"""Sending WhatsApp messages to the owner through CallMeBot (free, personal use only).

The bot writes to the one number that asked for the key. Its text passes through a third party,
so the WhatsApp rules carry only the store, the order id and the reason.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

from app.notifications.discord import WebhookError

API = "https://api.callmebot.com/whatsapp.php"
TIMEOUT = 30.0  # the bot answers slowly
MAX_TEXT = 1000

_LINK = re.compile(r"https://api\.callmebot\.com/whatsapp\.php\?\S+")
_PAIR = re.compile(r"^(\+?\d[\d\s().-]{6,20}\d)[\s,;|]+(\d{4,12})$")

# Tests replace this with an httpx.MockTransport; None means the real network.
transport: httpx.AsyncBaseTransport | None = None


def check_target(raw: str) -> str:
    """Accepts the link the bot sends with the key, or "phone key". Returns the clean link."""
    raw = raw.strip()
    phone = key = ""
    if link := _LINK.search(raw):
        # A "+" in a link means a space: both spellings of the number are accepted.
        query = parse_qs(urlsplit(link.group(0)).query)
        phone, key = query.get("phone", [""])[0], query.get("apikey", [""])[0]
    elif pair := _PAIR.match(raw):
        phone, key = pair.groups()
    digits = re.sub(r"\D", "", phone)
    if not 8 <= len(digits) <= 15 or not re.fullmatch(r"[\w-]{4,40}", key):
        raise ValueError(
            "For WhatsApp, enter your number with country code, a space and the CallMeBot key "
            "(+5491122334455 1234567), or paste the link the bot sent you."
        )
    return f"{API}?{urlencode({'phone': '+' + digits, 'apikey': key})}"


def hint(target: str) -> str:
    phone = parse_qs(urlsplit(target).query).get("phone", [""])[0]
    return f"WhatsApp …{phone[-4:]}"


def plain(text: str) -> str:
    """Discord markdown → WhatsApp."""
    text = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r"\2", text)
    return text.replace("**", "*").replace("`", "")


def text_of(body: dict[str, Any]) -> str:
    """The message stored for a delivery (a Discord embed) as WhatsApp text."""
    embed = body["embeds"][0]
    lines = [f"*{plain(embed['title']).replace('*', '')}*"] if embed.get("title") else []
    if embed.get("description"):
        lines.append(plain(embed["description"]))
    lines += [f"{plain(f['name'])}: {plain(f['value'])}" for f in embed.get("fields", [])]
    text = "\n".join(lines)
    return text if len(text) <= MAX_TEXT else text[: MAX_TEXT - 1] + "…"


async def post(target: str, body: dict[str, Any]) -> None:
    """Send one message. Errors never include the link: it holds the key."""
    query = parse_qs(urlsplit(target).query)
    params = {"phone": query["phone"][0], "text": text_of(body), "apikey": query["apikey"][0]}
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT, transport=transport) as client:
            response = await client.get(API, params=params)
    except httpx.HTTPError as exc:
        raise WebhookError(
            f"CallMeBot could not be reached: {type(exc).__name__}", retryable=True
        ) from None
    answer = response.text.lower()
    if "apikey is invalid" in answer or "apikey invalid" in answer:
        raise WebhookError("CallMeBot refused the number or the key.", retryable=False)
    if response.status_code == 200 and "error" not in answer:
        return
    raise WebhookError(
        f"CallMeBot did not accept the message ({response.status_code}).",
        retryable=response.status_code == 429 or response.status_code >= 500,
    )

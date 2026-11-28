"""Job handler: read the FunPay prices of a store's resale listings."""

from __future__ import annotations

from typing import Any

from app.core.jobs import JobContext
from app.core.modules import ModuleContext
from app.core.platform import Platform
from app.resale import service


async def run(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    assert ctx.store_id is not None
    platform: Platform = ctx.services["platform"]
    return {"read": await service.watch_prices(platform, ctx.store_id)}


def register(ctx: ModuleContext) -> None:
    ctx.jobs.register(service.PRICE_JOB, run)

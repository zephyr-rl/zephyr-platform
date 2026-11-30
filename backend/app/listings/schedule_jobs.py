"""Job handler of the offer schedule."""

from __future__ import annotations

from typing import Any

from app.core import audit
from app.core.jobs import JobContext
from app.core.modules import ModuleContext
from app.core.platform import Platform
from app.listings import schedule, service

SYNC_JOB = "listings.sync"
SYNC_ACTOR = audit.Actor.system("offers-read")


async def run(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    assert ctx.store_id is not None
    platform: Platform = ctx.services["platform"]
    return {"changed": await schedule.run_store(platform, ctx.store_id)}


async def sync(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    """Read the store's offers (state, quantity, expiry) so the panel and restock see what the
    marketplace shows. Only reads."""
    assert ctx.store_id is not None
    platform: Platform = ctx.services["platform"]
    async with platform.db.sessionmaker() as session:
        try:
            result = await service.sync_listings(
                session, platform, SYNC_ACTOR, ctx.store_id, quiet=True
            )
        except service.ListingError:
            return {"skipped": "no marketplace connection"}
        await session.commit()
    return {"updated": result.updated, "removed": result.removed, "errors": result.errors}


def register(ctx: ModuleContext) -> None:
    ctx.jobs.register(schedule.RUN_JOB, run)
    ctx.jobs.register(SYNC_JOB, sync)

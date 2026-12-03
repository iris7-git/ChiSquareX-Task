from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import SessionLocal
from app.models import AppSetting


async def load_webhook_url() -> str | None:
    async with SessionLocal() as s:
        return await s.scalar(select(AppSetting.webhook_url).where(AppSetting.id == 1))


async def save_webhook_url(session: AsyncSession, url: str | None) -> None:
    await session.execute(
        pg_insert(AppSetting)
        .values(id=1, webhook_url=url)
        .on_conflict_do_update(index_elements=["id"], set_={"webhook_url": url, "updated_at": func.now()})
    )
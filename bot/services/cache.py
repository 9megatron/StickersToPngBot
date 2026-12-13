from typing import Optional
from bot.database import (
    StickerCache,
    get_sticker_cache,
    create_sticker_cache,
    increment_sticker_cache_hits,
    DatabaseSession,
)
import structlog

logger = structlog.get_logger(__name__)


class CacheService:
    """Service for managing sticker cache using SQLite + Telegram file_ids."""

    @staticmethod
    async def get_sticker_entry(cache_key: str) -> Optional[StickerCache]:
        """Get full cached sticker entry by cache key."""
        async with DatabaseSession() as session:
            cache_entry = await get_sticker_cache(session, cache_key)
            if cache_entry:
                await increment_sticker_cache_hits(session, cache_key)
                logger.info("sticker_cache_hit", cache_key=cache_key[:16])
                return cache_entry
        return None

    @staticmethod
    async def get_sticker_file_id(file_unique_id: str) -> Optional[str]:
        """Get cached sticker file_id by file_unique_id."""
        entry = await CacheService.get_sticker_entry(file_unique_id)
        return entry.file_id if entry else None

    @staticmethod
    async def set_sticker_cache(
        file_unique_id: str,
        file_id: str,
        is_animated: bool,
        is_video: bool,
        width: int | None,
        height: int | None,
        file_size: int,
        mime_type: str,
    ) -> None:
        """Cache sticker file_id."""
        async with DatabaseSession() as session:
            await create_sticker_cache(
                session=session,
                file_unique_id=file_unique_id,
                file_id=file_id,
                is_animated=is_animated,
                is_video=is_video,
                width=width,
                height=height,
                file_size=file_size,
                mime_type=mime_type,
            )
            logger.info("sticker_cache_set", cache_key=file_unique_id[:16])


cache_service = CacheService()

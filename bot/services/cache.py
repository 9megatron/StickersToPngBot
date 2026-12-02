from typing import Optional
from bot.database import (
    get_audio_cache,
    create_audio_cache,
    increment_audio_cache_hits,
    get_sticker_cache,
    create_sticker_cache,
    increment_sticker_cache_hits,
    hash_url,
    DatabaseSession,
)
from bot.config import settings
import structlog

logger = structlog.get_logger(__name__)


class CacheService:
    """Service for managing audio and sticker cache using SQLite + Telegram file_ids."""

    @staticmethod
    async def get_audio_file_id(url: str) -> Optional[str]:
        """Get cached audio file_id for URL."""
        url_hash = hash_url(url)
        async with DatabaseSession() as session:
            cache_entry = await get_audio_cache(session, url_hash)
            if cache_entry:
                await increment_audio_cache_hits(session, url_hash)
                logger.info("cache_hit", url_hash=url_hash[:8], platform=cache_entry.platform)
                return cache_entry.file_id
        return None

    @staticmethod
    async def set_audio_cache(
        url: str,
        platform: str,
        file_id: str,
        file_unique_id: str | None,
        file_size: int,
        duration: int | None,
        title: str | None,
        performer: str | None,
        mime_type: str = "audio/mpeg",
    ) -> None:
        """Cache audio file_id for URL."""
        async with DatabaseSession() as session:
            await create_audio_cache(
                session=session,
                url=url,
                platform=platform,
                file_id=file_id,
                file_unique_id=file_unique_id,
                file_size=file_size,
                duration=duration,
                title=title,
                performer=performer,
                mime_type=mime_type,
            )
            logger.info("cache_set", url_hash=hash_url(url)[:8], platform=platform)

    @staticmethod
    async def get_sticker_file_id(file_unique_id: str) -> Optional[str]:
        """Get cached sticker file_id by file_unique_id."""
        async with DatabaseSession() as session:
            cache_entry = await get_sticker_cache(session, file_unique_id)
            if cache_entry:
                await increment_sticker_cache_hits(session, file_unique_id)
                logger.info("sticker_cache_hit", file_unique_id=file_unique_id[:8])
                return cache_entry.file_id
        return None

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
            logger.info("sticker_cache_set", file_unique_id=file_unique_id[:8])


cache_service = CacheService()
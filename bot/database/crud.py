from datetime import datetime, timedelta
from typing import Optional
from sqlalchemy import select, update, delete, func, and_
from sqlalchemy.ext.asyncio import AsyncSession
from bot.database.models import (
    User,
    StickerCache,
    RateLimit,
    BotLog,
)
from bot.config import settings
import xxhash


# User CRUD
async def get_or_create_user(
    session: AsyncSession,
    user_id: int,
    username: str | None = None,
    first_name: str | None = None,
    last_name: str | None = None,
    language_code: str | None = None,
    is_premium: bool = False,
    is_bot: bool = False,
) -> User:
    """Get existing user or create new one."""
    result = await session.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if user:
        # Update info if changed
        user.username = username
        user.first_name = first_name
        user.last_name = last_name
        user.language_code = language_code
        user.is_premium = is_premium
        user.is_bot = is_bot
        user.last_activity = datetime.utcnow()
        user.request_count_total += 1
    else:
        user = User(
            id=user_id,
            username=username,
            first_name=first_name,
            last_name=last_name,
            language_code=language_code,
            is_premium=is_premium,
            is_bot=is_bot,
        )
        session.add(user)

    return user


async def increment_cache_hits(session: AsyncSession, user_id: int) -> None:
    """Increment user cache hits counter."""
    await session.execute(
        update(User)
        .where(User.id == user_id)
        .values(cache_hits=User.cache_hits + 1)
    )


# StickerCache CRUD
async def get_sticker_cache(
    session: AsyncSession, file_unique_id: str
) -> StickerCache | None:
    """Get non-expired sticker cache entry by file_unique_id."""
    now = datetime.utcnow()
    result = await session.execute(
        select(StickerCache).where(
            StickerCache.file_unique_id == file_unique_id,
            (StickerCache.expires_at.is_(None)) | (StickerCache.expires_at > now),
        )
    )
    return result.scalar_one_or_none()


async def create_sticker_cache(
    session: AsyncSession,
    file_unique_id: str,
    file_id: str,
    is_animated: bool,
    is_video: bool,
    width: int | None,
    height: int | None,
    file_size: int,
    mime_type: str,
) -> StickerCache:
    """Create or update sticker cache entry."""
    expires_at = datetime.utcnow() + timedelta(days=settings.sticker_cache_ttl_days)

    cache_entry = StickerCache(
        file_unique_id=file_unique_id,
        file_id=file_id,
        is_animated=is_animated,
        is_video=is_video,
        width=width,
        height=height,
        file_size=file_size,
        mime_type=mime_type,
        expires_at=expires_at,
    )
    return await session.merge(cache_entry)


async def increment_sticker_cache_hits(
    session: AsyncSession, file_unique_id: str
) -> None:
    """Increment sticker cache hits and update last_accessed."""
    await session.execute(
        update(StickerCache)
        .where(StickerCache.file_unique_id == file_unique_id)
        .values(hits=StickerCache.hits + 1, last_accessed=datetime.utcnow())
    )


# RateLimit CRUD
async def get_rate_limit(session: AsyncSession, user_id: int) -> RateLimit | None:
    """Get rate limit entry for user."""
    result = await session.execute(
        select(RateLimit).where(RateLimit.user_id == user_id)
    )
    return result.scalar_one_or_none()


async def check_rate_limit(
    session: AsyncSession, user_id: int
) -> tuple[bool, dict[str, int]]:
    """
    Check and update rate limits for user.
    Returns (allowed, remaining_counts).
    """
    now = datetime.utcnow()
    rate_limit = await get_rate_limit(session, user_id)

    if not rate_limit:
        rate_limit = RateLimit(user_id=user_id)
        session.add(rate_limit)
        await session.flush()

    # Check if blocked
    if rate_limit.is_blocked and rate_limit.blocked_until:
        if rate_limit.blocked_until > now:
            return False, {"minute": 0, "hour": 0, "day": 0}
        else:
            # Block expired
            rate_limit.is_blocked = False
            rate_limit.blocked_until = None
            rate_limit.block_reason = None

    # Reset windows if needed
    if now - rate_limit.minute_window_start >= timedelta(minutes=1):
        rate_limit.minute_count = 0
        rate_limit.minute_window_start = now

    if now - rate_limit.hour_window_start >= timedelta(hours=1):
        rate_limit.hour_count = 0
        rate_limit.hour_window_start = now

    if now - rate_limit.day_window_start >= timedelta(days=1):
        rate_limit.day_count = 0
        rate_limit.day_window_start = now

    # Check limits
    minute_allowed = rate_limit.minute_count < settings.rate_limit_rpm
    hour_allowed = rate_limit.hour_count < settings.rate_limit_rph
    day_allowed = rate_limit.day_count < settings.rate_limit_rpd

    allowed = minute_allowed and hour_allowed and day_allowed

    if allowed:
        rate_limit.minute_count += 1
        rate_limit.hour_count += 1
        rate_limit.day_count += 1
        rate_limit.updated_at = now

    remaining = {
        "minute": max(0, settings.rate_limit_rpm - rate_limit.minute_count),
        "hour": max(0, settings.rate_limit_rph - rate_limit.hour_count),
        "day": max(0, settings.rate_limit_rpd - rate_limit.day_count),
    }

    return allowed, remaining


async def block_user(
    session: AsyncSession,
    user_id: int,
    duration_minutes: int = 60,
    reason: str = "Rate limit exceeded",
) -> None:
    """Block user for specified duration."""
    rate_limit = await get_rate_limit(session, user_id)
    if not rate_limit:
        rate_limit = RateLimit(user_id=user_id)
        session.add(rate_limit)

    rate_limit.is_blocked = True
    rate_limit.blocked_until = datetime.utcnow() + timedelta(minutes=duration_minutes)
    rate_limit.block_reason = reason
    rate_limit.updated_at = datetime.utcnow()


# BotLog CRUD
async def add_log(
    session: AsyncSession,
    level: str,
    event_type: str,
    message: str,
    user_id: int | None = None,
    username: str | None = None,
    meta_data: str | None = None,
) -> BotLog:
    """Add log entry."""
    log = BotLog(
        user_id=user_id,
        username=username,
        level=level,
        event_type=event_type,
        message=message,
        meta_data=meta_data,
    )
    session.add(log)
    return log


async def get_user_stats(session: AsyncSession, user_id: int) -> dict:
    """Get user statistics."""
    user = await session.execute(select(User).where(User.id == user_id))
    user = user.scalar_one_or_none()

    if not user:
        return {}

    return {
        "user_id": user.id,
        "username": user.username,
        "first_name": user.first_name,
        "total_requests": user.request_count_total,
        "cache_hits": user.cache_hits,
        "created_at": user.created_at,
        "last_activity": user.last_activity,
    }
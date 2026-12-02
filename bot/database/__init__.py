from bot.database.connection import (
    engine,
    async_session_maker,
    init_db,
    close_db,
    get_session,
    DatabaseSession,
)
from bot.database.models import (
    Base,
    User,
    AudioCache,
    StickerCache,
    RateLimit,
    BotLog,
)
from bot.database.crud import (
    get_or_create_user,
    increment_cache_hits,
    get_audio_cache,
    create_audio_cache,
    increment_audio_cache_hits,
    cleanup_expired_audio_cache,
    get_sticker_cache,
    create_sticker_cache,
    increment_sticker_cache_hits,
    check_rate_limit,
    block_user,
    add_log,
    get_user_stats,
    hash_url,
)

__all__ = [
    # Connection
    "engine",
    "async_session_maker",
    "init_db",
    "close_db",
    "get_session",
    "DatabaseSession",
    # Models
    "Base",
    "User",
    "AudioCache",
    "StickerCache",
    "RateLimit",
    "BotLog",
    # CRUD
    "get_or_create_user",
    "increment_cache_hits",
    "get_audio_cache",
    "create_audio_cache",
    "increment_audio_cache_hits",
    "cleanup_expired_audio_cache",
    "get_sticker_cache",
    "create_sticker_cache",
    "increment_sticker_cache_hits",
    "check_rate_limit",
    "block_user",
    "add_log",
    "get_user_stats",
    "hash_url",
]
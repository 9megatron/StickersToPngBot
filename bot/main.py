import asyncio
import logging
import sys
from contextlib import asynccontextmanager

import structlog
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import ErrorEvent

from bot.config import settings
from bot.database import init_db, close_db
from bot.handlers import (
    menu_router,
    audio_router,
    sticker_router,
    admin_router,
)
from bot.middleware import (
    LoggingMiddleware,
    ThrottlingMiddleware,
    UserTrackingMiddleware,
)

# Configure structlog
structlog.configure(
    processors=[
        structlog.stdlib.filter_by_level,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.UnicodeDecoder(),
        structlog.processors.JSONRenderer() if settings.log_format == "json" else structlog.dev.ConsoleRenderer(),
    ],
    context_class=dict,
    logger_factory=structlog.stdlib.LoggerFactory(),
    cache_logger_on_first_use=True,
)

# Configure standard logging
logging.basicConfig(
    format="%(message)s",
    stream=sys.stdout,
    level=getattr(logging, settings.log_level.upper()),
)

logger = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(dp: Dispatcher):
    """Application lifespan manager."""
    # Startup
    logger.info("starting_bot", version="1.0.0")
    await init_db()
    logger.info("database_initialized")

    yield

    # Shutdown
    logger.info("shutting_down")
    await close_db()
    logger.info("database_closed")


async def main():
    """Main entry point."""
    # Validate token
    if not settings.bot_token or settings.bot_token == "dummy_token":
        logger.error("bot_token_missing")
        print("\n❌ Ошибка: BOT_TOKEN не найден в .env файле!")
        print("Создай бота через @BotFather и добавь токен в .env:")
        print("BOT_TOKEN=123456789:ABCDEFGHIJKLMNOPQRSTUVWXYZ\n")
        return

    # Create bot and dispatcher
    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher(storage=MemoryStorage())

    # Register middleware (order matters!)
    dp.update.middleware(UserTrackingMiddleware())      # Track users first
    dp.update.middleware(LoggingMiddleware())           # Log all updates
    dp.message.middleware(ThrottlingMiddleware(rate_limit=30, window_seconds=1.0))  # Throttle messages

    # Register routers
    dp.include_router(menu_router)
    dp.include_router(audio_router)
    dp.include_router(sticker_router)
    dp.include_router(admin_router)

    # Error handler
    @dp.errors()
    async def error_handler(event: ErrorEvent):
        logger.error("unhandled_error", error=str(event.exception), update_type=type(event.update).__name__)
        return True  # Suppress exception

    # Startup info
    bot_info = await bot.get_me()
    logger.info("bot_started", username=bot_info.username, id=bot_info.id)

    print(f"\n✅ Бот @{bot_info.username} запущен!")
    print(f"🆔 ID: {bot_info.id}")
    print(f"📋 Команды:")
    print(f"   /start  — Главное меню")
    print(f"   /audio   — Конвертировать видео в аудио")
    print(f"   /sticker — Конвертировать стикер")
    print(f"   /stats   — Моя статистика")
    print(f"   /help    — Помощь")
    if settings.admin_ids:
        print(f"   /admin   — Админ-панель (только для админов)")
    print(f"\n⏳ Ожидание обновлений... (Ctrl+C для остановки)\n")

    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("bot_stopped_by_user")
        print("\n👋 Бот остановлен")
    except Exception as e:
        logger.error("fatal_error", error=str(e))
        print(f"\n💥 Критическая ошибка: {e}")
        sys.exit(1)
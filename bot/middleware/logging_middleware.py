import time
import structlog
from typing import Callable, Awaitable, Any
from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, Message, CallbackQuery, InlineQuery
from bot.database import add_log, DatabaseSession
from bot.config import settings

logger = structlog.get_logger(__name__)


class LoggingMiddleware(BaseMiddleware):
    """Middleware for logging all updates and errors."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        start_time = time.time()
        user_id = None
        username = None
        event_type = "unknown"

        # Extract user info and event type
        if isinstance(event, Message):
            user_id = event.from_user.id if event.from_user else None
            username = event.from_user.username if event.from_user else None
            if event.text and event.text.startswith("/"):
                event_type = f"command_{event.text.split()[0][1:]}"
            elif event.sticker:
                event_type = "sticker_received"
            elif event.text and event.text.startswith("http"):
                event_type = "url_received"
            else:
                event_type = "message"
        elif isinstance(event, CallbackQuery):
            user_id = event.from_user.id
            username = event.from_user.username
            event_type = f"callback_{event.data}"
        elif isinstance(event, InlineQuery):
            user_id = event.from_user.id
            username = event.from_user.username
            event_type = "inline_query"

        try:
            result = await handler(event, data)

            # Log successful processing
            duration = time.time() - start_time
            if user_id and duration > 1.0:  # Log slow requests
                logger.warning(
                    "slow_request",
                    user_id=user_id,
                    username=username,
                    event_type=event_type,
                    duration_ms=round(duration * 1000),
                )

            return result

        except Exception as e:
            # Log error
            duration = time.time() - start_time
            logger.error(
                "update_error",
                user_id=user_id,
                username=username,
                event_type=event_type,
                error=str(e),
                error_type=type(e).__name__,
                duration_ms=round(duration * 1000),
            )

            # Save to database
            try:
                async with DatabaseSession() as session:
                    await add_log(
                        session=session,
                        level="ERROR",
                        event_type=event_type,
                        message=f"{type(e).__name__}: {str(e)}",
                        user_id=user_id,
                        username=username,
                    )
            except Exception as db_e:
                logger.error("failed_to_save_error_log", error=str(db_e))

            # Re-raise to let error handler deal with it
            raise


class ThrottlingMiddleware(BaseMiddleware):
    """Middleware for request throttling per user."""

    def __init__(self, rate_limit: int = 30, window_seconds: float = 1.0):
        self.rate_limit = rate_limit
        self.window_seconds = window_seconds
        self._user_requests: dict[int, list[float]] = {}

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user_id = None
        if isinstance(event, (Message, CallbackQuery, InlineQuery)):
            user_id = event.from_user.id if event.from_user else None

        if user_id is None:
            return await handler(event, data)

        now = time.time()
        # Clean old requests
        if user_id in self._user_requests:
            self._user_requests[user_id] = [
                t for t in self._user_requests[user_id] if now - t < self.window_seconds
            ]
        else:
            self._user_requests[user_id] = []

        # Check limit
        if len(self._user_requests[user_id]) >= self.rate_limit:
            # Send throttling message if it's a message
            if isinstance(event, Message):
                try:
                    await event.answer(
                        "⚠️ Слишком много запросов. Подождите немного перед следующим."
                    )
                except Exception:
                    pass
            return None

        # Add current request
        self._user_requests[user_id].append(now)

        return await handler(event, data)


class UserTrackingMiddleware(BaseMiddleware):
    """Middleware for tracking users in database."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user = None
        if isinstance(event, (Message, CallbackQuery, InlineQuery)):
            user = event.from_user

        if user and not user.is_bot:
            # Get or create user in database
            async with DatabaseSession() as session:
                from bot.database import get_or_create_user
                await get_or_create_user(
                    session=session,
                    user_id=user.id,
                    username=user.username,
                    first_name=user.first_name,
                    last_name=user.last_name,
                    language_code=user.language_code,
                    is_premium=user.is_premium or False,
                    is_bot=user.is_bot,
                )

        return await handler(event, data)
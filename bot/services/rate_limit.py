from dataclasses import dataclass
from bot.database import check_rate_limit, block_user, DatabaseSession
from bot.config import settings
import structlog

logger = structlog.get_logger(__name__)


@dataclass
class RateLimitResult:
    allowed: bool
    remaining_minute: int
    remaining_hour: int
    remaining_day: int
    retry_after_seconds: int | None = None


class RateLimitService:
    """Service for rate limiting using persistent SQLite storage."""

    @staticmethod
    async def check_limit(user_id: int) -> RateLimitResult:
        """Check if user is allowed to make a request."""
        # Skip rate limits in debug mode
        if settings.debug:
            return RateLimitResult(
                allowed=True,
                remaining_minute=999,
                remaining_hour=999,
                remaining_day=999,
            )

        async with DatabaseSession() as session:
            allowed, remaining = await check_rate_limit(session, user_id)

            if not allowed:
                # Calculate retry time (simplified - assume minute window)
                retry_after = 60
                logger.warning(
                    "rate_limit_exceeded",
                    user_id=user_id,
                    remaining=remaining,
                )
                return RateLimitResult(
                    allowed=False,
                    remaining_minute=remaining["minute"],
                    remaining_hour=remaining["hour"],
                    remaining_day=remaining["day"],
                    retry_after_seconds=retry_after,
                )

            return RateLimitResult(
                allowed=True,
                remaining_minute=remaining["minute"],
                remaining_hour=remaining["hour"],
                remaining_day=remaining["day"],
            )

    @staticmethod
    async def block_user(
        user_id: int,
        duration_minutes: int = 60,
        reason: str = "Rate limit exceeded",
    ) -> None:
        """Block user for specified duration."""
        async with DatabaseSession() as session:
            await block_user(session, user_id, duration_minutes, reason)
            logger.warning("user_blocked", user_id=user_id, duration=duration_minutes, reason=reason)


rate_limit_service = RateLimitService()
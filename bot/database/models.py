from datetime import datetime
from sqlalchemy import (
    BigInteger,
    String,
    DateTime,
    Integer,
    Boolean,
    Index,
    func,
    Text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)  # Telegram user_id
    username: Mapped[str | None] = mapped_column(String(255), nullable=True)
    first_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    last_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    language_code: Mapped[str | None] = mapped_column(String(10), nullable=True)
    is_premium: Mapped[bool] = mapped_column(Boolean, default=False)
    is_bot: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    last_activity: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )
    request_count_total: Mapped[int] = mapped_column(Integer, default=0)
    cache_hits: Mapped[int] = mapped_column(Integer, default=0)

    def __repr__(self) -> str:
        return f"<User(id={self.id}, username={self.username})>"


class AudioCache(Base):
    __tablename__ = "audio_cache"
    __table_args__ = (
        Index("ix_audio_cache_platform", "platform"),
        Index("ix_audio_cache_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    url_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    platform: Mapped[str] = mapped_column(String(32), nullable=False)  # tiktok, instagram, youtube
    original_url: Mapped[str] = mapped_column(Text, nullable=False)
    file_id: Mapped[str] = mapped_column(String(255), nullable=False)  # Telegram file_id
    file_unique_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    duration: Mapped[int | None] = mapped_column(Integer, nullable=True)  # seconds
    title: Mapped[str | None] = mapped_column(String(512), nullable=True)
    performer: Mapped[str | None] = mapped_column(String(255), nullable=True)
    mime_type: Mapped[str] = mapped_column(String(64), default="audio/mpeg")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    hits: Mapped[int] = mapped_column(Integer, default=0)
    last_accessed: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )

    def __repr__(self) -> str:
        return f"<AudioCache(url_hash={self.url_hash[:8]}..., platform={self.platform})>"


class StickerCache(Base):
    __tablename__ = "sticker_cache"
    __table_args__ = (
        Index("ix_sticker_cache_created_at", "created_at"),
    )

    file_unique_id: Mapped[str] = mapped_column(
        String(64), primary_key=True
    )  # Telegram file_unique_id
    file_id: Mapped[str] = mapped_column(String(255), nullable=False)  # Telegram file_id
    is_animated: Mapped[bool] = mapped_column(Boolean, default=False)
    is_video: Mapped[bool] = mapped_column(Boolean, default=False)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    hits: Mapped[int] = mapped_column(Integer, default=0)
    last_accessed: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )

    def __repr__(self) -> str:
        return f"<StickerCache(file_unique_id={self.file_unique_id[:8]}..., animated={self.is_animated})>"


class RateLimit(Base):
    __tablename__ = "rate_limits"
    __table_args__ = (
        Index("ix_rate_limits_user_id", "user_id", unique=True),
        Index("ix_rate_limits_minute_window_start", "minute_window_start"),
    )

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    # Minute window
    minute_count: Mapped[int] = mapped_column(Integer, default=0)
    minute_window_start: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    # Hour window
    hour_count: Mapped[int] = mapped_column(Integer, default=0)
    hour_window_start: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    # Day window
    day_count: Mapped[int] = mapped_column(Integer, default=0)
    day_window_start: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    is_blocked: Mapped[bool] = mapped_column(Boolean, default=False)
    blocked_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    block_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )

    def __repr__(self) -> str:
        return f"<RateLimit(user_id={self.user_id}, minute={self.minute_count}, hour={self.hour_count}, day={self.day_count})>"


class BotLog(Base):
    __tablename__ = "bot_logs"
    __table_args__ = (
        Index("ix_bot_logs_user_id", "user_id"),
        Index("ix_bot_logs_level", "level"),
        Index("ix_bot_logs_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    username: Mapped[str | None] = mapped_column(String(255), nullable=True)
    level: Mapped[str] = mapped_column(String(16), nullable=False)  # INFO, WARNING, ERROR
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)  # audio_request, sticker_request, error, etc.
    message: Mapped[str] = mapped_column(Text, nullable=False)
    meta_data: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    def __repr__(self) -> str:
        return f"<BotLog(id={self.id}, level={self.level}, event={self.event_type})>"
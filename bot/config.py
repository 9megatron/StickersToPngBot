from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, field_validator
from typing import Optional


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Bot
    bot_token: str = Field(..., validation_alias="BOT_TOKEN")
    bot_parse_mode: str = Field(default="HTML", validation_alias="BOT_PARSE_MODE")

    # Database
    database_url: str = Field(
        default="sqlite+aiosqlite:///./data/bot.db",
        validation_alias="DATABASE_URL",
    )

    # Rate Limits (free tier)
    rate_limit_rpm: int = Field(default=5, validation_alias="RATE_LIMIT_RPM")
    rate_limit_rph: int = Field(default=20, validation_alias="RATE_LIMIT_RPH")
    rate_limit_rpd: int = Field(default=50, validation_alias="RATE_LIMIT_RPD")
    max_video_duration: int = Field(default=600, validation_alias="MAX_VIDEO_DURATION")

    # Debug mode (disables rate limits, etc.)
    debug: bool = Field(default=False, validation_alias="DEBUG")

    # Cache
    cache_ttl_days: int = Field(default=30, validation_alias="CACHE_TTL_DAYS")
    sticker_cache_ttl_days: int = Field(default=365, validation_alias="STICKER_CACHE_TTL_DAYS")

    # yt-dlp
    ytdlp_format: str = Field(
        default="bestaudio[ext=m4a]/bestaudio/best",
        validation_alias="YTDLP_FORMAT",
    )
    ytdlp_audio_quality: str = Field(default="192K", validation_alias="YTDLP_AUDIO_QUALITY")
    ytdlp_proxy: str | None = Field(default=None, validation_alias="YTDLP_PROXY")

    # Admin (optional) - store as string, parse in validator
    admin_ids_raw: str = Field(default="", validation_alias="ADMIN_IDS")
    
    @field_validator("admin_ids_raw", mode="before")
    @classmethod
    def parse_admin_ids(cls, v):
        if isinstance(v, str):
            if not v.strip():
                return ""
            # Try to parse as comma-separated
            try:
                ids = [int(x.strip()) for x in v.split(",") if x.strip()]
                return ",".join(str(x) for x in ids)
            except ValueError:
                return ""
        if isinstance(v, list):
            return ",".join(str(x) for x in v)
        return ""

    @property
    def admin_ids(self) -> list[int]:
        if not self.admin_ids_raw:
            return []
        try:
            return [int(x.strip()) for x in self.admin_ids_raw.split(",") if x.strip()]
        except ValueError:
            return []

    error_chat_id: int | None = Field(default=None, validation_alias="ERROR_CHAT_ID")

    # Logging
    log_level: str = Field(default="INFO", validation_alias="LOG_LEVEL")
    log_format: str = Field(default="json", validation_alias="LOG_FORMAT")  # json or console

    # File size limits
    max_file_size_mb: int = Field(default=50, validation_alias="MAX_FILE_SIZE_MB")

    @property
    def max_file_size_bytes(self) -> int:
        return self.max_file_size_mb * 1024 * 1024

    @property
    def admin_id_set(self) -> set[int]:
        return set(self.admin_ids)

    def is_admin(self, user_id: int) -> bool:
        return user_id in self.admin_id_set


settings = Settings()
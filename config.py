import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


@dataclass
class Config:
    bot_token: str = os.getenv("BOT_TOKEN", "")
    redis_url: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    rate_limit: int = int(os.getenv("RATE_LIMIT", "5"))
    cache_ttl: int = int(os.getenv("CACHE_TTL", "86400"))  # 24 hours
    max_file_size: int = 50 * 1024 * 1024  # 50MB - лимит Telegram


config = Config()
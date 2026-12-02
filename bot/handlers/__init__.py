from bot.handlers.menu import router as menu_router
from bot.handlers.audio import router as audio_router
from bot.handlers.sticker import router as sticker_router
from bot.handlers.admin import router as admin_router

__all__ = [
    "menu_router",
    "audio_router",
    "sticker_router",
    "admin_router",
]
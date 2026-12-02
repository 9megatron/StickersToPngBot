from aiogram.types import (
    ReplyKeyboardMarkup,
    KeyboardButton,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)
from aiogram.utils.keyboard import ReplyKeyboardBuilder, InlineKeyboardBuilder


def get_main_menu_keyboard() -> ReplyKeyboardMarkup:
    """Get main reply keyboard menu."""
    builder = ReplyKeyboardBuilder()
    builder.button(text="🎵 Видео → Аудио")
    builder.button(text="🖼 Стикер → PNG/GIF")
    builder.button(text="📊 Моя статистика")
    builder.button(text="ℹ️ Помощь")
    builder.adjust(2, 2)
    return builder.as_markup(resize_keyboard=True, one_time_keyboard=False)


def get_audio_inline_keyboard() -> InlineKeyboardMarkup:
    """Get inline keyboard for audio conversion."""
    builder = InlineKeyboardBuilder()
    builder.button(text="📋 Пришли ссылку на видео", switch_inline_query="audio")
    builder.button(text="❓ Как использовать", callback_data="help_audio")
    builder.adjust(1)
    return builder.as_markup()


def get_sticker_inline_keyboard() -> InlineKeyboardMarkup:
    """Get inline keyboard for sticker conversion."""
    builder = InlineKeyboardBuilder()
    builder.button(text="📎 Пришли стикер", switch_inline_query="sticker")
    builder.button(text="❓ Как использовать", callback_data="help_sticker")
    builder.adjust(1)
    return builder.as_markup()


def get_result_keyboard(
    action_type: str,  # "audio" or "sticker"
    file_id: str | None = None,
) -> InlineKeyboardMarkup:
    """Get inline keyboard for result message."""
    builder = InlineKeyboardBuilder()

    if action_type == "audio":
        builder.button(text="🔁 Ещё раз", switch_inline_query="audio")
        builder.button(text="📤 Поделиться", switch_inline_query=f"share_audio_{file_id}" if file_id else "share_audio")
    elif action_type == "sticker":
        builder.button(text="🔁 Ещё раз", switch_inline_query="sticker")
        builder.button(text="📤 Поделиться", switch_inline_query=f"share_sticker_{file_id}" if file_id else "share_sticker")

    builder.button(text="❌ Удалить", callback_data="delete_message")
    builder.adjust(2, 1)
    return builder.as_markup()


def get_help_keyboard() -> InlineKeyboardMarkup:
    """Get help inline keyboard."""
    builder = InlineKeyboardBuilder()
    builder.button(text="🎵 Конвертировать видео", switch_inline_query="audio")
    builder.button(text="🖼️ Конвертировать стикер", switch_inline_query="sticker")
    builder.adjust(1)
    return builder.as_markup()


def get_admin_keyboard() -> InlineKeyboardMarkup:
    """Get admin inline keyboard."""
    builder = InlineKeyboardBuilder()
    builder.button(text="📊 Статистика бота", callback_data="admin_stats")
    builder.button(text="👥 Пользователи", callback_data="admin_users")
    builder.button(text="🧹 Очистить кэш", callback_data="admin_clear_cache")
    builder.button(text="📢 Рассылка", callback_data="admin_broadcast")
    builder.adjust(2)
    return builder.as_markup()
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.filters import Command
from bot.keyboards import (
    get_main_menu_keyboard,
    get_sticker_inline_keyboard,
    get_help_keyboard,
)
from bot.utils import escape_html
from bot.config import settings
from bot.database import get_user_stats, add_log, DatabaseSession
import structlog

logger = structlog.get_logger(__name__)
router = Router()


@router.message(Command("start"))
async def cmd_start(message: Message):
    """Handle /start command."""
    welcome_text = (
        f"👋 Привет, {escape_html(message.from_user.first_name or 'друг')}!\n\n"
        "Я — <b>StickersToPngBot</b>. Могу помочь тебе:\n\n"
        "🖼 <b>Стикер → PNG/GIF</b> — пришли любой стикер из Telegram,\n"
        "   и я конвертирую его в картинку (PNG для статичных, GIF для анимированных/видео).\n\n"
        "Выбери действие в меню ниже 👇"
    )

    await message.answer(
        welcome_text,
        reply_markup=get_main_menu_keyboard(),
        parse_mode="HTML",
    )


@router.message(Command("help"))
async def cmd_help(message: Message):
    """Handle /help command."""
    help_text = (
        "📚 <b>Как пользоваться ботом:</b>\n\n"
        "<b>🖼 Стикер в PNG/GIF:</b>\n"
        "1. Нажми «🖼 Стикер → PNG/GIF» или отправь команду /sticker\n"
        "2. Пришли любой стикер из Telegram (просто перешли его)\n"
        "3. Получишь PNG (статичный) или GIF (анимированный/видео)!\n\n"
        "<b>⚡ Лимиты:</b>\n"
        f"• {settings.rate_limit_rpm} запросов в минуту\n"
        f"• {settings.rate_limit_rph} запросов в час\n"
        f"• {settings.rate_limit_rpd} запросов в день\n\n"
        "<b>💡 Совет:</b> Уже конвертированные стикеры кэшируются — "
        "повторные запросы работают мгновенно!"
    )

    await message.answer(help_text, parse_mode="HTML", reply_markup=get_help_keyboard())


@router.message(F.text == "🖼 Стикер → PNG/GIF")
@router.message(Command("sticker"))
async def cmd_sticker_menu(message: Message):
    """Show sticker conversion menu."""
    await message.answer(
        "🖼 <b>Конвертер стикеров</b>\n\n"
        "Пришли любой стикер из Telegram (просто перешли его в чат),\n"
        "и я конвертирую его:\n\n"
        "• Статичный стикер (WebP) → <b>PNG</b>\n"
        "• Анимированный стикер (WebP) → <b>GIF</b>\n"
        "• Видео-стикер (WebM/MP4) → <b>GIF</b>\n\n"
        "Работает мгновенно для уже конвертированных стикеров!",
        parse_mode="HTML",
        reply_markup=get_sticker_inline_keyboard(),
    )


@router.message(F.text == "📊 Моя статистика")
@router.message(Command("stats"))
async def cmd_stats(message: Message):
    """Show user statistics."""
    async with DatabaseSession() as session:
        stats = await get_user_stats(session, message.from_user.id)

    if not stats:
        await message.answer("📊 Статистика пока недоступна.")
        return

    stats_text = (
        f"📊 <b>Твоя статистика:</b>\n\n"
        f"👤 <b>Имя:</b> {escape_html(stats.get('first_name', '—'))}\n"
        f"🆔 <b>ID:</b> <code>{stats['user_id']}</code>\n"
        f"📝 <b>Всего запросов:</b> {stats['total_requests']}\n"
        f"⚡ <b>Кэш-попаданий:</b> {stats['cache_hits']}\n"
        f"📅 <b>Первый запуск:</b> {stats['created_at'].strftime('%d.%m.%Y %H:%M')}\n"
        f"🕐 <b>Последняя активность:</b> {stats['last_activity'].strftime('%d.%m.%Y %H:%M')}"
    )

    await message.answer(stats_text, parse_mode="HTML")


@router.message(F.text == "ℹ️ Помощь")
async def cmd_help_menu(message: Message):
    """Handle help button from main menu."""
    await cmd_help(message)


@router.callback_query(F.data == "help_sticker")
async def cb_help_sticker(callback: CallbackQuery):
    """Handle help sticker callback."""
    await callback.message.edit_text(
        "🖼 <b>Как конвертировать стикер:</b>\n\n"
        "1. В Telegram найди нужный стикер\n"
        "2. Нажми на него правой кнопкой (или зажми на мобильном)\n"
        "3. Выбери «Переслать» → выбери этот чат\n"
        "4. Я конвертирую:\n"
        "   • Статичный → PNG\n"
        "   • Анимированный → GIF\n"
        "   • Видео-стикер → GIF",
        parse_mode="HTML",
    )
    await callback.answer()


@router.callback_query(F.data == "delete_message")
async def cb_delete_message(callback: CallbackQuery):
    """Delete message on button press."""
    await callback.message.delete()
    await callback.answer("Удалено ✅")


@router.callback_query(F.data == "admin_stats")
async def cb_admin_stats(callback: CallbackQuery):
    """Admin stats callback."""
    if not settings.is_admin(callback.from_user.id):
        await callback.answer("⛔ Нет доступа", show_alert=True)
        return

    async with DatabaseSession() as session:
        from sqlalchemy import select, func
        from bot.database import User, StickerCache

        total_users = await session.scalar(select(func.count(User.id)))
        total_sticker_cache = await session.scalar(select(func.count(StickerCache.id)))

    await callback.message.edit_text(
        f"📊 <b>Статистика бота (админ):</b>\n\n"
        f"👥 Пользователей: <b>{total_users}</b>\n"
        f"🖼 Стикеров в кэше: <b>{total_sticker_cache}</b>",
        parse_mode="HTML",
    )
    await callback.answer()
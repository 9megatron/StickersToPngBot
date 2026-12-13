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
        "   и я конвертирую его без потери качества (PNG с прозрачностью для статичных, GIF для анимированных).\n\n"
        "🟩 <b>Анимированный эмодзи → GIF на хромакее</b> — отправь кастомный анимированный эмодзи,\n"
        "   и я пришлю его в GIF на зелёном фоне (<code>#00FF00</code>) для монтажа!\n\n"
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
        "3. Получишь файл без сжатия: PNG (статичный) или GIF (анимированный)!\n\n"
        "<b>🟩 Анимированный эмодзи в GIF (хромакей):</b>\n"
        "• Отправь боту кастомный анимированный эмодзи (из набора Telegram)\n"
        "• Бот пришлёт GIF на зелёном фоне <code>#00FF00</code> для видеомонтажа!\n\n"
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
        "🖼 <b>Конвертер стикеров и эмодзи</b>\n\n"
        "Пришли любой стикер или кастомный эмодзи из Telegram:\n\n"
        "• Статичный стикер → <b>PNG</b> (прозрачный фон, без сжатия)\n"
        "• Анимированный стикер (WebP / WebM / TGS) → <b>GIF</b>\n"
        "• Анимированный эмодзи-стикер → <b>GIF на зелёном фоне (хромакей)</b>\n\n"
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
        "🖼 <b>Как конвертировать стикер или эмодзи:</b>\n\n"
        "1. В Telegram найди нужный стикер или кастомный эмодзи\n"
        "2. Перешли стикер или отправь эмодзи в этот чат\n"
        "3. Я конвертирую без потери качества:\n"
        "   • Статичный стикер → PNG (прозрачный фон)\n"
        "   • Анимированный стикер (WebP/WebM/TGS) → GIF\n"
        "   • Анимированный эмодзи → GIF на зелёном фоне (хромакей <code>#00FF00</code>)",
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
        total_sticker_cache = await session.scalar(select(func.count(StickerCache.file_unique_id)))

    await callback.message.edit_text(
        f"📊 <b>Статистика бота (админ):</b>\n\n"
        f"👥 Пользователей: <b>{total_users}</b>\n"
        f"🖼 Стикеров в кэше: <b>{total_sticker_cache}</b>",
        parse_mode="HTML",
    )
    await callback.answer()
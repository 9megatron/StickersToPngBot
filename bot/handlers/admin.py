from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from bot.config import settings
from bot.database import DatabaseSession
from bot.keyboards import get_admin_keyboard
import structlog
from sqlalchemy import select, func, delete
from bot.database import User, AudioCache, StickerCache, BotLog, RateLimit

logger = structlog.get_logger(__name__)
router = Router()


class BroadcastState(StatesGroup):
    waiting_for_message = State()


def admin_required(func):
    """Decorator to check admin permissions."""
    async def wrapper(message: Message, *args, **kwargs):
        if not settings.is_admin(message.from_user.id):
            await message.answer("⛔ <b>Нет доступа к админ-панели</b>", parse_mode="HTML")
            return
        return await func(message, *args, **kwargs)
    return wrapper


@router.message(Command("admin"))
@admin_required
async def cmd_admin(message: Message):
    """Admin panel entry point."""
    await message.answer(
        "👑 <b>Админ-панель</b>\n\nВыбери действие:",
        parse_mode="HTML",
        reply_markup=get_admin_keyboard(),
    )


@router.callback_query(F.data == "admin_stats")
@admin_required
async def cb_admin_stats(callback: CallbackQuery):
    """Show bot statistics."""
    async with DatabaseSession() as session:
        total_users = await session.scalar(select(func.count(User.id)))
        total_audio = await session.scalar(select(func.count(AudioCache.id)))
        total_stickers = await session.scalar(select(func.count(StickerCache.id)))
        total_logs = await session.scalar(select(func.count(BotLog.id)))
        blocked_users = await session.scalar(
            select(func.count(RateLimit.user_id)).where(RateLimit.is_blocked == True)
        )

        # Recent activity (last 24h)
        from datetime import datetime, timedelta
        day_ago = datetime.utcnow() - timedelta(days=1)
        recent_logs = await session.scalar(
            select(func.count(BotLog.id)).where(BotLog.created_at >= day_ago)
        )
        recent_users = await session.scalar(
            select(func.count(User.id)).where(User.last_activity >= day_ago)
        )

    await callback.message.edit_text(
        f"📊 <b>Статистика бота:</b>\n\n"
        f"👥 Всего пользователей: <b>{total_users}</b>\n"
        f"📅 Активных за 24ч: <b>{recent_users}</b>\n\n"
        f"🎵 Аудио в кэше: <b>{total_audio}</b>\n"
        f"🖼 Стикеров в кэше: <b>{total_stickers}</b>\n\n"
        f"📝 Всего логов: <b>{total_logs}</b>\n"
        f"📝 Логов за 24ч: <b>{recent_logs}</b>\n\n"
        f"🚫 Заблокировано: <b>{blocked_users}</b>",
        parse_mode="HTML",
    )
    await callback.answer()


@router.callback_query(F.data == "admin_users")
@admin_required
async def cb_admin_users(callback: CallbackQuery):
    """Show recent users."""
    async with DatabaseSession() as session:
        result = await session.execute(
            select(User)
            .order_by(User.last_activity.desc())
            .limit(20)
        )
        users = result.scalars().all()

    if not users:
        await callback.message.edit_text("👥 Пользователей нет.", parse_mode="HTML")
        await callback.answer()
        return

    text = "👥 <b>Последние 20 пользователей:</b>\n\n"
    for i, user in enumerate(users, 1):
        name = user.first_name or "—"
        username = f"@{user.username}" if user.username else "нет username"
        text += (
            f"{i}. <code>{user.id}</code> — {name} ({username})\n"
            f"   📝 Запросов: {user.request_count_total} | ⚡ Кэш: {user.cache_hits}\n"
            f"   📅 {user.last_activity.strftime('%d.%m %H:%M')}\n\n"
        )

    await callback.message.edit_text(text, parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "admin_clear_cache")
@admin_required
async def cb_admin_clear_cache(callback: CallbackQuery):
    """Clear old cache entries."""
    async with DatabaseSession() as session:
        # Delete expired audio cache
        audio_deleted = await session.execute(
            delete(AudioCache).where(AudioCache.expires_at < func.now())
        )
        # Delete expired sticker cache
        sticker_deleted = await session.execute(
            delete(StickerCache).where(StickerCache.expires_at < func.now())
        )

    await callback.message.edit_text(
        f"🧹 <b>Кэш очищен:</b>\n\n"
        f"🎵 Аудио удалено: <b>{audio_deleted.rowcount}</b>\n"
        f"🖼 Стикеров удалено: <b>{sticker_deleted.rowcount}</b>",
        parse_mode="HTML",
    )
    await callback.answer("Готово!")


@router.callback_query(F.data == "admin_broadcast")
@admin_required
async def cb_admin_broadcast(callback: CallbackQuery, state: FSMContext):
    """Start broadcast."""
    await callback.message.edit_text(
        "📢 <b>Рассылка</b>\n\n"
        "Пришли сообщение, которое хочешь разослать всем пользователям.\n"
        "Поддерживается HTML-разметка.\n\n"
        "Для отмены отправь /cancel",
        parse_mode="HTML",
    )
    await state.set_state(BroadcastState.waiting_for_message)
    await callback.answer()


@router.message(BroadcastState.waiting_for_message, F.content_type.in_({"text", "photo", "video", "animation", "document", "audio"}))
@admin_required
async def process_broadcast(message: Message, state: FSMContext):
    """Process broadcast message."""
    async with DatabaseSession() as session:
        result = await session.execute(select(User.id).where(User.is_bot == False))
        user_ids = [row[0] for row in result.all()]

    success = 0
    failed = 0

    for user_id in user_ids:
        try:
            await message.copy_to(user_id)
            success += 1
        except Exception:
            failed += 1

    await message.answer(
        f"📢 <b>Рассылка завершена:</b>\n\n"
        f"✅ Успешно: <b>{success}</b>\n"
        f"❌ Ошибок: <b>{failed}</b>\n"
        f"📊 Всего: <b>{len(user_ids)}</b>",
        parse_mode="HTML",
    )
    await state.clear()


@router.message(Command("cancel"))
@admin_required
async def cmd_cancel(message: Message, state: FSMContext):
    """Cancel FSM state."""
    await state.clear()
    await message.answer("❌ Отменено", parse_mode="HTML")
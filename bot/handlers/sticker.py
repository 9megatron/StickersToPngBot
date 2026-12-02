from aiogram import Router, F
from aiogram.types import Message, Sticker, BufferedInputFile, FSInputFile
from aiogram.filters import Command
from aiogram.enums import ChatAction
from bot.services import sticker_converter_service, cache_service, rate_limit_service
from bot.database import add_log, increment_cache_hits, DatabaseSession
from bot.keyboards import get_result_keyboard
from bot.utils import (
    validate_sticker_format,
    validate_sticker_size,
    validate_file_size,
    escape_html,
    format_file_size,
    detect_file_format,
)
from bot.config import settings
import structlog
import os

logger = structlog.get_logger(__name__)
router = Router()


@router.message(F.sticker)
async def handle_sticker(message: Message):
    """Handle sticker from user."""
    sticker: Sticker = message.sticker
    user_id = message.from_user.id
    username = message.from_user.username

    logger.info("sticker_received", user_id=user_id, username=username, 
                file_unique_id=sticker.file_unique_id[:8], 
                is_animated=sticker.is_animated, 
                is_video=sticker.is_video,
                file_size=sticker.file_size,
                file_name=getattr(sticker, 'file_name', None))

    # Check rate limit
    rate_result = await rate_limit_service.check_limit(user_id)
    if not rate_result.allowed:
        retry_min = rate_result.retry_after_seconds // 60 if rate_result.retry_after_seconds else 1
        await message.answer(
            f"⚠️ <b>Превышен лимит запросов!</b>\n\n"
            f"Осталось сегодня: {rate_result.remaining_day}\n"
            f"Попробуй через {retry_min} мин.",
            parse_mode="HTML",
        )
        logger.warning("rate_limit_exceeded", user_id=user_id, remaining=rate_result.remaining_day)
        return

    # Check cache first using file_unique_id
    cached_file_id = await cache_service.get_sticker_file_id(sticker.file_unique_id)
    if cached_file_id:
        await increment_cache_hits(user_id)
        logger.info("sticker_cache_hit", user_id=user_id, file_unique_id=sticker.file_unique_id[:8])
        if sticker.is_animated or sticker.is_video:
            await message.answer_animation(
                animation=cached_file_id,
                caption="🖼 <b>Из кэша!</b> Мгновенная доставка ⚡",
                parse_mode="HTML",
                reply_markup=get_result_keyboard("sticker", cached_file_id),
            )
        else:
            await message.answer_photo(
                photo=cached_file_id,
                caption="🖼 <b>Из кэша!</b> Мгновенная доставка ⚡",
                parse_mode="HTML",
                reply_markup=get_result_keyboard("sticker", cached_file_id),
            )
        return

    # Validate sticker format
    file_name = getattr(sticker, 'file_name', '') or f"sticker.{sticker.file_unique_id[:8]}"
    valid, error = validate_sticker_format(
        file_name=file_name,
        is_animated=sticker.is_animated,
        is_video=sticker.is_video
    )
    if not valid:
        logger.warning("sticker_format_invalid", file_name=file_name, error=error)
        await message.answer(error, parse_mode="HTML")
        return

    # Validate size
    valid, error = validate_sticker_size(sticker.file_size)
    if not valid:
        logger.warning("sticker_size_invalid", file_size=sticker.file_size, error=error)
        await message.answer(error, parse_mode="HTML")
        return

    # Send processing message
    processing_msg = await message.answer(
        "🖼 <b>Скачиваю и конвертирую стикер...</b>",
        parse_mode="HTML",
    )

    # Show upload action
    await message.bot.send_chat_action(message.chat.id, ChatAction.UPLOAD_DOCUMENT)

    temp_input_path = None
    try:
        # Download sticker file to temp without extension (we'll detect format)
        os.makedirs("downloads", exist_ok=True)
        temp_input_path = f"downloads/sticker_{sticker.file_id}.tmp"
        logger.info("downloading_sticker", file_id=sticker.file_id[:20], dest=temp_input_path)
        await message.bot.download(file=sticker.file_id, destination=temp_input_path)
        
        if not os.path.exists(temp_input_path):
            raise ValueError("Failed to download sticker file")
            
        downloaded_size = os.path.getsize(temp_input_path)
        logger.info("sticker_downloaded", path=temp_input_path, size=downloaded_size)
        
        if downloaded_size == 0:
            raise ValueError("Downloaded sticker file is empty")

        # Detect actual file format from content (magic bytes)
        actual_ext = detect_file_format(temp_input_path)
        if actual_ext:
            proper_path = temp_input_path.replace('.tmp', f'.{actual_ext}')
            os.rename(temp_input_path, proper_path)
            temp_input_path = proper_path
            logger.info("sticker_format_detected", format=actual_ext, path=temp_input_path)
        else:
            logger.warning("sticker_format_unknown", path=temp_input_path)
            # Keep .tmp extension, converter will try to handle

        # Convert sticker
        logger.info("converting_sticker", input_path=temp_input_path)
        result = await sticker_converter_service.convert_sticker(temp_input_path)
        logger.info("sticker_converted", output_path=result.file_path, 
                   is_animated=result.is_animated, 
                   mime_type=result.mime_type,
                   width=result.width,
                   height=result.height,
                   file_size=result.file_size)

        # Validate result size
        valid, error = validate_file_size(result.file_size)
        if not valid:
            logger.warning("sticker_result_size_invalid", file_size=result.file_size, error=error)
            await processing_msg.edit_text(error, parse_mode="HTML")
            return

        # Upload to Telegram using FSInputFile (aiogram 3.x)
        logger.info("uploading_sticker_to_telegram", path=result.file_path, is_animated=result.is_animated)
        try:
            if result.is_animated:
                animation_file = FSInputFile(result.file_path, filename="sticker.gif")
                sent = await message.answer_animation(
                    animation=animation_file,
                    caption=(
                        f"🖼 <b>Готово!</b> Анимированный стикер → GIF\n\n"
                        f"📐 {result.width}×{result.height}\n"
                        f"📦 {format_file_size(result.file_size)}"
                    ),
                    parse_mode="HTML",
                    reply_markup=get_result_keyboard("sticker"),
                )
                file_id = sent.animation.file_id if sent.animation else None
                file_unique_id = sent.animation.file_unique_id if sent.animation else None
            else:
                photo_file = FSInputFile(result.file_path, filename="sticker.png")
                sent = await message.answer_photo(
                    photo=photo_file,
                    caption=(
                        f"🖼 <b>Готово!</b> Статичный стикер → PNG\n\n"
                        f"📐 {result.width}×{result.height}\n"
                        f"📦 {format_file_size(result.file_size)}"
                    ),
                    parse_mode="HTML",
                    reply_markup=get_result_keyboard("sticker"),
                )
                file_id = sent.photo[-1].file_id if sent.photo else None
                file_unique_id = sent.photo[-1].file_unique_id if sent.photo else None
        except Exception as e:
            logger.error("telegram_upload_failed", error=str(e), exc_info=True)
            # Fallback to BufferedInputFile
            try:
                with open(result.file_path, "rb") as f:
                    file_data = f.read()
                if result.is_animated:
                    animation_file = BufferedInputFile(file_data, filename="sticker.gif")
                    sent = await message.answer_animation(
                        animation=animation_file,
                        caption=(
                            f"🖼 <b>Готово!</b> Анимированный стикер → GIF\n\n"
                            f"📐 {result.width}×{result.height}\n"
                            f"📦 {format_file_size(result.file_size)}"
                        ),
                        parse_mode="HTML",
                        reply_markup=get_result_keyboard("sticker"),
                    )
                    file_id = sent.animation.file_id if sent.animation else None
                    file_unique_id = sent.animation.file_unique_id if sent.animation else None
                else:
                    photo_file = BufferedInputFile(file_data, filename="sticker.png")
                    sent = await message.answer_photo(
                        photo=photo_file,
                        caption=(
                            f"🖼 <b>Готово!</b> Статичный стикер → PNG\n\n"
                            f"📐 {result.width}×{result.height}\n"
                            f"📦 {format_file_size(result.file_size)}"
                        ),
                        parse_mode="HTML",
                        reply_markup=get_result_keyboard("sticker"),
                    )
                    file_id = sent.photo[-1].file_id if sent.photo else None
                    file_unique_id = sent.photo[-1].file_unique_id if sent.photo else None
            except Exception as e2:
                logger.error("telegram_upload_fallback_failed", error=str(e2))
                raise

        logger.info("sticker_uploaded", file_id=file_id[:20] if file_id else None)

        # Cache the result
        if file_id and file_unique_id:
            logger.info("caching_sticker_result", file_unique_id=sticker.file_unique_id[:8], new_file_id=file_id[:20])
            await cache_service.set_sticker_cache(
                file_unique_id=sticker.file_unique_id,
                file_id=file_id,
                is_animated=result.is_animated,
                is_video=sticker.is_video,
                width=result.width,
                height=result.height,
                file_size=result.file_size,
                mime_type=result.mime_type,
            )

        # Delete processing message
        await processing_msg.delete()

        # Log success
        async with DatabaseSession() as session:
            await add_log(
                session=session,
                level="INFO",
                event_type="sticker_success",
                message=f"Converted sticker: {sticker.file_unique_id[:8]}... (animated={sticker.is_animated}, video={sticker.is_video})",
                user_id=user_id,
                username=username,
            )

        logger.info("sticker_processing_success", user_id=user_id, 
                   file_unique_id=sticker.file_unique_id[:8])

    except Exception as e:
        logger.error("sticker_processing_failed", sticker_id=sticker.file_unique_id[:8], error=str(e), user_id=user_id, exc_info=True)
        await processing_msg.edit_text(
            "❌ <b>Не удалось обработать стикер</b>\n\n"
            "Попробуй другой стикер или напиши в поддержку.",
            parse_mode="HTML",
        )
        async with DatabaseSession() as session:
            await add_log(
                session=session,
                level="ERROR",
                event_type="sticker_error",
                message=f"Failed to convert sticker {sticker.file_unique_id}: {e}",
                user_id=user_id,
                username=username,
            )
    finally:
        # Cleanup temp files
        for path in [temp_input_path, result.file_path if "result" in locals() else None]:
            if path and os.path.exists(path):
                try:
                    os.remove(path)
                    logger.debug("temp_file_cleaned", path=path)
                except Exception as e:
                    logger.warning("temp_file_cleanup_failed", path=path, error=str(e))


@router.message(Command("sticker"))
async def cmd_sticker(message: Message):
    """Handle /sticker command."""
    from bot.keyboards import get_sticker_inline_keyboard
    await message.answer(
        "🖼 <b>Конвертер стикеров</b>\n\n"
        "Пришли любой стикер из Telegram (просто перешли его в чат)!\n\n"
        "• Статичный (WebP) → PNG\n"
        "• Анимированный (WebP) → GIF\n"
        "• Видео-стикер (WebM/MP4) → GIF",
        parse_mode="HTML",
        reply_markup=get_sticker_inline_keyboard(),
    )
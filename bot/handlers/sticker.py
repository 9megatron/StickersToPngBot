import os
import uuid
from aiogram import Router, F
from aiogram.enums import ChatAction
from aiogram.filters import Command, StateFilter
from aiogram.types import (
    BufferedInputFile,
    FSInputFile,
    InlineKeyboardMarkup,
    Message,
    Sticker,
)
import structlog

from bot.database import DatabaseSession, add_log, increment_cache_hits
from bot.keyboards import get_result_keyboard, get_sticker_inline_keyboard
from bot.services import cache_service, rate_limit_service, sticker_converter_service
from bot.utils import (
    detect_file_format,
    format_file_size,
    validate_file_size,
    validate_sticker_format,
    validate_sticker_size,
)

logger = structlog.get_logger(__name__)
router = Router()

MAX_CUSTOM_EMOJIS_PER_MESSAGE = 10


def _extract_custom_emoji_ids(message: Message) -> list[str]:
    """Extract unique custom_emoji_id values from message entities."""
    entities = message.entities or message.caption_entities or []
    seen: set[str] = set()
    ids: list[str] = []
    for ent in entities:
        if ent.type == "custom_emoji" and ent.custom_emoji_id and ent.custom_emoji_id not in seen:
            seen.add(ent.custom_emoji_id)
            ids.append(ent.custom_emoji_id)
    return ids


def _is_plain_emoji_text(text: str | None) -> bool:
    """Return True if text is short and consists primarily of standard Unicode emojis."""
    if not text:
        return False
    stripped = text.strip()
    if not stripped or len(stripped) > 16:
        return False
    has_emoji = False
    for ch in stripped:
        if ch.isalnum():
            return False
        cp = ord(ch)
        if (
            0x1F300 <= cp <= 0x1FAFF
            or 0x2600 <= cp <= 0x27BF
            or 0x2300 <= cp <= 0x23FF
            or cp == 0xFE0F
        ):
            has_emoji = True
    return has_emoji


def _build_result_caption(
    is_animated: bool,
    is_chromakey: bool,
    width: int | None,
    height: int | None,
    file_size: int | None,
    from_cache: bool = False,
) -> str:
    """Build consistent result caption for PNG, transparent GIF, or chromakey GIF."""
    if is_animated and is_chromakey:
        kind_label = "Анимированный эмодзи → GIF (хромакей #00FF00)"
        icon = "🟩"
    elif is_animated:
        kind_label = "Анимированный стикер → GIF"
        icon = "🎞"
    else:
        kind_label = "Статичный стикер → PNG"
        icon = "🖼"

    if from_cache:
        header = f"{icon} <b>Из кэша!</b> {kind_label} ⚡"
    else:
        header = f"{icon} <b>Готово!</b> {kind_label}"

    details: list[str] = []
    if width and height:
        details.append(f"📐 {width}×{height}")
    if file_size:
        details.append(f"📦 {format_file_size(file_size)}")

    return f"{header}\n\n" + "\n".join(details) if details else header


def _extract_sent_file_ids(sent: Message) -> tuple[str | None, str | None]:
    """Extract (file_id, file_unique_id) from a sent Telegram message."""
    if sent.document:
        return sent.document.file_id, sent.document.file_unique_id
    if sent.animation:
        return sent.animation.file_id, sent.animation.file_unique_id
    if sent.photo:
        return sent.photo[-1].file_id, sent.photo[-1].file_unique_id
    return None, None


async def _send_document_with_fallback(
    message: Message,
    file_path: str,
    filename: str,
    caption: str,
    disable_content_type_detection: bool,
    reply_markup: InlineKeyboardMarkup,
) -> Message:
    """Send converted file as an uncompressed document, falling back to BufferedInputFile."""
    try:
        return await message.answer_document(
            document=FSInputFile(file_path, filename=filename),
            caption=caption,
            parse_mode="HTML",
            disable_content_type_detection=disable_content_type_detection,
            reply_markup=reply_markup,
        )
    except Exception as e:
        logger.warning("fs_input_upload_failed_retrying_buffered", error=str(e))
        with open(file_path, "rb") as f:
            file_data = f.read()
        return await message.answer_document(
            document=BufferedInputFile(file_data, filename=filename),
            caption=caption,
            parse_mode="HTML",
            disable_content_type_detection=disable_content_type_detection,
            reply_markup=reply_markup,
        )


async def _check_user_rate_limit(message: Message) -> bool:
    """Check rate limit and notify user if exceeded. Returns True if allowed."""
    user_id = message.from_user.id if message.from_user else message.chat.id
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
        return False
    return True


async def _process_single_sticker(
    message: Message,
    sticker: Sticker,
    is_emoji_chromakey: bool,
) -> None:
    """Download, convert, send, and cache a single Sticker or Custom Emoji."""
    user_id = message.from_user.id if message.from_user else message.chat.id
    username = message.from_user.username if message.from_user else None
    mode = "ck" if is_emoji_chromakey else "std"
    cache_key = f"{sticker.file_unique_id}:v2:{mode}"

    logger.info(
        "sticker_processing_start",
        user_id=user_id,
        username=username,
        file_unique_id=sticker.file_unique_id[:8],
        sticker_type=getattr(sticker, "type", None),
        is_animated=sticker.is_animated,
        is_video=sticker.is_video,
        chromakey=is_emoji_chromakey,
        file_size=sticker.file_size,
    )

    # Check cache first
    cached_entry = await cache_service.get_sticker_entry(cache_key)
    if cached_entry:
        async with DatabaseSession() as session:
            await increment_cache_hits(session, user_id)
        logger.info("sticker_cache_hit", user_id=user_id, cache_key=cache_key[:16])
        cached_chromakey = is_emoji_chromakey and cached_entry.is_animated
        caption = _build_result_caption(
            is_animated=cached_entry.is_animated,
            is_chromakey=cached_chromakey,
            width=cached_entry.width,
            height=cached_entry.height,
            file_size=cached_entry.file_size,
            from_cache=True,
        )
        await message.answer_document(
            document=cached_entry.file_id,
            caption=caption,
            parse_mode="HTML",
            disable_content_type_detection=cached_entry.is_animated,
            reply_markup=get_result_keyboard("sticker", cached_entry.file_id),
        )
        return

    # Validate format & size
    file_name = getattr(sticker, "file_name", "") or f"sticker.{sticker.file_unique_id[:8]}"
    valid, error = validate_sticker_format(
        file_name=file_name,
        is_animated=sticker.is_animated,
        is_video=sticker.is_video,
    )
    if not valid:
        logger.warning("sticker_format_invalid", file_name=file_name, error=error)
        await message.answer(error, parse_mode="HTML")
        return

    valid, error = validate_sticker_size(sticker.file_size)
    if not valid:
        logger.warning("sticker_size_invalid", file_size=sticker.file_size, error=error)
        await message.answer(error, parse_mode="HTML")
        return

    processing_text = (
        "🟩 <b>Конвертирую эмодзи в GIF на хромакее...</b>"
        if is_emoji_chromakey
        else "🖼 <b>Скачиваю и конвертирую стикер...</b>"
    )
    processing_msg = await message.answer(processing_text, parse_mode="HTML")
    await message.bot.send_chat_action(message.chat.id, ChatAction.UPLOAD_DOCUMENT)

    temp_input_path = None
    result = None
    try:
        os.makedirs("downloads", exist_ok=True)
        temp_input_path = f"downloads/sticker_{sticker.file_unique_id}_{uuid.uuid4().hex[:8]}.tmp"
        await message.bot.download(file=sticker.file_id, destination=temp_input_path)

        if not os.path.exists(temp_input_path) or os.path.getsize(temp_input_path) == 0:
            raise ValueError("Downloaded sticker file is empty or missing")

        actual_ext = detect_file_format(temp_input_path)
        if actual_ext:
            proper_path = f"{temp_input_path[:-4]}.{actual_ext}"
            os.rename(temp_input_path, proper_path)
            temp_input_path = proper_path
            logger.info("sticker_format_detected", format=actual_ext, path=temp_input_path)
        else:
            logger.warning("sticker_format_unknown", path=temp_input_path)

        result = await sticker_converter_service.convert_sticker(
            temp_input_path,
            chromakey=is_emoji_chromakey,
        )

        valid, error = validate_file_size(result.file_size)
        if not valid:
            logger.warning("sticker_result_size_invalid", file_size=result.file_size, error=error)
            await processing_msg.edit_text(error, parse_mode="HTML")
            return

        if result.is_animated:
            out_filename = "emoji_chromakey.gif" if result.is_chromakey else "sticker.gif"
        else:
            out_filename = "sticker.png"

        caption = _build_result_caption(
            is_animated=result.is_animated,
            is_chromakey=result.is_chromakey,
            width=result.width,
            height=result.height,
            file_size=result.file_size,
            from_cache=False,
        )

        sent = await _send_document_with_fallback(
            message=message,
            file_path=result.file_path,
            filename=out_filename,
            caption=caption,
            disable_content_type_detection=result.is_animated,
            reply_markup=get_result_keyboard("sticker"),
        )
        file_id, file_unique_id = _extract_sent_file_ids(sent)

        if file_id and file_unique_id:
            await cache_service.set_sticker_cache(
                file_unique_id=cache_key,
                file_id=file_id,
                is_animated=result.is_animated,
                is_video=bool(sticker.is_video),
                width=result.width,
                height=result.height,
                file_size=result.file_size,
                mime_type=result.mime_type,
            )

        try:
            await processing_msg.delete()
        except Exception:
            pass

        async with DatabaseSession() as session:
            await add_log(
                session=session,
                level="INFO",
                event_type="sticker_success",
                message=(
                    f"Converted sticker: {sticker.file_unique_id[:8]}... "
                    f"(out_animated={result.is_animated}, chromakey={result.is_chromakey}, mime={result.mime_type})"
                ),
                user_id=user_id,
                username=username,
            )

        logger.info("sticker_processing_success", user_id=user_id, file_unique_id=sticker.file_unique_id[:8])

    except Exception as e:
        logger.error(
            "sticker_processing_failed",
            sticker_id=sticker.file_unique_id[:8],
            error=str(e),
            user_id=user_id,
            exc_info=True,
        )
        try:
            await processing_msg.edit_text(
                "❌ <b>Не удалось обработать стикер</b>\n\n"
                "Попробуй другой стикер или напиши в поддержку.",
                parse_mode="HTML",
            )
        except Exception:
            pass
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
        result_path = result.file_path if result is not None else None
        for path in (temp_input_path, result_path):
            if path and os.path.exists(path):
                try:
                    os.remove(path)
                except Exception as e:
                    logger.warning("temp_file_cleanup_failed", path=path, error=str(e))


@router.message(F.sticker)
async def handle_sticker(message: Message):
    """Handle regular or custom-emoji sticker from user."""
    if not await _check_user_rate_limit(message):
        return
    sticker: Sticker = message.sticker
    is_emoji_chromakey = (getattr(sticker, "type", None) == "custom_emoji") or bool(
        getattr(sticker, "custom_emoji_id", None)
    )
    await _process_single_sticker(message, sticker, is_emoji_chromakey=is_emoji_chromakey)


@router.message(StateFilter(None), lambda m: bool(_extract_custom_emoji_ids(m)))
async def handle_custom_emoji_message(message: Message):
    """Handle Telegram custom emoji(s) sent in a message -> animated ones become green-screen GIFs."""
    emoji_ids = _extract_custom_emoji_ids(message)
    if not emoji_ids:
        return
    if not await _check_user_rate_limit(message):
        return

    if len(emoji_ids) > MAX_CUSTOM_EMOJIS_PER_MESSAGE:
        emoji_ids = emoji_ids[:MAX_CUSTOM_EMOJIS_PER_MESSAGE]
        await message.answer(
            f"ℹ️ Обработаю первые {MAX_CUSTOM_EMOJIS_PER_MESSAGE} эмодзи из сообщения.",
            parse_mode="HTML",
        )

    try:
        stickers = await message.bot.get_custom_emoji_stickers(emoji_ids)
    except Exception as e:
        logger.error("get_custom_emoji_stickers_failed", error=str(e), exc_info=True)
        await message.answer(
            "❌ Не удалось получить данные эмодзи от Telegram.",
            parse_mode="HTML",
        )
        return

    if not stickers:
        await message.answer("❌ Не удалось загрузить выбранный эмодзи.", parse_mode="HTML")
        return

    for sticker in stickers:
        await _process_single_sticker(message, sticker, is_emoji_chromakey=True)


@router.message(StateFilter(None), F.text & ~F.text.startswith("/"), lambda m: _is_plain_emoji_text(m.text))
async def handle_plain_unicode_emoji(message: Message):
    """Explain how to send Telegram custom emojis when user sends a standard Unicode emoji."""
    await message.answer(
        "ℹ️ Обычные системные эмодзи Telegram не отдаёт как файлы через Bot API.\n\n"
        "Отправь <b>кастомный анимированный эмодзи</b> (из эмодзи-паков Telegram) "
        "или перешли любой <b>стикер</b> — и я сделаю GIF на зелёном фоне (хромакей <code>#00FF00</code>) или PNG!",
        parse_mode="HTML",
    )


@router.message(Command("sticker"))
async def cmd_sticker(message: Message):
    """Handle /sticker command."""
    await message.answer(
        "🖼 <b>Конвертер стикеров и эмодзи</b>\n\n"
        "Пришли любой стикер или кастомный эмодзи из Telegram:\n\n"
        "• Статичный стикер → <b>PNG</b> (прозрачный фон, без сжатия)\n"
        "• Анимированный стикер (WebP / WebM / TGS) → <b>GIF</b>\n"
        "• Анимированный эмодзи-стикер → <b>GIF на зелёном фоне (хромакей)</b>",
        parse_mode="HTML",
        reply_markup=get_sticker_inline_keyboard(),
    )

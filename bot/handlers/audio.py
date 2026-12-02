from aiogram import Router, F
from aiogram.types import Message
from aiogram.filters import Command
from bot.services import downloader_service, cache_service, rate_limit_service
from bot.database import add_log, increment_cache_hits, DatabaseSession
from bot.keyboards import get_result_keyboard
from bot.utils import (
    is_supported_url,
    extract_url,
    detect_platform,
    format_duration,
    format_file_size,
    escape_html,
    get_platform_emoji,
    get_platform_name,
    validate_video_duration,
    validate_file_size,
)
from bot.database import hash_url
from bot.config import settings
import structlog
import os
import yt_dlp

logger = structlog.get_logger(__name__)
router = Router()


@router.message(F.text.func(is_supported_url))
async def handle_video_url(message: Message):
    """Handle video URL from user."""
    url = extract_url(message.text)
    if not url:
        logger.warning("no_url_extracted", text=message.text[:100])
        return

    user_id = message.from_user.id
    username = message.from_user.username

    logger.info("url_received", user_id=user_id, username=username, url=url[:100])

    # Check rate limit
    rate_result = await rate_limit_service.check_limit(user_id)
    if not rate_result.allowed:
        retry_min = rate_result.retry_after_seconds // 60 if rate_result.retry_after_seconds else 1
        await message.answer(
            f"⚠️ <b>Превышен лимит запросов!</b>\n\n"
            f"Осталось сегодня: {rate_result.remaining_day}\n"
            f"Попробуй через {retry_min} мин.\n\n"
            f"Лимиты: {settings.rate_limit_rpm} в мин / {settings.rate_limit_rph} в час / {settings.rate_limit_rpd} в день",
            parse_mode="HTML",
        )
        logger.warning("rate_limit_exceeded", user_id=user_id, remaining=rate_result.remaining_day)
        return

    platform = detect_platform(url)
    platform_emoji = get_platform_emoji(platform)
    platform_name = get_platform_name(platform)

    logger.info("platform_detected", platform=platform, url=url[:50])

    # Check cache first
    cached_file_id = await cache_service.get_audio_file_id(url)
    if cached_file_id:
        await increment_cache_hits(user_id)
        logger.info("cache_hit", user_id=user_id, url_hash=hash_url(url)[:8])
        await message.answer_audio(
            audio=cached_file_id,
            caption=(
                f"{platform_emoji} <b>Из кэша!</b> Мгновенная доставка ⚡\n\n"
                f"Платформа: {platform_name}"
            ),
            parse_mode="HTML",
            reply_markup=get_result_keyboard("audio", cached_file_id),
        )
        return

    # Send "processing" message
    processing_msg = await message.answer(
        f"🎧 {platform_emoji} <b>Обрабатываю {platform_name}...</b>\n"
        f"Скачиваю видео и извлекаю аудио, подожди ~30 сек",
        parse_mode="HTML",
    )

    # Show typing action
    await message.bot.send_chat_action(message.chat.id, "upload_audio")

    try:
        # Download and extract audio (extract_info is called internally)
        logger.info("downloading_audio", url=url[:50], platform=platform)
        audio_result = await downloader_service.download_audio(url)

        # Check if it's a photo post after extracting info (resolved URL)
        # The check is done in downloader_service.download_audio, but we can also check here
        if audio_result.duration == 0 and audio_result.file_size < 100000:
            # Likely a photo post or unsupported content
            await processing_msg.edit_text(
                "📸 <b>Это фото-пост или неподдерживаемый контент</b>\n\n"
                "TikTok фото-посты не содержат аудио.\n"
                "Пришли ссылку на видео (Reels/Shorts/обычное видео).",
                parse_mode="HTML",
            )
            logger.warning("photo_post_rejected", url=url)
            return
        logger.info("download_complete", file_path=audio_result.file_path, file_size=audio_result.file_size)

        # Validate duration
        valid, error = validate_video_duration(audio_result.duration)
        if not valid:
            logger.warning("duration_validation_failed", duration=audio_result.duration, error=error)
            await processing_msg.edit_text(error, parse_mode="HTML")
            return

        # Validate file size
        valid, error = validate_file_size(audio_result.file_size)
        if not valid:
            logger.warning("file_size_validation_failed", file_size=audio_result.file_size, error=error)
            await processing_msg.edit_text(error, parse_mode="HTML")
            return

        # Upload to Telegram
        logger.info("uploading_to_telegram", file_path=audio_result.file_path)
        with open(audio_result.file_path, "rb") as audio_file:
            sent_audio = await message.answer_audio(
                audio=audio_file,
                caption=(
                    f"{platform_emoji} <b>Готово!</b> {platform_name}\n\n"
                    f"📝 {escape_html(audio_result.title or 'Без названия')}\n"
                    f"⏱ {format_duration(audio_result.duration)}\n"
                    f"📦 {format_file_size(audio_result.file_size)}"
                ),
                parse_mode="HTML",
                reply_markup=get_result_keyboard("audio"),
                performer=audio_result.performer,
                title=audio_result.title,
                duration=audio_result.duration,
            )

        # Cache the file_id
        if sent_audio.audio:
            logger.info("caching_file_id", file_id=sent_audio.audio.file_id[:20])
            await cache_service.set_audio_cache(
                url=url,
                platform=platform,
                file_id=sent_audio.audio.file_id,
                file_unique_id=sent_audio.audio.file_unique_id,
                file_size=audio_result.file_size,
                duration=audio_result.duration,
                title=audio_result.title,
                performer=audio_result.performer,
                mime_type=sent_audio.audio.mime_type or "audio/mpeg",
            )

        # Delete processing message
        await processing_msg.delete()

        # Log success
        async with DatabaseSession() as session:
            await add_log(
                session=session,
                level="INFO",
                event_type="audio_success",
                message=f"Processed {platform} video: {url}",
                user_id=user_id,
                username=username,
            )

        logger.info("audio_processing_success", user_id=user_id, platform=platform)

    except ValueError as e:
        logger.warning("audio_validation_error", url=url, error=str(e))
        await processing_msg.edit_text(
            f"❌ <b>Не удалось обработать</b>\n\n{escape_html(str(e))}",
            parse_mode="HTML",
        )
        async with DatabaseSession() as session:
            await add_log(
                session=session,
                level="WARNING",
                event_type="audio_error",
                message=f"Validation error for {url}: {e}",
                user_id=user_id,
                username=username,
            )
    except yt_dlp.utils.UnsupportedError as e:
        # Unsupported URL (e.g., photo post, live stream, etc.)
        logger.warning("unsupported_url", url=url, error=str(e))
        await processing_msg.edit_text(
            "📸 <b>Этот тип контента не поддерживается</b>\n\n"
            "Это может быть фото-пост, трансляция или другой неподдерживаемый формат.\n"
            "Пришли ссылку на обычное видео, Reels или Shorts.",
            parse_mode="HTML",
        )
        async with DatabaseSession() as session:
            await add_log(
                session=session,
                level="WARNING",
                event_type="audio_error",
                message=f"Unsupported URL for {url}: {e}",
                user_id=user_id,
                username=username,
            )
    except Exception as e:
        logger.error("audio_processing_failed", url=url, error=str(e), user_id=user_id, exc_info=True)
        await processing_msg.edit_text(
            "❌ <b>Не удалось обработать запрос</b>\n\n"
            "Попробуй другую ссылку или напиши в поддержку.",
            parse_mode="HTML",
        )
        async with DatabaseSession() as session:
            await add_log(
                session=session,
                level="ERROR",
                event_type="audio_error",
                message=f"Failed to process {url}: {e}",
                user_id=user_id,
                username=username,
            )
    finally:
        # Cleanup temp file
        if "audio_result" in locals() and os.path.exists(audio_result.file_path):
            try:
                os.remove(audio_result.file_path)
                logger.debug("temp_file_cleaned", path=audio_result.file_path)
            except Exception as e:
                logger.warning("temp_file_cleanup_failed", path=audio_result.file_path, error=str(e))


@router.message(Command("audio"))
async def cmd_audio(message: Message):
    """Handle /audio command."""
    from bot.keyboards import get_audio_inline_keyboard
    await message.answer(
        "🎵 <b>Конвертер видео в аудио</b>\n\n"
        "Пришли ссылку на видео с TikTok, Instagram Reels или YouTube Shorts!",
        parse_mode="HTML",
        reply_markup=get_audio_inline_keyboard(),
    )
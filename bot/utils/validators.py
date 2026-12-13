from typing import Optional
from bot.config import settings


def validate_video_duration(duration: int | None) -> tuple[bool, str | None]:
    """Validate video duration against limits."""
    if duration is None:
        return True, None  # Unknown duration, allow

    if duration > settings.max_video_duration:
        return False, (
            f"❌ Видео слишком длинное: {duration // 60}:{duration % 60:02d}.\n"
            f"Максимальная длительность: {settings.max_video_duration // 60} минут."
        )

    return True, None


def validate_file_size(file_size: int) -> tuple[bool, str | None]:
    """Validate file size against Telegram limits."""
    if file_size > settings.max_file_size_bytes:
        return False, (
            f"❌ Файл слишком большой: {file_size / (1024*1024):.1f} MB.\n"
            f"Максимальный размер: {settings.max_file_size_mb} MB."
        )

    return True, None


def validate_sticker_format(file_name: str = "", is_animated: bool = False, is_video: bool = False) -> tuple[bool, str | None]:
    """Validate sticker format.
    
    If file_name is empty or has no valid extension (Telegram doesn't provide it for stickers), 
    check is_animated/is_video flags instead.
    """
    # If we have file_name with a VALID extension, validate it
    if file_name and '.' in file_name:
        # Extract extension (part after last dot)
        ext = '.' + file_name.split('.')[-1].lower()
        supported = [".webp", ".webm", ".mp4", ".tgs", ".png", ".gif"]
        if ext in supported:
            return True, None
        # If extension is not supported BUT we have is_animated/is_video flags, trust them
        # (Telegram sometimes sends file_name without proper extension)
        if is_animated or is_video:
            return True, None
        # If it's our generated filename like "sticker.AgADLnIA", trust the flags
        if file_name.startswith("sticker."):
            return True, None
        return False, "❌ Поддерживаются только стикеры WebP, WebM, MP4, TGS, PNG или GIF."
    
    # If no file_name or no extension, trust is_animated/is_video flags
    # Telegram only sends WebP (static/animated) or WebM/MP4 (video) stickers
    if is_animated or is_video:
        return True, None
    
    # Static sticker (WebP)
    return True, None


def validate_sticker_size(file_size: int | None) -> tuple[bool, str | None]:
    """Validate sticker file size."""
    if file_size is None:
        return True, None
    max_sticker_size = 50 * 1024 * 1024  # 50 MB
    if file_size > max_sticker_size:
        return False, f"❌ Стикер слишком большой (макс. 50 MB)."
    return True, None
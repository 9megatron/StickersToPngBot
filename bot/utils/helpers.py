import re
import html
from typing import Optional
from bot.config import settings


# URL patterns for supported platforms
TIKTOK_PATTERNS = [
    r"https?://(?:www\.)?tiktok\.com/@[\w.-]+/video/\d+",
    r"https?://vm\.tiktok\.com/[\w]+",
    r"https?://vt\.tiktok\.com/[\w]+",
    r"https?://(?:www\.)?tiktok\.com/t/[\w]+",
]

INSTAGRAM_PATTERNS = [
    r"https?://(?:www\.)?instagram\.com/reel/[\w-]+",
    r"https?://(?:www\.)?instagram\.com/p/[\w-]+",
    r"https?://(?:www\.)?instagram\.com/tv/[\w-]+",
]

YOUTUBE_PATTERNS = [
    r"https?://(?:www\.)?youtube\.com/watch\?v=[\w-]+",
    r"https?://youtu\.be/[\w-]+",
    r"https?://(?:www\.)?youtube\.com/shorts/[\w-]+",
]

ALL_PATTERNS = TIKTOK_PATTERNS + INSTAGRAM_PATTERNS + YOUTUBE_PATTERNS
URL_REGEX = re.compile("|".join(f"({p})" for p in ALL_PATTERNS))


def is_supported_url(text: str) -> bool:
    """Check if text contains a supported video URL."""
    return bool(URL_REGEX.search(text))


def extract_url(text: str) -> Optional[str]:
    """Extract first supported URL from text."""
    match = URL_REGEX.search(text)
    return match.group(0) if match else None


def detect_platform(url: str) -> str:
    """Detect platform from URL."""
    url_lower = url.lower()
    if any(domain in url_lower for domain in ["tiktok.com", "vm.tiktok.com", "vt.tiktok.com"]):
        return "tiktok"
    if "instagram.com" in url_lower:
        return "instagram"
    if any(domain in url_lower for domain in ["youtube.com", "youtu.be"]):
        return "youtube"
    return "unknown"


def format_duration(seconds: int | None) -> str:
    """Format duration in seconds to MM:SS or HH:MM:SS."""
    if seconds is None:
        return "—"
    if seconds < 3600:
        return f"{seconds // 60}:{seconds % 60:02d}"
    return f"{seconds // 3600}:{(seconds % 3600) // 60:02d}:{seconds % 60:02d}"


def format_file_size(bytes_size: int) -> str:
    """Format file size in bytes to human readable."""
    for unit in ["B", "KB", "MB", "GB"]:
        if bytes_size < 1024:
            return f"{bytes_size:.1f} {unit}"
        bytes_size /= 1024
    return f"{bytes_size:.1f} TB"


def truncate_text(text: str, max_length: int = 100, suffix: str = "…") -> str:
    """Truncate text to max length."""
    if len(text) <= max_length:
        return text
    return text[: max_length - len(suffix)] + suffix


def escape_html(text: str) -> str:
    """Escape HTML special characters."""
    return html.escape(text)


def get_platform_emoji(platform: str) -> str:
    """Get emoji for platform."""
    emojis = {
        "tiktok": "🎵",
        "instagram": "📷",
        "youtube": "▶️",
        "unknown": "🔗",
    }
    return emojis.get(platform, "🔗")


def get_platform_name(platform: str) -> str:
    """Get human-readable platform name."""
    names = {
        "tiktok": "TikTok",
        "instagram": "Instagram",
        "youtube": "YouTube",
        "unknown": "Неизвестно",
    }
    return names.get(platform, "Неизвестно")


def detect_file_format(file_path: str) -> str | None:
    """Detect file format from magic bytes."""
    try:
        with open(file_path, 'rb') as f:
            header = f.read(16)
        
        # WebP: RIFF....WEBP
        if header[:4] == b'RIFF' and header[8:12] == b'WEBP':
            return 'webp'
        # PNG: \x89PNG\r\n\x1a\n
        if header[:8] == b'\x89PNG\r\n\x1a\n':
            return 'png'
        # GIF: GIF87a or GIF89a
        if header[:6] in (b'GIF87a', b'GIF89a'):
            return 'gif'
        # WebM/Matroska: \x1a\x45\xdf\xa3
        if header[:4] == b'\x1a\x45\xdf\xa3':
            return 'webm'
        # MP4: ftyp at offset 4
        if len(header) >= 12 and header[4:8] == b'ftyp':
            return 'mp4'
        # JPEG: \xff\xd8\xff
        if header[:3] == b'\xff\xd8\xff':
            return 'jpg'
        # TGS (Lottie): gzip compressed JSON, starts with \x1f\x8b
        if header[:2] == b'\x1f\x8b':
            return 'tgs'
    except Exception:
        pass
    return None
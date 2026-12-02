import re
import html
from typing import Optional
from bot.config import settings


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
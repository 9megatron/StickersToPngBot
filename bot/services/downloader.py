import asyncio
import os
import tempfile
import yt_dlp
import ffmpeg
from dataclasses import dataclass
from typing import Optional
from bot.config import settings
import structlog

logger = structlog.get_logger(__name__)


@dataclass
class VideoInfo:
    platform: str
    title: str | None
    duration: int | None
    uploader: str | None
    thumbnail: str | None
    webpage_url: str


@dataclass
class AudioResult:
    file_path: str
    file_size: int
    duration: int | None
    title: str | None
    performer: str | None
    mime_type: str = "audio/mpeg"


class DownloaderService:
    """Service for downloading videos and extracting audio using yt-dlp."""

    # Platform detection patterns
    PLATFORMS = {
        "tiktok.com": "tiktok",
        "vm.tiktok.com": "tiktok",
        "vt.tiktok.com": "tiktok",
        "instagram.com": "instagram",
        "www.instagram.com": "instagram",
        "youtube.com": "youtube",
        "youtu.be": "youtube",
        "youtube.com/shorts": "youtube",
    }

    @classmethod
    def detect_platform(cls, url: str) -> str:
        """Detect platform from URL."""
        url_lower = url.lower()
        for domain, platform in cls.PLATFORMS.items():
            if domain in url_lower:
                return platform
        return "unknown"

    @classmethod
    def normalize_url(cls, url: str) -> str:
        """Normalize URL by removing tracking parameters."""
        # yt-dlp handles most redirects and normalization internally
        return url.strip()

    @classmethod
    def get_ydl_opts(cls, output_dir: str, platform: str = "unknown") -> dict:
        """Get yt-dlp options for audio extraction."""
        # Platform-specific format selection
        if platform == "tiktok":
            # TikTok: use bytevc1 formats which contain both video+audio
            format_selector = "bytevc1_1080p/bytevc1_720p/bytevc1_480p/bv*+ba/b[ext=mp4]/best"
        elif platform == "instagram":
            format_selector = "bv*+ba/b[ext=mp4]/best"
        else:
            format_selector = "bv*+ba/b[ext=mp4]/best"

        return {
            "format": format_selector,
            "outtmpl": os.path.join(output_dir, "%(id)s.%(ext)s"),
            "quiet": False,
            "no_warnings": False,
            "ignoreerrors": False,
            "extractaudio": True,
            "audioformat": "mp3",
            "audioquality": settings.ytdlp_audio_quality.replace("K", ""),
            "postprocessors": [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": settings.ytdlp_audio_quality.replace("K", ""),
                }
            ],
            "noplaylist": True,
            "extract_flat": False,
            "socket_timeout": 30,
            "retries": 3,
            "fragment_retries": 3,
            "postprocessor_args": {
                "ffmpeg": ["-vn", "-acodec", "libmp3lame"]
            },
            "prefer_ffmpeg": True,
            "keepvideo": False,
            "merge_output_format": "mp4",
            "progress_hooks": [cls._progress_hook],
        }

    @staticmethod
    def _progress_hook(d):
        """Log yt-dlp progress."""
        if d['status'] == 'downloading':
            percent = d.get('_percent_str', '').strip()
            speed = d.get('_speed_str', '').strip()
            eta = d.get('_eta_str', '').strip()
            logger.debug("yt_dlp_downloading", percent=percent, speed=speed, eta=eta)
        elif d['status'] == 'finished':
            logger.info("yt_dlp_finished", filename=d.get('filename', 'unknown'))
        elif d['status'] == 'error':
            logger.error("yt_dlp_error", error=d.get('error', 'unknown'))

    @classmethod
    async def extract_info(cls, url: str) -> VideoInfo:
        """Extract video info without downloading."""
        logger.info("extracting_video_info", url=url[:100])
        loop = asyncio.get_event_loop()

        def _extract():
            with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True}) as ydl:
                info = ydl.extract_info(url, download=False)
                return info

        try:
            info = await loop.run_in_executor(None, _extract)
            logger.info("video_info_extracted", 
                       title=info.get("title"),
                       duration=info.get("duration"),
                       uploader=info.get("uploader"),
                       ext=info.get("ext"),
                       formats_count=len(info.get("formats", [])))
        except Exception as e:
            logger.error("extract_info_failed", url=url, error=str(e), exc_info=True)
            raise

        return VideoInfo(
            platform=cls.detect_platform(url),
            title=info.get("title"),
            duration=info.get("duration"),
            uploader=info.get("uploader"),
            thumbnail=info.get("thumbnail"),
            webpage_url=info.get("webpage_url", url),
        )

    @classmethod
    async def download_audio(cls, url: str) -> AudioResult:
        """Download video and extract audio to MP3."""
        normalized_url = cls.normalize_url(url)
        platform = cls.detect_platform(normalized_url)

        logger.info("starting_audio_download", url=normalized_url[:100], platform=platform)

        # Check duration before downloading
        info = await cls.extract_info(normalized_url)
        if info.duration and info.duration > settings.max_video_duration:
            logger.warning("video_too_long", duration=info.duration, max=settings.max_video_duration)
            raise ValueError(
                f"Video too long: {info.duration}s (max {settings.max_video_duration}s)"
            )

        # Create temp directory for download
        with tempfile.TemporaryDirectory() as temp_dir:
            logger.debug("temp_dir_created", path=temp_dir)
            ydl_opts = cls.get_ydl_opts(temp_dir, platform)

            # Add proxy if configured
            if settings.ytdlp_proxy:
                ydl_opts["proxy"] = settings.ytdlp_proxy
                logger.info("using_proxy", proxy=settings.ytdlp_proxy)

            loop = asyncio.get_event_loop()

            def _download():
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    result = ydl.extract_info(normalized_url, download=True)
                    return result

            try:
                logger.info("yt_dlp_starting_download", url=normalized_url[:50])
                result = await loop.run_in_executor(None, _download)
                logger.info("yt_dlp_download_complete", result_keys=list(result.keys()) if result else None)
            except yt_dlp.utils.DownloadError as e:
                logger.error("download_failed", url=url, error=str(e), exc_info=True)
                raise ValueError(f"Failed to download: {str(e)}")
            except Exception as e:
                logger.error("download_exception", url=url, error=str(e), exc_info=True)
                raise ValueError(f"Download error: {str(e)}")

            if not result:
                logger.error("no_result_from_yt_dlp", url=url)
                raise ValueError("No result from yt-dlp")

            # Find the downloaded audio file
            audio_file = None
            for filename in os.listdir(temp_dir):
                logger.debug("checking_file", filename=filename)
                if filename.endswith(".mp3"):
                    audio_file = os.path.join(temp_dir, filename)
                    break

            if not audio_file or not os.path.exists(audio_file):
                # List all files for debugging
                all_files = os.listdir(temp_dir)
                logger.error("audio_file_not_found", temp_dir=temp_dir, files=all_files)
                raise ValueError(f"Audio file not found after download. Files in dir: {all_files}")

            # Get file info
            file_size = os.path.getsize(audio_file)
            logger.info("audio_file_found", path=audio_file, size=file_size, size_mb=round(file_size/1024/1024, 2))

            # Check file size limit
            if file_size > settings.max_file_size_bytes:
                logger.warning("file_too_large", file_size=file_size, max=settings.max_file_size_bytes)
                raise ValueError(
                    f"File too large: {file_size} bytes (max {settings.max_file_size_bytes})"
                )

            return AudioResult(
                file_path=audio_file,
                file_size=file_size,
                duration=info.duration,
                title=info.title,
                performer=info.uploader,
            )


downloader_service = DownloaderService()
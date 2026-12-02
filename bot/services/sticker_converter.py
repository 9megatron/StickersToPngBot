import asyncio
import os
import tempfile
import subprocess
import json
from dataclasses import dataclass
from typing import Optional
from PIL import Image
import imageio
import structlog

logger = structlog.get_logger(__name__)


@dataclass
class StickerResult:
    file_path: str
    file_size: int
    mime_type: str
    is_animated: bool
    width: int
    height: int


class StickerConverterService:
    """Service for converting Telegram stickers to PNG/GIF using ffmpeg subprocess."""

    @staticmethod
    def is_animated_webp(file_path: str) -> bool:
        """Check if WebP is animated."""
        try:
            with Image.open(file_path) as img:
                result = hasattr(img, "n_frames") and img.n_frames > 1
                logger.debug("is_animated_webp_check", path=file_path, n_frames=getattr(img, "n_frames", 1), result=result)
                return result
        except Exception as e:
            logger.error("is_animated_webp_check_failed", path=file_path, error=str(e))
            return False

    @staticmethod
    def is_video_sticker(file_path: str) -> bool:
        """Check if file is a video sticker (WebM/MP4)."""
        result = file_path.lower().endswith((".webm", ".mp4"))
        logger.debug("is_video_sticker_check", path=file_path, result=result)
        return result

    @classmethod
    def webp_to_png(cls, webp_path: str, output_path: str) -> StickerResult:
        """Convert static WebP to PNG."""
        logger.info("webp_to_png_start", input=webp_path, output=output_path)
        try:
            with Image.open(webp_path) as img:
                logger.debug("webp_opened", path=webp_path, format=img.format, mode=img.mode, size=img.size, n_frames=getattr(img, "n_frames", 1))
                # Get first frame if animated
                if hasattr(img, "n_frames") and img.n_frames > 1:
                    logger.debug("taking_first_frame", n_frames=img.n_frames)
                    img.seek(0)

                # Convert to RGBA and save as PNG
                img = img.convert("RGBA")
                width, height = img.size
                img.save(output_path, "PNG")
                logger.debug("png_saved", output=output_path, size=f"{width}x{height}")

            file_size = os.path.getsize(output_path)
            logger.info("webp_to_png_done", output=output_path, size=file_size, width=width, height=height)
            return StickerResult(
                file_path=output_path,
                file_size=file_size,
                mime_type="image/png",
                is_animated=False,
                width=width,
                height=height,
            )
        except Exception as e:
            logger.error("webp_to_png_failed", input=webp_path, error=str(e), exc_info=True)
            raise

    @classmethod
    def webp_to_gif(cls, webp_path: str, output_path: str) -> StickerResult:
        """Convert animated WebP to GIF using ffmpeg subprocess."""
        logger.info("webp_to_gif_start", input=webp_path, output=output_path)
        try:
            # Get dimensions using PIL
            with Image.open(webp_path) as img:
                width, height = img.size
                logger.debug("webp_dimensions", width=width, height=height)

            # Use ffmpeg subprocess
            cmd = [
                "ffmpeg", "-y", "-i", webp_path,
                "-vf", "fps=15",
                "-loop", "0",
                output_path
            ]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            if result.returncode != 0:
                logger.error("ffmpeg_webp_to_gif_failed", stderr=result.stderr, stdout=result.stdout)
                raise RuntimeError(f"ffmpeg failed: {result.stderr}")

            logger.debug("ffmpeg_webp_to_gif_done", output=output_path)

            file_size = os.path.getsize(output_path)
            logger.info("webp_to_gif_done", output=output_path, size=file_size, width=width, height=height)
            return StickerResult(
                file_path=output_path,
                file_size=file_size,
                mime_type="image/gif",
                is_animated=True,
                width=width,
                height=height,
            )
        except Exception as e:
            logger.error("webp_to_gif_failed", input=webp_path, error=str(e), exc_info=True)
            raise

    @classmethod
    def video_to_gif(cls, video_path: str, output_path: str) -> StickerResult:
        """Convert video sticker (WebM/MP4) to GIF using ffmpeg subprocess."""
        logger.info("video_to_gif_start", input=video_path, output=output_path)
        try:
            # Probe video first using ffprobe
            width, height = 512, 512
            try:
                probe_cmd = [
                    "ffprobe", "-v", "quiet",
                    "-print_format", "json",
                    "-show_streams", video_path
                ]
                probe_result = subprocess.run(probe_cmd, capture_output=True, text=True, timeout=10)
                if probe_result.returncode == 0:
                    probe_data = json.loads(probe_result.stdout)
                    for stream in probe_data.get("streams", []):
                        if stream.get("codec_type") == "video":
                            width = stream.get("width", 512)
                            height = stream.get("height", 512)
                            logger.debug("video_probe", codec=stream.get("codec_name"), width=width, height=height)
                            break
            except Exception as e:
                logger.warning("video_probe_failed", error=str(e))

            # Convert to GIF using ffmpeg
            cmd = [
                "ffmpeg", "-y", "-i", video_path,
                "-vf", "fps=15,scale=512:-1:flags=lanczos",
                "-loop", "0",
                output_path
            ]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            if result.returncode != 0:
                logger.error("ffmpeg_video_to_gif_failed", stderr=result.stderr, stdout=result.stdout)
                raise RuntimeError(f"ffmpeg failed: {result.stderr}")

            logger.debug("ffmpeg_video_to_gif_done", output=output_path)

            file_size = os.path.getsize(output_path)
            logger.info("video_to_gif_done", output=output_path, size=file_size, width=width, height=height)
            return StickerResult(
                file_path=output_path,
                file_size=file_size,
                mime_type="image/gif",
                is_animated=True,
                width=width,
                height=height,
            )
        except Exception as e:
            logger.error("video_to_gif_failed", input=video_path, error=str(e), exc_info=True)
            raise

    @classmethod
    async def convert_sticker(cls, file_path: str) -> StickerResult:
        """Convert sticker file to PNG or GIF."""
        logger.info("convert_sticker_start", input=file_path)
        loop = asyncio.get_event_loop()

        # Determine output format and path
        if file_path.lower().endswith(".webp"):
            if cls.is_animated_webp(file_path):
                output_suffix = ".gif"
                converter = cls.webp_to_gif
                logger.info("sticker_type_detected", type="animated_webp->gif")
            else:
                output_suffix = ".png"
                converter = cls.webp_to_png
                logger.info("sticker_type_detected", type="static_webp->png")
        elif cls.is_video_sticker(file_path):
            output_suffix = ".gif"
            converter = cls.video_to_gif
            logger.info("sticker_type_detected", type="video->gif")
        else:
            logger.error("unsupported_sticker_format", path=file_path)
            raise ValueError(f"Unsupported sticker format: {file_path}")

        output_path = tempfile.mktemp(suffix=output_suffix)
        logger.debug("output_path_generated", path=output_path)

        try:
            result = await loop.run_in_executor(None, converter, file_path, output_path)
            logger.info("sticker_converted", input=file_path, output=output_path, 
                       type=result.mime_type, size=result.file_size)
            return result
        except Exception as e:
            logger.error("convert_sticker_failed", input=file_path, output=output_path, error=str(e), exc_info=True)
            # Cleanup on error
            if os.path.exists(output_path):
                try:
                    os.remove(output_path)
                except Exception:
                    pass
            raise


sticker_converter_service = StickerConverterService()
import asyncio
from dataclasses import dataclass
import json
import os
import subprocess
import tempfile
from typing import Optional

from PIL import Image, ImageChops, ImageSequence
import structlog

from bot.config import settings

try:
    from rlottie_python import LottieAnimation
except ImportError:  # pragma: no cover - optional runtime guard if wheel unavailable
    LottieAnimation = None  # type: ignore[assignment]

logger = structlog.get_logger(__name__)

MAX_DIMENSION = 512
MAX_GIF_FPS = 25.0
TGS_MAX_FRAMES = 150
STATIC_PIXEL_DIFF_THRESHOLD = 4
CHROMAKEY_HEX = "0x00FF00"
CHROMAKEY_RGBA = (0, 255, 0, 255)


@dataclass
class StickerResult:
    file_path: str
    file_size: int
    mime_type: str
    is_animated: bool
    width: int
    height: int
    is_chromakey: bool = False


class StickerConverterService:
    """Service for converting Telegram stickers and custom emojis to PNG/GIF."""

    @staticmethod
    def _fit_dimensions(width: int, height: int, max_dim: int = MAX_DIMENSION) -> tuple[int, int]:
        """Downscale dimensions proportionally only when exceeding max_dim."""
        if width <= 0 or height <= 0:
            return max_dim, max_dim
        if max(width, height) <= max_dim:
            return width, height
        if width >= height:
            return max_dim, max(1, int(round(height * (max_dim / width))))
        return max(1, int(round(width * (max_dim / height)))), max_dim

    @staticmethod
    def _tgs_dimensions(width: int, height: int, max_dim: int = MAX_DIMENSION) -> tuple[int, int]:
        """Target dimensions for vector TGS rendering (renders crisp up to max_dim)."""
        if width <= 0 or height <= 0:
            return max_dim, max_dim
        if width >= height:
            return max_dim, max(1, int(round(height * (max_dim / width))))
        return max(1, int(round(width * (max_dim / height)))), max_dim

    @staticmethod
    def _parse_fps(rate_str: str | None) -> float | None:
        if not rate_str or "/" not in rate_str:
            try:
                val = float(rate_str) if rate_str else 0.0
                return val if val > 0 else None
            except (TypeError, ValueError):
                return None
        num_s, den_s = rate_str.split("/", 1)
        try:
            num, den = float(num_s), float(den_s)
            if den <= 0 or num <= 0:
                return None
            val = num / den
            # Sanity clamp for bogus container timebases (e.g. 1000/1 tbn)
            return val if 1.0 <= val <= 120.0 else None
        except ValueError:
            return None

    @staticmethod
    def _video_input_args(codec_name: str | None) -> list[str]:
        """Return explicit decoder args required to preserve VP8/VP9 alpha channel."""
        if codec_name == "vp9":
            return ["-c:v", "libvpx-vp9"]
        if codec_name == "vp8":
            return ["-c:v", "libvpx"]
        return []

    @classmethod
    def _probe_video(cls, video_path: str) -> dict:
        """Probe video stream metadata using ffprobe."""
        info = {
            "width": MAX_DIMENSION,
            "height": MAX_DIMENSION,
            "codec_name": None,
            "fps": None,
            "nb_frames": None,
        }
        try:
            probe_cmd = [
                "ffprobe",
                "-v",
                "quiet",
                "-print_format",
                "json",
                "-show_streams",
                "-select_streams",
                "v:0",
                video_path,
            ]
            probe_result = subprocess.run(probe_cmd, capture_output=True, text=True, timeout=10)
            if probe_result.returncode == 0:
                probe_data = json.loads(probe_result.stdout or "{}")
                for stream in probe_data.get("streams", []):
                    if stream.get("codec_type") == "video":
                        info["width"] = int(stream.get("width") or MAX_DIMENSION)
                        info["height"] = int(stream.get("height") or MAX_DIMENSION)
                        info["codec_name"] = stream.get("codec_name")
                        info["fps"] = (
                            cls._parse_fps(stream.get("avg_frame_rate"))
                            or cls._parse_fps(stream.get("r_frame_rate"))
                        )
                        nb = stream.get("nb_frames")
                        if nb is not None and str(nb).isdigit():
                            info["nb_frames"] = int(nb)
                        break
        except Exception as e:
            logger.warning("video_probe_failed", path=video_path, error=str(e))
        return info

    @staticmethod
    def _frames_have_motion(frames: list[Image.Image], threshold: int = STATIC_PIXEL_DIFF_THRESHOLD) -> bool:
        """Return True if at least two frames differ by more than threshold."""
        if len(frames) <= 1:
            return False
        base = frames[0]
        for frame in frames[1:]:
            extrema = ImageChops.difference(base, frame).getextrema()
            if any(hi > threshold for _, hi in extrema):
                return True
        return False

    @classmethod
    def _is_animated_pillow(cls, file_path: str) -> bool:
        """Check if a Pillow-readable image (WebP/GIF/PNG) actually has motion across frames."""
        try:
            with Image.open(file_path) as img:
                n_frames = getattr(img, "n_frames", 1)
                if n_frames <= 1:
                    return False
                sample_count = min(n_frames, 12)
                indices = sorted({int(round(i * (n_frames - 1) / (sample_count - 1))) for i in range(sample_count)})
                sampled: list[Image.Image] = []
                for idx in indices:
                    img.seek(idx)
                    sampled.append(img.convert("RGBA").resize((64, 64), Image.Resampling.BILINEAR))
                animated = cls._frames_have_motion(sampled)
                logger.debug(
                    "pillow_animation_check",
                    path=file_path,
                    n_frames=n_frames,
                    animated=animated,
                )
                return animated
        except Exception as e:
            logger.error("pillow_animation_check_failed", path=file_path, error=str(e))
            return False

    @classmethod
    def is_animated_webp(cls, file_path: str) -> bool:
        """Check if WebP is animated (has multiple distinct frames)."""
        return cls._is_animated_pillow(file_path)

    @classmethod
    def is_animated_video(cls, file_path: str, probe: dict | None = None) -> bool:
        """Check if video sticker (WebM/MP4) actually has multiple distinct frames."""
        probe = probe or cls._probe_video(file_path)
        if probe.get("nb_frames") == 1:
            logger.debug("video_single_frame_detected", path=file_path)
            return False

        input_args = cls._video_input_args(probe.get("codec_name"))
        cmd = [
            "ffmpeg",
            "-v",
            "error",
            *input_args,
            "-i",
            file_path,
            "-vf",
            "scale=64:64",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgba",
            "-",
        ]
        try:
            res = subprocess.run(cmd, capture_output=True, timeout=15)
            if res.returncode != 0:
                logger.warning("video_motion_probe_ffmpeg_failed", path=file_path, stderr=res.stderr.decode(errors="ignore"))
                return probe.get("nb_frames") != 1

            frame_size = 64 * 64 * 4
            total_frames = len(res.stdout) // frame_size
            if total_frames <= 1:
                logger.debug("video_decoded_single_frame", path=file_path, total_frames=total_frames)
                return False

            step = max(1, total_frames // 24)
            frames = [
                Image.frombytes("RGBA", (64, 64), res.stdout[i * frame_size : (i + 1) * frame_size])
                for i in range(0, total_frames, step)
            ]
            if (total_frames - 1) % step != 0:
                frames.append(
                    Image.frombytes(
                        "RGBA",
                        (64, 64),
                        res.stdout[(total_frames - 1) * frame_size : total_frames * frame_size],
                    )
                )
            animated = cls._frames_have_motion(frames)
            logger.debug("video_motion_check", path=file_path, total_frames=total_frames, animated=animated)
            return animated
        except Exception as e:
            logger.warning("video_motion_check_failed", path=file_path, error=str(e))
            return probe.get("nb_frames") != 1

    @classmethod
    def is_animated_tgs(cls, file_path: str) -> bool:
        """Check if TGS (Lottie) sticker has multiple distinct frames."""
        if LottieAnimation is None:
            raise RuntimeError("rlottie-python is required to process .tgs stickers")
        anim = LottieAnimation.from_tgs(file_path)
        total = anim.lottie_animation_get_totalframe()
        if total <= 1:
            return False
        sample_count = min(total, 12)
        indices = sorted({int(round(i * (total - 1) / (sample_count - 1))) for i in range(sample_count)})
        frames = [anim.render_pillow_frame(idx, width=64, height=64).convert("RGBA") for idx in indices]
        return cls._frames_have_motion(frames)

    @staticmethod
    def is_video_sticker(file_path: str) -> bool:
        """Check if file is a video sticker (WebM/MP4)."""
        return file_path.lower().endswith((".webm", ".mp4"))

    @classmethod
    def _save_pillow_png(cls, img: Image.Image, output_path: str) -> StickerResult:
        """Convert a Pillow image to optimized RGBA PNG."""
        rgba = img.convert("RGBA")
        w, h = cls._fit_dimensions(*rgba.size)
        if (w, h) != rgba.size:
            rgba = rgba.resize((w, h), Image.Resampling.LANCZOS)
        rgba.save(output_path, "PNG", optimize=True)
        file_size = os.path.getsize(output_path)
        return StickerResult(
            file_path=output_path,
            file_size=file_size,
            mime_type="image/png",
            is_animated=False,
            width=w,
            height=h,
            is_chromakey=False,
        )

    @classmethod
    def webp_to_png(cls, webp_path: str, output_path: str) -> StickerResult:
        """Convert static image (WebP/PNG/GIF) to lossless RGBA PNG."""
        logger.info("raster_to_png_start", input=webp_path, output=output_path)
        with Image.open(webp_path) as img:
            if hasattr(img, "n_frames") and img.n_frames > 1:
                img.seek(0)
            result = cls._save_pillow_png(img, output_path)
        logger.info("raster_to_png_done", output=output_path, size=result.file_size, width=result.width, height=result.height)
        return result

    @classmethod
    def video_to_png(cls, video_path: str, output_path: str, probe: dict | None = None) -> StickerResult:
        """Extract single RGBA PNG frame from a static WebM/MP4 sticker."""
        logger.info("video_to_png_start", input=video_path, output=output_path)
        probe = probe or cls._probe_video(video_path)
        input_args = cls._video_input_args(probe.get("codec_name"))
        out_w, out_h = cls._fit_dimensions(probe["width"], probe["height"])

        cmd = ["ffmpeg", "-y", *input_args, "-i", video_path, "-vframes", "1"]
        if (out_w, out_h) != (probe["width"], probe["height"]):
            cmd.extend(["-vf", f"scale={out_w}:{out_h}:flags=lanczos"])
        cmd.extend(["-pix_fmt", "rgba", output_path])

        res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        if res.returncode != 0:
            logger.error("ffmpeg_video_to_png_failed", stderr=res.stderr)
            raise RuntimeError(f"ffmpeg failed: {res.stderr}")

        with Image.open(output_path) as img:
            w, h = img.size
        file_size = os.path.getsize(output_path)
        logger.info("video_to_png_done", output=output_path, size=file_size, width=w, height=h)
        return StickerResult(
            file_path=output_path,
            file_size=file_size,
            mime_type="image/png",
            is_animated=False,
            width=w,
            height=h,
            is_chromakey=False,
        )

    @classmethod
    def tgs_to_png(cls, tgs_path: str, output_path: str) -> StickerResult:
        """Render a static TGS (Lottie) sticker to high-res RGBA PNG."""
        if LottieAnimation is None:
            raise RuntimeError("rlottie-python is required to convert .tgs stickers")
        logger.info("tgs_to_png_start", input=tgs_path, output=output_path)
        anim = LottieAnimation.from_tgs(tgs_path)
        src_w, src_h = anim.lottie_animation_get_size()
        out_w, out_h = cls._tgs_dimensions(src_w, src_h)
        frame = anim.render_pillow_frame(0, width=out_w, height=out_h)
        result = cls._save_pillow_png(frame, output_path)
        logger.info("tgs_to_png_done", output=output_path, size=result.file_size, width=result.width, height=result.height)
        return result

    @classmethod
    def _encode_gif_ffmpeg(
        cls,
        input_args: list[str],
        src_w: int,
        src_h: int,
        out_w: int,
        out_h: int,
        fps: float | None,
        chromakey: bool,
        output_path: str,
    ) -> tuple[int, int]:
        """Encode input stream into high-quality palette-optimized GIF with optional #00FF00 chromakey."""
        max_bytes = settings.max_file_size_bytes

        attempts: list[tuple[int, int, float | None]] = [(out_w, out_h, fps)]
        # Adaptive size fallbacks only if the GIF exceeds Telegram's limit
        fallback_fps = min(fps, 15.0) if fps else 15.0
        attempts.append((out_w, out_h, fallback_fps))
        if max(out_w, out_h) > 360:
            fw, fh = cls._fit_dimensions(out_w, out_h, 360)
            attempts.append((fw, fh, fallback_fps))

        last_err = ""
        for idx, (cur_w, cur_h, cur_fps) in enumerate(attempts):
            fg_filters: list[str] = []
            if cur_fps is not None:
                fg_filters.append(f"fps={cur_fps:g}")
            if (cur_w, cur_h) != (src_w, src_h):
                fg_filters.append(f"scale={cur_w}:{cur_h}:flags=lanczos")
            fg_filters.append("format=rgba")
            fg_chain = ",".join(fg_filters)

            if chromakey:
                bg_fps = cur_fps or MAX_GIF_FPS
                filter_complex = (
                    f"color=c={CHROMAKEY_HEX}:s={cur_w}x{cur_h}:r={bg_fps:g}[bg];"
                    f"[0:v]{fg_chain}[fg];"
                    f"[bg][fg]overlay=shortest=1:format=rgb,split[s0][s1];"
                    f"[s0]palettegen=stats_mode=full:reserve_transparent=0[p];"
                    f"[s1][p]paletteuse=dither=sierra2_4a:diff_mode=rectangle"
                )
            else:
                filter_complex = (
                    f"[0:v]{fg_chain},split[s0][s1];"
                    f"[s0]palettegen=stats_mode=diff:reserve_transparent=1[p];"
                    f"[s1][p]paletteuse=dither=sierra2_4a:alpha_threshold=128:diff_mode=rectangle"
                )

            cmd = [
                "ffmpeg",
                "-y",
                *input_args,
                "-filter_complex",
                filter_complex,
                "-loop",
                "0",
                output_path,
            ]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            if res.returncode != 0:
                last_err = res.stderr
                raise RuntimeError(f"ffmpeg failed: {last_err}")

            if os.path.getsize(output_path) <= max_bytes or idx == len(attempts) - 1:
                return cur_w, cur_h

            logger.warning(
                "gif_exceeds_size_retrying",
                attempt=idx + 1,
                size=os.path.getsize(output_path),
                limit=max_bytes,
            )

        return out_w, out_h

    @classmethod
    def webp_to_gif(cls, webp_path: str, output_path: str, chromakey: bool = False) -> StickerResult:
        """Convert animated WebP (or GIF) to high-quality GIF (optionally on #00FF00 chromakey)."""
        logger.info("webp_to_gif_start", input=webp_path, output=output_path, chromakey=chromakey)
        with Image.open(webp_path) as img:
            src_w, src_h = img.size
            durations = []
            for frame in ImageSequence.Iterator(img):
                durations.append(frame.info.get("duration") or 40)
            avg_ms = sum(durations) / len(durations) if durations else 40.0
            est_fps = min(MAX_GIF_FPS, 1000.0 / max(10.0, avg_ms))

        out_w, out_h = cls._fit_dimensions(src_w, src_h)
        target_fps = est_fps if chromakey or est_fps >= MAX_GIF_FPS else None

        try:
            final_w, final_h = cls._encode_gif_ffmpeg(
                input_args=["-i", webp_path],
                src_w=src_w,
                src_h=src_h,
                out_w=out_w,
                out_h=out_h,
                fps=target_fps,
                chromakey=chromakey,
                output_path=output_path,
            )
        except Exception as ff_err:
            logger.warning("ffmpeg_direct_webp_failed_using_pillow_fallback", error=str(ff_err))
            final_w, final_h = cls._webp_pillow_fallback_gif(webp_path, output_path, out_w, out_h, est_fps, chromakey)

        file_size = os.path.getsize(output_path)
        logger.info("webp_to_gif_done", output=output_path, size=file_size, width=final_w, height=final_h, chromakey=chromakey)
        return StickerResult(
            file_path=output_path,
            file_size=file_size,
            mime_type="image/gif",
            is_animated=True,
            width=final_w,
            height=final_h,
            is_chromakey=chromakey,
        )

    @classmethod
    def _webp_pillow_fallback_gif(
        cls,
        webp_path: str,
        output_path: str,
        out_w: int,
        out_h: int,
        fps: float,
        chromakey: bool,
    ) -> tuple[int, int]:
        """Fallback animated WebP decoder using Pillow frames + FFmpeg palette pipeline."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            with Image.open(webp_path) as img:
                for idx, frame in enumerate(ImageSequence.Iterator(img)):
                    rgba = frame.convert("RGBA")
                    if (out_w, out_h) != rgba.size:
                        rgba = rgba.resize((out_w, out_h), Image.Resampling.LANCZOS)
                    rgba.save(os.path.join(tmp_dir, f"f_{idx:04d}.png"), "PNG")
            return cls._encode_gif_ffmpeg(
                input_args=["-framerate", f"{fps:g}", "-i", os.path.join(tmp_dir, "f_%04d.png")],
                src_w=out_w,
                src_h=out_h,
                out_w=out_w,
                out_h=out_h,
                fps=None,
                chromakey=chromakey,
                output_path=output_path,
            )

    @classmethod
    def video_to_gif(
        cls,
        video_path: str,
        output_path: str,
        chromakey: bool = False,
        probe: dict | None = None,
    ) -> StickerResult:
        """Convert animated video sticker (WebM/MP4) to high-quality GIF (optionally on #00FF00 chromakey)."""
        logger.info("video_to_gif_start", input=video_path, output=output_path, chromakey=chromakey)
        probe = probe or cls._probe_video(video_path)
        src_w, src_h = probe["width"], probe["height"]
        out_w, out_h = cls._fit_dimensions(src_w, src_h)
        src_fps = probe.get("fps") or MAX_GIF_FPS
        target_fps = min(MAX_GIF_FPS, src_fps)
        input_args = [*cls._video_input_args(probe.get("codec_name")), "-i", video_path]

        final_w, final_h = cls._encode_gif_ffmpeg(
            input_args=input_args,
            src_w=src_w,
            src_h=src_h,
            out_w=out_w,
            out_h=out_h,
            fps=target_fps,
            chromakey=chromakey,
            output_path=output_path,
        )

        file_size = os.path.getsize(output_path)
        logger.info("video_to_gif_done", output=output_path, size=file_size, width=final_w, height=final_h, chromakey=chromakey)
        return StickerResult(
            file_path=output_path,
            file_size=file_size,
            mime_type="image/gif",
            is_animated=True,
            width=final_w,
            height=final_h,
            is_chromakey=chromakey,
        )

    @classmethod
    def tgs_to_gif(cls, tgs_path: str, output_path: str, chromakey: bool = False) -> StickerResult:
        """Convert animated TGS (Lottie) sticker to high-quality GIF (optionally on #00FF00 chromakey)."""
        if LottieAnimation is None:
            raise RuntimeError("rlottie-python is required to convert .tgs stickers")
        logger.info("tgs_to_gif_start", input=tgs_path, output=output_path, chromakey=chromakey)

        anim = LottieAnimation.from_tgs(tgs_path)
        total_frames = anim.lottie_animation_get_totalframe()
        src_fps = anim.lottie_animation_get_framerate() or 30.0
        src_w, src_h = anim.lottie_animation_get_size()
        out_w, out_h = cls._tgs_dimensions(src_w, src_h)

        duration = max(0.1, total_frames / src_fps)
        out_fps = min(MAX_GIF_FPS, src_fps)
        out_frame_count = min(TGS_MAX_FRAMES, max(2, int(round(duration * out_fps))))
        actual_fps = out_frame_count / duration

        with tempfile.TemporaryDirectory() as tmp_dir:
            green_bg = Image.new("RGBA", (out_w, out_h), CHROMAKEY_RGBA) if chromakey else None
            for idx in range(out_frame_count):
                src_idx = min(
                    total_frames - 1,
                    int(round(idx * (total_frames - 1) / max(1, out_frame_count - 1))),
                )
                frame = anim.render_pillow_frame(src_idx, width=out_w, height=out_h).convert("RGBA")
                if chromakey and green_bg is not None:
                    frame = Image.alpha_composite(green_bg, frame).convert("RGB")
                frame.save(os.path.join(tmp_dir, f"f_{idx:04d}.png"), "PNG")

            final_w, final_h = cls._encode_gif_ffmpeg(
                input_args=["-framerate", f"{actual_fps:g}", "-i", os.path.join(tmp_dir, "f_%04d.png")],
                src_w=out_w,
                src_h=out_h,
                out_w=out_w,
                out_h=out_h,
                fps=None,
                chromakey=chromakey,
                output_path=output_path,
            )

        file_size = os.path.getsize(output_path)
        logger.info("tgs_to_gif_done", output=output_path, size=file_size, width=final_w, height=final_h, chromakey=chromakey)
        return StickerResult(
            file_path=output_path,
            file_size=file_size,
            mime_type="image/gif",
            is_animated=True,
            width=final_w,
            height=final_h,
            is_chromakey=chromakey,
        )

    @classmethod
    def _convert_sync(cls, file_path: str, chromakey: bool = False) -> StickerResult:
        """Synchronous conversion dispatcher inspecting actual frame motion."""
        lower = file_path.lower()

        if lower.endswith((".webp", ".gif", ".png")):
            is_anim = cls._is_animated_pillow(file_path)
            suffix = ".gif" if is_anim else ".png"
            out_path = tempfile.mktemp(suffix=suffix)
            try:
                if is_anim:
                    return cls.webp_to_gif(file_path, out_path, chromakey=chromakey)
                return cls.webp_to_png(file_path, out_path)
            except Exception:
                if os.path.exists(out_path):
                    os.remove(out_path)
                raise

        if cls.is_video_sticker(file_path):
            probe = cls._probe_video(file_path)
            is_anim = cls.is_animated_video(file_path, probe=probe)
            suffix = ".gif" if is_anim else ".png"
            out_path = tempfile.mktemp(suffix=suffix)
            try:
                if is_anim:
                    return cls.video_to_gif(file_path, out_path, chromakey=chromakey, probe=probe)
                return cls.video_to_png(file_path, out_path, probe=probe)
            except Exception:
                if os.path.exists(out_path):
                    os.remove(out_path)
                raise

        if lower.endswith(".tgs"):
            is_anim = cls.is_animated_tgs(file_path)
            suffix = ".gif" if is_anim else ".png"
            out_path = tempfile.mktemp(suffix=suffix)
            try:
                if is_anim:
                    return cls.tgs_to_gif(file_path, out_path, chromakey=chromakey)
                return cls.tgs_to_png(file_path, out_path)
            except Exception:
                if os.path.exists(out_path):
                    os.remove(out_path)
                raise

        raise ValueError(f"Unsupported sticker format: {file_path}")

    @classmethod
    async def convert_sticker(cls, file_path: str, chromakey: bool = False) -> StickerResult:
        """Convert sticker file to PNG (if static) or GIF (if animated; optionally with #00FF00 chromakey)."""
        logger.info("convert_sticker_start", input=file_path, chromakey=chromakey)
        loop = asyncio.get_running_loop()
        result = await loop.run_in_executor(None, cls._convert_sync, file_path, chromakey)
        logger.info(
            "sticker_converted",
            input=file_path,
            output=result.file_path,
            type=result.mime_type,
            animated=result.is_animated,
            chromakey=result.is_chromakey,
            size=result.file_size,
        )
        return result


sticker_converter_service = StickerConverterService()

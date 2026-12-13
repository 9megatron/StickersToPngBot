import asyncio
import gzip
import json
import os
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from PIL import Image, ImageDraw
from rlottie_python import LottieAnimation

# Ensure project root is importable
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bot.services.sticker_converter import StickerConverterService  # noqa: E402
from bot.handlers.sticker import (  # noqa: E402
    _extract_custom_emoji_ids,
    _is_plain_emoji_text,
    _process_single_sticker,
)
from bot.utils.validators import validate_sticker_format, validate_sticker_size  # noqa: E402


def _make_lottie_dict(animated: bool = True) -> dict:
    opacity = (
        {
            "a": 1,
            "k": [
                {
                    "t": 0,
                    "s": [100],
                    "e": [10],
                    "i": {"x": [0.5], "y": [0.5]},
                    "o": {"x": [0.5], "y": [0.5]},
                },
                {"t": 30, "s": [10]},
            ],
        }
        if animated
        else {"a": 0, "k": 100}
    )
    return {
        "v": "5.5.2",
        "fr": 30,
        "ip": 0,
        "op": 30 if animated else 1,
        "w": 512,
        "h": 512,
        "nm": "test",
        "ddd": 0,
        "assets": [],
        "layers": [
            {
                "ddd": 0,
                "ind": 1,
                "ty": 4,
                "nm": "box",
                "sr": 1,
                "ks": {
                    "o": opacity,
                    "r": {"a": 0, "k": 0},
                    "p": {"a": 0, "k": [256, 256, 0]},
                    "a": {"a": 0, "k": [0, 0, 0]},
                    "s": {"a": 0, "k": [100, 100, 100]},
                },
                "ao": 0,
                "shapes": [
                    {"ty": "rc", "d": 1, "s": {"a": 0, "k": [200, 200]}, "p": {"a": 0, "k": [0, 0]}, "r": {"a": 0, "k": 0}},
                    {"ty": "fl", "c": {"a": 0, "k": [1, 0.2, 0.1, 1]}, "o": {"a": 0, "k": 100}},
                ],
                "ip": 0,
                "op": 30 if animated else 1,
                "st": 0,
            }
        ],
    }


class TestStickerConversion(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def _make_static_webp(self, name: str = "static.webp") -> str:
        path = os.path.join(self.dir, name)
        im = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
        ImageDraw.Draw(im).rectangle([50, 50, 150, 150], fill=(255, 0, 0, 255))
        im.save(path, "WEBP", lossless=True)
        return path

    def _make_animated_webp(self, name: str = "anim.webp") -> str:
        path = os.path.join(self.dir, name)
        frames = []
        for i in range(6):
            im = Image.new("RGBA", (160, 160), (0, 0, 0, 0))
            ImageDraw.Draw(im).ellipse([10 + i * 15, 40, 60 + i * 15, 90], fill=(0, 120, 255, 255))
            frames.append(im)
        frames[0].save(path, save_all=True, append_images=frames[1:], duration=50, loop=0, lossless=True)
        return path

    def _make_static_webm(self, frames: int = 15, name: str = "static.webm") -> str:
        path = os.path.join(self.dir, name)
        dur = frames / 15.0
        subprocess.run(
            [
                "ffmpeg", "-y", "-f", "lavfi",
                "-i", f"color=c=black@0.0:s=128x128:d={dur:.2f},format=rgba,drawbox=x=32:y=32:w=64:h=64:color=blue@1.0:t=fill:replace=1",
                "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-r", "15", path,
            ],
            capture_output=True,
            check=True,
        )
        return path

    def _make_animated_webm(self, name: str = "anim.webm") -> str:
        path = os.path.join(self.dir, name)
        frames_dir = os.path.join(self.dir, "webm_frames")
        os.makedirs(frames_dir, exist_ok=True)
        for i in range(10):
            im = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
            ImageDraw.Draw(im).rectangle([10 + i * 8, 30, 50 + i * 8, 90], fill=(255, 60, 0, 255))
            im.save(os.path.join(frames_dir, f"f_{i:04d}.png"))
        subprocess.run(
            [
                "ffmpeg", "-y", "-framerate", "20",
                "-i", os.path.join(frames_dir, "f_%04d.png"),
                "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", path,
            ],
            capture_output=True,
            check=True,
        )
        return path

    def _make_tgs(self, animated: bool, name: str) -> str:
        path = os.path.join(self.dir, name)
        with gzip.open(path, "wt", encoding="utf-8") as f:
            json.dump(_make_lottie_dict(animated=animated), f)
        return path

    def test_static_webp_to_png_preserves_alpha(self):
        src = self._make_static_webp()
        res = asyncio.run(StickerConverterService.convert_sticker(src))
        try:
            self.assertFalse(res.is_animated)
            self.assertEqual(res.mime_type, "image/png")
            with Image.open(res.file_path) as out:
                self.assertEqual(out.format, "PNG")
                self.assertEqual(out.mode, "RGBA")
                self.assertEqual(out.getpixel((0, 0))[3], 0)
                self.assertEqual(out.getpixel((100, 100)), (255, 0, 0, 255))
        finally:
            os.remove(res.file_path)

    def test_static_webm_to_png_not_gif(self):
        src = self._make_static_webm(frames=15)
        res = asyncio.run(StickerConverterService.convert_sticker(src))
        try:
            self.assertFalse(res.is_animated)
            self.assertEqual(res.mime_type, "image/png")
            with Image.open(res.file_path) as out:
                self.assertEqual(out.format, "PNG")
                self.assertEqual(out.mode, "RGBA")
                self.assertEqual(out.getpixel((5, 5))[3], 0)
                self.assertGreater(out.getpixel((64, 64))[2], 200)
                self.assertEqual(out.getpixel((64, 64))[3], 255)
        finally:
            os.remove(res.file_path)

    def test_animated_webp_to_gif_and_chromakey(self):
        src = self._make_animated_webp()
        res = asyncio.run(StickerConverterService.convert_sticker(src, chromakey=False))
        res_ck = asyncio.run(StickerConverterService.convert_sticker(src, chromakey=True))
        try:
            self.assertTrue(res.is_animated)
            self.assertFalse(res.is_chromakey)
            self.assertEqual(res.mime_type, "image/gif")
            with Image.open(res.file_path) as g:
                self.assertGreater(g.n_frames, 1)
                self.assertEqual(g.convert("RGBA").getpixel((0, 0))[3], 0)

            self.assertTrue(res_ck.is_animated)
            self.assertTrue(res_ck.is_chromakey)
            with Image.open(res_ck.file_path) as g_ck:
                self.assertGreater(g_ck.n_frames, 1)
                self.assertEqual(g_ck.convert("RGB").getpixel((0, 0)), (0, 255, 0))
        finally:
            for p in (res.file_path, res_ck.file_path):
                if os.path.exists(p):
                    os.remove(p)

    def test_animated_webm_to_gif_and_chromakey(self):
        src = self._make_animated_webm()
        res = asyncio.run(StickerConverterService.convert_sticker(src, chromakey=False))
        res_ck = asyncio.run(StickerConverterService.convert_sticker(src, chromakey=True))
        try:
            self.assertTrue(res.is_animated)
            self.assertEqual(res.mime_type, "image/gif")
            with Image.open(res.file_path) as g:
                self.assertGreater(g.n_frames, 1)
                self.assertEqual(g.convert("RGBA").getpixel((0, 0))[3], 0)

            self.assertTrue(res_ck.is_animated)
            self.assertTrue(res_ck.is_chromakey)
            with Image.open(res_ck.file_path) as g_ck:
                self.assertGreater(g_ck.n_frames, 1)
                self.assertEqual(g_ck.convert("RGB").getpixel((0, 0)), (0, 255, 0))
        finally:
            for p in (res.file_path, res_ck.file_path):
                if os.path.exists(p):
                    os.remove(p)

    def test_tgs_animated_and_static(self):
        tgs_anim = self._make_tgs(animated=True, name="anim.tgs")
        tgs_stat = self._make_tgs(animated=False, name="stat.tgs")

        res_std = asyncio.run(StickerConverterService.convert_sticker(tgs_anim, chromakey=False))
        res_ck = asyncio.run(StickerConverterService.convert_sticker(tgs_anim, chromakey=True))
        res_stat = asyncio.run(StickerConverterService.convert_sticker(tgs_stat, chromakey=True))
        try:
            self.assertTrue(res_std.is_animated)
            self.assertFalse(res_std.is_chromakey)
            self.assertEqual((res_std.width, res_std.height), (512, 512))
            with Image.open(res_std.file_path) as g:
                self.assertGreater(g.n_frames, 1)
                self.assertEqual(g.convert("RGBA").getpixel((5, 5))[3], 0)

            self.assertTrue(res_ck.is_animated)
            self.assertTrue(res_ck.is_chromakey)
            self.assertEqual((res_ck.width, res_ck.height), (512, 512))
            with Image.open(res_ck.file_path) as g_ck:
                self.assertGreater(g_ck.n_frames, 1)
                self.assertEqual(g_ck.convert("RGB").getpixel((5, 5)), (0, 255, 0))

            # Static emoji stays transparent PNG even if chromakey=True
            self.assertFalse(res_stat.is_animated)
            self.assertFalse(res_stat.is_chromakey)
            self.assertEqual(res_stat.mime_type, "image/png")
        finally:
            for p in (res_std.file_path, res_ck.file_path, res_stat.file_path):
                if os.path.exists(p):
                    os.remove(p)


class TestHandlersAndValidators(unittest.TestCase):
    def test_validators(self):
        self.assertEqual(validate_sticker_size(None), (True, None))
        self.assertEqual(validate_sticker_size(1024), (True, None))
        self.assertFalse(validate_sticker_size(60 * 1024 * 1024)[0])
        self.assertTrue(validate_sticker_format("emoji.tgs", is_animated=True)[0])

    def test_extract_custom_emoji_ids_and_plain_emoji(self):
        msg = SimpleNamespace(
            entities=[
                SimpleNamespace(type="custom_emoji", custom_emoji_id="id_1"),
                SimpleNamespace(type="bold", custom_emoji_id=None),
                SimpleNamespace(type="custom_emoji", custom_emoji_id="id_1"),
                SimpleNamespace(type="custom_emoji", custom_emoji_id="id_2"),
            ],
            caption_entities=None,
        )
        self.assertEqual(_extract_custom_emoji_ids(msg), ["id_1", "id_2"])
        self.assertTrue(_is_plain_emoji_text("🔥"))
        self.assertFalse(_is_plain_emoji_text("hello"))
        self.assertFalse(_is_plain_emoji_text("🖼 Стикер → PNG/GIF"))

    def test_cache_hit_and_document_delivery(self):
        async def run():
            mock_msg = MagicMock()
            mock_msg.from_user = SimpleNamespace(id=12345, username="tester")
            mock_msg.chat = SimpleNamespace(id=12345)
            mock_msg.answer_document = AsyncMock()

            sticker = SimpleNamespace(
                file_id="f1",
                file_unique_id="u1",
                type="custom_emoji",
                is_animated=True,
                is_video=False,
                file_size=None,
            )
            cached = SimpleNamespace(
                file_id="cached_doc_id",
                is_animated=True,
                width=512,
                height=512,
                file_size=4096,
            )

            mock_session = MagicMock()
            mock_session_cm = MagicMock()
            mock_session_cm.__aenter__ = AsyncMock(return_value=mock_session)
            mock_session_cm.__aexit__ = AsyncMock(return_value=False)

            with patch("bot.handlers.sticker.cache_service.get_sticker_entry", AsyncMock(return_value=cached)), \
                 patch("bot.handlers.sticker.DatabaseSession", return_value=mock_session_cm), \
                 patch("bot.handlers.sticker.increment_cache_hits", AsyncMock()) as mock_inc:
                await _process_single_sticker(mock_msg, sticker, is_emoji_chromakey=True)
                mock_inc.assert_awaited_once_with(mock_session, 12345)
                mock_msg.answer_document.assert_awaited_once()
                kwargs = mock_msg.answer_document.call_args.kwargs
                self.assertEqual(kwargs["document"], "cached_doc_id")
                self.assertTrue(kwargs["disable_content_type_detection"])
                self.assertIn("хромакей", kwargs["caption"])

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main(verbosity=2)

"""Offline checks for the optional video-understanding helper."""

import importlib.util
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

PATH = Path(__file__).resolve().parents[1] / "registry/skills/video-understanding/media.py"
SPEC = importlib.util.spec_from_file_location("video_media", PATH)
assert SPEC and SPEC.loader
media = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(media)


class VideoMediaTests(unittest.TestCase):
    def test_bounds_and_frame_limits(self):
        self.assertEqual(media.clip_bounds(700, 0, None), (0, 600))
        self.assertEqual(media.frame_times(1, 4, 1, 3), [1, 2, 3])
        for interval in (0, -1, float("nan")):
            with self.assertRaises(ValueError):
                media.frame_times(0, 2, interval, 24)
        with self.assertRaises(ValueError):
            media.frame_times(0, 100, 1, 24)
        with self.assertRaises(ValueError):
            media.clip_bounds(1000, 0, 700)

    def test_local_file_only(self):
        with self.assertRaises(OSError):
            media.local_media("https://example.invalid/movie.mp4")
        with tempfile.TemporaryDirectory() as temp:
            playlist = Path(temp) / "video.m3u8"
            playlist.touch()
            with self.assertRaises(ValueError):
                media.local_media(str(playlist))

    def test_audio_missing(self):
        with patch.object(media, "probe", return_value={"duration_s": 3, "has_audio": False}):
            with self.assertRaisesRegex(ValueError, "no audio stream"):
                media.transcribe(Path("unused.mp4"), Path("unused"), 0, None, None, "cpu")

    def test_asr_offsets_and_local_only_loading(self):
        with tempfile.TemporaryDirectory() as temp:
            model_dir = Path(temp) / "model"
            model_dir.mkdir()
            for name in ("model.bin", "config.json", "tokenizer.json", "preprocessor_config.json"):
                (model_dir / name).touch()
            segment = SimpleNamespace(start=0.2, end=1.1, text=" example words ", avg_logprob=-0.4)
            metadata = SimpleNamespace(language="es", language_probability=0.95)
            mock_model = SimpleNamespace(transcribe=lambda *a, **kw: (iter([segment]), metadata))
            calls = []
            def load_model(*args, **kwargs):
                calls.append(kwargs)
                return mock_model
            with patch.object(media, "probe", return_value={"duration_s": 15, "has_audio": True}), \
                 patch.object(media, "invoke"), \
                 patch.dict("sys.modules", {"faster_whisper": SimpleNamespace(WhisperModel=load_model)}):
                result = media.transcribe(Path("unused.mp4"), model_dir, 5, 10, None, "cpu")
            self.assertTrue(calls[0]["local_files_only"])
            self.assertEqual(calls[0]["compute_type"], "int8")
            self.assertEqual(result["source_language"], "es")
            self.assertEqual(result["segments"][0]["start_s"], 5.2)
            self.assertEqual(result["segments"][0]["text"], "example words")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg not on PATH")
    def test_real_silent_video_frames(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "silent.avi"
            subprocess.run([
                shutil.which("ffmpeg"), "-nostdin", "-v", "error", "-f", "lavfi",
                "-i", "color=c=blue:s=160x120:r=10:d=3",
                "-c:v", "mpeg4", str(source),
            ], check=True, timeout=30)
            info = media.probe(source)
            self.assertTrue(info["has_video"])
            self.assertFalse(info["has_audio"])
            output = root / "frames"
            result = media.sample_frames(source, output, 0, 2, 1, 2)
            self.assertEqual(len(result["frames"]), 2)
            self.assertTrue((output / "frames.json").is_file())
            self.assertTrue((output / "frame-000.jpg").is_file())
            with self.assertRaises(FileExistsError):
                media.sample_frames(source, output, 0, 2, 1, 2)


if __name__ == "__main__":
    unittest.main()

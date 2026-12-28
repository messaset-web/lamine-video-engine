import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from render_engine import render_editorial_timeline, render_title_overlays


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg tools unavailable")
class EditorialRenderIntegrationTests(unittest.TestCase):
    def test_renders_arabic_title_and_preserves_video_audio_streams(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.mp4"
            output = root / "rendered.mp4"
            subprocess.run([
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "color=c=navy:s=640x360:d=2:r=24",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-c:a", "aac", str(source),
            ], check=True, capture_output=True, text=True)
            segments = [{
                "start_seconds": 0.25,
                "end_seconds": 1.75,
                "type": "title_card",
                "title": "اختبار العنوان العربي",
            }]
            render_title_overlays(source, output, segments)
            probe = subprocess.run([
                "ffprobe", "-v", "error", "-show_entries",
                "stream=codec_type,width,height:format=duration",
                "-of", "json", str(output),
            ], check=True, capture_output=True, text=True)
            data = json.loads(probe.stdout)
            streams = data["streams"]
            self.assertTrue(any(s["codec_type"] == "video" for s in streams))
            self.assertTrue(any(s["codec_type"] == "audio" for s in streams))
            video = next(s for s in streams if s["codec_type"] == "video")
            self.assertEqual((video["width"], video["height"]), (640, 360))
            self.assertGreater(float(data["format"]["duration"]), 1.8)

    def test_rejects_non_text_assets_in_first_render_stage(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.mp4"
            output = root / "out.mp4"
            with self.assertRaisesRegex(ValueError, "supports title cards"):
                render_title_overlays(source, output, [{
                    "type": "voiceover", "title": "Narration",
                    "start_seconds": 0, "end_seconds": 1,
                }])

    def test_renders_uploaded_image_and_voiceover_assets(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.mp4"
            image = root / "overlay.png"
            voice = root / "voice.wav"
            output = root / "rendered.mp4"
            subprocess.run([
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "color=c=navy:s=640x360:d=2:r=24",
                "-f", "lavfi", "-i", "sine=frequency=220:duration=2",
                "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-c:a", "aac", str(source),
            ], check=True, capture_output=True, text=True)
            subprocess.run([
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "color=c=yellow:s=160x90:d=1",
                "-frames:v", "1", str(image),
            ], check=True, capture_output=True, text=True)
            subprocess.run([
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "sine=frequency=880:duration=0.8",
                str(voice),
            ], check=True, capture_output=True, text=True)
            segments = [
                {"start_seconds": 0.2, "end_seconds": 1.5, "type": "image",
                 "title": "Supporting image", "asset_path": str(image)},
                {"start_seconds": 0.5, "end_seconds": 1.3, "type": "voiceover",
                 "title": "Original voiceover", "asset_path": str(voice)},
            ]
            render_editorial_timeline(source, output, segments)
            probe = subprocess.run([
                "ffprobe", "-v", "error", "-show_entries",
                "stream=codec_type,width,height:format=duration",
                "-of", "json", str(output),
            ], check=True, capture_output=True, text=True)
            data = json.loads(probe.stdout)
            self.assertTrue(any(s["codec_type"] == "video" for s in data["streams"]))
            self.assertTrue(any(s["codec_type"] == "audio" for s in data["streams"]))
            self.assertGreater(float(data["format"]["duration"]), 1.8)

    def test_rejects_missing_uploaded_image(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaisesRegex(ValueError, "Missing uploaded asset"):
                render_editorial_timeline(root / "source.mp4", root / "out.mp4", [{
                    "start_seconds": 0, "end_seconds": 1, "type": "image",
                    "title": "Image without an asset",
                }])


if __name__ == "__main__":
    unittest.main()

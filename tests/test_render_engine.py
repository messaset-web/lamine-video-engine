import json
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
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

            # Verify that Arabic glyphs were actually rasterized into the frame,
            # not merely that FFmpeg produced a valid video stream.
            font = subprocess.run([
                "fc-match", "-f", "%{family}", "Noto Sans Arabic"
            ], check=True, capture_output=True, text=True)
            self.assertIn("Noto Sans Arabic", font.stdout)

            def decode_gray_frame(path):
                return subprocess.run([
                    "ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", "1.0",
                    "-i", str(path), "-vf", "format=gray",
                    "-frames:v", "1", "-f", "rawvideo", "pipe:1",
                ], check=True, capture_output=True).stdout

            source_frame = decode_gray_frame(source)
            rendered_frame = decode_gray_frame(output)
            self.assertEqual(len(source_frame), len(rendered_frame))
            # Compare against the same source frame: this avoids assumptions
            # about the background's exact luma after H.264 encoding. Bright
            # glyph strokes must create a substantial number of changed pixels.
            changed_glyph_pixels = sum(
                abs(before - after) > 45
                for before, after in zip(source_frame, rendered_frame)
            )
            self.assertGreater(changed_glyph_pixels, 100,
                               "Arabic title did not produce visible glyph pixels")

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

    def test_rejects_missing_voiceover_asset(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.mp4"
            output = root / "out.mp4"
            with self.assertRaisesRegex(ValueError, "Missing uploaded asset"):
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
            self.assertLessEqual(float(data["format"]["duration"]), 2.1)

            def sample_overlay_pixel(timestamp):
                result = subprocess.run([
                    "ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", str(timestamp),
                    "-i", str(output), "-vf", "crop=1:1:500:280,format=rgb24",
                    "-frames:v", "1", "-f", "rawvideo", "pipe:1",
                ], check=True, capture_output=True)
                self.assertEqual(len(result.stdout), 3)
                return tuple(result.stdout)

            before_overlay = sample_overlay_pixel(0.1)
            during_overlay = sample_overlay_pixel(1.0)
            after_overlay = sample_overlay_pixel(1.7)
            self.assertGreater(before_overlay[2], before_overlay[0])
            self.assertGreater(during_overlay[0], during_overlay[2])
            self.assertGreater(during_overlay[1], during_overlay[2])
            self.assertGreater(after_overlay[2], after_overlay[0])

    def test_mixes_multiple_voiceovers_when_source_has_no_audio(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "silent-source.mp4"
            voice_a = root / "voice-a.wav"
            voice_b = root / "voice-b.wav"
            output = root / "rendered.mp4"
            subprocess.run([
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "color=c=black:s=320x180:d=2:r=24",
                "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(source),
            ], check=True, capture_output=True, text=True)
            for frequency, target in ((440, voice_a), (880, voice_b)):
                subprocess.run([
                    "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", f"sine=frequency={frequency}:duration=0.6",
                    str(target),
                ], check=True, capture_output=True, text=True)
            render_editorial_timeline(source, output, [
                {"start_seconds": 0.2, "end_seconds": 0.8, "type": "voiceover",
                 "title": "First narration", "asset_path": str(voice_a)},
                {"start_seconds": 1.0, "end_seconds": 1.6, "type": "voiceover",
                 "title": "Second narration", "asset_path": str(voice_b)},
            ])
            probe = subprocess.run([
                "ffprobe", "-v", "error", "-show_entries",
                "stream=codec_type:format=duration", "-of", "json", str(output),
            ], check=True, capture_output=True, text=True)
            data = json.loads(probe.stdout)
            self.assertEqual(sum(s["codec_type"] == "audio" for s in data["streams"]), 1)
            self.assertGreater(float(data["format"]["duration"]), 1.8)

    def test_rejects_corrupt_voiceover_before_render(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            voice = root / "corrupt.wav"
            voice.write_bytes(b"not-a-real-audio-file")
            with self.assertRaisesRegex(ValueError, "Invalid media asset"):
                render_editorial_timeline(root / "source.mp4", root / "out.mp4", [{
                    "start_seconds": 0, "end_seconds": 1, "type": "voiceover",
                    "title": "Corrupt narration", "asset_path": str(voice),
                }])

    def test_rejects_voiceover_that_has_a_stream_but_cannot_be_decoded(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            voice = root / "damaged.wav"
            voice.write_bytes(b"placeholder")
            probe_result = subprocess.CompletedProcess(
                args=["ffprobe"], returncode=0, stdout="audio\n", stderr=""
            )
            decode_error = subprocess.CalledProcessError(
                1, ["ffmpeg"], output="", stderr="audio decode failed"
            )
            with patch("render_engine.subprocess.run",
                       side_effect=[probe_result, decode_error]):
                with self.assertRaisesRegex(ValueError, "Invalid media asset"):
                    render_editorial_timeline(root / "source.mp4", root / "out.mp4", [{
                        "start_seconds": 0, "end_seconds": 1, "type": "voiceover",
                        "title": "Unreadable narration", "asset_path": str(voice),
                    }])

    def test_rejects_image_above_free_tier_4k_pixel_budget_before_decode(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image = root / "large.png"
            image.write_bytes(b"placeholder")
            probe_result = subprocess.CompletedProcess(
                args=["ffprobe"], returncode=0, stdout="video,5000,2000\\n", stderr=""
            )
            with patch("render_engine.subprocess.run", return_value=probe_result) as mocked:
                with self.assertRaisesRegex(ValueError, "dimensions exceed"):
                    render_editorial_timeline(root / "source.mp4", root / "out.mp4", [{
                        "start_seconds": 0, "end_seconds": 1, "type": "image",
                        "title": "Large image", "asset_path": str(image),
                    }])
                self.assertEqual(mocked.call_count, 1)

    def test_rejects_oversized_image_dimensions_before_decode(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image = root / "oversized.png"
            image.write_bytes(b"placeholder")
            probe_result = subprocess.CompletedProcess(
                args=["ffprobe"], returncode=0, stdout="video,12000,12000\n", stderr=""
            )
            with patch("render_engine.subprocess.run", return_value=probe_result) as mocked:
                with self.assertRaisesRegex(ValueError, "dimensions exceed"):
                    render_editorial_timeline(root / "source.mp4", root / "out.mp4", [{
                        "start_seconds": 0, "end_seconds": 1, "type": "image",
                        "title": "Oversized image", "asset_path": str(image),
                    }])
                self.assertEqual(mocked.call_count, 1)

    def test_rejects_voiceover_with_unexpected_video_stream(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            voice = root / "mixed.wav"
            voice.write_bytes(b"placeholder")
            probe_result = subprocess.CompletedProcess(
                args=["ffprobe"], returncode=0, stdout="audio,,\nvideo,320,180\n", stderr=""
            )
            with patch("render_engine.subprocess.run", return_value=probe_result) as mocked:
                with self.assertRaisesRegex(ValueError, "exactly one audio stream"):
                    render_editorial_timeline(root / "source.mp4", root / "out.mp4", [{
                        "start_seconds": 0, "end_seconds": 1, "type": "voiceover",
                        "title": "Mixed narration", "asset_path": str(voice),
                    }])
                self.assertEqual(mocked.call_count, 1)

    def test_rejects_image_with_unexpected_audio_stream(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image = root / "mixed.png"
            image.write_bytes(b"placeholder")
            probe_result = subprocess.CompletedProcess(
                args=["ffprobe"], returncode=0, stdout="video,320,180\naudio,,\n", stderr=""
            )
            with patch("render_engine.subprocess.run", return_value=probe_result) as mocked:
                with self.assertRaisesRegex(ValueError, "exactly one video stream"):
                    render_editorial_timeline(root / "source.mp4", root / "out.mp4", [{
                        "start_seconds": 0, "end_seconds": 1, "type": "image",
                        "title": "Mixed image", "asset_path": str(image),
                    }])
                self.assertEqual(mocked.call_count, 1)

    def test_rejects_image_file_without_video_stream(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            wrong = root / "not-an-image.png"
            wrong.write_bytes(b"plain text with an image extension")
            with self.assertRaisesRegex(ValueError, "Invalid media asset"):
                render_editorial_timeline(root / "source.mp4", root / "out.mp4", [{
                    "start_seconds": 0, "end_seconds": 1, "type": "image",
                    "title": "Corrupt image", "asset_path": str(wrong),
                }])

    def test_rejects_missing_uploaded_image(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaisesRegex(ValueError, "Missing uploaded asset"):
                render_editorial_timeline(root / "source.mp4", root / "out.mp4", [{
                    "start_seconds": 0, "end_seconds": 1, "type": "image",
                    "title": "Image without an asset",
                }])


    def test_voiceover_starts_at_its_timeline_position(self):
        import array
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "silent-source.mp4"
            voice = root / "voice.wav"
            output = root / "rendered.mp4"
            decoded = root / "decoded.pcm"
            source_decoded = root / "source-decoded.pcm"
            subprocess.run([
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "color=c=black:s=320x180:d=2:r=24",
                "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(source),
            ], check=True, capture_output=True, text=True)
            subprocess.run([
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "sine=frequency=660:duration=0.5",
                "-c:a", "pcm_s16le", str(voice),
            ], check=True, capture_output=True, text=True)
            render_editorial_timeline(source, output, [{
                "start_seconds": 0.7, "end_seconds": 1.2, "type": "voiceover",
                "title": "Delayed narration", "asset_path": str(voice),
            }])
            subprocess.run([
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-i", str(output), "-vn", "-ac", "1", "-ar", "48000",
                "-f", "s16le", str(decoded),
            ], check=True, capture_output=True, text=True)
            samples = array.array("h")
            with decoded.open("rb") as handle:
                samples.frombytes(handle.read())
            if __import__("sys").byteorder != "little":
                samples.byteswap()

            def rms(start, end):
                chunk = samples[int(start * 48000):int(end * 48000)]
                return (sum(value * value for value in chunk) / max(1, len(chunk))) ** 0.5

            self.assertLess(rms(0.15, 0.45), 80)
            self.assertGreater(rms(0.85, 1.05), 1500)


    def test_stops_if_source_audio_probe_fails_instead_of_dropping_audio(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            probe_error = subprocess.CalledProcessError(
                1, ["ffprobe"], output="", stderr="probe failed"
            )
            with patch("render_engine.subprocess.run", side_effect=probe_error) as mocked:
                with self.assertRaisesRegex(ValueError, "Could not verify the source audio stream"):
                    render_editorial_timeline(root / "source.mp4", root / "out.mp4", [{
                        "start_seconds": 0, "end_seconds": 1,
                        "type": "title_card", "title": "Audio preservation guard",
                    }])
                mocked.assert_called_once()


    def test_preserves_source_audio_while_mixing_voiceover(self):
        import array
        import math
        import sys
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source-with-audio.mp4"
            voice = root / "voice.wav"
            output = root / "mixed.mp4"
            decoded = root / "decoded.pcm"
            source_decoded = root / "source-decoded.pcm"
            subprocess.run([
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "color=c=black:s=320x180:d=2:r=24",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=2",
                "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-c:a", "aac", str(source),
            ], check=True, capture_output=True, text=True)
            subprocess.run([
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "sine=frequency=880:sample_rate=48000:duration=0.6",
                "-c:a", "pcm_s16le", str(voice),
            ], check=True, capture_output=True, text=True)
            render_editorial_timeline(source, output, [{
                "start_seconds": 0.6, "end_seconds": 1.2, "type": "voiceover",
                "title": "Added narration", "asset_path": str(voice),
            }])
            subprocess.run([
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-i", str(output), "-vn", "-ac", "1", "-ar", "48000",
                "-f", "s16le", str(decoded),
            ], check=True, capture_output=True, text=True)
            subprocess.run([
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-i", str(source), "-vn", "-ac", "1", "-ar", "48000",
                "-f", "s16le", str(source_decoded),
            ], check=True, capture_output=True, text=True)
            samples = array.array("h")
            with decoded.open("rb") as handle:
                samples.frombytes(handle.read())
            source_samples = array.array("h")
            with source_decoded.open("rb") as handle:
                source_samples.frombytes(handle.read())
            if sys.byteorder != "little":
                samples.byteswap()
                source_samples.byteswap()

            def tone_amplitude(data, start, end, frequency):
                chunk = data[int(start * 48000):int(end * 48000)]
                self.assertGreater(len(chunk), 1000)
                real = sum(value * math.cos(2 * math.pi * frequency * i / 48000)
                           for i, value in enumerate(chunk))
                imag = sum(value * math.sin(2 * math.pi * frequency * i / 48000)
                           for i, value in enumerate(chunk))
                return 2 * math.hypot(real, imag) / len(chunk)

            # The original 440 Hz soundtrack must remain audible before and during narration.
            source_level = tone_amplitude(source_samples, 0.15, 0.45, 440)
            output_level = tone_amplitude(samples, 0.15, 0.45, 440)
            self.assertGreater(source_level, 800)
            self.assertGreater(output_level, source_level * 0.85)
            self.assertGreater(tone_amplitude(samples, 0.75, 1.05, 440), 500)
            # The added 880 Hz voiceover must also be present in its scheduled interval.
            self.assertGreater(tone_amplitude(samples, 0.75, 1.05, 880), 500)


    def test_preserves_source_frame_count_and_frame_rate(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source-24fps.mp4"
            output = root / "rendered-24fps.mp4"
            subprocess.run([
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=24:duration=2",
                "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(source),
            ], check=True, capture_output=True, text=True)
            render_editorial_timeline(source, output, [{
                "start_seconds": 0.2, "end_seconds": 1.8,
                "type": "title_card", "title": "Frame cadence check",
            }])
            probe = subprocess.run([
                "ffprobe", "-v", "error", "-count_frames",
                "-select_streams", "v:0", "-show_entries",
                "stream=avg_frame_rate,nb_read_frames,width,height",
                "-of", "json", str(output),
            ], check=True, capture_output=True, text=True)
            video = json.loads(probe.stdout)["streams"][0]
            self.assertEqual(video["avg_frame_rate"], "24/1")
            self.assertEqual(int(video["nb_read_frames"]), 48)
            self.assertEqual((video["width"], video["height"]), (320, 180))


    def test_mixes_multiple_voiceovers_with_source_audio_without_extending_video(self):
        import array
        import math
        import sys
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source-with-audio.mp4"
            voice_a = root / "voice-a.wav"
            voice_b = root / "voice-b.wav"
            output = root / "mixed.mp4"
            decoded = root / "decoded.pcm"
            source_decoded = root / "source-decoded.pcm"
            subprocess.run([
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "color=c=black:s=320x180:d=2:r=24",
                "-f", "lavfi", "-i", "sine=frequency=330:sample_rate=48000:duration=2",
                "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-c:a", "aac", str(source),
            ], check=True, capture_output=True, text=True)
            for frequency, target in ((660, voice_a), (880, voice_b)):
                subprocess.run([
                    "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i",
                    f"sine=frequency={frequency}:sample_rate=48000:duration=0.5",
                    "-c:a", "pcm_s16le", str(target),
                ], check=True, capture_output=True, text=True)

            render_editorial_timeline(source, output, [
                {"start_seconds": 0.4, "end_seconds": 0.9, "type": "voiceover",
                 "title": "First narration", "asset_path": str(voice_a)},
                {"start_seconds": 1.1, "end_seconds": 1.6, "type": "voiceover",
                 "title": "Second narration", "asset_path": str(voice_b)},
            ])

            probe = subprocess.run([
                "ffprobe", "-v", "error", "-show_entries",
                "stream=codec_type:format=duration", "-of", "json", str(output),
            ], check=True, capture_output=True, text=True)
            metadata = json.loads(probe.stdout)
            self.assertEqual(sum(s["codec_type"] == "audio" for s in metadata["streams"]), 1)
            self.assertLessEqual(float(metadata["format"]["duration"]), 2.05)

            for media, destination in ((output, decoded), (source, source_decoded)):
                subprocess.run([
                    "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                    "-i", str(media), "-vn",
                    "-ac", "1",
                    "-ar", "48000", "-f", "s16le", str(destination),
                ], check=True, capture_output=True, text=True)

            def read_samples(path):
                data = array.array("h")
                with path.open("rb") as handle:
                    data.frombytes(handle.read())
                if sys.byteorder != "little":
                    data.byteswap()
                return data

            mixed_samples = read_samples(decoded)
            original_samples = read_samples(source_decoded)

            def tone_amplitude(data, start, end, frequency):
                chunk = data[int(start * 48000):int(end * 48000)]
                self.assertGreater(len(chunk), 1000)
                real = sum(value * math.cos(2 * math.pi * frequency * i / 48000)
                           for i, value in enumerate(chunk))
                imag = sum(value * math.sin(2 * math.pi * frequency * i / 48000)
                           for i, value in enumerate(chunk))
                return 2 * math.hypot(real, imag) / len(chunk)

            original_level = tone_amplitude(original_samples, 0.12, 0.32, 330)
            self.assertGreater(original_level, 800)
            # The source soundtrack remains audible both before and during each voiceover.
            for start, end in ((0.12, 0.32), (0.52, 0.78), (1.22, 1.48)):
                self.assertGreater(tone_amplitude(mixed_samples, start, end, 330),
                                   original_level * 0.80)
            # Each narration must be audible only in its own scheduled interval.
            self.assertGreater(tone_amplitude(mixed_samples, 0.52, 0.78, 660), 500)
            self.assertGreater(tone_amplitude(mixed_samples, 1.22, 1.48, 880), 500)
            self.assertLess(tone_amplitude(mixed_samples, 1.22, 1.48, 660), 250)
            self.assertLess(tone_amplitude(mixed_samples, 0.52, 0.78, 880), 250)


if __name__ == "__main__":
    unittest.main()

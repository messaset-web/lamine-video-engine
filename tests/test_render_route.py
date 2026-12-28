import io
import unittest
from pathlib import Path
from unittest.mock import patch

import app as engine


class EditorialRenderRouteTests(unittest.TestCase):
    def setUp(self):
        engine.app.config.update(TESTING=True)
        self.client = engine.app.test_client()

    def test_oversized_upload_returns_a_friendly_redirect(self):
        previous_limit = engine.app.config["MAX_CONTENT_LENGTH"]
        self.addCleanup(engine.app.config.__setitem__, "MAX_CONTENT_LENGTH", previous_limit)
        engine.app.config["MAX_CONTENT_LENGTH"] = 512
        response = self.client.post(
            "/render",
            data={"video": (io.BytesIO(b"x" * 2048), "large.mp4")},
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("حجم الرفع يتجاوز الحد المسموح به", response.get_data(as_text=True))

    @patch("app.render_editorial_timeline")
    @patch("app.run_probe")
    def test_render_route_rejects_source_video_over_safe_pixel_limit(self, probe, render):
        probe.return_value = {
            "duration": 12.0, "width": 12000, "height": 12000,
            "audio_streams": 0, "subtitle_streams": 0, "other_streams": 0,
        }
        response = self.client.post(
            "/render",
            data={
                "video": (io.BytesIO(b"source-video"), "source.mp4"),
                "start_1": "1", "end_1": "4", "type_1": "title_card",
                "title_1": "Large source dimensions",
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("أبعاد الفيديو تتجاوز حدود المعالجة الآمنة", response.get_data(as_text=True))
        render.assert_not_called()

    @patch("app.render_editorial_timeline")
    @patch("app.run_probe")
    def test_render_route_returns_mp4(self, probe, render):
        probe.side_effect = [{"duration": 12.0, "width": 640, "height": 360, "audio_streams": 0, "subtitle_streams": 0, "other_streams": 0}, {"duration": 12.0, "width": 640, "height": 360, "audio_streams": 0}]
        def create_output(source, output, segments):
            output.write_bytes(b"mock-mp4-output")
            return output
        render.side_effect = create_output
        response = self.client.post(
            "/render",
            data={
                "video": (io.BytesIO(b"source-video"), "source.mp4"),
                "start_1": "1", "end_1": "4", "type_1": "title_card",
                "title_1": "Original Arabic title",
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "video/mp4")
        self.assertEqual(response.data, b"mock-mp4-output")
        render.assert_called_once()

    @patch("app.run_probe")
    def test_render_route_rejects_video_over_five_minutes(self, probe):
        probe.return_value = {"duration": 301.0}
        response = self.client.post(
            "/render",
            data={
                "video": (io.BytesIO(b"source-video"), "source.mp4"),
                "start_1": "1", "end_1": "4", "type_1": "title_card",
                "title_1": "Original Arabic title",
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/"))

    @patch("app.render_editorial_timeline")
    @patch("app.run_probe")
    def test_render_route_passes_uploaded_image_asset(self, probe, render):
        probe.side_effect = [{"duration": 12.0, "width": 640, "height": 360, "audio_streams": 0, "subtitle_streams": 0, "other_streams": 0}, {"duration": 12.0, "width": 640, "height": 360, "audio_streams": 0}]
        def create_output(source, output, segments):
            self.assertTrue(Path(segments[0]["asset_path"]).is_file())
            self.assertEqual(segments[0]["type"], "image")
            output.write_bytes(b"mock-mp4-with-image")
            return output
        render.side_effect = create_output
        response = self.client.post(
            "/render",
            data={
                "video": (io.BytesIO(b"source-video"), "source.mp4"),
                "start_1": "1", "end_1": "4", "type_1": "image",
                "title_1": "Creator supplied image",
                "asset_1": (io.BytesIO(b"fake-png-bytes"), "overlay.png"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "video/mp4")
        render.assert_called_once()

    @patch("app.render_editorial_timeline")
    @patch("app.run_probe")
    def test_render_route_rejects_changed_output_dimensions(self, probe, render):
        probe.side_effect = [
            {"duration": 12.0, "width": 640, "height": 360, "audio_streams": 0,
             "subtitle_streams": 0, "other_streams": 0},
            {"duration": 12.0, "width": 1280, "height": 720, "audio_streams": 0},
        ]
        def create_output(source, output, segments):
            output.write_bytes(b"mock-mp4-output")
            return output
        render.side_effect = create_output
        response = self.client.post(
            "/render",
            data={
                "video": (io.BytesIO(b"source-video"), "source.mp4"),
                "start_1": "1", "end_1": "4", "type_1": "title_card",
                "title_1": "Original Arabic title",
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 302)

    @patch("app.render_editorial_timeline")
    @patch("app.run_probe")
    def test_render_route_rejects_missing_audio_in_output(self, probe, render):
        probe.side_effect = [
            {"duration": 12.0, "width": 640, "height": 360, "video_streams": 1,
             "audio_streams": 1, "subtitle_streams": 0, "other_streams": 0, "hdr": False},
            {"duration": 12.0, "width": 640, "height": 360, "video_streams": 1,
             "audio_streams": 0, "hdr": False},
        ]
        def create_output(source, output, segments):
            output.write_bytes(b"mock-mp4-with-lost-audio")
            return output
        render.side_effect = create_output
        response = self.client.post(
            "/render",
            data={
                "video": (io.BytesIO(b"source-video"), "source.mp4"),
                "start_1": "1", "end_1": "4", "type_1": "title_card",
                "title_1": "Original Arabic title",
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 302)
        render.assert_called_once()


    @patch("app.render_editorial_timeline")
    @patch("app.run_probe")
    def test_render_route_rejects_output_with_changed_duration(self, probe, render):
        probe.side_effect = [
            {"duration": 12.0, "width": 640, "height": 360, "video_streams": 1,
             "audio_streams": 0, "subtitle_streams": 0, "other_streams": 0, "hdr": False},
            {"duration": 15.0, "width": 640, "height": 360, "video_streams": 1,
             "audio_streams": 0, "hdr": False},
        ]
        def create_output(source, output, segments):
            output.write_bytes(b"mock-mp4-with-wrong-duration")
            return output
        render.side_effect = create_output
        response = self.client.post(
            "/render",
            data={
                "video": (io.BytesIO(b"source-video"), "source.mp4"),
                "start_1": "1", "end_1": "4", "type_1": "title_card",
                "title_1": "Duration integrity",
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 302)
        render.assert_called_once()


    @patch("app.render_editorial_timeline")
    @patch("app.run_probe")
    def test_render_route_refuses_multiple_source_audio_tracks(self, probe, render):
        probe.return_value = {
            "duration": 12.0, "width": 640, "height": 360,
            "audio_streams": 2, "subtitle_streams": 0, "other_streams": 0,
        }
        response = self.client.post(
            "/render",
            data={
                "video": (io.BytesIO(b"source-video"), "source.mp4"),
                "start_1": "1", "end_1": "4", "type_1": "title_card",
                "title_1": "Original Arabic title",
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 302)
        render.assert_not_called()

    @patch("app.render_editorial_timeline")
    @patch("app.run_probe")
    def test_render_route_rejects_multiple_video_streams_and_hdr(self, probe, render):
        probe.side_effect = [
            {"duration": 12.0, "width": 640, "height": 360, "video_streams": 2,
             "audio_streams": 0, "subtitle_streams": 0, "other_streams": 0, "hdr": False},
            {"duration": 12.0, "width": 640, "height": 360, "video_streams": 1,
             "audio_streams": 0, "subtitle_streams": 0, "other_streams": 0, "hdr": True},
        ]
        for _ in range(2):
            response = self.client.post(
                "/render",
                data={
                    "video": (io.BytesIO(b"source-video"), "source.mp4"),
                    "start_1": "1", "end_1": "4", "type_1": "title_card",
                    "title_1": "Original Arabic title",
                },
                content_type="multipart/form-data",
            )
            self.assertEqual(response.status_code, 302)
        render.assert_not_called()


    @patch("app.render_editorial_timeline")
    @patch("app.run_probe")
    def test_render_route_passes_uploaded_voiceover_asset(self, probe, render):
        probe.side_effect = [
            {"duration": 12.0, "width": 640, "height": 360, "video_streams": 1,
             "audio_streams": 0, "subtitle_streams": 0, "other_streams": 0, "hdr": False},
            {"duration": 12.0, "width": 640, "height": 360, "video_streams": 1,
             "audio_streams": 1, "hdr": False},
        ]
        def create_output(source, output, segments):
            self.assertTrue(Path(segments[0]["asset_path"]).is_file())
            self.assertEqual(segments[0]["type"], "voiceover")
            self.assertEqual(Path(segments[0]["asset_path"]).suffix, ".wav")
            output.write_bytes(b"mock-mp4-with-voiceover")
            return output
        render.side_effect = create_output
        response = self.client.post(
            "/render",
            data={
                "video": (io.BytesIO(b"source-video"), "source.mp4"),
                "start_1": "1", "end_1": "4", "type_1": "voiceover",
                "title_1": "Creator narration",
                "asset_1": (io.BytesIO(b"fake-wave-bytes"), "narration.wav"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "video/mp4")
        render.assert_called_once()

    @patch("app.render_editorial_timeline")
    @patch("app.run_probe")
    def test_render_route_rejects_voiceover_without_uploaded_asset(self, probe, render):
        probe.return_value = {
            "duration": 12.0, "width": 640, "height": 360, "video_streams": 1,
            "audio_streams": 0, "subtitle_streams": 0, "other_streams": 0, "hdr": False,
        }
        response = self.client.post(
            "/render",
            data={
                "video": (io.BytesIO(b"source-video"), "source.mp4"),
                "start_1": "1", "end_1": "4", "type_1": "voiceover",
                "title_1": "Missing narration file",
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 302)
        render.assert_not_called()


    @patch("app.render_editorial_timeline")
    @patch("app.run_probe")
    def test_render_route_rejects_oversized_image_asset(self, probe, render):
        probe.return_value = {
            "duration": 12.0, "width": 640, "height": 360, "video_streams": 1,
            "audio_streams": 0, "subtitle_streams": 0, "other_streams": 0, "hdr": False,
        }
        previous = engine.MAX_IMAGE_ASSET_BYTES
        engine.MAX_IMAGE_ASSET_BYTES = 8
        self.addCleanup(setattr, engine, "MAX_IMAGE_ASSET_BYTES", previous)
        response = self.client.post(
            "/render",
            data={
                "video": (io.BytesIO(b"source-video"), "source.mp4"),
                "start_1": "1", "end_1": "4", "type_1": "image",
                "title_1": "Oversized image upload",
                "asset_1": (io.BytesIO(b"x" * 16), "overlay.png"),
            },
            content_type="multipart/form-data", follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("حجم ملف الإضافة يتجاوز الحد المسموح".encode(), response.data)
        render.assert_not_called()

    @patch("app.render_editorial_timeline")
    @patch("app.run_probe")
    def test_render_route_rejects_oversized_voiceover_asset(self, probe, render):
        probe.return_value = {
            "duration": 12.0, "width": 640, "height": 360, "video_streams": 1,
            "audio_streams": 0, "subtitle_streams": 0, "other_streams": 0, "hdr": False,
        }
        previous = engine.MAX_VOICEOVER_ASSET_BYTES
        engine.MAX_VOICEOVER_ASSET_BYTES = 8
        self.addCleanup(setattr, engine, "MAX_VOICEOVER_ASSET_BYTES", previous)
        response = self.client.post(
            "/render",
            data={
                "video": (io.BytesIO(b"source-video"), "source.mp4"),
                "start_1": "1", "end_1": "4", "type_1": "voiceover",
                "title_1": "Oversized voiceover upload",
                "asset_1": (io.BytesIO(b"x" * 16), "narration.wav"),
            },
            content_type="multipart/form-data", follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("حجم ملف الإضافة يتجاوز الحد المسموح".encode(), response.data)
        render.assert_not_called()


    @patch("app.render_editorial_timeline")
    @patch("app.run_probe")
    def test_render_route_rejects_empty_uploaded_asset(self, probe, render):
        probe.return_value = {
            "duration": 12.0, "width": 640, "height": 360, "video_streams": 1,
            "audio_streams": 0, "subtitle_streams": 0, "other_streams": 0, "hdr": False,
        }
        response = self.client.post(
            "/render",
            data={
                "video": (io.BytesIO(b"source-video"), "source.mp4"),
                "start_1": "1", "end_1": "4", "type_1": "voiceover",
                "title_1": "Empty narration",
                "asset_1": (io.BytesIO(b""), "narration.wav"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 302)
        render.assert_not_called()


    @patch("app.render_editorial_timeline")
    @patch("app.run_probe")
    def test_render_route_rejects_unexpected_output_streams(self, probe, render):
        probe.side_effect = [
            {"duration": 12.0, "width": 640, "height": 360, "video_streams": 1,
             "audio_streams": 0, "subtitle_streams": 0, "other_streams": 0, "hdr": False},
            {"duration": 12.0, "width": 640, "height": 360, "video_streams": 1,
             "audio_streams": 0, "subtitle_streams": 1, "other_streams": 0, "hdr": False},
        ]
        def create_output(source, output, segments):
            output.write_bytes(b"mock-mp4-with-unexpected-subtitle")
            return output
        render.side_effect = create_output
        response = self.client.post(
            "/render",
            data={
                "video": (io.BytesIO(b"source-video"), "source.mp4"),
                "start_1": "1", "end_1": "4", "type_1": "title_card",
                "title_1": "Stream integrity",
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 302)
        render.assert_called_once()


    @patch("app.render_editorial_timeline")
    @patch("app.run_probe")
    def test_render_route_accepts_overlapping_title_and_voiceover_layers(self, probe, render):
        probe.side_effect = [
            {"duration": 12.0, "width": 640, "height": 360, "video_streams": 1,
             "audio_streams": 0, "subtitle_streams": 0, "other_streams": 0, "hdr": False},
            {"duration": 12.0, "width": 640, "height": 360, "video_streams": 1,
             "audio_streams": 1, "subtitle_streams": 0, "other_streams": 0, "hdr": False},
        ]

        def create_output(source, output, segments):
            output.write_bytes(b"mock-overlapping-editorial-output")
            return output

        render.side_effect = create_output
        response = self.client.post(
            "/render",
            data={
                "video": (io.BytesIO(b"source-video"), "source.mp4"),
                "start_1": "0", "end_1": "5", "type_1": "title_card",
                "title_1": "Opening title",
                "start_2": "1", "end_2": "4", "type_2": "voiceover",
                "title_2": "Original narration",
                "asset_2": (io.BytesIO(b"voiceover-bytes"), "voice.wav"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "video/mp4")
        rendered_segments = render.call_args.args[2]
        self.assertEqual(
            [(item["type"], item["start_seconds"], item["end_seconds"])
             for item in rendered_segments],
            [("title_card", 0.0, 5.0), ("voiceover", 1.0, 4.0)],
        )

class TimelinePreviewMarkupTests(unittest.TestCase):
    def test_editor_has_local_video_preview_and_timed_overlay(self):
        html = (Path(__file__).resolve().parents[1] / "templates" / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="source-preview"', html)
        self.assertIn('id="preview-overlay"', html)
        self.assertIn('sourceInput.addEventListener(\'change\'', html)
        self.assertIn("video.addEventListener('timeupdate',updateOverlay)", html)
        self.assertIn("video.currentTime=x.start", html)
        self.assertIn("URL.revokeObjectURL", html)


    def test_editor_has_mobile_touch_and_accessibility_styles(self):
        html = (Path(__file__).resolve().parents[1] / "templates" / "index.html").read_text(encoding="utf-8")
        self.assertIn("@media(max-width:520px)", html)
        self.assertIn("min-height:48px;touch-action:manipulation", html)
        self.assertIn(":focus-visible", html)
        self.assertIn("prefers-reduced-motion:reduce", html)
        self.assertIn(".preview-stage video{max-height:48vh}", html)


    def test_editor_syncs_voiceover_audio_to_video_timeline(self):
        html = (Path(__file__).resolve().parents[1] / "templates" / "index.html").read_text(encoding="utf-8")
        self.assertIn("function syncVoicePreview(seg)", html)
        self.assertIn("video.currentTime-seg.start", html)
        self.assertIn("voicePreview.play()", html)
        self.assertIn("voicePreview.readyState<1||!Number.isFinite(voicePreview.duration)", html)
        self.assertIn("voicePreview.addEventListener('loadedmetadata',()=>syncVoicePreview(activeSegment()))", html)
        self.assertIn("video.addEventListener('pause',()=>voicePreview.pause())", html)
        self.assertIn("URL.revokeObjectURL(voiceUrl)", html)



if __name__ == "__main__":
    unittest.main()

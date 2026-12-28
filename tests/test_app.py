import unittest

import app as engine


class VideoEngineTests(unittest.TestCase):
    def setUp(self):
        engine.app.config.update(TESTING=True)
        self.client = engine.app.test_client()

    def test_health_endpoint(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "ok")

    def test_home_page_loads(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("محرك هندسة الفيديو".encode(), response.data)

    def test_analyze_endpoint_returns_429_when_media_slot_is_busy(self):
        import io
        engine._RENDER_LOCK.acquire()
        try:
            response = self.client.post(
                "/analyze",
                data={"video": (io.BytesIO(b"video-data"), "sample.mp4")},
                content_type="multipart/form-data",
            )
        finally:
            engine._RENDER_LOCK.release()
        self.assertEqual(response.status_code, 429)
        self.assertIn("error", response.get_json())
        self.assertIn("قيد التنفيذ", response.get_json()["error"])

    def test_analyze_endpoint_returns_preflight_metadata(self):
        import io
        from unittest.mock import patch
        info = {"duration": 2.0, "width": 640, "height": 360, "video_codec": "h264"}
        with patch("app.run_probe", return_value=info):
            response = self.client.post(
                "/analyze",
                data={"video": (io.BytesIO(b"valid-test-file"), "sample.mp4")},
                content_type="multipart/form-data",
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["analysis"], info)

    def test_analyze_endpoint_rejects_unsupported_file(self):
        import io
        response = self.client.post(
            "/analyze",
            data={"video": (io.BytesIO(b"not-video"), "sample.exe")},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 415)

    def test_video_dimension_validation_rejects_unknown_dimensions(self):
        with self.assertRaisesRegex(ValueError, "أبعاد الفيديو"):
            engine.validate_video_dimensions({"width": 0, "height": 1080})

    def test_video_dimension_validation_accepts_4k_uhd(self):
        engine.validate_video_dimensions({"width": 3840, "height": 2160})

    def test_video_dimension_validation_rejects_over_five_minutes(self):
        with self.assertRaisesRegex(ValueError, "5 دقائق"):
            engine.validate_video_dimensions({"width": 1920, "height": 1080, "duration": 301})

    def test_video_dimension_validation_accepts_five_minutes(self):
        engine.validate_video_dimensions({"width": 1920, "height": 1080, "duration": 300})

    def test_video_dimension_validation_rejects_above_4k_pixel_budget(self):
        with self.assertRaisesRegex(ValueError, "تتجاوز حدود المعالجة"):
            engine.validate_video_dimensions({"width": 5120, "height": 2880})

    def test_video_dimension_validation_rejects_excessive_pixel_count(self):
        with self.assertRaisesRegex(ValueError, "تتجاوز حدود المعالجة"):
            engine.validate_video_dimensions({"width": 12000, "height": 12000})

    def test_video_dimension_validation_accepts_standard_4k(self):
        engine.validate_video_dimensions({"width": 3840, "height": 2160})

    def test_source_metadata_rejects_unsafe_dimensions(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        with TemporaryDirectory() as directory:
            source = Path(directory) / "source.mp4"
            source.write_bytes(b"mock-video")
            with patch("app.run_probe", return_value={
                "width": 12000, "height": 12000, "duration": 1.0,
            }):
                with self.assertRaisesRegex(ValueError, "تتجاوز حدود المعالجة"):
                    engine._source_metadata(source)

    def test_auto_profile_for_4k(self):
        profile = engine.choose_auto_profile({"width": 3840, "height": 2160})
        self.assertEqual(profile["crf"], "20")
        self.assertEqual(profile["preset"], "veryfast")

    def test_auto_profile_for_hd(self):
        profile = engine.choose_auto_profile({"width": 1920, "height": 1080})
        self.assertEqual(profile["crf"], "21")

    def test_auto_profile_for_small_video(self):
        profile = engine.choose_auto_profile({"width": 640, "height": 480})
        self.assertEqual(profile["crf"], "23")

    def test_auto_profile_preserves_compatible_aac_audio(self):
        from pathlib import Path
        source = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")
        self.assertIn('["-c:a", "copy"] if original.get("audio_codec") == "aac"', source)
        self.assertNotIn('"-b:a", "256k"', source)

    def test_unknown_profile_falls_back_to_auto(self):
        self.assertIn("auto", engine.PROFILES)

    def test_rejects_unsupported_extension(self):
        response = self.client.post(
            "/process",
            data={"video": ( __import__("io").BytesIO(b"not a video"), "payload.exe")},
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("صيغة الملف غير مدعومة".encode(), response.data)


    def test_analyze_endpoint_returns_json_for_oversized_upload(self):
        import io
        previous = engine.app.config["MAX_CONTENT_LENGTH"]
        engine.app.config["MAX_CONTENT_LENGTH"] = 4
        self.addCleanup(engine.app.config.update, MAX_CONTENT_LENGTH=previous)
        response = self.client.post(
            "/analyze",
            data={"video": (io.BytesIO(b"this-is-too-large"), "sample.mp4")},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 413)
        self.assertIn("error", response.get_json())

    def test_analyze_endpoint_returns_clear_error_for_corrupt_video(self):
        import io
        from unittest.mock import patch
        with patch("app.run_probe", side_effect=ValueError("invalid media")):
            response = self.client.post(
                "/analyze",
                data={"video": (io.BytesIO(b"not-a-real-video"), "sample.mp4")},
                content_type="multipart/form-data",
            )
        self.assertEqual(response.status_code, 422)
        self.assertIn("تحقق من سلامة الملف", response.get_json()["error"])

    def test_analyze_endpoint_handles_probe_timeout(self):
        import io
        import subprocess
        from unittest.mock import patch
        with patch("app.run_probe", side_effect=subprocess.TimeoutExpired("ffprobe", 45)):
            response = self.client.post(
                "/analyze",
                data={"video": (io.BytesIO(b"video-data"), "sample.mp4")},
                content_type="multipart/form-data",
            )
        self.assertEqual(response.status_code, 422)
        self.assertIn("الوقت المحدد", response.get_json()["error"])

    def test_analyze_endpoint_rejects_unsafe_dimensions(self):
        import io
        from unittest.mock import patch
        info = {"duration": 2.0, "width": 12000, "height": 12000}
        with patch("app.run_probe", return_value=info):
            response = self.client.post(
                "/analyze",
                data={"video": (io.BytesIO(b"valid-test-file"), "sample.mp4")},
                content_type="multipart/form-data",
            )
        self.assertEqual(response.status_code, 422)
        self.assertIn("error", response.get_json())

    def test_analyze_endpoint_rejects_empty_upload(self):
        import io
        response = self.client.post(
            "/analyze",
            data={"video": (io.BytesIO(b""), "empty.mp4")},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 400)


class CleanCopyWorkflowMarkupTests(unittest.TestCase):
    def test_content_security_policy_allows_the_local_upload_handler(self):
        response = engine.app.test_client().get("/")
        policy = response.headers.get("Content-Security-Policy", "")
        self.assertIn("script-src 'self' 'unsafe-inline'", policy)

    def test_main_page_offers_one_automatic_video_upload(self):
        from pathlib import Path
        html = (Path(__file__).resolve().parents[1] / "templates" / "index.html").read_text(encoding="utf-8")
        self.assertIn('action="/process"', html)
        self.assertIn('name="video"', html)
        self.assertIn('name="profile" value="auto"', html)
        self.assertIn("form.submit()", html)
        self.assertIn("دون شعارات أو عناوين أو مؤثرات مضافة", html)
        self.assertIn("get_flashed_messages()", html)
        self.assertNotIn('action="/timeline"', html)
        self.assertNotIn('action="/inspect"', html)


if __name__ == "__main__":
    unittest.main()

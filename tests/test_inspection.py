import io
import json
import unittest
from unittest.mock import patch

import app as engine


class SourceInspectionRouteTests(unittest.TestCase):
    def setUp(self):
        engine.app.config.update(TESTING=True)
        self.client = engine.app.test_client()

    @patch("app.run_probe")
    def test_inspection_returns_hashed_provenance_report(self, probe):
        probe.return_value = {
            "duration": 12.5, "size_mb": 0.01, "format": "mov,mp4",
            "video_codec": "h264", "audio_codec": "aac", "audio_streams": 1,
            "video_streams": 1, "subtitle_streams": 0, "other_streams": 0,
            "width": 1280, "height": 720, "fps": "30/1",
            "pixel_format": "yuv420p", "hdr": False,
        }
        response = self.client.post(
            "/inspect",
            data={
                "video": (io.BytesIO(b"sample-video-bytes"), "sample.mp4"),
                "rights_status": "owned",
                "contribution": "I wrote an original explanation and critical analysis.",
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("application/json", response.mimetype)
        report = json.loads(response.get_data(as_text=True))
        self.assertEqual(report["rights_declaration"]["status"], "owned")
        self.assertEqual(report["source"]["file_name"], "sample.mp4")
        self.assertEqual(len(report["source"]["sha256"]), 64)
        self.assertIn("original explanation", report["creator_contribution"])

    def test_inspection_rejects_missing_contribution(self):
        response = self.client.post(
            "/inspect",
            data={
                "video": (io.BytesIO(b"sample-video-bytes"), "sample.mp4"),
                "rights_status": "owned",
                "contribution": "too short",
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 302)
        with self.client.session_transaction() as session:
            messages = [message for _category, message in session.get("_flashes", [])]
        self.assertTrue(any("contribution" in message.lower() for message in messages))


if __name__ == "__main__":
    unittest.main()

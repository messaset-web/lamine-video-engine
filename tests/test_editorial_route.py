import io
import json
import unittest
from unittest.mock import patch

import app as engine


class EditorialPlanRouteTests(unittest.TestCase):
    def setUp(self):
        engine.app.config.update(TESTING=True)
        self.client = engine.app.test_client()

    @patch("app.run_probe")
    def test_plan_download_contains_source_hash_and_editorial_brief(self, probe):
        probe.return_value = {
            "duration": 18.0, "size_mb": 0.02, "format": "mov,mp4",
            "video_codec": "h264", "audio_codec": "aac", "audio_streams": 1,
            "video_streams": 1, "subtitle_streams": 0, "other_streams": 0,
            "width": 1280, "height": 720, "fps": "30/1",
            "pixel_format": "yuv420p", "hdr": False,
        }
        response = self.client.post(
            "/plan",
            data={
                "video": (io.BytesIO(b"sample-video-bytes"), "source.mp4"),
                "title": "A critical reading",
                "objective": "Explain the context and provide an original critical interpretation.",
                "audience": "General viewers",
                "narration": "This original narration explains and critically interprets the material for viewers.",
                "source_notes": "Creator records the source and permission details.",
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/json")
        plan = json.loads(response.get_data(as_text=True))
        self.assertEqual(plan["editorial_brief"]["title"], "A critical reading")
        self.assertEqual(len(plan["production_structure"]), 4)
        self.assertEqual(len(plan["source"]["sha256"]), 64)

    def test_plan_rejects_short_editorial_objective(self):
        response = self.client.post(
            "/plan",
            data={
                "video": (io.BytesIO(b"sample-video-bytes"), "source.mp4"),
                "title": "A title",
                "objective": "too short",
                "audience": "Viewers",
                "narration": "This is a sufficiently long original narration for this production plan.",
                "source_notes": "Source and permission information are recorded here.",
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 302)
        with self.client.session_transaction() as session:
            messages = [message for _category, message in session.get("_flashes", [])]
        self.assertTrue(any("objective" in message.lower() for message in messages))


if __name__ == "__main__":
    unittest.main()

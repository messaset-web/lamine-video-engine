import io
import json
import unittest
from unittest.mock import patch

import app as engine


class TimelineRouteTests(unittest.TestCase):
    def setUp(self):
        engine.app.config.update(TESTING=True)
        self.client = engine.app.test_client()

    @patch("app.run_probe")
    def test_timeline_route_exports_validated_edl(self, probe):
        probe.return_value = {
            "duration": 30.0, "size_mb": 0.01, "format": "mov,mp4",
            "video_codec": "h264", "audio_codec": "aac", "audio_streams": 1,
            "video_streams": 1, "subtitle_streams": 0, "other_streams": 0,
            "width": 1280, "height": 720, "fps": "30/1",
            "pixel_format": "yuv420p", "hdr": False,
        }
        response = self.client.post(
            "/timeline",
            data={
                "video": (io.BytesIO(b"timeline-source"), "source.mp4"),
                "start_1": "0", "end_1": "5", "type_1": "title_card",
                "title_1": "Opening title", "notes_1": "Creator-made opening title",
                "start_2": "8", "end_2": "14", "type_2": "voiceover",
                "title_2": "Original narration", "notes_2": "Explain the subject",
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 200)
        plan = json.loads(response.get_data(as_text=True))
        self.assertEqual(len(plan["segments"]), 2)
        self.assertEqual(plan["segments"][0]["type"], "title_card")
        self.assertEqual(plan["render_status"], "planning_only_not_rendered")

    @patch("app.run_probe")
    def test_timeline_route_rejects_out_of_range_segment(self, probe):
        probe.return_value = {"duration": 10.0, "width": 640, "height": 360}
        response = self.client.post(
            "/timeline",
            data={
                "video": (io.BytesIO(b"timeline-source"), "source.mp4"),
                "start_1": "8", "end_1": "15", "type_1": "image",
                "title_1": "Beyond source duration",
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("fit within".encode(), response.data)


if __name__ == "__main__":
    unittest.main()

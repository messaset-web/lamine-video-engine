import io
import unittest
from unittest.mock import patch

import app as engine


class EditorialRenderRouteTests(unittest.TestCase):
    def setUp(self):
        engine.app.config.update(TESTING=True)
        self.client = engine.app.test_client()

    @patch("app.render_editorial_timeline")
    @patch("app.run_probe")
    def test_render_route_returns_mp4(self, probe, render):
        probe.return_value = {"duration": 12.0}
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
        with self.client.session_transaction() as session:
            messages = [message for _category, message in session.get("_flashes", [])]
        self.assertTrue(any("five minutes" in message for message in messages))


if __name__ == "__main__":
    unittest.main()

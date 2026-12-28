import unittest

from editorial_plan import build_editorial_plan, build_timeline


class EditorialPlanTests(unittest.TestCase):
    def setUp(self):
        self.source = {"duration": 60.0, "width": 1920, "height": 1080, "sha256": "a" * 64}
        self.fields = {
            "title": "A critical reading",
            "objective": "Explain the context and provide an original critical interpretation of the source.",
            "audience": "General viewers",
            "narration": "This is an original narration script that explains, compares, and critically interprets the material.",
            "source_notes": "Source ownership and permission records are kept by the creator.",
        }


    def test_timeline_rejects_non_finite_source_duration(self):
        for duration in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(duration=duration):
                with self.assertRaisesRegex(ValueError, "duration"):
                    build_timeline(
                        dict(self.source, duration=duration),
                        [{"start": 1, "end": 5, "type": "title_card", "title": "Opening"}],
                    )

    def test_timeline_rejects_non_finite_segment_times(self):
        for start, end in ((float("nan"), 5), (1, float("nan")), (float("inf"), 5), (1, float("inf"))):
            with self.subTest(start=start, end=end):
                with self.assertRaisesRegex(ValueError, "finite"):
                    build_timeline(
                        self.source,
                        [{"start": start, "end": end, "type": "title_card", "title": "Opening"}],
                    )

    def test_timeline_allows_simultaneous_editorial_layers(self):
        plan = build_timeline(self.source, [
            {"start": 4, "end": 12, "type": "title_card", "title": "Opening title"},
            {"start": 6, "end": 14, "type": "voiceover", "title": "Narration"},
            {"start": 6, "end": 10, "type": "image", "title": "Supporting image"},
        ])
        self.assertEqual(
            [item["type"] for item in plan["segments"]],
            ["title_card", "image", "voiceover"],
        )
        self.assertEqual(
            [(item["start_seconds"], item["end_seconds"]) for item in plan["segments"]],
            [(4.0, 12.0), (6.0, 10.0), (6.0, 14.0)],
        )

    def test_builds_four_part_production_structure(self):
        plan = build_editorial_plan(self.source, **self.fields)
        self.assertEqual(len(plan["production_structure"]), 4)
        self.assertEqual(plan["source"]["sha256"], "a" * 64)
        self.assertFalse(plan["integrity"]["source_media_replaced"])
        self.assertFalse(plan["integrity"]["rights_verified_by_engine"])

    def test_rejects_short_objective(self):
        fields = dict(self.fields, objective="too short")
        with self.assertRaisesRegex(ValueError, "objective"):
            build_editorial_plan(self.source, **fields)

    def test_rejects_missing_source_data(self):
        with self.assertRaises(ValueError):
            build_editorial_plan(None, **self.fields)


if __name__ == "__main__":
    unittest.main()

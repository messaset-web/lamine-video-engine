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

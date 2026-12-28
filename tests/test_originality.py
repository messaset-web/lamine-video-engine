import unittest

from originality import build_provenance_manifest


class ProvenanceManifestTests(unittest.TestCase):
    def test_builds_manifest_with_declared_contribution(self):
        source = {"duration": 42.0, "width": 1920, "height": 1080}
        result = build_provenance_manifest(
            source,
            rights_status="owned",
            contribution="Original commentary explaining the historical context and sources.",
            added_assets=[{"type": "narration", "author": "creator"}],
        )
        self.assertEqual(result["source"], source)
        self.assertFalse(result["rights_declaration"]["verified_by_engine"])
        self.assertEqual(len(result["added_assets"]), 1)
        self.assertIn("does not establish ownership", result["integrity_note"])

    def test_rejects_unknown_rights_status(self):
        with self.assertRaises(ValueError):
            build_provenance_manifest({}, rights_status="guaranteed-safe",
                                      contribution="A sufficiently detailed editorial contribution.")

    def test_rejects_added_assets_when_not_a_list(self):
        with self.assertRaisesRegex(ValueError, "list of asset description objects"):
            build_provenance_manifest(
                {}, rights_status="owned",
                contribution="Original narration and contextual analysis.",
                added_assets="not-a-list",
            )

    def test_rejects_non_object_added_asset(self):
        with self.assertRaisesRegex(ValueError, "list of asset description objects"):
            build_provenance_manifest(
                {}, rights_status="owned",
                contribution="Original narration and contextual analysis.",
                added_assets=[{"type": "image"}, "unexpected-entry"],
            )

    def test_copies_added_asset_descriptions(self):
        asset = {"type": "image", "description": "Creator-made illustration"}
        result = build_provenance_manifest(
            {}, rights_status="owned",
            contribution="Original narration and contextual analysis.",
            added_assets=[asset],
        )
        self.assertEqual(result["added_assets"], [asset])
        self.assertIsNot(result["added_assets"][0], asset)

    def test_rejects_empty_contribution(self):
        with self.assertRaises(ValueError):
            build_provenance_manifest({}, rights_status="licensed", contribution="   ")


if __name__ == "__main__":
    unittest.main()

"""Tests for end-to-end histmap-align pipeline."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from histmap_align.pipeline import run_alignment_pipeline

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


class TestPipeline(unittest.TestCase):
    def test_end_to_end_pipeline_preserves_all_annotations(self) -> None:
        res = run_alignment_pipeline(
            map_image_path=FIXTURES / "synthetic_map.png",
            gcps_annotation_path=FIXTURES / "synthetic_map_gcps.json",
            annotations_csv_path=FIXTURES / "synthetic_annotations.csv",
            gazetteer_csv_path=FIXTURES / "synthetic_gazetteer.csv",
            chgis_geojson_path=FIXTURES / "synthetic_chgis.geojson",
            variants_json_path=FIXTURES / "synthetic_variants.json",
            query_year=1650,
        )
        self.assertEqual(res.image_shape, (800, 600))
        self.assertTrue(res.used_homeomorphic)
        self.assertEqual(res.stats["total_annotations"], 12)
        self.assertEqual(res.stats["matched_count"] + res.stats["unmatched_count"], 12)
        self.assertGreaterEqual(res.stats["unmatched_count"], 4)
        self.assertEqual(len(res.geojson["features"]), 12)

        # Verify unmatched annotations are retained verbatim
        unmatched_texts = [
            f["properties"]["historic_text"]
            for f in res.geojson["features"]
            if f["properties"]["match_status"] == "未匹配"
        ]
        self.assertIn("合成失考废驿", unmatched_texts)
        self.assertIn("合成未知孤岛", unmatched_texts)

    def test_optional_geojson_output_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_path = Path(td) / "aligned.geojson"
            run_alignment_pipeline(
                map_image_path=FIXTURES / "synthetic_map.png",
                gcps_annotation_path=FIXTURES / "synthetic_map_gcps.json",
                annotations_csv_path=FIXTURES / "synthetic_annotations.csv",
                gazetteer_csv_path=FIXTURES / "synthetic_gazetteer.csv",
                chgis_geojson_path=FIXTURES / "synthetic_chgis.geojson",
                variants_json_path=FIXTURES / "synthetic_variants.json",
                query_year=1650,
                output_geojson_path=out_path,
            )
            loaded = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(loaded["type"], "FeatureCollection")
            self.assertEqual(len(loaded["features"]), 12)


if __name__ == "__main__":
    unittest.main()

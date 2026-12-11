"""Tests for historical map annotation loading and OCR ingestion hook."""

from __future__ import annotations

import unittest
from pathlib import Path

from histmap_align.annotation import ingest_ocr_results, load_synthetic_annotations

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


class TestAnnotations(unittest.TestCase):
    def test_load_synthetic_annotations_csv(self) -> None:
        records = load_synthetic_annotations(FIXTURES / "synthetic_annotations.csv")
        self.assertGreaterEqual(len(records), 10)
        self.assertEqual(records[0].text, "合成北门镇")
        self.assertEqual(records[0].source, "synthetic")

    def test_ingest_ocr_triples_computes_center(self) -> None:
        triples = [
            ("合成测试注记", (100.0, 200.0, 140.0, 240.0), 0.88),
        ]
        recs = ingest_ocr_results(triples, source="external_ocr_mock")
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0].pixel_x, 120.0)
        self.assertEqual(recs[0].pixel_y, 220.0)
        self.assertEqual(recs[0].confidence, 0.88)
        self.assertEqual(recs[0].source, "external_ocr_mock")


if __name__ == "__main__":
    unittest.main()

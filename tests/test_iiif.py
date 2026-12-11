"""Tests for Allmaps IIIF Georeference Annotation parser and transforms."""

from __future__ import annotations

import copy
import json
import unittest
import warnings
from pathlib import Path

from histmap_align.iiif import (
    HAS_SCIPY,
    IIIFGeorefError,
    load_georeference_annotation,
    parse_georeference_annotation,
)

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"
GCPS_JSON = FIXTURES / "synthetic_map_gcps.json"


class TestIIIFGeoref(unittest.TestCase):
    def _load_raw(self) -> dict:
        return json.loads(GCPS_JSON.read_text(encoding="utf-8"))

    def test_polynomial_order_1_and_2(self) -> None:
        res1 = load_georeference_annotation(GCPS_JSON)
        self.assertEqual(res1.transformation_type, "polynomial")
        self.assertEqual(res1.order, 1)
        self.assertLess(res1.rms_pixels, 5.0)
        self.assertEqual(len(res1.warnings), 0)

        raw2 = self._load_raw()
        raw2["body"]["transformation"] = {"type": "polynomial", "options": {"order": 2}}
        res2 = parse_georeference_annotation(raw2)
        self.assertEqual(res2.order, 2)
        self.assertLessEqual(res2.rms_pixels, res1.rms_pixels + 1e-6)

    def test_helmert_transform(self) -> None:
        raw = self._load_raw()
        raw["body"]["transformation"] = {"type": "helmert"}
        res = parse_georeference_annotation(raw)
        self.assertEqual(res.transformation_type, "helmert")
        lon, lat = res.forward_fn(400.0, 300.0)
        self.assertAlmostEqual(lon, 10.4, delta=0.05)
        self.assertAlmostEqual(lat, 20.26, delta=0.05)

    @unittest.skipUnless(HAS_SCIPY, "scipy not installed")
    def test_thin_plate_spline_transform(self) -> None:
        raw = self._load_raw()
        raw["body"]["transformation"] = {"type": "thinPlateSpline"}
        res = parse_georeference_annotation(raw)
        self.assertEqual(res.transformation_type, "thinPlateSpline")
        # TPS interpolates GCPs nearly exactly
        self.assertLess(res.rms_pixels, 1e-5)

    def test_residual_threshold_warning_triggered(self) -> None:
        raw = copy.deepcopy(self._load_raw())
        # Perturb center GCP significantly so polynomial order 1 RMS > 5 px
        raw["body"]["gcps"][4]["target"] = [10.48, 20.32]
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            res = parse_georeference_annotation(raw, residual_threshold_px=5.0)
        self.assertGreater(res.rms_pixels, 5.0)
        self.assertTrue(len(res.warnings) >= 1)
        self.assertTrue(any("exceeds threshold" in str(w.message) for w in caught))

    def test_invalid_motivation_raises(self) -> None:
        raw = self._load_raw()
        raw["motivation"] = "commenting"
        with self.assertRaises(IIIFGeorefError):
            parse_georeference_annotation(raw)


if __name__ == "__main__":
    unittest.main()

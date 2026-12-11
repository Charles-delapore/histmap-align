"""Tests for Maplat-style homeomorphic bidirectional coordinate mapping."""

from __future__ import annotations

import math
import unittest
from pathlib import Path

from histmap_align.homeomorphic import (
    HAS_SCIPY,
    FlippedTriangleError,
    HomeomorphicMapper,
    HomeomorphicMappingError,
    OutOfHullError,
)
from histmap_align.iiif import GCP, load_georeference_annotation

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"
GCPS_JSON = FIXTURES / "synthetic_map_gcps.json"


@unittest.skipUnless(HAS_SCIPY, "scipy not installed")
class TestHomeomorphicMapper(unittest.TestCase):
    def setUp(self) -> None:
        self.georef = load_georeference_annotation(GCPS_JSON)
        self.mapper = HomeomorphicMapper(self.georef.gcps, extrapolate_policy="mark")

    def test_roundtrip_error_within_measured_tolerance(self) -> None:
        test_pixels = [
            (200.0, 180.0),
            (400.0, 300.0),
            (550.0, 220.0),
            (260.0, 420.0),
            (600.0, 460.0),
        ]
        max_err_px = 0.0
        for px_x, px_y in test_pixels:
            fwd = self.mapper.pixel_to_geo(px_x, px_y)
            self.assertFalse(fwd.extrapolated)
            inv = self.mapper.geo_to_pixel(fwd.x, fwd.y)
            self.assertFalse(inv.extrapolated)
            err = math.hypot(inv.x - px_x, inv.y - px_y)
            max_err_px = max(max_err_px, err)
        # Piecewise linear barycentric map is analytically invertible up to float precision
        self.assertLess(max_err_px, 1e-6)

    def test_flipped_triangle_detected_and_lists_gcps(self) -> None:
        # Swap two corner geo coordinates to create an orientation fold
        gcps = [
            GCP(0.0, 0.0, 10.0, 20.5, "NW"),
            GCP(100.0, 0.0, 10.5, 20.5, "NE"),
            GCP(0.0, 100.0, 10.0, 20.0, "SW"),
            GCP(100.0, 100.0, 10.5, 20.0, "SE"),
            # Center point pushed past eastern edge -> flips adjacent triangle
            GCP(50.0, 50.0, 10.9, 20.25, "FOLDED_CENTER"),
        ]
        with self.assertRaises(FlippedTriangleError) as ctx:
            HomeomorphicMapper(gcps)
        self.assertTrue(len(ctx.exception.involved_gcps) == 3)
        self.assertIn("FOLDED_CENTER", ctx.exception.involved_gcps)

    def test_too_few_gcps_raises(self) -> None:
        with self.assertRaises(HomeomorphicMappingError):
            HomeomorphicMapper(self.georef.gcps[:3])

    def test_out_of_hull_mark_and_reject_policies(self) -> None:
        outside = self.mapper.pixel_to_geo(10.0, 10.0)
        self.assertTrue(outside.extrapolated)

        strict_mapper = HomeomorphicMapper(self.georef.gcps, extrapolate_policy="reject")
        with self.assertRaises(OutOfHullError):
            strict_mapper.pixel_to_geo(10.0, 10.0)

    def test_local_scale_distortion_bounded(self) -> None:
        metrics = self.mapper.local_scale_distortions()
        self.assertGreater(len(metrics), 0)
        max_aniso = max(m["anisotropy_ratio"] for m in metrics)
        # Synthetic map has bounded local proportion distortion
        self.assertLess(max_aniso, 2.0)


if __name__ == "__main__":
    unittest.main()

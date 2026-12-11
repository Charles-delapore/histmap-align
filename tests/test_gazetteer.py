"""Tests for gazetteer matching, variant normalization, fuzzy periods, and CHGIS lookup."""

from __future__ import annotations

import unittest
from pathlib import Path

from histmap_align.gazetteer import (
    CHGISLayer,
    Gazetteer,
    TimeInterval,
    VariantNormalizer,
    parse_fuzzy_period,
)

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


class TestGazetteerAndCHGIS(unittest.TestCase):
    def setUp(self) -> None:
        self.normalizer = VariantNormalizer.from_json(FIXTURES / "synthetic_variants.json")
        self.gaz = Gazetteer.from_csv(FIXTURES / "synthetic_gazetteer.csv", normalizer=self.normalizer)
        self.chgis = CHGISLayer.from_geojson(FIXTURES / "synthetic_chgis.geojson")

    def test_exact_and_variant_normalized_matches(self) -> None:
        m_exact = self.gaz.match("合成北门镇")
        self.assertEqual(m_exact.status, "精确匹配")
        self.assertEqual(m_exact.modern_name, "合成现代北城区")

        # Variant characters: 臺 -> 台, 峯 -> 峰, 驛 -> 驿
        m_var = self.gaz.match("合成中街臺")
        self.assertEqual(m_var.status, "归一化匹配")
        self.assertEqual(m_var.modern_name, "合成现代中心广场")

    def test_unmatched_places_preserved_not_dropped_or_guessed(self) -> None:
        # Case 1: Explicitly in gazetteer with empty modern_name & confidence 0
        m_zero = self.gaz.match("合成失考废驿")
        self.assertEqual(m_zero.status, "未匹配")
        self.assertEqual(m_zero.historic_name, "合成失考废驿")
        self.assertIsNone(m_zero.modern_name)

        # Case 2: Completely absent from gazetteer
        m_absent = self.gaz.match("合成未知孤岛")
        self.assertEqual(m_absent.status, "未匹配")
        self.assertEqual(m_absent.historic_name, "合成未知孤岛")
        self.assertIsNone(m_absent.modern_name)

    def test_fuzzy_period_intervals(self) -> None:
        p1 = parse_fuzzy_period("17世纪初")
        self.assertEqual((p1.start_year, p1.end_year), (1600, 1630))
        p2 = parse_fuzzy_period("1620-1680")
        self.assertTrue(p1.overlaps(p2))
        self.assertTrue(p2.contains_year(1650))
        self.assertFalse(p1.contains_interval(p2))

    def test_chgis_temporal_replacement_and_overlap(self) -> None:
        # North point (10.2, 20.4) before & after 1640/1641 replacement
        u1620 = self.chgis.query_admin_unit(10.2, 20.4, 1620)
        self.assertEqual([u["name"] for u in u1620], ["合成北县（旧制）"])

        u1650 = self.chgis.query_admin_unit(10.2, 20.4, 1650)
        self.assertEqual([u["name"] for u in u1650], ["合成新置北县"])

        # East overlap zone (10.65, 20.36) in 1650 belongs to two overlapping polygons
        u_east = self.chgis.query_admin_unit(10.65, 20.36, 1650)
        names = {u["name"] for u in u_east}
        self.assertIn("合成新置北县", names)
        self.assertIn("合成东置监区", names)


if __name__ == "__main__":
    unittest.main()

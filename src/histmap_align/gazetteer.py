"""Gazetteer alignment, variant normalization, fuzzy chronological intervals, and CHGIS/WHG hooks.

All bundled fixtures and variant tables are synthetic examples, not authoritative
historical gazetteers. WHG integration is a pass-through placeholder (ID/URL only;
online resolution is out of scope offline).
"""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    from shapely.geometry import Point as ShapelyPoint, shape as shapely_shape  # type: ignore
    HAS_SHAPELY = True
except ImportError:  # pragma: no cover
    ShapelyPoint = None
    shapely_shape = None
    HAS_SHAPELY = False


@dataclass(frozen=True)
class TimeInterval:
    """Inclusive chronological interval `[start_year, end_year]`."""

    start_year: int
    end_year: int
    label: Optional[str] = None

    def __post_init__(self) -> None:
        if self.start_year > self.end_year:
            raise ValueError(f"start_year ({self.start_year}) > end_year ({self.end_year})")

    def overlaps(self, other: "TimeInterval") -> bool:
        return self.start_year <= other.end_year and other.start_year <= self.end_year

    def contains_year(self, year: int) -> bool:
        return self.start_year <= year <= self.end_year

    def contains_interval(self, other: "TimeInterval") -> bool:
        return self.start_year <= other.start_year and other.end_year <= self.end_year


def parse_fuzzy_period(
    expr: str,
    *,
    period_table: Optional[Dict[str, Tuple[int, int]]] = None,
) -> TimeInterval:
    """Parse a generic century/range or synthetic period label into a TimeInterval."""
    s = expr.strip()
    if period_table and s in period_table:
        start, end = period_table[s]
        return TimeInterval(start, end, label=s)

    m_range = re.match(r"^(\d{3,4})\s*[-~—至]\s*(\d{3,4})$", s)
    if m_range:
        return TimeInterval(int(m_range.group(1)), int(m_range.group(2)), label=s)

    m_century = re.match(r"^(\d{1,2})\s*世纪(初|中叶|中|末|后期)?$", s)
    if m_century:
        c = int(m_century.group(1))
        base = (c - 1) * 100
        qual = m_century.group(2) or ""
        if qual == "初":
            return TimeInterval(base, base + 30, label=s)
        if qual in ("中", "中叶"):
            return TimeInterval(base + 31, base + 70, label=s)
        if qual in ("末", "后期"):
            return TimeInterval(base + 71, base + 99, label=s)
        return TimeInterval(base, base + 99, label=s)

    m_year = re.match(r"^(\d{3,4})$", s)
    if m_year:
        y = int(m_year.group(1))
        return TimeInterval(y, y, label=s)

    raise ValueError(f"Unrecognized fuzzy period expression: {expr!r}")


@dataclass
class WHGLink:
    """Placeholder pass-through for World Historical Gazetteer (WHG) IDs/URLs (offline)."""

    whg_id: Optional[str] = None
    whg_url: Optional[str] = None


@dataclass
class GazetteerEntry:
    historic_name: str
    modern_name: str
    dynasty: str
    start_year: int
    end_year: int
    lon: float
    lat: float
    confidence: float
    source: str
    whg: WHGLink = field(default_factory=WHGLink)

    @property
    def interval(self) -> TimeInterval:
        return TimeInterval(self.start_year, self.end_year, label=self.dynasty)


@dataclass
class MatchResult:
    """Result of aligning an annotation place name against the gazetteer."""

    query_text: str
    status: str  # "精确匹配" | "归一化匹配" | "未匹配"
    historic_name: str
    modern_name: Optional[str]
    confidence: float
    source: str
    entry: Optional[GazetteerEntry] = None
    whg: WHGLink = field(default_factory=WHGLink)


class VariantNormalizer:
    """Character variant normalizer using a synthetic mapping table (非权威合成示例)."""

    def __init__(self, mapping: Dict[str, str], *, source_note: str = "合成示例，非权威") -> None:
        self.mapping = dict(mapping)
        self.source_note = source_note

    @classmethod
    def from_json(cls, path: Path | str) -> "VariantNormalizer":
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(
            mapping=raw.get("variants") or {},
            source_note=str(raw.get("source") or "合成示例，非权威"),
        )

    def normalize(self, text: str) -> str:
        return "".join(self.mapping.get(ch, ch) for ch in text.strip())


class Gazetteer:
    """Historical-to-modern gazetteer matcher preserving unmatched place names verbatim."""

    def __init__(
        self,
        entries: Sequence[GazetteerEntry],
        *,
        normalizer: Optional[VariantNormalizer] = None,
    ) -> None:
        self.entries = list(entries)
        self.normalizer = normalizer or VariantNormalizer({})
        self._exact_index: Dict[str, List[GazetteerEntry]] = {}
        self._norm_index: Dict[str, List[GazetteerEntry]] = {}
        for entry in self.entries:
            self._exact_index.setdefault(entry.historic_name, []).append(entry)
            norm_key = self.normalizer.normalize(entry.historic_name)
            self._norm_index.setdefault(norm_key, []).append(entry)

    @classmethod
    def from_csv(
        cls,
        csv_path: Path | str,
        *,
        normalizer: Optional[VariantNormalizer] = None,
    ) -> "Gazetteer":
        entries: List[GazetteerEntry] = []
        with Path(csv_path).open("r", encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                whg = WHGLink(
                    whg_id=(row.get("whg_id") or "").strip() or None,
                    whg_url=(row.get("whg_url") or "").strip() or None,
                )
                entries.append(
                    GazetteerEntry(
                        historic_name=(row.get("historic_name") or "").strip(),
                        modern_name=(row.get("modern_name") or "").strip(),
                        dynasty=(row.get("dynasty") or "").strip(),
                        start_year=int(row["start_year"]),
                        end_year=int(row["end_year"]),
                        lon=float(row["lon"]),
                        lat=float(row["lat"]),
                        confidence=float(row["confidence"]),
                        source=(row.get("source") or "synthetic").strip(),
                        whg=whg,
                    )
                )
        return cls(entries, normalizer=normalizer)

    def _pick_best(
        self,
        candidates: List[GazetteerEntry],
        period: Optional[TimeInterval],
    ) -> Optional[GazetteerEntry]:
        filtered = candidates
        if period is not None:
            overlap = [c for c in candidates if c.interval.overlaps(period)]
            if overlap:
                filtered = overlap
        return sorted(filtered, key=lambda c: c.confidence, reverse=True)[0] if filtered else None

    def match(self, text: str, *, period: Optional[TimeInterval] = None) -> MatchResult:
        """Match place name; unmatched entries are NEVER dropped or guessed."""
        cleaned = text.strip()
        if cleaned in self._exact_index:
            best = self._pick_best(self._exact_index[cleaned], period)
            if best and best.modern_name and best.confidence > 0:
                return MatchResult(
                    query_text=cleaned,
                    status="精确匹配",
                    historic_name=best.historic_name,
                    modern_name=best.modern_name,
                    confidence=best.confidence,
                    source=best.source,
                    entry=best,
                    whg=best.whg,
                )
            # Entry exists explicitly as "no modern counterpart" (modern_name empty / confidence 0)
            return MatchResult(
                query_text=cleaned,
                status="未匹配",
                historic_name=cleaned,
                modern_name=None,
                confidence=0.0,
                source=best.source if best else "unmatched",
                entry=best,
                whg=best.whg if best else WHGLink(),
            )

        norm_key = self.normalizer.normalize(cleaned)
        if norm_key in self._norm_index:
            best = self._pick_best(self._norm_index[norm_key], period)
            if best and best.modern_name and best.confidence > 0:
                return MatchResult(
                    query_text=cleaned,
                    status="归一化匹配",
                    historic_name=best.historic_name,
                    modern_name=best.modern_name,
                    confidence=best.confidence,
                    source=best.source,
                    entry=best,
                    whg=best.whg,
                )

        return MatchResult(
            query_text=cleaned,
            status="未匹配",
            historic_name=cleaned,
            modern_name=None,
            confidence=0.0,
            source="unmatched",
            entry=None,
            whg=WHGLink(),
        )


def _point_in_ring_stdlib(lon: float, lat: float, ring: List[List[float]]) -> bool:
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if ((yi > lat) != (yj > lat)) and (lon < (xj - xi) * (lat - yi) / (yj - yi + 1e-15) + xi):
            inside = not inside
        j = i
    return inside


class CHGISLayer:
    """Offline synthetic CHGIS-style historical county polygon layer."""

    def __init__(self, geojson_data: Dict[str, Any]) -> None:
        self.features: List[Dict[str, Any]] = list(geojson_data.get("features") or [])

    @classmethod
    def from_geojson(cls, path: Path | str) -> "CHGISLayer":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(data)

    def _contains(self, geom: Dict[str, Any], lon: float, lat: float) -> bool:
        if HAS_SHAPELY:
            poly = shapely_shape(geom)
            pt = ShapelyPoint(lon, lat)
            return bool(poly.covers(pt))
        if geom.get("type") == "Polygon":
            rings = geom.get("coordinates") or []
            return bool(rings and _point_in_ring_stdlib(lon, lat, rings[0]))
        return False

    def query_admin_unit(self, lon: float, lat: float, year: int) -> List[Dict[str, Any]]:
        """Return matching administrative polygons covering (lon, lat) in `year`."""
        matches: List[Dict[str, Any]] = []
        for feat in self.features:
            props = feat.get("properties") or {}
            sy = int(props["start_year"])
            ey = int(props["end_year"])
            if sy <= year <= ey and self._contains(feat.get("geometry") or {}, lon, lat):
                matches.append(
                    {
                        "name": props.get("name"),
                        "start_year": sy,
                        "end_year": ey,
                        "source": props.get("source", "synthetic"),
                    }
                )
        return matches

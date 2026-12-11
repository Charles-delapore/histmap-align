"""Historical map annotation record structures, synthetic parser, and OCR hook.

Note: This package does NOT include an OCR model. OCR inference is out of scope
for offline execution and is documented in the verification log.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Optional, Tuple


@dataclass
class AnnotationRecord:
    """Single text annotation extracted from a historical map."""

    text: str
    pixel_x: float
    pixel_y: float
    confidence: float
    source: str = "synthetic"
    bbox: Optional[Tuple[float, float, float, float]] = None
    lon: Optional[float] = None
    lat: Optional[float] = None
    extrapolated: bool = False


def load_synthetic_annotations(csv_path: Path | str, *, source: str = "synthetic") -> List[AnnotationRecord]:
    """Read synthetic annotation table CSV (`text,pixel_x,pixel_y,confidence`)."""
    records: List[AnnotationRecord] = []
    with Path(csv_path).open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            text = (row.get("text") or "").strip()
            if not text:
                continue
            records.append(
                AnnotationRecord(
                    text=text,
                    pixel_x=float(row["pixel_x"]),
                    pixel_y=float(row["pixel_y"]),
                    confidence=float(row.get("confidence") or 0.0),
                    source=source,
                )
            )
    return records


def ingest_ocr_results(
    triples: Iterable[Tuple[str, Tuple[float, float, float, float], float]],
    *,
    source: str = "ocr_external",
) -> List[AnnotationRecord]:
    """Ingest external OCR output triples `(text, bbox, confidence)` -> AnnotationRecords.

    Args:
        triples: Iterable of `(text, (x_min, y_min, x_max, y_max), confidence)`.
        source: Provenance label for the external OCR engine.
    """
    records: List[AnnotationRecord] = []
    for text, bbox, confidence in triples:
        cleaned = str(text).strip()
        if not cleaned:
            continue
        if len(bbox) != 4:
            raise ValueError(f"OCR bbox must have 4 numbers (x_min, y_min, x_max, y_max), got {bbox!r}")
        x_min, y_min, x_max, y_max = [float(v) for v in bbox]
        cx = 0.5 * (x_min + x_max)
        cy = 0.5 * (y_min + y_max)
        records.append(
            AnnotationRecord(
                text=cleaned,
                pixel_x=cx,
                pixel_y=cy,
                confidence=float(confidence),
                source=source,
                bbox=(x_min, y_min, x_max, y_max),
            )
        )
    return records

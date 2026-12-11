"""End-to-end 3D alignment pipeline: IIIF georef -> homeomorphic map -> annotations -> gazetteer/CHGIS -> GeoJSON."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from .annotation import AnnotationRecord, load_synthetic_annotations
from .gazetteer import CHGISLayer, Gazetteer, TimeInterval, VariantNormalizer
from .homeomorphic import HomeomorphicMapper, HomeomorphicMappingError
from .iiif import GeoreferenceResult, load_georeference_annotation

try:
    from PIL import Image  # type: ignore
    HAS_PIL = True
except ImportError:  # pragma: no cover
    Image = None
    HAS_PIL = False

try:
    import rasterio  # type: ignore  # noqa: F401
    HAS_RASTERIO = True
except ImportError:
    HAS_RASTERIO = False


@dataclass
class PipelineOutput:
    """End-to-end alignment output bundle with provenance and stats."""

    geojson: Dict[str, Any]
    georef: GeoreferenceResult
    used_homeomorphic: bool
    degradation_notes: List[str]
    image_shape: Optional[Tuple[int, int]]
    stats: Dict[str, Any]


def load_map_image_shape(image_path: Path | str) -> Tuple[int, int]:
    """Read map image dimensions (width, height) using PIL fallback when rasterio is absent."""
    p = Path(image_path)
    if HAS_PIL:
        with Image.open(p) as img:
            return img.size  # (width, height)
    # Minimal PNG header fallback (width, height at bytes 16..24)
    header = p.read_bytes()[:24]
    if header[:8] == b"\x89PNG\r\n\x1a\n":
        w = int.from_bytes(header[16:20], "big")
        h = int.from_bytes(header[20:24], "big")
        return (w, h)
    raise RuntimeError(f"Cannot read image dimensions for {p} without PIL/rasterio")


def run_alignment_pipeline(
    *,
    map_image_path: Path | str,
    gcps_annotation_path: Path | str,
    annotations_csv_path: Path | str,
    gazetteer_csv_path: Path | str,
    chgis_geojson_path: Path | str,
    variants_json_path: Optional[Path | str] = None,
    query_year: int = 1650,
    residual_threshold_px: float = 5.0,
    output_geojson_path: Optional[Path | str] = None,
) -> PipelineOutput:
    """Execute the full alignment pipeline and optionally write output GeoJSON."""
    degradation_notes: List[str] = []
    if not HAS_RASTERIO:
        degradation_notes.append("未核验：缺 rasterio，古图读取降级为 PNG + PIL/NumPy；GeoTIFF 输出路径未核验")

    img_shape = load_map_image_shape(map_image_path)
    georef = load_georeference_annotation(gcps_annotation_path, residual_threshold_px=residual_threshold_px)

    mapper: Optional[HomeomorphicMapper] = None
    used_homeomorphic = False
    try:
        mapper = HomeomorphicMapper(georef.gcps, extrapolate_policy="mark")
        used_homeomorphic = True
    except HomeomorphicMappingError as exc:
        degradation_notes.append(f"同胚映射退化为 Allmaps 全局变换：{exc}")

    annotations: List[AnnotationRecord] = load_synthetic_annotations(annotations_csv_path)
    normalizer = VariantNormalizer.from_json(variants_json_path) if variants_json_path else VariantNormalizer({})
    gazetteer = Gazetteer.from_csv(gazetteer_csv_path, normalizer=normalizer)
    chgis = CHGISLayer.from_geojson(chgis_geojson_path)
    period = TimeInterval(query_year, query_year)

    features: List[Dict[str, Any]] = []
    matched_count = 0
    unmatched_count = 0

    for idx, ann in enumerate(annotations):
        if mapper is not None:
            mapped = mapper.pixel_to_geo(ann.pixel_x, ann.pixel_y)
            lon, lat, extrap = mapped.x, mapped.y, mapped.extrapolated
        else:
            lon, lat = georef.forward_fn(ann.pixel_x, ann.pixel_y)
            extrap = False

        ann.lon = lon
        ann.lat = lat
        ann.extrapolated = extrap

        match = gazetteer.match(ann.text, period=period)
        if match.status == "未匹配":
            unmatched_count += 1
        else:
            matched_count += 1

        admin_units = chgis.query_admin_unit(lon, lat, query_year)
        features.append(
            {
                "type": "Feature",
                "geometry": {
                    "type": "Point",
                    "coordinates": [round(lon, 6), round(lat, 6)],
                },
                "properties": {
                    "annotation_id": f"ANN_{idx + 1:03d}",
                    "historic_text": ann.text,
                    "pixel_x": ann.pixel_x,
                    "pixel_y": ann.pixel_y,
                    "annotation_confidence": ann.confidence,
                    "extrapolated": extrap,
                    "match_status": match.status,
                    "modern_name": match.modern_name,
                    "gazetteer_confidence": match.confidence,
                    "admin_units": admin_units,
                    "query_year": query_year,
                    "whg_id": match.whg.whg_id,
                    "whg_url": match.whg.whg_url,
                    "source": match.source,
                    "annotation_source": ann.source,
                },
            }
        )

    geojson = {
        "type": "FeatureCollection",
        "metadata": {
            "notice": "合成数据管线输出，不代表真实历史地理事实",
            "transformation_type": georef.transformation_type,
            "rms_pixels": georef.rms_pixels,
            "used_homeomorphic": used_homeomorphic,
            "image_shape": list(img_shape),
            "query_year": query_year,
            "degradation_notes": degradation_notes,
        },
        "features": features,
    }

    if output_geojson_path is not None:
        out_p = Path(output_geojson_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(geojson, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    stats = {
        "total_annotations": len(annotations),
        "matched_count": matched_count,
        "unmatched_count": unmatched_count,
        "rms_pixels": georef.rms_pixels,
        "used_homeomorphic": used_homeomorphic,
        "warnings": list(georef.warnings),
    }

    return PipelineOutput(
        geojson=geojson,
        georef=georef,
        used_homeomorphic=used_homeomorphic,
        degradation_notes=degradation_notes,
        image_shape=img_shape,
        stats=stats,
    )

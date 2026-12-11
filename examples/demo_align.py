"""End-to-end synthetic demonstration for histmap-align.

Uses only synthetic fixtures in `fixtures/` (not real historical data).
Does NOT write any external file unless `--output <path>` is explicitly given.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from histmap_align.pipeline import run_alignment_pipeline


def main() -> int:
    parser = argparse.ArgumentParser(description="Run histmap-align synthetic end-to-end demo.")
    parser.add_argument("--year", type=int, default=1650, help="Query year for CHGIS admin unit lookup")
    parser.add_argument("--output", type=str, default=None, help="Optional GeoJSON output path")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    fixtures = repo_root / "fixtures"

    result = run_alignment_pipeline(
        map_image_path=fixtures / "synthetic_map.png",
        gcps_annotation_path=fixtures / "synthetic_map_gcps.json",
        annotations_csv_path=fixtures / "synthetic_annotations.csv",
        gazetteer_csv_path=fixtures / "synthetic_gazetteer.csv",
        chgis_geojson_path=fixtures / "synthetic_chgis.geojson",
        variants_json_path=fixtures / "synthetic_variants.json",
        query_year=args.year,
        output_geojson_path=args.output,
    )

    stats = result.stats
    print("=== histmap-align Synthetic Demo Alignment Stats ===")
    print(f"Image size (W x H)  : {result.image_shape}")
    print(f"Transform type      : {result.georef.transformation_type}")
    print(f"Used homeomorphic   : {stats['used_homeomorphic']}")
    print(f"RMS residual (px)   : {stats['rms_pixels']:.4f}")
    print(f"Total annotations   : {stats['total_annotations']}")
    print(f"Matched count       : {stats['matched_count']}")
    print(f"Unmatched count     : {stats['unmatched_count']}")
    if result.degradation_notes:
        print("Degradation notes   :")
        for note in result.degradation_notes:
            print(f"  - {note}")
    if args.output:
        print(f"Wrote GeoJSON to    : {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

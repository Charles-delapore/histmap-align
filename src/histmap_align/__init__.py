"""histmap-align: MIT-licensed historical map, annotation, and gazetteer alignment pipeline."""

from .annotation import AnnotationRecord, ingest_ocr_results, load_synthetic_annotations
from .gazetteer import (
    CHGISLayer,
    Gazetteer,
    GazetteerEntry,
    MatchResult,
    TimeInterval,
    VariantNormalizer,
    WHGLink,
    parse_fuzzy_period,
)
from .homeomorphic import (
    FlippedTriangleError,
    HomeomorphicMapper,
    HomeomorphicMappingError,
    MappingPointResult,
    OutOfHullError,
)
from .iiif import (
    GCP,
    GeoreferenceResult,
    IIIFGeorefError,
    load_georeference_annotation,
    parse_georeference_annotation,
)
from .pipeline import PipelineOutput, run_alignment_pipeline

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "AnnotationRecord",
    "CHGISLayer",
    "FlippedTriangleError",
    "GCP",
    "Gazetteer",
    "GazetteerEntry",
    "GeoreferenceResult",
    "HomeomorphicMapper",
    "HomeomorphicMappingError",
    "IIIFGeorefError",
    "MappingPointResult",
    "MatchResult",
    "OutOfHullError",
    "PipelineOutput",
    "TimeInterval",
    "VariantNormalizer",
    "WHGLink",
    "ingest_ocr_results",
    "load_georeference_annotation",
    "load_synthetic_annotations",
    "parse_fuzzy_period",
    "parse_georeference_annotation",
    "run_alignment_pipeline",
]

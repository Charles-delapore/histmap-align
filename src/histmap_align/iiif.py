"""Allmaps IIIF Georeference Annotation parser and global transformation models.

Functional implementation based on `spec-allmaps-iiif.md` (offline summary, not
official Allmaps source code). Exact JSON-LD `@context`, nesting, and optional
field names are marked as unverified (未核验：以 Allmaps 官方文档为准).
"""

from __future__ import annotations

import json
import warnings
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np

try:
    from scipy.linalg import solve as scipy_solve  # type: ignore
    HAS_SCIPY = True
except ImportError:  # pragma: no cover
    scipy_solve = None
    HAS_SCIPY = False


class IIIFGeorefError(ValueError):
    """Raised when a Georeference Annotation or transformation is invalid."""


@dataclass
class GCP:
    """Single Ground Control Point pairing pixel resource coords with WGS84 target coords."""

    pixel_x: float
    pixel_y: float
    lon: float
    lat: float
    gcp_id: str = ""


@dataclass
class GeoreferenceResult:
    """Result of fitting an Allmaps IIIF transformation model."""

    transformation_type: str
    order: Optional[int]
    gcps: List[GCP]
    forward_fn: Callable[[float, float], Tuple[float, float]]
    params: Dict[str, Any]
    residuals_px: List[float]
    rms_pixels: float
    pixel_bounds: Tuple[float, float, float, float]
    geo_bounds: Tuple[float, float, float, float]
    warnings: List[str] = field(default_factory=list)
    unverified_fields: List[str] = field(default_factory=list)
    target_service: Optional[str] = None


def _are_collinear(pts: np.ndarray, tol: float = 1e-6) -> bool:
    if len(pts) < 3:
        return True
    centered = pts - pts.mean(axis=0)
    _, s, _ = np.linalg.svd(centered, full_matrices=False)
    return bool(len(s) < 2 or s[1] <= tol * max(1.0, s[0]))


def _fit_helmert(px: np.ndarray, geo: np.ndarray) -> Tuple[Callable[[float, float], Tuple[float, float]], Dict[str, Any]]:
    """4-parameter similarity transform (Helmert) with image y-down to north-up convention.

    lon = a * x + b * y + tx
    lat = b * x - a * y + ty
    """
    n = len(px)
    if n < 2:
        raise IIIFGeorefError("Helmert transformation requires at least 2 GCPs")
    A = np.zeros((2 * n, 4), dtype=float)
    y_vec = np.zeros(2 * n, dtype=float)
    for i in range(n):
        x, y = px[i]
        A[2 * i] = [x, y, 1.0, 0.0]
        A[2 * i + 1] = [-y, x, 0.0, 1.0]
        y_vec[2 * i] = geo[i, 0]
        y_vec[2 * i + 1] = geo[i, 1]
    sol, *_ = np.linalg.lstsq(A, y_vec, rcond=None)
    a, b, tx, ty = [float(v) for v in sol]

    def forward(x: float, y: float) -> Tuple[float, float]:
        return (a * x + b * y + tx, b * x - a * y + ty)

    return forward, {"a": a, "b": b, "tx": tx, "ty": ty, "convention": "image-y-down-to-wgs84-y-up"}


def _poly_features(x: float, y: float, order: int) -> List[float]:
    if order == 1:
        return [1.0, x, y]
    if order == 2:
        return [1.0, x, y, x * x, x * y, y * y]
    raise IIIFGeorefError(f"Unsupported polynomial order {order}; expected 1 or 2")


def _fit_polynomial(
    px: np.ndarray,
    geo: np.ndarray,
    order: int = 1,
) -> Tuple[Callable[[float, float], Tuple[float, float]], Dict[str, Any]]:
    min_gcps = 3 if order == 1 else 6
    if len(px) < min_gcps:
        raise IIIFGeorefError(f"Polynomial order {order} requires at least {min_gcps} GCPs")
    if _are_collinear(px):
        raise IIIFGeorefError("GCP pixel coordinates are collinear")

    design = np.array([_poly_features(float(x), float(y), order) for x, y in px], dtype=float)
    cx, *_ = np.linalg.lstsq(design, geo[:, 0], rcond=None)
    cy, *_ = np.linalg.lstsq(design, geo[:, 1], rcond=None)

    def forward(x: float, y: float) -> Tuple[float, float]:
        feats = np.array(_poly_features(x, y, order), dtype=float)
        return (float(feats @ cx), float(feats @ cy))

    return forward, {"order": order, "coeff_lon": cx.tolist(), "coeff_lat": cy.tolist()}


def _tps_kernel(r: np.ndarray) -> np.ndarray:
    with np.errstate(divide="ignore", invalid="ignore"):
        val = np.where(r > 0, (r ** 2) * np.log(r), 0.0)
    return val


def _fit_tps(
    px: np.ndarray,
    geo: np.ndarray,
) -> Tuple[Callable[[float, float], Tuple[float, float]], Dict[str, Any]]:
    if not HAS_SCIPY:
        raise IIIFGeorefError("未实现：缺 scipy，无法计算 thinPlateSpline 变换")
    n = len(px)
    if n < 3 or _are_collinear(px):
        raise IIIFGeorefError("thinPlateSpline requires at least 3 non-collinear GCPs")

    diff = px[:, None, :] - px[None, :, :]
    dist = np.sqrt(np.sum(diff ** 2, axis=-1))
    K = _tps_kernel(dist)
    P = np.column_stack([np.ones(n), px])

    L = np.zeros((n + 3, n + 3), dtype=float)
    L[:n, :n] = K
    L[:n, n:] = P
    L[n:, :n] = P.T

    rhs_lon = np.concatenate([geo[:, 0], np.zeros(3)])
    rhs_lat = np.concatenate([geo[:, 1], np.zeros(3)])

    w_lon = scipy_solve(L, rhs_lon)
    w_lat = scipy_solve(L, rhs_lat)

    pts_ref = px.copy()

    def forward(x: float, y: float) -> Tuple[float, float]:
        r = np.sqrt((pts_ref[:, 0] - x) ** 2 + (pts_ref[:, 1] - y) ** 2)
        u = _tps_kernel(r)
        lon = float(u @ w_lon[:n] + w_lon[n] + w_lon[n + 1] * x + w_lon[n + 2] * y)
        lat = float(u @ w_lat[:n] + w_lat[n] + w_lat[n + 1] * x + w_lat[n + 2] * y)
        return (lon, lat)

    return forward, {
        "weights_lon": w_lon.tolist(),
        "weights_lat": w_lat.tolist(),
        "control_points": n,
    }


def _estimate_pixel_residuals(
    px: np.ndarray,
    geo: np.ndarray,
    forward_fn: Callable[[float, float], Tuple[float, float]],
) -> Tuple[List[float], float]:
    """Convert geo residuals to equivalent pixel units via inverse affine geo->pixel fit."""
    # Fit inverse affine from geo -> pixel to convert degree errors into pixel-equivalent errors
    design = np.column_stack([np.ones(len(geo)), geo])
    inv_x, *_ = np.linalg.lstsq(design, px[:, 0], rcond=None)
    inv_y, *_ = np.linalg.lstsq(design, px[:, 1], rcond=None)

    # Linear part Jacobian (d_px / d_geo)
    J = np.array([[inv_x[1], inv_x[2]], [inv_y[1], inv_y[2]]], dtype=float)
    residuals: List[float] = []
    for i in range(len(px)):
        pred_lon, pred_lat = forward_fn(float(px[i, 0]), float(px[i, 1]))
        dgeo = np.array([pred_lon - geo[i, 0], pred_lat - geo[i, 1]], dtype=float)
        dpx = J @ dgeo
        residuals.append(float(np.hypot(dpx[0], dpx[1])))

    rms = float(np.sqrt(np.mean(np.square(residuals)))) if residuals else 0.0
    return residuals, rms


def parse_georeference_annotation(
    annotation: Dict[str, Any],
    *,
    residual_threshold_px: float = 5.0,
) -> GeoreferenceResult:
    """Parse an Allmaps-style Georeference Annotation dict and fit the declared transform.

    未核验：JSON-LD `@context`、motivation 与 body 字段精确嵌套以 Allmaps 官方文档为准。
    """
    unverified_notes: List[str] = [
        "未核验：Allmaps Georeference Annotation 的精确 JSON-LD @context 与字段嵌套以 allmaps.org 官方文档为准"
    ]

    if not isinstance(annotation, dict):
        raise IIIFGeorefError("Georeference Annotation must be a JSON object")

    if "@context" not in annotation:
        unverified_notes.append("未核验：输入缺少 @context 字段")

    motivation = annotation.get("motivation")
    if motivation is not None and motivation != "georeferencing":
        raise IIIFGeorefError(f"Expected motivation='georeferencing', got {motivation!r}")

    target_service = None
    target_obj = annotation.get("target")
    if isinstance(target_obj, dict):
        target_service = target_obj.get("id") or target_obj.get("source")
    elif isinstance(target_obj, str):
        target_service = target_obj

    body = annotation.get("body")
    if not isinstance(body, dict):
        raise IIIFGeorefError("Annotation missing 'body' object")

    raw_gcps = body.get("gcps")
    if raw_gcps is None and isinstance(body.get("features"), list):
        # Support FeatureCollection-shaped body variant
        raw_gcps = body["features"]
    if not isinstance(raw_gcps, list) or len(raw_gcps) < 2:
        raise IIIFGeorefError("Annotation body must contain at least 2 GCPs")

    gcps: List[GCP] = []
    for idx, item in enumerate(raw_gcps):
        if not isinstance(item, dict):
            raise IIIFGeorefError(f"GCP at index {idx} must be an object")
        # Support both {resource: [x,y], target: [lon,lat]} and GeoJSON Feature shape
        if "resource" in item and "target" in item:
            res = item["resource"]
            tgt = item["target"]
            gid = str(item.get("id") or f"GCP_{idx + 1}")
        elif item.get("type") == "Feature" and isinstance(item.get("properties"), dict):
            res = item["properties"].get("resourceCoords")
            tgt = (item.get("geometry") or {}).get("coordinates")
            gid = str(item.get("id") or f"GCP_{idx + 1}")
        else:
            raise IIIFGeorefError(f"Unrecognized GCP format at index {idx}")

        if not (isinstance(res, (list, tuple)) and len(res) >= 2 and isinstance(tgt, (list, tuple)) and len(tgt) >= 2):
            raise IIIFGeorefError(f"Invalid coordinate pair in GCP {gid}")
        lon, lat = float(tgt[0]), float(tgt[1])
        if not (-180.0 <= lon <= 180.0) or not (-90.0 <= lat <= 90.0):
            raise IIIFGeorefError(f"GCP {gid} target coordinate out of WGS84 bounds: ({lon}, {lat})")
        gcps.append(GCP(pixel_x=float(res[0]), pixel_y=float(res[1]), lon=lon, lat=lat, gcp_id=gid))

    trans = body.get("transformation") or {}
    if isinstance(trans, str):
        t_type = trans
        t_order = None
    elif isinstance(trans, dict):
        t_type = str(trans.get("type") or "polynomial")
        t_order = (trans.get("options") or {}).get("order") if isinstance(trans.get("options"), dict) else trans.get("order")
    else:
        raise IIIFGeorefError("Invalid 'transformation' declaration")

    px = np.array([[g.pixel_x, g.pixel_y] for g in gcps], dtype=float)
    geo = np.array([[g.lon, g.lat] for g in gcps], dtype=float)

    if t_type == "helmert":
        forward_fn, params = _fit_helmert(px, geo)
        order_used = None
    elif t_type == "polynomial":
        order_used = int(t_order) if t_order is not None else 1
        forward_fn, params = _fit_polynomial(px, geo, order=order_used)
    elif t_type == "thinPlateSpline":
        forward_fn, params = _fit_tps(px, geo)
        order_used = None
    else:
        raise IIIFGeorefError(f"Unsupported transformation type {t_type!r}")

    residuals_px, rms_pixels = _estimate_pixel_residuals(px, geo, forward_fn)
    warn_list: List[str] = []
    if rms_pixels > residual_threshold_px:
        msg = (
            f"GCP residual RMS ({rms_pixels:.3f} px) exceeds threshold "
            f"({residual_threshold_px:.3f} px) for transformation={t_type}"
        )
        warnings.warn(msg, UserWarning, stacklevel=2)
        warn_list.append(msg)

    pixel_bounds = (float(px[:, 0].min()), float(px[:, 1].min()), float(px[:, 0].max()), float(px[:, 1].max()))
    geo_bounds = (float(geo[:, 0].min()), float(geo[:, 1].min()), float(geo[:, 0].max()), float(geo[:, 1].max()))

    return GeoreferenceResult(
        transformation_type=t_type,
        order=order_used,
        gcps=gcps,
        forward_fn=forward_fn,
        params=params,
        residuals_px=residuals_px,
        rms_pixels=rms_pixels,
        pixel_bounds=pixel_bounds,
        geo_bounds=geo_bounds,
        warnings=warn_list,
        unverified_fields=unverified_notes,
        target_service=target_service,
    )


def load_georeference_annotation(
    path: Path | str,
    *,
    residual_threshold_px: float = 5.0,
) -> GeoreferenceResult:
    """Load a Georeference Annotation JSON file from disk and fit its transform."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return parse_georeference_annotation(data, residual_threshold_px=residual_threshold_px)

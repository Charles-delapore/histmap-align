"""Maplat-style homeomorphic nonlinear bidirectional coordinate mapping.

Functional implementation based on `spec-maplat.md` (offline summary, not
official Maplat source code): Delaunay triangulation on pixel GCPs +
barycentric interpolation in both forward (pixel -> geo) and inverse
(geo -> pixel) directions, with strict orientation/non-folding checks.

未核验：Maplat 官方具体算法、控制点文件格式与凸包外处理规则以官方文档为准。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from .iiif import GCP

try:
    from scipy.spatial import Delaunay  # type: ignore
    HAS_SCIPY = True
except ImportError:  # pragma: no cover
    Delaunay = None
    HAS_SCIPY = False


class HomeomorphicMappingError(ValueError):
    """Base error for invalid homeomorphic mapping inputs or topology."""


class FlippedTriangleError(HomeomorphicMappingError):
    """Raised when a triangle flips orientation or degenerates (fold/tear detected)."""

    def __init__(self, message: str, involved_gcps: List[str]) -> None:
        self.involved_gcps = involved_gcps
        super().__init__(f"{message}; involved GCPs: {involved_gcps}")


class OutOfHullError(HomeomorphicMappingError):
    """Raised when a point lies outside the GCP convex hull under reject policy."""


@dataclass
class MappingPointResult:
    """Mapped coordinates plus extrapolation metadata."""

    x: float
    y: float
    extrapolated: bool
    triangle_index: int


def _signed_area_2x(p0: np.ndarray, p1: np.ndarray, p2: np.ndarray) -> float:
    return float((p1[0] - p0[0]) * (p2[1] - p0[1]) - (p2[0] - p0[0]) * (p1[1] - p0[1]))


def _barycentric_weights(p: np.ndarray, a: np.ndarray, b: np.ndarray, c: np.ndarray) -> Tuple[float, float, float]:
    v0 = b - a
    v1 = c - a
    v2 = p - a
    denom = float(v0[0] * v1[1] - v1[0] * v0[1])
    if abs(denom) < 1e-15:
        raise HomeomorphicMappingError("Degenerate triangle encountered during barycentric interpolation")
    v = float((v2[0] * v1[1] - v1[0] * v2[1]) / denom)
    w = float((v0[0] * v2[1] - v2[0] * v0[1]) / denom)
    u = 1.0 - v - w
    return (u, v, w)


class HomeomorphicMapper:
    """Piecewise-linear homeomorphic mapper preserving local artistic proportions."""

    def __init__(
        self,
        gcps: Sequence[GCP],
        *,
        extrapolate_policy: str = "mark",
        area_tol: float = 1e-12,
    ) -> None:
        if extrapolate_policy not in ("mark", "reject"):
            raise HomeomorphicMappingError("extrapolate_policy must be 'mark' or 'reject'")
        if len(gcps) < 4:
            raise HomeomorphicMappingError(
                f"Homeomorphic mapping requires at least 4 GCP pairs (got {len(gcps)})"
            )
        if not HAS_SCIPY:
            raise HomeomorphicMappingError("未实现：缺 scipy，无法构建 Delaunay 三角剖分")

        self.gcps: List[GCP] = list(gcps)
        self.extrapolate_policy = extrapolate_policy
        self.px_pts = np.array([[g.pixel_x, g.pixel_y] for g in self.gcps], dtype=float)
        self.geo_pts = np.array([[g.lon, g.lat] for g in self.gcps], dtype=float)

        try:
            self._tri = Delaunay(self.px_pts)
        except Exception as exc:
            raise HomeomorphicMappingError(f"Delaunay triangulation failed (collinear GCPs?): {exc}") from exc

        self.simplices: np.ndarray = self._tri.simplices.copy()
        self._verify_homeomorphism(area_tol=area_tol)

    def _verify_homeomorphism(self, *, area_tol: float) -> None:
        """Verify consistent orientation (no flipped or degenerate triangles)."""
        signs: List[int] = []
        tri_records: List[Tuple[int, int, List[str]]] = []

        for t_idx, simplex in enumerate(self.simplices):
            i, j, k = int(simplex[0]), int(simplex[1]), int(simplex[2])
            ids = [self.gcps[i].gcp_id or str(i), self.gcps[j].gcp_id or str(j), self.gcps[k].gcp_id or str(k)]
            a_px = _signed_area_2x(self.px_pts[i], self.px_pts[j], self.px_pts[k])
            a_geo = _signed_area_2x(self.geo_pts[i], self.geo_pts[j], self.geo_pts[k])
            if abs(a_px) <= area_tol or abs(a_geo) <= area_tol:
                raise FlippedTriangleError(f"Degenerate zero-area triangle #{t_idx}", involved_gcps=ids)
            prod_sign = 1 if (a_px * a_geo) > 0 else -1
            signs.append(prod_sign)
            tri_records.append((t_idx, prod_sign, ids))

        # Majority orientation sign (for north-up image y-down -> geo y-up, typically -1)
        expected_sign = 1 if sum(signs) >= 0 else -1
        flipped = [rec for rec in tri_records if rec[1] != expected_sign]
        if flipped:
            t_idx, _, ids = flipped[0]
            raise FlippedTriangleError(
                f"Flipped/folded triangle #{t_idx} detected (violates homeomorphism)",
                involved_gcps=ids,
            )

    def _locate_and_interpolate(
        self,
        pt: np.ndarray,
        src_pts: np.ndarray,
        dst_pts: np.ndarray,
        *,
        tol: float = 1e-9,
    ) -> MappingPointResult:
        best_idx = -1
        best_min_w = -float("inf")
        best_weights: Optional[Tuple[float, float, float]] = None

        for t_idx, simplex in enumerate(self.simplices):
            i, j, k = int(simplex[0]), int(simplex[1]), int(simplex[2])
            u, v, w = _barycentric_weights(pt, src_pts[i], src_pts[j], src_pts[k])
            min_w = min(u, v, w)
            if min_w >= -tol:
                out = u * dst_pts[i] + v * dst_pts[j] + w * dst_pts[k]
                return MappingPointResult(
                    x=float(out[0]),
                    y=float(out[1]),
                    extrapolated=False,
                    triangle_index=t_idx,
                )
            if min_w > best_min_w:
                best_min_w = min_w
                best_idx = t_idx
                best_weights = (u, v, w)

        if self.extrapolate_policy == "reject":
            raise OutOfHullError(f"Point ({pt[0]}, {pt[1]}) lies outside the GCP convex hull")

        # Nearest triangle extrapolation explicitly marked
        assert best_weights is not None and best_idx >= 0
        i, j, k = [int(v) for v in self.simplices[best_idx]]
        u, v, w = best_weights
        out = u * dst_pts[i] + v * dst_pts[j] + w * dst_pts[k]
        return MappingPointResult(
            x=float(out[0]),
            y=float(out[1]),
            extrapolated=True,
            triangle_index=best_idx,
        )

    def pixel_to_geo(self, pixel_x: float, pixel_y: float) -> MappingPointResult:
        """Map pixel coordinates (x, y) -> WGS84 (lon, lat)."""
        return self._locate_and_interpolate(
            np.array([pixel_x, pixel_y], dtype=float),
            self.px_pts,
            self.geo_pts,
        )

    def geo_to_pixel(self, lon: float, lat: float) -> MappingPointResult:
        """Inverse map WGS84 (lon, lat) -> pixel coordinates (x, y)."""
        return self._locate_and_interpolate(
            np.array([lon, lat], dtype=float),
            self.geo_pts,
            self.px_pts,
        )

    def local_scale_distortions(self) -> List[Dict[str, float]]:
        """Compute local Jacobian singular value ratio (anisotropy) per triangle.

        Bounded local anisotropy demonstrates preservation of local artistic proportions
        without imposing a global rigid/polynomial reprojection.
        """
        metrics: List[Dict[str, float]] = []
        for t_idx, simplex in enumerate(self.simplices):
            i, j, k = [int(v) for v in simplex]
            dp = np.column_stack([self.px_pts[j] - self.px_pts[i], self.px_pts[k] - self.px_pts[i]])
            dg = np.column_stack([self.geo_pts[j] - self.geo_pts[i], self.geo_pts[k] - self.geo_pts[i]])
            J = dg @ np.linalg.inv(dp)
            s = np.linalg.svd(J, compute_uv=False)
            anisotropy = float(s[0] / s[1]) if s[1] > 0 else float("inf")
            metrics.append(
                {
                    "triangle_index": float(t_idx),
                    "sigma_max": float(s[0]),
                    "sigma_min": float(s[1]),
                    "anisotropy_ratio": anisotropy,
                }
            )
        return metrics

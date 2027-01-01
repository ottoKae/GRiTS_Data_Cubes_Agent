"""Exact centre membership on each original grid. Only coordinates are transformed."""

from dataclasses import dataclass
from hashlib import sha256

import numpy as np
import shapely
from pyproj import CRS, Transformer

from .native import OutsideGrid

# Bound each rectangular read, including excluded pixels between disjoint parts.
MAX_CELLS = 8_388_608


class NoCentres(OutsideGrid):
    """The polygon intersects the grid but contains no source centres."""


@dataclass
class Window:
    x: np.ndarray
    y: np.ndarray
    inside: np.ndarray
    crs: str
    step: float
    row: int
    col: int
    complete: bool

    @property
    def slices(self):
        return slice(self.row, self.row + len(self.y)), slice(self.col, self.col + len(self.x))

    @property
    def grid(self):
        half = self.step / 2
        return {
            "crs": self.crs,
            "step": self.step,
            "width": len(self.x),
            "height": len(self.y),
            "bounds": [
                float(v) for v in (self.x[0] - half, self.y[-1] - half, self.x[-1] + half, self.y[0] + half)
            ],
            "scope": "region" if self.complete else "grid_intersection",
        }

    @property
    def grid_id(self):
        h = sha256(self.crs.encode())
        for a in ((self.step,), self.x, self.y):
            h.update(np.asarray(a, dtype="<f8").tobytes())
            h.update(b"\0")
        return h.hexdigest()[:16]


def projected(grid, geometry):
    from affine import Affine

    tf = Affine(*grid.transform)
    crs = CRS.from_user_input(grid.crs)
    if not (
        crs.is_projected
        and crs.axis_info[0].unit_conversion_factor == 1
        and tf.a > 0
        and tf.a == -tf.e
        and tf.b == tf.d == 0
    ):
        raise ValueError("Expected a north-up projected grid with square metre pixels")
    x = tf.c + (np.arange(grid.width) + 0.5) * tf.a
    y = tf.f + (np.arange(grid.height) + 0.5) * tf.e
    return clip(geometry, x, y, tf.a, crs.to_string())


def clip(geometry, x, y, step, crs="EPSG:4326"):
    """Select a compact rectangle and mask in WGS84, including polygon boundaries."""
    x, y = np.asarray(x, dtype="float64"), np.asarray(y, dtype="float64")
    if (
        not np.isfinite(step)
        or step <= 0
        or any(
            a.ndim != 1
            or not a.size
            or not np.isfinite(a).all()
            or not np.allclose(np.diff(a), delta, rtol=0, atol=step * 1e-5)
            for a, delta in ((x, step), (y, -step))
        )
    ):
        raise ValueError("Expected regular, unique native grid axes")
    west, south, east, north = geometry.bounds
    transform = None
    if crs != "EPSG:4326":
        project = Transformer.from_crs(4326, crs, always_xy=True)
        west, south, east, north = project.transform_bounds(west, south, east, north, densify_pts=41)
        transform = Transformer.from_crs(crs, 4326, always_xy=True)
    if not np.isfinite([west, south, east, north]).all():
        raise OutsideGrid("Region cannot be projected to this grid")
    half = step / 2
    # A one-cell halo avoids losing a centre to roundoff at the candidate bounds.
    cols = np.flatnonzero((x >= west - step) & (x <= east + step))
    rows = np.flatnonzero((y >= south - step) & (y <= north + step))
    if (
        not cols.size
        or not rows.size
        or west > x[-1] + half
        or south > y[0] + half
        or east < x[0] - half
        or north < y[-1] - half
    ):
        raise OutsideGrid("Region outside grid")
    if rows.size * cols.size > MAX_CELLS:
        raise ValueError("Split the region. A native window exceeds 8,388,608 cells.")
    full = x[0] - half <= west and x[-1] + half >= east and y[-1] - half <= south and y[0] + half >= north
    inside = np.empty((len(rows), len(cols)), dtype=bool)
    shapely.prepare(geometry)
    for i in range(0, len(rows), 128):
        a, b = np.meshgrid(x[cols], y[rows[i : i + 128]])
        if transform is not None:
            a, b = transform.transform(a, b)
        inside[i : i + 128] = shapely.intersects_xy(geometry, a, b)
    if not inside.any():
        raise NoCentres("No source centres in this region")
    r, c = np.flatnonzero(inside.any(axis=1)), np.flatnonzero(inside.any(axis=0))
    a, b = int(r[0]), int(r[-1]) + 1
    i, j = int(c[0]), int(c[-1]) + 1
    return Window(
        x[cols[i:j]],
        y[rows[a:b]],
        inside[a:b, i:j].copy(),
        crs,
        float(step),
        int(rows[a]),
        int(cols[i]),
        bool(full),
    )

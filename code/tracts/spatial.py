"""Raster center zonal means on the decennial Census geography of each observation."""

import csv
from pathlib import Path

import numpy as np
import rasterio
from scipy.ndimage import binary_erosion
from scipy.spatial import cKDTree

CACHE = Path("data/cache/tract_conus")


def vintage(year):
    if not 2000 <= year < 2030:
        raise ValueError(f"No boundary vintage for {year}")
    return year // 10 * 10


def xyz(lat, lon):
    phi, theta = np.deg2rad(lat), np.deg2rad(lon)
    return np.column_stack(
        (np.cos(phi) * np.cos(theta), np.cos(phi) * np.sin(theta), np.sin(phi))
    )


def alignment(axis, start, step, size):
    axis = np.asarray(axis, dtype=float)
    index = np.rint((axis - start) / step).astype(int)
    if max(abs(axis - (start + index * step))) > 1.5e-5 or not np.all(
        np.diff(index) == 1
    ):
        raise ValueError(f"Unexpected grid: {axis[0]}, {axis[-1]}, {len(axis)}")
    keep = np.flatnonzero((index >= 0) & (index < size))
    if not len(keep):
        raise ValueError("No overlap")
    return slice(keep[0], keep[-1] + 1), slice(index[keep[0]], index[keep[-1]] + 1)


class Grid:
    def __init__(self, year, lattice, lat, lon):
        self.vintage = vintage(year)
        root = CACHE / str(self.vintage)
        with (root / "tracts.csv").open() as f:
            rows = list(csv.DictReader(f))
        self.ids = np.array([int(r["tract_geoid"]) for r in rows], dtype=np.int64)
        self.points = xyz(
            np.array([float(r["lat"]) for r in rows]),
            np.array([float(r["lon"]) for r in rows]),
        )
        self.lat, self.lon = np.array(lat, float), np.array(lon, float)
        self.reverse = lat[0] < lat[-1]
        with rasterio.open(root / f"{lattice}.tif") as src:
            x, y = src.xy(0, 0)
            yy, ry = alignment(
                self.lat[::-1] if self.reverse else self.lat, y, -src.res[1], src.height
            )
            xx, rx = alignment(self.lon, x, src.res[0], src.width)
            zones = src.read(
                1, window=((ry.start, ry.stop), (rx.start, rx.stop))
            ).astype(np.int64)
        if self.reverse:
            yy = slice(len(lat) - yy.stop, len(lat) - yy.start)
            zones = zones[::-1]
        self.window = yy, xx
        self.y, self.x = self.lat[yy], self.lon[xx]
        self.shape = zones.shape
        cell = zones.ravel()
        self.cells = np.flatnonzero(cell)
        self.groups = np.searchsorted(self.ids, cell[self.cells])
        if (
            not np.array_equal(self.ids[self.groups], cell[self.cells])
            or len(np.unique(self.groups)) < 30000
        ):
            raise ValueError("Invalid tract grid")
        self.previous = None

    def read(self, nc, var, t=None):
        v = nc[var]
        lat, lon = (
            ("Latitude", "Longitude") if "Latitude" in nc.variables else ("lat", "lon")
        )
        if not (
            np.allclose(nc[lat][:], self.lat, atol=1e-5, rtol=0)
            and np.allclose(nc[lon][:], self.lon, atol=1e-5, rtol=0)
        ):
            raise ValueError("Coordinate change within product")
        yy, xx = self.window
        axes = v.dimensions[-2:]
        if axes not in ((lat, lon), (lon, lat)):
            raise ValueError(v.dimensions)
        key = (yy, xx) if axes == (lat, lon) else (xx, yy)
        if t is not None:
            key = (t, *key)
        a = v[key]
        if axes == (lon, lat):
            a = a.T
        return np.ma.filled(a.astype(np.float32, copy=False), np.nan)

    def prepare(self, valid):
        # The validity mask is often constant over an entire product.
        # Reuse the lookup only after verifying it on the current observation.
        included = valid.ravel()[self.cells]
        self.keep = self.cells[included]
        self.labels = self.groups[included]
        self.n = np.bincount(self.labels, minlength=len(self.ids)).astype(np.int32)
        self.empty = np.flatnonzero(self.n == 0)
        self.distance = np.zeros(len(self.ids), np.int32)
        if len(self.empty):
            # Include the closest regular-grid candidate for interior points,
            # plus the entire valid-mask boundary for offshore and missing cells.
            candidates = valid & ~binary_erosion(valid)
            pts = self.points[self.empty]
            lon = np.rad2deg(np.arctan2(pts[:, 1], pts[:, 0]))
            lat = np.rad2deg(np.arcsin(pts[:, 2]))
            col = (
                np.rint((lon - self.x[0]) / np.mean(np.diff(self.x)))
                .astype(int)
                .clip(0, len(self.x) - 1)
            )
            row = (
                np.rint((lat - self.y[0]) / np.mean(np.diff(self.y)))
                .astype(int)
                .clip(0, len(self.y) - 1)
            )
            for dr in (-1, 0, 1):
                r = (row + dr).clip(0, len(self.y) - 1)
                candidates[r, col] |= valid[r, col]
            y, x = np.nonzero(candidates)
            chord, match = cKDTree(xyz(self.y[y], self.x[x])).query(pts)
            meters = 12742000 * np.arcsin(chord / 2)
            if not np.all(meters < 200000):
                raise ValueError(f"Fill over 200 km: {np.nanmax(meters)}")
            self.distance[self.empty] = np.rint(meters).astype(int)
            self.nearest = y[match], x[match]
        self.previous = valid

    def reduce(self, a):
        if a.shape != self.shape:
            raise ValueError(a.shape)
        valid = np.isfinite(a)
        if not np.array_equal(self.previous, valid):
            self.prepare(valid)
        total = np.bincount(self.labels, a.ravel()[self.keep], minlength=len(self.ids))
        values = total / np.maximum(1, self.n)
        if len(self.empty):
            values[self.empty] = a[self.nearest]
        if not np.isfinite(values).all():
            raise ValueError("Missing tract values")
        return values.astype(np.float32), self.n, self.distance

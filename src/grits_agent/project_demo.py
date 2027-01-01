"""A reproducible offline training landscape. No real boundaries or remote observations."""

from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import shapely
from pyproj import Transformer

from .area_grid import clip
from .area_store import Frames, publish
from .client import GRiTS
from .project import _write, _yaml

KEYS = ["s2.ndvi", "hls.ndvi", "s1.vv", "s1.vh"]


def _landscape(window):
    """A meandering channel, vegetation strips, tracks and staggered crop parcels."""
    x, y = np.meshgrid((window.x - 500000) / 1920, (2601500 - window.y) / 1500)
    u, v = x + 0.26 * y, y - 0.37 * x
    i = np.floor(u * 17)
    j = np.floor((v + np.sin(i) * 0.035) * 12)
    parcels = np.sin(8.87 * i + 41.3 * j) * 0.5 + 0.5
    texture = 0.014 * np.cos(461 * u) + 0.015 * np.sin(343 * x + 211 * y)
    roads = (u * 17 % 1 < 0.033) | ((v + np.sin(i) * 0.035) * 12 % 1 < 0.04)
    river = y - 0.64 + 0.32 * x - 0.13 * np.sin(8 * x + 0.2) - 0.035 * np.sin(18 * x)
    bank = np.abs(river) < 0.115 + 0.025 * np.cos(39 * x + 19 * y)
    water = (np.abs(river) < 0.05 + 0.015 * np.sin(10 * x)) | (
        (np.abs(x - 0.29 + 0.31 * y - 0.04 * np.sin(18 * y)) < 0.012) & (river < 0)
    )
    return x, y, parcels, texture, roads, bank, water


def create(cls, folder):
    root = GRiTS(folder).workspace
    if root.exists() and any(root.iterdir()):
        raise ValueError("Use an empty project folder for the synthetic demo")
    crs = "EPSG:32649"
    inverse = Transformer.from_crs(crs, 4326, always_xy=True)
    bounds = inverse.transform_bounds(500001, 2600001, 501919, 2601499)
    p = cls.create(root, GRiTS.bbox(*bounds), "2020-01-01", "2025-01-01", KEYS, name="River plain")
    p.config["synthetic"] = True
    _write(p.path, _yaml(p.config))
    index = p.index / "areas"
    index.mkdir()
    with TemporaryDirectory(prefix=".demo-", dir=index) as tmp:
        batch = Frames(
            p.area, p.config["start"], p.config["end"], path=Path(tmp) / "batch", origin="synthetic"
        )
        for step, keys in [(10, KEYS[:1]), (30, KEYS[1:])]:
            window = clip(
                shapely.geometry.shape(p.area),
                500000 + np.arange(-step / 2, 1920 + step, step),
                2601500 - np.arange(-step / 2, 1500 + step, step),
                step,
                crs,
            )
            x, y, parcels, texture, roads, bank, water = _landscape(window)
            for n in range(60):
                date = f"{2020 + n // 12}-{1 + n % 12:02d}-01"
                season = (1 - np.cos((n - 0.7) * np.pi / 6 + 0.9 * parcels)) / 2
                leaf = 0.18 + parcels * 0.18 + season * (0.18 + 0.31 * parcels)
                leaf = np.where(bank, 0.49 + 0.36 * season, np.where(roads, 0.13, leaf))
                leaf = np.where(water, -0.19 + 0.025 * np.cos(n), leaf)
                leaf += texture + 0.04 * np.sin(0.47 * n + 3 * parcels)
                for key in keys:
                    if (key == "s2.ndvi" and n in (15, 47)) or (key == "hls.ndvi" and n == 34):
                        continue
                    radar = key.startswith("s1.")
                    if radar:
                        a = np.where(water, -21.0, -14.0 + 6 * leaf) + 14 * texture
                        if key.endswith("vh"):
                            a = a - 6.5 + 0.45 * np.cos(n)
                    else:
                        a = leaf + (0.012 * np.sin(n) if step == 30 else 0)
                    cloud = 0.55 * x + y + 0.075 * np.cos(19 * x + n)
                    mask = (
                        cloud > (0.55 if (n + step) % 17 == 3 else 0.08 + 0.19 * np.cos(n))
                        if not radar
                        else x >= 0
                    )
                    batch.emit(key, window, date, a, mask, synthetic=True)
        batch.finish()
        publish(p.index, batch.path)
    return p

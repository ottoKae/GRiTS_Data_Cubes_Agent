"""Read a rectangular S1 monthly block without changing track or losing paired validity."""

import numpy as np

from .area_grid import MAX_CELLS, projected


def radar(out, pair, keys, tile):
    from grits_resolver.spatial import open_dataset

    grid = pair.monthly
    w = projected(grid, out.geometry)
    ys, xs = w.slices
    if pair.provenance is not None:
        pair.provenance.assert_current(stores=[grid.zarr_path])
    try:
        with open_dataset(grid) as ds:
            times = ds.time.values.astype("datetime64[M]")
            if np.isnat(times).any() or len(set(times)) != len(times):
                raise ValueError("Invalid S1 monthly axis")
            selected = [i for i, t in enumerate(times) if out.start <= str(t) + "-01" < out.end]
            block = max(1, MAX_CELLS // w.inside.size)
            for first in range(0, len(selected), block):
                indices = selected[first : first + block]
                subset = ds.isel(time=indices, y=ys, x=xs)
                bands = {
                    key: subset[name].transpose("time", "y", "x").values
                    for key, name in (("s1.vv", "VV_dB"), ("s1.vh", "VH_dB"))
                }
                valid = np.isfinite(bands["s1.vv"]) & np.isfinite(bands["s1.vh"])
                if "n_obs" in subset:
                    valid &= subset.n_obs.transpose("time", "y", "x").values > 0
                for j, i in enumerate(indices):
                    for key in sorted(keys):
                        out.emit(
                            key,
                            w,
                            str(times[i]) + "-01",
                            bands[key][j],
                            valid[j],
                            tile=tile,
                            track=pair.track_key,
                        )
    finally:
        if pair.provenance is not None:
            pair.provenance.assert_current(stores=[grid.zarr_path])

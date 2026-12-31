"""Identify candidate inputs at explicitly selected locations. Never register them."""

import csv
import json

from .landsat import PRODUCTS


def _catalog_kind(path):
    import pyarrow.parquet as pq

    with pq.ParquetFile(path) as catalog:
        fields = set(catalog.schema_arrow.names)
        if {"product_key", "time_start_ms", "system_index", "observation_index"} <= fields:
            return "s5p"
        if path.name != "catalog.parquet":
            return None
        if {"grid_id", "processing_signature", "range_start", "collection", "tile_id", "product"} <= fields:
            return "ntl"
        if {"observation", "platform", "relative_orbit", "covered", "valid", "start", "end"} <= fields:
            return "s3"
        if {"product", "variable", "start", "end_exclusive", "path"} <= fields:
            return "era5"
        if {"collection_id", "tile_id", "product_type", "grid_id"} <= fields:
            for batch in catalog.iter_batches(columns=["collection_id"]):
                names = set(batch.column(0).to_pylist())
                if "s1grits-smonthly" in names:
                    return "s1"
                if "s2grits-scenes-native" in names:
                    return "scl" if (path.parent / "companion.json").is_file() else "s2"


def _kinds(root):
    if root.is_file():
        if root.suffix == ".parquet" and _catalog_kind(root) == "s5p":
            yield "s5p"
        return
    catalog = root / "catalog.parquet"
    if catalog.is_file() and catalog.resolve() == catalog:
        kind = _catalog_kind(catalog)
        if kind:
            yield kind
    table = root / "series.csv"
    if table.is_file() and table.resolve() == table and table.stat().st_size <= 32 * 1024**2:
        with table.open(encoding="utf-8-sig", newline="") as f:
            required = {
                "variable",
                "lon",
                "lat",
                "window_m",
                "date",
                "unit",
                "support",
                "valid",
                "total",
                "value",
                "id",
            }
            if required <= set(next(csv.reader(f), [])):
                yield "table"
    for filename in ("zarr.json", ".zattrs"):
        marker = root / filename
        if not marker.is_file() or marker.resolve() != marker or marker.stat().st_size > 1024**2:
            continue
        attributes = json.loads(marker.read_text(encoding="utf-8"))
        meta = attributes.get("attributes", attributes)
        if meta.get("product_type") == "monthly" and "hlsgrits_version" in meta:
            yield "hls"
        elif "contract" in meta:
            yield "landsat"
    if any((root / name).is_dir() for name in PRODUCTS):
        yield "landsat"


def discover(folder, children=False):
    """Inspect one input or one level of children. Results use paths relative to the supplied folder."""
    from .client import _check, _local

    root = _local(folder)
    if not root.exists() or (children and not root.is_dir()):
        raise ValueError("Choose a local input or a parent directory for --children")
    results = []
    for path in sorted(root.iterdir()) if children else [root]:
        if path.is_symlink() or path.is_junction() or path.resolve() != path:
            continue
        relative = str(path.relative_to(root))
        try:
            for kind in _kinds(path):
                _check(kind, path)
                results.append({"path": relative, "kind": kind, "status": "candidate"})
        except ImportError:
            results.append({"path": relative, "status": "requires_pyarrow"})
        except (ValueError, OSError, KeyError, TypeError, AttributeError, csv.Error):
            results.append({"path": relative, "status": "check_metadata"})
    return results

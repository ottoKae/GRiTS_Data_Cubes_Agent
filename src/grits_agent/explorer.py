"""Read verified project cubes and render local, portable Explorer snapshots."""

import base64
import csv
import io
import json
from collections import defaultdict
from datetime import UTC, datetime
from importlib.resources import files
from math import ceil
from pathlib import Path

import numpy as np
import shapely
import zarr
from pyproj import Transformer

from . import area_store, areas, project_chunks, project_plan
from .acquisition import PRODUCTS
from .point_cube import _local
from .project import _write


def _collect(project, variable=None, *, split=True):
    project._current()
    c = project.config
    if variable is not None and variable not in c["variables"]:
        raise ValueError("Use a variable configured in project.yaml")
    records = {k: [] for k in c["variables"] if variable is None or variable == k}
    shapes = {}
    for source, keys, tile, track in project_chunks.groups(c):
        wanted = [k for k in keys if k in records]
        if not wanted:
            continue
        for area in project_chunks.parts(project.area, source) if split else [project.area]:
            region = areas.describe(area)["region_id"]
            shapes[region] = area
            seen = set()
            rows = area_store.rows(
                project.index, region, wanted, c["start"], c["end"], tile, track, with_batch=True
            )
            for row in rows:
                key = row["variable"]
                meta = json.loads(row["metadata"])
                if row["unit"] != PRODUCTS[key][2] or row["identity"] in seen:
                    raise ValueError("Duplicate or incompatible regional measurement")
                seen.add(row["identity"])
                row["region_id"] = region
                row["grid"] = json.loads(row["grid"])
                row["synthetic"] = bool(meta.get("synthetic"))
                for label in ("phase", "timeliness", "processing", "platform"):
                    row[label] = meta.get(label)
                records[key].append(row)
    for items in records.values():
        items.sort(key=lambda r: (r["stamp"], r["region_id"], r["grid_id"], r["identity"]))
    return records, shapes


def _path(path, extension):
    if str(path).startswith(("//", "\\\\")) or "://" in str(path):
        raise ValueError("Choose a new local output file")
    path = _local(Path(path).expanduser().absolute())
    if path.suffix.lower() != extension or path.exists():
        raise ValueError(f"Choose a new {extension} file without overwriting an existing file")
    return path


def _excel(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def series(project, variable, csv_path):
    data, _ = _collect(project, variable)
    columns = (
        "variable",
        "stamp",
        "value",
        "unit",
        "valid",
        "covered",
        "total",
        "synthetic",
        "region_id",
        "grid_id",
        "tile",
        "track",
        "phase",
        "timeliness",
        "processing",
        "platform",
    )
    rows = [
        {
            **{k: r[k] for k in columns},
            "scope": r["grid"]["scope"],
            "support": PRODUCTS[key][1],
            "crs": r["grid"]["crs"],
            "step": r["grid"]["step"],
            "step_unit": "degree" if r["grid"]["crs"] == "EPSG:4326" else "m",
        }
        for key, items in data.items()
        for r in items
    ]
    if csv_path is None:
        return rows
    path = _path(csv_path, ".csv")
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow([*columns, "scope", "support", "crs", "step", "step_unit"])
    writer.writerows([_excel(v) for v in row.values()] for row in rows)
    _write(path, output.getvalue(), new=True)
    return {"csv": str(path), "records": len(rows)}


def _month(label):
    return int(label[:4]) * 12 + int(label[5:7]) - 1


def snapshot(project, *, details, saved_region=False):
    records, shapes = _collect(project, split=not saved_region)
    c = project.config
    end = c["end"]
    months = _month(end) - _month(c["start"]) + int(not end.endswith("-01"))
    info = {}
    for key, rows in records.items():
        accepted = [r for r in rows if r["value"] is not None]
        observed = len({r["date"][:7] for r in rows})
        passed = len({r["date"][:7] for r in accepted})
        info[key] = {
            "product": PRODUCTS[key][0],
            "unit": PRODUCTS[key][2],
            "support": PRODUCTS[key][1],
            "records": len(rows),
            "accepted": len(accepted),
            "rejected": len(rows) - len(accepted),
            "months_with_value": passed,
            "months_qc_only": observed - passed,
            "months_without_label": months - observed,
            "synthetic": any(r["synthetic"] for r in rows),
        }
        if key.startswith("era5."):
            info[key]["expected_hours"] = (
                24 * (datetime.fromisoformat(end) - datetime.fromisoformat(c["start"])).days
            )
            info[key]["labelled_hours"] = len({r["stamp"] for r in rows})
    result = {
        "name": c["name"],
        "start": c["start"],
        "end_exclusive": end,
        "months": months,
        "synthetic": c.get("synthetic", False) or any(v["synthetic"] for v in info.values()),
        "series": info,
        "budget": None if saved_region else project.budget,
        "catalogue": None,
    }
    preview = None if saved_region else project_plan.reviewed(project)
    if preview:
        result["catalogue"] = {
            "checked_utc": preview["checked_utc"],
            "remote_checked": preview["remote_checked"],
            "jobs_for_review": sum(bool(j.get("job_id")) for j in preview["jobs"]),
            "incomplete_jobs": sum(j["status"] == "incomplete" for j in preview["jobs"]),
            "estimated_bytes": preview["estimated_bytes"],
        }
    if details:
        result["bounds"] = areas.describe(project.area)["bounds"]
        result["outline"] = _outline(project.area, result["bounds"])
        result["views"] = _views(project, records, shapes)
    return result


def _outline(area, bounds, crs="EPSG:4326"):
    """Normalize a display-only boundary to the native raster frame."""
    geom = shapely.geometry.shape(area)
    if crs != "EPSG:4326":
        project = Transformer.from_crs(4326, crs, always_xy=True)
        geom = shapely.transform(geom, lambda xy: np.column_stack(project.transform(*xy.T)))
    x0, y0, x1, y1 = bounds
    geom = geom.simplify(max(x1 - x0, y1 - y0) / 900)
    return [
        [[round((x - x0) / (x1 - x0), 5), round((y1 - y) / (y1 - y0), 5)] for x, y in ring.coords]
        for polygon in shapely.get_parts(geom)
        for ring in (polygon.exterior, *polygon.interiors)
    ]


def _indices(rows, limit):
    """Keep a bounded set of maps. Never thin the actual observation series."""
    if limit >= len(rows):
        return range(len(rows))
    latest = next((i for i in reversed(range(len(rows))) if rows[i]["value"] is not None), len(rows) - 1)
    return sorted({latest, *(int(i) for i in np.linspace(0, len(rows) - 1, limit - 1))})


def _preview(project, rows, quota):
    h, w = (rows[0]["grid"][k] for k in ("height", "width"))
    stride = max(1, ceil(max(h, w) / 240))
    height, width = ceil(h / stride), ceil(w / stride)
    indices = _indices(rows, min(180, max(1, quota // (height * width))))
    layers = {}
    group, last = None, None
    for idx in indices:
        r = rows[idx]
        ref = (r["batch"], r["group"])
        if last != ref:
            cube = _local(project.index / "areas" / r["batch"] / "cube.zarr")
            group = zarr.open_group(str(cube), mode="r")[r["group"]]
            last = ref
            inside = group["inside"][::stride, ::stride]
        frame = np.s_[r["index"], ::stride, ::stride]
        values = group["value"][frame]
        valid, covered = group["valid"][frame], group["covered"][frame]
        layers[idx] = values, valid, np.where(~inside, 0, np.where(covered, 2, 1)).astype("u1")
    return {"width": width, "height": height, "stride": stride}, layers


def _views(project, records, shapes):
    fields = ("region_id", "grid_id", "tile", "track", "phase", "processing", "timeliness", "synthetic")
    grouped = {key: defaultdict(list) for key in records}
    for key, items in records.items():
        for r in items:
            grouped[key][tuple(r[k] for k in fields)].append(r)
    count = sum(len(g) for g in grouped.values())
    quota = 8_000_000 // max(1, count)
    result = []
    for key, groups in grouped.items():
        maps = []
        for ident, rows in groups.items():
            first = rows[0]
            grid = first["grid"]
            area = shapes[first["region_id"]]
            preview, layers = _preview(project, rows, quota)
            view = dict(
                **dict(zip(fields, ident, strict=True)),
                key=key,
                grid=grid,
                bounds=areas.describe(area)["bounds"],
                outline=_outline(area, grid["bounds"], grid["crs"]),
                preview=preview,
                rows=[[r["stamp"], r["value"], r["valid"], r["covered"], r["total"]] for r in rows],
            )
            maps.append((view, layers))
        if not maps:
            continue
        values = np.concatenate([v[mask] for _, layers in maps for v, mask, _ in layers.values()])
        if key.endswith(".ndvi"):
            low, high = -0.3, 0.9
        elif values.size:
            low, high = np.percentile(values, [1, 99])
            if low == high:
                low, high = low - 0.5, high + 0.5
        else:
            low, high = 0.0, 1.0
        for view, layers in maps:
            view["scale"] = [float(low), float(high)] if values.size else None
            for i, (v, mask, index) in layers.items():
                index[mask] = 3 + np.clip(np.rint((v[mask] - low) * 252 / (high - low)), 0, 252).astype("u1")
                view["rows"][i].append(base64.b64encode(index).decode("ascii"))
            result.append(view)
    return result


def asset(name):
    return files("grits_agent").joinpath(name).read_text(encoding="utf-8")


def report(project, output, language):
    if language not in ("en", "zh"):
        raise ValueError("Choose en or zh for the Explorer language")
    if output is None:
        folder = _local(project.index / "reports")
        folder.mkdir(exist_ok=True)
        output = folder / ("grits-explorer-" + datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f") + ".html")
    path = _path(output, ".html")
    data = snapshot(project, details=True)
    data["created_utc"] = datetime.now(UTC).isoformat(timespec="seconds")
    script = json.dumps(data, ensure_ascii=True, allow_nan=False, separators=(",", ":")).replace(
        "<", "\\u003c"
    )
    template = (
        asset("explorer.html")
        .replace("__VIEW__", asset("viewer.html"))
        .replace("__STYLE__", asset("viewer.css"))
        .replace("__VIEWER__", asset("viewer.js"))
    )
    _write(path, template.replace("__LANG__", language).replace("__PROJECT__", script), new=True)
    return path

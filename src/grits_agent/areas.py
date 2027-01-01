"""Explicit local WGS84 boundaries. Never geocode a name or use it as a path."""

import hashlib
import json
import math
import re
from pathlib import Path

from .point_cube import _local

MAX_FILE = 32 * 1024**2


def _number(x):
    return type(x) in (float, int) and -180 <= x <= 180 and math.isfinite(x)


def bbox(west, south, east, north):
    """Return a GeoJSON rectangle in WGS84 longitude/latitude order."""
    if not all(map(_number, (west, south, east, north))) or not (
        -180 <= west < east <= 180 and -90 <= south < north <= 90 and east - west <= 180
    ):
        raise ValueError("Use west < east and south < north in WGS84. Split dateline crossings first.")
    return {
        "type": "Polygon",
        "coordinates": [[[west, south], [east, south], [east, north], [west, north], [west, south]]],
    }


def _crs(obj):
    if not isinstance(obj, dict):
        raise TypeError("Expected a GeoJSON object")
    if "crs" in obj:
        crs = obj["crs"]
        if (
            not isinstance(crs, dict)
            or crs.get("type") != "name"
            or crs.get("properties")
            not in (
                {"name": "urn:ogc:def:crs:OGC:1.3:CRS84"},
                {"name": "urn:ogc:def:crs:EPSG::4326"},
                {"name": "EPSG:4326"},
            )
        ):
            raise ValueError("Supply WGS84 longitude/latitude GeoJSON")


def _shape(obj):
    import shapely

    _crs(obj)
    coords = obj.get("coordinates")
    if (
        obj.get("type") not in ("Polygon", "MultiPolygon")
        or not isinstance(coords, (tuple, list))
        or not coords
    ):
        raise ValueError("Expected a nonempty Polygon or MultiPolygon")
    for polygon in [coords] if obj["type"] == "Polygon" else coords:
        if not isinstance(polygon, (tuple, list)) or not polygon:
            raise ValueError("Empty polygon")
        for ring in polygon:
            if not isinstance(ring, (tuple, list)) or len(ring) < 4 or ring[0] != ring[-1]:
                raise ValueError("Each ring must be explicitly closed")
            for p in ring:
                if not (
                    isinstance(p, (list, tuple))
                    and len(p) == 2
                    and all(map(_number, p))
                    and -180 <= p[0] <= 180
                    and -90 <= p[1] <= 90
                ):
                    raise ValueError("Expected finite WGS84 longitude/latitude pairs")
    geom = shapely.geometry.shape(obj)
    if geom.is_empty or not geom.is_valid or geom.area <= 0:
        raise ValueError("Invalid polygon, ring or hole")
    if geom.bounds[2] - geom.bounds[0] > 180:
        raise ValueError("Split wide or dateline-crossing areas into smaller regions")
    return geom


def geojson(data, *, admin=None, field=None):
    """Select exactly one administrative feature, or dissolve the supplied polygons."""
    import shapely

    if isinstance(data, (str, Path)):
        if str(data).startswith(("//", "\\\\")) or "://" in str(data):
            raise ValueError("Specify a local GeoJSON file")
        path = Path(data).expanduser()
        if not path.is_file() or path.stat().st_size > MAX_FILE:
            raise ValueError("Expected a local GeoJSON file up to 32 MiB")
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    _crs(data)
    features = data.get("features") if data.get("type") == "FeatureCollection" else [data]
    if not isinstance(features, list) or not features:
        raise ValueError("Empty or invalid FeatureCollection")
    if admin is not None and (type(admin) not in (int, str) or not str(admin).strip()):
        raise ValueError("Specify a nonempty administrative name or integer code")
    if field is not None and (not isinstance(field, str) or not field.strip()):
        raise ValueError("Specify a property name")
    if field is not None and admin is None:
        raise ValueError("Select --admin with --field")
    selected = []
    for item in features:
        _crs(item)
        feature = item.get("type") == "Feature"
        if not feature and item is not data:
            raise ValueError("Expected a Feature in the collection")
        if admin is not None:
            props = item.get("properties") if feature else None
            name = props.get(field or "name") if isinstance(props, dict) else None
            if type(name) not in (str, int) or str(name) != str(admin):
                continue
        selected.append(_shape(item.get("geometry") if feature else item))
    if not selected or (admin is not None and len(selected) != 1):
        raise ValueError("Expected one exact administrative match. Use a unique name or code field.")
    geom = shapely.union_all(selected) if len(selected) > 1 else selected[0]
    if not geom.is_valid or geom.bounds[2] - geom.bounds[0] > 180:
        raise ValueError("Split invalid or dateline-crossing regions first")
    # Discard all feature properties. Normalize ring direction, start and component order.
    return json.loads(shapely.to_geojson(geom.normalize()))


def describe(geometry):
    import shapely

    shape = _shape(geometry).normalize()
    return {
        "type": "region",
        "region_id": hashlib.sha256(shapely.to_wkb(shape, byte_order=1)).hexdigest()[:24],
        "bounds": list(shape.bounds),
        "parts": len(shapely.get_parts(shape)),
    }


def _file(folder, name):
    if not isinstance(name, str) or not re.fullmatch(r"[\w-][\w .-]{0,79}", name) or name != name.strip():
        raise ValueError("Use a short region name without path separators")
    return _local(folder / "boundaries" / (hashlib.sha256(name.encode()).hexdigest() + ".json"))


def save(folder, name, geometry):
    if not folder.is_dir():
        raise ValueError("Initialize the workspace first")
    path = _file(folder, name)
    geometry = geojson(geometry)
    info = dict(describe(geometry), name=name)
    path.parent.mkdir(mode=0o700, exist_ok=True)
    payload = json.dumps(dict(info, geometry=geometry), ensure_ascii=False, allow_nan=False)
    with path.open("x", encoding="utf-8") as stream:
        stream.write(payload)
    return info


def _load(folder, path):
    item = json.loads(_local(path).read_bytes())
    geometry = geojson(item["geometry"])
    info = describe(geometry)
    if _file(folder, item["name"]) != path or item["region_id"] != info["region_id"]:
        raise ValueError("Region identity has changed")
    return dict(info, name=item["name"]), geometry


def load(folder, name):
    return _load(folder, _file(folder, name))[1]


def names(folder):
    directory = _local(folder / "boundaries")
    if not directory.exists():
        return []
    return sorted(
        (_load(folder, p)[0] for p in directory.iterdir() if p.suffix == ".json"), key=lambda r: r["name"]
    )

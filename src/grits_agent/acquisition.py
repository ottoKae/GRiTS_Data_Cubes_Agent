"""Offline coverage and catalogue search proposals. Never call a data service."""

from datetime import date

from .geographic import NIGHT, RADIANCE, SURFACE
from .landsat import L2, MSS
from .manager import plan
from .series import tools

# A scene month is a search interval, not a predicted number of acquisitions.
PRODUCTS = {
    "s1.vv": ("S1 monthly RTC", "month_label", "dB"),
    "s1.vh": ("S1 monthly RTC", "month_label", "dB"),
    "s2.ndvi": ("S2 L2A + SCL", "scene_month", "1"),
    "hls.ndvi": ("HLS monthly NDVI", "month_label", "1"),
    "s5p.no2": ("S5P OFFL NO2", "scene_month", "mol m-2"),
    "s3.lst": ("SL_2_LST___", "scene_month", "K"),
    **dict.fromkeys(L2, ("Landsat C2 L2", "scene_month", "1")),
    **dict.fromkeys(MSS, ("Landsat C2 MSS L1", "scene_month", "DN")),
    **{"era5." + name: ("ERA5 surface analysis", "hour", unit) for name, (_, unit) in SURFACE.items()},
    **{
        "ntl." + name[-2:].lower(): (
            name,
            {"A3": "full_month", "A4": "full_year"}.get(name[-2:], "day"),
            RADIANCE,
        )
        for name in NIGHT
    },
}
# The first producer command whose help a human should review.
ENTRY = {
    "s1": "process_scenes",
    "s2": "process_pipeline",
    "hls": "scenes search",
    "s5p": "inventory",
    "landsat": "plan",
    "s3": "inventory",
    "ntl": "discover",
    "era5": "plan",
}


def _slot(day, unit, hour=0):
    if unit == "hour":
        return day.toordinal() * 24 + hour
    if unit == "day":
        return day.toordinal()
    if unit == "full_year":
        return day.year
    return day.year * 12 + day.month - 1


def _boundary(index, unit):
    if unit == "hour":
        day, hour = divmod(index, 24)
        return f"{date.fromordinal(day)}T{hour:02d}:00:00Z"
    if unit == "day":
        return date.fromordinal(index).isoformat()
    if unit == "full_year":
        return f"{index:04d}-01-01"
    year, month = divmod(index, 12)
    return f"{year:04d}-{month + 1:02d}-01"


def _bounds(start, end, unit):
    first = _slot(date.fromisoformat(start), unit)
    stop = _slot(date.fromisoformat(end), unit)
    if unit in ("month_label", "scene_month", "full_month", "full_year"):
        # NTL composite labels may be the first day of a partial source period.
        # Only assess complete periods. S1/HLS always label the first of the month.
        if unit != "scene_month":
            first += start != _boundary(first, unit)
        if unit in ("scene_month", "month_label"):
            stop += end != _boundary(stop, unit)
        stop = max(first, stop)
    return first, stop


def _empty_ranges(start, end, unit, first, stop, seen):
    windows = []
    cursor = first
    for index in sorted(seen) + [stop]:
        if cursor < index:
            left, right = _boundary(cursor, unit), _boundary(index, unit)
            if unit == "scene_month" and cursor == first:
                left = start
            if unit in ("scene_month", "month_label") and index == stop:
                right = end
            windows.append((left, right))
        cursor = index + 1
    return tuple(windows)


def _gaps(group, rows, start, end, unit):
    """Find absent labels from observed bins, counting rejected records as present."""
    first, stop = _bounds(start, end, unit)
    seen = {}
    for row in rows:
        index = _slot(date.fromisoformat(row["date"]), unit, row.get("hour_utc", 0))
        if first <= index < stop:
            seen[index] = seen.get(index, False) or row["value"] is not None

    group.update(
        bin=unit,
        bins=stop - first,
        accepted_bins=sum(seen.values()),
        qc_only_bins=len(seen) - sum(seen.values()),
        empty_bins=stop - first - len(seen),
    )
    return _empty_ranges(start, end, unit, first, stop, seen)


def build(result, registrations, table, tile, track, *, online=False):
    """Keep each measurement's QC, grouping only identical product requests."""
    searches = {}
    profiles = {p["id"]: p for p in tools()}
    for key, group in result["series"].items():
        source = key.split(".")[0]
        rows = group.pop("records", [])
        if key in table:
            group["origin"] = "table"
            group["next"] = "review_table"
            continue
        if key not in PRODUCTS:
            raise ValueError(f"Unknown native key {key}. Use catalog list for plannable variables.")
        product, unit, expected_unit = PRODUCTS[key]
        group["expected_unit"] = expected_unit
        group["registered"] = source in registrations or bool(group.get("point_cubes"))
        outside = group["status"] == "outside_grid"
        if outside and not (online and source in ("ntl", "s3", "era5", "s5p")):
            group["next"] = "check_grid"
            continue
        if group["status"] in ("needs_selection", "needs_companion", "unavailable", "no_centres"):
            group["next"] = group["status"]
            continue
        group["basis"] = "request_only" if group["status"] == "missing_input" else "local_labels"
        if outside:
            group["basis"] = "outside_registered_grid"
        windows = _gaps(group, rows, result["start"], result["end_exclusive"], unit)
        if group.get("synthetic"):
            group["next"] = "synthetic_only"
        elif not windows:
            group["next"] = "no_empty_bins" if group["bins"] else "check_dates"
            if group["qc_only_bins"]:
                group["next"] = "review_qc"
        else:
            group["next"] = "check_registration" if group["status"] == "missing_input" else "review_search"
            searches.setdefault((source, product, windows), []).append(key)

    proposals = []
    revisions = {entry["id"]: entry["revision"] for entry in plan(profile="all")} if searches else {}
    for (source, product, windows), keys in searches.items():
        proposals.append(
            {
                "source": source,
                "product": product,
                "variables": keys,
                "windows": [{"start": a, "end_exclusive": b} for a, b in windows],
                "access": profiles[source]["access"],
                "revision": revisions[source],
                "grid_reference": profiles[source]["spatial"]["reference"],
                "help": f"grits run {source} -- {ENTRY[source]} --help",
            }
        )
    return dict(
        result,
        mode="local_plan",
        tile=tile,
        track=track,
        searches=proposals,
        remote_checked=False,
        confirmation_required=True,
        estimated_bytes=None,
        estimated_cost=None,
    )

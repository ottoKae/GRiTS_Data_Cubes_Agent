"""Look up GRiTS tools and inspect the Shenzhen Bay example without network access."""

import csv
import json
import math
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from statistics import median

CATALOG = Path(__file__).with_name("tools.json")
FILES = {k: f"{k}.json" for k in ("fine", "landsat", "context", "extra-qc", "planet", "lidar", "phenocam")}
SERIES = {
    "landsat": ("scene", "red and NIR coverage", "cells"),
    "s2": ("scene", "NDVI", "1"),
    "s1": ("month", "VV, VH", "dB"),
    "aef": ("year", "cosine vs 2017", "1"),
    "hls": ("month", "median scene NDVI", "1"),
    "s5p": ("days 1–5 UTC", "tropospheric NO2", "µmol m-2"),
    "ntl": ("days 1–5 UTC", "direct night radiance", "nW cm-2 sr-1"),
    "s3": ("days 1–5 UTC", "daytime land surface temperature", "degC"),
    "era5": ("days 1–5, 06 UTC", "2 m air temperature", "degC"),
}


SAMPLING = {
    "landsat": "49QHE, 4 x 4 at 60 m (MSS) or 9 x 9 at 30 m (L2)",
    "s2": "49QHE, 27 x 27 at 10 m, SCL at 20 m",
    "s1": "49QHE, ascending TK11, 9 x 9 at 30 m",
    "aef": "49QHE, 27 x 27 at 10 m",
    "hls": "49QHE, 9 x 9 at 30 m, L30 and S30",
    "s5p": "0.01 degree target cell at 113.975 E, 22.525 N",
    "ntl": "h29v06, 15 arcseconds, row 1793, column 953",
    "s3": "0.01 degree target cell, [113.97, 22.52, 113.98, 22.53]",
    "era5": "0.25 degree node at 114 E, 22.5 N",
}
MONTHLY = ("s1", "s2", "ntl", "s3", "era5", "hls", "s5p")
STARTS = {"s3": "2018-05", "s5p": "2018-07"}


def tools(term="", source=None):
    """Return matching profiles. Listing a tool makes no claim about installed data."""
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    return [
        v
        for v in catalog
        if (source is None or v["id"] == source)
        and term.casefold() in json.dumps(v, ensure_ascii=False).casefold()
    ]


def synthetic():
    """Deliberately small, artificial records for November and December."""
    return {
        "fine": {
            "tile": "49QHE",
            "bounds": [805500, 2494110, 805770, 2494380],
            "track": "49QHE_ASCENDING_TK11",
            "radar": [
                {"month": "2025-11", "count": 64, "vv": None, "vh": None},
                {"month": "2025-12", "count": 65, "vv": 0.0, "vh": -12.0},
            ],
            "optical": [{"utc": "2025-12-08T03:15:00Z", "count": 700, "item": "demo-optical", "ndvi": 0.42}],
            "annual": [{"year": 2025, "count": 729, "cosine": 0.8}],
        },
        "landsat": [
            {
                "utc": "2025-12-07T02:00:00Z",
                "count": 81,
                "total": 81,
                "step_m": 30,
                "track": "demo",
                "scene": "demo-landsat",
            }
        ],
        "extra-qc": {
            "l30": [{"day": "2025-11-11", "sensor": "l30", "accepted": 65, "value": 0.29}],
            "s30": [
                {"day": "2025-12-02", "sensor": "s30", "accepted": 64, "value": None},
                {"day": "2025-12-08", "sensor": "s30", "accepted": 72, "value": 0.4},
            ],
            "s5p": [{"day": "2025-12-03", "sensor": "s5p", "accepted": 1, "value": -0.000001}],
        },
        "planet": [{"date": "2025-11-02", "pixels": 81, "usable": 70}],
        "lidar": {"ATL08": {"year": 2021, "scene_rows": [["2021-01-05T02:00:00Z", False, True]]}},
        "phenocam": {"snapshot": "2025-11-01", "records": 2, "valid": 2, "scene_n": 0},
        "context": {
            "ntl": [{"month": "2025-12", "count": 1, "total": 5, "value": 0.0}],
            "s3": [{"month": "2025-12", "count": 0, "total": 6, "value": None}],
            "era": [{"month": "2025-12", "count": 5, "total": 5, "value": 21.0}],
        },
    }


def local_inputs(folder):
    """Read only the named case exports inside an explicitly chosen local directory."""
    if str(folder).startswith(("//", "\\\\")) or not folder.is_dir():
        raise ValueError("Local input directory missing")
    folder = folder.resolve()
    result = {}
    for key, filename in FILES.items():
        path = folder / filename
        if path.is_symlink() or path.resolve() != path:
            raise ValueError("An input resolves outside the selected folder")
        if path.is_file():
            if path.stat().st_size > 32 * 1024**2:
                raise ValueError("Expected a compact case export")
            result[key] = json.loads(path.read_text(encoding="utf-8-sig"))
    return result


def utc_day(stamp):
    dt = datetime.fromisoformat(stamp)
    if dt.tzinfo is None:
        raise ValueError("An acquisition must include its time zone")
    return dt.astimezone(UTC).date().isoformat()


def record(source, label, count, total, value, **metadata):
    """Keep acquisition counts, cell counts and the zero value distinct."""
    if type(count) is not int or type(total) is not int or not 0 <= count <= total or total < 1:
        raise ValueError("Invalid sample counts")
    passed = count > 0 if source in ("era5", "ntl", "s3", "hls", "s5p") else 5 * count >= 4 * total
    values = value if isinstance(value, list) else [value]
    for v in values:
        if passed and (type(v) not in (int, float) or not math.isfinite(v)):
            raise ValueError("Missing or nonfinite value in an accepted record")
        if not passed and v is not None:
            raise ValueError("Rejected records must have null values")
    return dict(
        label=label,
        status="pass" if passed else "rejected",
        valid=count,
        total=total,
        value=value if passed else None,
        **metadata,
    )


def extra_months(extra):
    """Reduce retained asset medians. An asset is not a day or a pixel."""
    for key, products in (("hls", ("l30", "s30")), ("s5p", ("s5p",))):
        if not all(name in extra for name in products):
            continue
        monthly = defaultdict(list)
        for name in products:
            for row in extra[name]:
                day = date.fromisoformat(row["day"])
                count, value = row["accepted"], row["value"]
                if row["sensor"] != name or day.isoformat() != row["day"] or type(count) is not int:
                    raise ValueError("Invalid sensor, date or accepted count")
                if key == "hls":
                    if not 0 <= count <= 81:
                        raise ValueError("Invalid HLS patch")
                    passed = count >= 65
                else:
                    if day.day > 5 or count not in (0, 1):
                        raise ValueError("Expected one S5P target cell on days 1–5")
                    passed = count == 1
                if passed:
                    if type(value) not in (int, float) or not math.isfinite(value):
                        raise ValueError("Accepted assets require a finite value")
                    if key == "hls" and abs(value) > 1:
                        raise ValueError("NDVI out of range")
                elif value is not None:
                    raise ValueError("Rejected assets require null")
                monthly[row["day"][:7]].append(value)
        records = []
        for label, values in monthly.items():
            valid = [x for x in values if x is not None]
            factor = 1_000_000 if key == "s5p" else 1
            value = median(valid) * factor if valid else None
            records.append(record(key, label, len(valid), len(values), value))
        yield key, records


def coverage_checks(inputs):
    """Three ancillary checks with their own units and time support."""
    out = {}
    if "planet" in inputs:
        counts = [0] * 12
        for item in inputs["planet"]:
            day = date.fromisoformat(item["date"])
            valid, total = item["usable"], item["pixels"]
            if (
                day.year != 2025
                or type(valid) is not int
                or type(total) is not int
                or not 0 <= valid <= total
                or total == 0
            ):
                raise ValueError("Invalid selected scene")
            if 5 * valid >= 4 * total:
                counts[day.month - 1] += 1
        out["ps"] = {
            "year": 2025,
            "selected": sum(counts),
            "by_month": counts,
            "unit": "scenes",
            "window_m": 270,
        }
    if "lidar" in inputs:
        result = {}
        for name in ("GEDI02_A", "ATL08", "GLAH14"):
            if name not in inputs["lidar"]:
                continue
            product = inputs["lidar"][name]
            year = product["year"]
            days = {utc_day(row[0]) for row in product["scene_rows"]}
            if type(year) is not int or any(int(day[:4]) != year for day in days):
                raise ValueError("Observation outside declared year")
            counts = [sum(int(day[5:7]) == month for day in days) for month in range(1, 13)]
            result[name] = {"year": year, "utc_days": len(days), "by_month": counts, "unit": "UTC days"}
        out["lidar"] = {"products": result, "footprint_km": 15.36}
    if "phenocam" in inputs:
        site = inputs["phenocam"]
        n, checked, inside = site["records"], site["valid"], site["scene_n"]
        if not all(type(i) is int for i in (n, checked, inside)) or not 0 <= inside <= checked <= n:
            raise ValueError("Invalid station counts")
        out["phenocam"] = {
            "snapshot": date.fromisoformat(site["snapshot"]).isoformat(),
            "stations": inside,
            "checked": checked,
            "total": n,
            "footprint_km": 15.36,
        }
    for name in ("ps", "lidar", "phenocam"):
        out.setdefault(name, {"status": "missing_input"})
    return out


def observations(inputs):
    """Keep observations at their original support. No cross-sensor averaging."""
    collected = {}
    fine = inputs.get("fine")
    if fine is not None:
        if (
            fine["tile"] != "49QHE"
            or fine["bounds"] != [805500, 2494110, 805770, 2494380]
            or fine["track"] != "49QHE_ASCENDING_TK11"
        ):
            raise ValueError("Unexpected 49QHE footprint or radar track")
        collected["s1"] = [
            record("s1", r["month"], r["count"], 81, [r["vv"], r["vh"]], track=fine["track"])
            for r in fine["radar"]
        ]
        collected["s2"] = [
            record("s2", utc_day(r["utc"]), r["count"], 729, r["ndvi"], utc=r["utc"], item=r["item"])
            for r in fine["optical"]
        ]
        if fine.get("annual"):
            collected["aef"] = [
                record("aef", str(r["year"]), r["count"], 729, r["cosine"]) for r in fine["annual"]
            ]
    if "landsat" in inputs:
        collected["landsat"] = []
        for r in inputs["landsat"]:
            n, capacity = r["count"], r["total"]
            if (r["step_m"], capacity) not in ((30, 81), (60, 16)):
                raise ValueError("Unexpected Landsat footprint")
            value = n if 5 * n >= 4 * capacity else None
            collected["landsat"].append(
                record(
                    "landsat",
                    utc_day(r["utc"]),
                    n,
                    capacity,
                    value,
                    utc=r["utc"],
                    scene=r["scene"],
                    track=r["track"],
                    step_m=r["step_m"],
                )
            )
    context = inputs.get("context", {})
    for source, key in (("ntl", "ntl"), ("era5", "era"), ("s3", "s3")):
        if key in context:
            collected[source] = [
                record(source, r["month"], r["count"], r["total"], r["value"]) for r in context[key]
            ]
    collected.update(extra_months(inputs.get("extra-qc", {})))
    for source, rows in collected.items():
        seen = set()
        for row in rows:
            key = row.get("scene", row.get("item", row["label"]))
            if not key or key in seen:
                raise ValueError(f"Empty or duplicate {source} record identity")
            seen.add(key)
            label = row["label"]
            if SERIES[source][0] != "scene":
                suffix = "-01-01" if source == "aef" else "-01"
                start = date.fromisoformat(label + suffix)
                if start.isoformat() != label + suffix:
                    raise ValueError("Use calendar labels in ISO format")
            if source != "landsat" and not "2017" <= label[:4] <= "2025":
                raise ValueError("Observation outside the case interval")
            if label < STARTS.get(source, ""):
                raise ValueError("Observation before the first product query")
        rows.sort(key=lambda r: (r["label"], r.get("utc", "")))
    return collected


def calendar(source, first, stop):
    """Requested slots, without fabricating acquisition days for scene archives."""
    if source == "landsat":
        return []  # Sparse historical selection with no regular sampling design.
    if source == "aef":
        return list(dict.fromkeys(m[:4] for m in calendar("s1", first, stop)))
    return [
        f"{y}-{m:02d}"
        for y in range(2017, 2026)
        for m in range(1, 13)
        if first <= f"{y}-{m:02d}" < stop and f"{y}-{m:02d}" >= STARTS.get(source, "")
    ]


def report(inputs, *, mode, month=None, source=None, details=False):
    """Count returned records, rejected records and empty calendar slots separately."""
    first = "2025-11" if mode == "synthetic" else "2017-01"
    stop = "2026-01"
    if mode not in {"local", "synthetic"}:
        raise ValueError("Expected local or synthetic mode")
    if month:
        begin = date.fromisoformat(month + "-01")
        if month != begin.isoformat()[:7]:
            raise ValueError("Use YYYY-MM")
        first, stop = month, (begin + timedelta(days=32)).isoformat()[:7]
    data = observations(inputs)
    output = {"mode": mode, "month_filter": month, "series": {}}
    for key, (support, variable, unit) in SERIES.items():
        if source and key != source:
            continue
        result = output["series"][key] = {
            "spatial": SAMPLING[key],
            "support": support,
            "variable": variable,
            "unit": unit,
        }
        if key not in data:
            result.update(status="missing_input")
            continue
        expected = calendar(key, first, stop)
        outside_demo = mode == "synthetic" and month not in {"2025-11", "2025-12"}
        if month and ((key != "landsat" and not expected) or outside_demo):
            result.update(status="outside_sample")
            continue
        rows = data[key]
        if month:
            rows = (
                [r for r in rows if r["label"] == month[:4]]
                if key == "aef"
                else [r for r in rows if r["label"][:7] == month]
            )
        present = {r["label"][:7] for r in rows}
        empty = [m for m in expected if m not in present]
        n = sum(r["status"] == "pass" for r in rows)
        if n:
            state = "pass" if n == len(rows) and not empty else "partial"
        else:
            state = "rejected" if rows else "no_record"
        result.update(status=state, accepted=n, rejected=len(rows) - n, returned=len(rows))
        if key != "landsat":
            result.update(empty_slots=empty, expected_slots=len(expected))
        if month or details:
            result.update(records=rows)
    if source is None and month is None:
        output["coverage_checks"] = coverage_checks(inputs)
    return output


def overlap(inputs, sources, *, mode):
    """Compare calendar availability only. Never substitute one sensor's values for another."""
    unique = set(sources)
    if len(unique) < 2 or len(unique) != len(sources) or not unique.issubset(MONTHLY):
        raise ValueError("Select two or more distinct monthly calendars")
    data = report(inputs, mode=mode, details=True)["series"]
    missing = [s for s in sources if data[s]["status"] == "missing_input"]
    result = {"mode": mode, "rule": "same UTC month, at least one pass per source", "sources": list(sources)}
    if missing:
        return dict(result, status="missing_input", missing=missing)
    first = "2025-11" if mode == "synthetic" else "2017-01"
    common = set.intersection(*(set(calendar(s, first, "2026-01")) for s in sources))
    passes = [{r["label"][:7] for r in data[s]["records"] if r["status"] == "pass"} for s in sources]
    shared = sorted(common.intersection(*passes))
    return dict(
        result,
        expected=len(common),
        any_pass=len(common & set.union(*passes)),
        all_pass=len(shared),
        months=shared,
        neither=len(common - set.union(*passes)),
        passed={s: len(common & p) for s, p in zip(sources, passes, strict=True)},
    )


def shenzhen(start="2017-01", stop="2026-01", *, details=False):
    """Recompute the published S2/HLS calendar from released monthly flags only."""
    for m in (start, stop):
        if date.fromisoformat(m + "-01").isoformat()[:7] != m:
            raise ValueError("Use YYYY-MM")
    if not "2017-01" <= start < stop <= "2026-01":
        raise ValueError("Choose months within [2017-01, 2026-01)")
    with CATALOG.with_name("shenzhen.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if [r["month"] for r in rows] != calendar("s2", "2017-01", "2026-01"):
        raise ValueError("Invalid reference calendar")
    codes = {"11": "both", "10": "s2_only", "01": "hls_only", "00": "neither"}
    months = {r["month"]: codes[r["s2"] + r["hls"]] for r in rows if start <= r["month"] < stop}
    counts = {key: list(months.values()).count(key) for key in codes.values()}
    result = dict(
        mode="published_flags",
        tile="49QHE",
        window_m=270,
        start=start,
        stop_exclusive=stop,
        expected=len(months),
        s2=counts["both"] + counts["s2_only"],
        hls=counts["both"] + counts["hls_only"],
        any_pass=len(months) - counts["neither"],
        rule="At least one accepted NDVI per source per UTC month. Inputs may overlap.",
        **counts,
    )
    if details:
        result["months"] = months
    return result

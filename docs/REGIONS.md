# Build a regional data cube

[Home](../README.md) · [简体中文](REGIONS.zh-CN.md) · [Register inputs](USAGE.md#native-grids) · [AI clients](AGENT.md) · [Projects and Explorer](PROJECTS.md)

A boundary can select many cells on one grid and none on another. GRiTS uses the same WGS84 geometry for every source. It keeps each source's sample positions, units, UTC labels and quality masks.

## Try an offline plan

Use Python 3.12 in a fresh environment. The `regions` extra is enough to save boundaries, plan without inputs and open regional batches. For all seven local readers, replace `[regions]` with `[regions,native,landsat,ntl,s3]`. From a checkout, use `python -m pip install ".[regions,native,landsat,ntl,s3]"`. Installation needs network access. The plan runs offline.

```sh
python -m pip install "grits-data-cubes-agent[regions] @ https://github.com/ottoKae/GRiTS_Data_Cubes_Agent/archive/refs/heads/main.zip"
grits init districts
grits --workspace districts region add bay --bbox 113.96 22.49 114.01 22.54
grits --workspace districts query --region bay --start 2025-11-14 --end 2025-11-15 --variables ntl.a2 s3.lst era5.t2m --plan
```

In this Shenzhen Bay rectangle, `target_centres` is 144 for Black Marble, 25 for S3 across two 1° cells, and 1 for ERA5. These are geometric counts. An empty workspace reports `missing_input` with `remote_checked=false`. The example uses 14 November UTC and excludes 15 November.

## Select a boundary

Use one of `--bbox WEST SOUTH EAST NORTH`, `--geojson FILE` or a saved `--region NAME` on each query. To save a polygon or administrative district, substitute your local files and field value below.

```sh
grits --workspace districts region add zone --geojson boundary.geojson
grits --workspace districts region add district --geojson districts.geojson --field code --admin 440305
grits --workspace districts region list
```

* Supply UTF-8 GeoJSON up to 32 MiB in WGS84 longitude, latitude order. Polygon and MultiPolygon geometries, Features and FeatureCollections are accepted. Close each ring. Holes and islands are retained. Without a selector the polygons are dissolved.
* `--admin` matches exactly one string or integer property. It defaults to the `name` field. Use a unique code when names repeat. The user supplies the boundary and its edition. No name lookup service runs. Save a new name for a revised boundary. Properties are discarded, so keep the source file and its licence separately.
* In Python use `db.bbox(west, south, east, north)` or `db.geojson(path_or_dict, field="code", admin="440305")`, then `db.add_region(name, geometry)`. `db.region(name)` returns the saved geometry. The ID uses normalized geometry, including holes. Names are local aliases.
* Split dateline crossings and extents wider than 180°. Point windows, exact point archives, station tables, S5P orbits and the published Shenzhen Bay flags cannot supply an area raster.

## Build from existing archives

Install the matching [native readers](USAGE.md#native-grids) first. Register only the sources you have, replacing the capitalized paths. For S2 also register its matching SCL archive. The inputs remain in place.

```sh
grits --workspace districts catalog add ntl A2_BATCH
grits --workspace districts catalog add s3 SLSTR_BATCH
grits --workspace districts catalog add era5 ERA5_ROOT
```

```sh
grits --workspace districts query --region bay --start 2025-11-14 --end 2025-11-15 --variables ntl.a2 s3.lst era5.t2m --coverage
grits --workspace districts query --region bay --start 2025-11-14 --end 2025-11-15 --variables ntl.a2 s3.lst era5.t2m --build
grits --workspace districts query --region bay --start 2025-11-14 --end 2025-11-15 --variables ntl.a2 s3.lst era5.t2m
grits --workspace districts catalog list
```

`--coverage` reads available grids. `--build` alone materializes selected cells without contacting any service. In Python use `db.build_region(area, start, end, variables)`. If no label is available the result is `no_data`. Check each variable in `series` even when the batch is registered. A rejected observation still has a time and a mask.

For each source, GRiTS transforms grid centres to WGS84 and includes those covered by the polygon, including its boundary. Pixels are never resized across sources. No weighting by area or fractional intersection is applied. Windows can cover just part of a region. Read `grids[grid_id].scope` to distinguish `region` from `grid_intersection`.

| Source | Regional support and quality |
| --- | --- |
| S1 | One selected tile and track per query. Paired VV/VH in dB per month. Online RTC bursts must share a native lattice. Median linear power precedes conversion to dB. |
| S2 | Scene NDVI at 10 m. Spectral centres select the 20 m SCL class. Classes 4, 5 and 6 can pass. |
| HLS | Monthly 30 m NDVI. Respect producer observation counts and source flags. Online composites require three valid pairs after masking. |
| Landsat | Collection 2 scenes with pixel and saturation QA. L2 red and NDVI at 30 m. MSS L1 red DN stays separate at 60 m. |
| NTL | A1/A2 daily, A3 monthly and A4 annual Black Marble radiances on 15″ centres. Preserve the product-specific quality and time bounds. |
| S3 | SLSTR land surface temperature in K on the producer's 0.01° grid. Keep overpasses and day/night phases separate. Retain uncovered and rejected labels. |
| ERA5 | Hourly surface fields on 0.25° nodes. Count missing hours. A small polygon can contain no node even when a point query has a nearest neighbour. |

The record counts are `total` selected centres on that grid, `covered` within the observation footprint and phase, and `valid` after source QC. The median uses valid values only when `5 × valid ≥ 4 × total`. For example, 8 of 10 passes and 7 of 10 yields `null`. A valid zero stays zero. For tiled data keep per-grid results separate. Never average grid medians. `--compare` counts months with an accepted record for each source. It does not establish complete regional or same-day coverage.

## Open the output

Each verified batch lives in `.grits/areas/JOB_ID/`. `registration.json` identifies the boundary and checksums. `catalog.parquet` maps each variable, UTC label and grid to a Zarr v3 `group` and zero-based `index`. Groups hold `value`, `valid` and `covered` in `(time, y, x)` order, `inside(y, x)`, coordinates and source metadata. Invalid values are NaN. Run this after creating the example batch.

```python
from pathlib import Path
import pyarrow.parquet as pq
import xarray as xr
from grits_agent import GRiTS

db = GRiTS("districts")
area = db.region("bay")
args = area, "2025-11-14", "2025-11-15", ["ntl.a2", "s3.lst", "era5.t2m"]
region_id = db.coverage(*args)["aoi"]["region_id"]
for entry in db.inventory().get("regional_batches", []):
    if entry["region_id"] != region_id:
        continue
    root = Path("districts/.grits/areas") / entry["job_id"]
    rows = pq.read_table(root / "catalog.parquet").to_pylist()
    for row in rows:
        if row["variable"] not in args[3] or not args[1] <= row["date"] < args[2]:
            continue
        with xr.open_zarr(root / "cube.zarr", group=row["group"],
                          consolidated=False, chunks=None) as ds:
            layer = ds.isel(time=row["index"])
            assert int(layer.valid.sum()) == row["valid"]
            print(row["variable"], row["date"], row["value"], row["unit"],
                  row["valid"], row["total"], ds.attrs["grid"]["crs"])
```

Queries reuse the matching boundary's registered results and read other time ranges from the original archives. Rebuilding an identical offline batch is safe. Use disjoint dates or variables to extend it. Conflicting labels are refused. Keep separate workspaces for revisions or different processing methods. Source tables and point cubes remain separate.

## Preview and confirm one download

Only use these commands if the [disclosure and transfer terms](../SECURITY.md) are acceptable. The lookup can disclose bounding boxes or source grid locations, dates and products. Polygon vertices and administrative attributes stay local. `--online` alone previews metadata. Add `--build` to obtain reviewable jobs.

```sh
grits --workspace districts query --region bay --start 2025-11-14 --end 2025-11-15 --variables ntl.a2 s3.lst era5.t2m --online --build
```

Review candidate counts, tile and track choices, reference sizes and limits. Use [the pinned producer setup](USAGE.md#build-and-register). Replace `JOB_ID` and `MIB` with one fresh ID and an approved positive integer cap. Refresh the plan after every registration. A different polygon with identical bounds still requires a new review.

```sh
grits --workspace districts query --region bay --start 2025-11-14 --end 2025-11-15 --variables ntl.a2 s3.lst era5.t2m --online --build --confirm JOB_ID --max-mib MIB
```

* S1, S2, HLS and Landsat use capped COG range reads. Their requested catalogue rectangle can contain scenes outside the polygon. Only selected centres contribute. Use whole UTC months for S1 and HLS. Choose `--tile` and `--track` when requested.
* NTL and S3 download the producer's complete tile or core files for each selected grid. ERA5 requests a rectangular node subset. Keep space for the raw files, verified native batch and cropped region. Check `regional.status` and `regional.batch`. If the crop fails after native registration, the native grid remains available for an offline build.
* One review allows up to 64 catalogue windows. Split large areas or dates. Each rectangular read, including its candidate margin, is limited to 8,388,608 cells. A monthly COG stack also has this total sample limit. The MiB cap covers product transfer, not local disk use or metadata. Read the [budget rules](USAGE.md#build-and-register).
* Use `db.online_plan(*args, build=True)` and `db.handoff(*args, build=True, job_id=reviewed_id, max_mib=approved_limit)` in Python. MCP can read a workspace and preview jobs only when configured. It cannot load an arbitrary boundary file, save a region or execute a build.

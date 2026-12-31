# Query a local data cube

[Home](../README.md) · [简体中文](USAGE.zh-CN.md) · [AI clients](AGENT.md) · [Shenzhen Bay methods](SHENZHEN.md)

## Choose tools

Use Python 3.12 and install the [client](../README.md#quick-start) once. The first four commands work offline. The fifth downloads software and dependencies. The last runs provider help.

```sh
grits tools
grits tools temperature
grits tools --source s2
grits install --profile optical
grits install s1 s2 --apply
grits run s2 -- --help
```

Choose IDs or a profile from `optical`, `thermal`, `urban`, `radar`, `forest`, `atmosphere`, `phenology` or `all`. Review the [pinned versions](../src/grits_agent/versions.json), requirements and licenses before applying the plan. For multiple entry points specify one, for example `grits run --command lidar-grits lidar -- --help`.

The plan lists the extras required by each workflow. AEF and NTL use `download`, PS uses `quad` and `scenes`, ERA5 uses `spatial`, S5P uses `export` and PhenoCam uses `earthdata`. AEF point and grid commands now have their spatial libraries. Installing these dependencies does not sign you in.

Each tool gets a separate environment under `~/.grits/providers/ID/` using the current Python interpreter. The folder name includes the full commit and any extras, for example `COMMIT+download`. Run `grits install aef --apply` again to upgrade an older base install. The client leaves that environment in place. It checks the new version and command files before reuse. Source revisions are pinned. Pip resolves dependencies during installation. If installation stops early, inspect and move only the incomplete folder before retrying. Provider commands can use accounts, write files and incur fees.

## Bring a table

Create a folder named `samples` containing `series.csv` with this **synthetic** example. It works with the base client.

```csv
variable,lon,lat,window_m,date,unit,support,valid,total,value,id
s1.vv,5,-2,90,2024-01-01,dB,monthly,4,9,,a
s1.vv,5,-2,90,2024-02-01,dB,monthly,8,9,0.0,b
s2.ndvi,5,-2,90,2024-02-08,1,scene,81,81,-0.3,c
```

```sh
grits init study
grits --workspace study catalog add table samples
grits --workspace study catalog list
grits --workspace study query --lon 5 --lat -2 --window-m 90 --start 2024-01-01 --end 2024-03-01 --variables s1.vv s2.ndvi --compare
```

February 2024 is the only common month. January has a rejected radar record and no optical record. The accepted radar value of zero is retained. Use `--coverage` for counts or omit both switches for records. Python exposes `compare`, `coverage` and `timeseries`.

* Use a product ID before the dot. Supply the exact WGS84 longitude, latitude and full width in metres. Matching uses the declared centre and width without any nearest-neighbour search.
* Dates are ISO UTC labels. Include the start and exclude the end. An ID distinguishes records on the same date. Keep support and unit constant per variable at one point.
* `valid` and `total` are integer counts. A blank value records a rejection after the producer's QC. Reported values must be finite with a positive valid count. The table retains the producer's threshold.
* Each workspace stores local paths in `.grits/`, one per input kind. Keep this directory private. Register trusted, stable files. Use a new workspace for conflicting versions. Tables and case files are limited to 32 MiB each.

Omit `--variables` for a point and date query across all registered variables. Supply the exact 90 m width for this table. Projected rasters default to the containing cell. S1 and S2 select a unique matching tile automatically. Ambiguous tiles or tracks produce `needs_selection` and choices. Specify `--tile` or `--track` and query again. A projected grid that misses part of the window gives `outside_grid`.

## Native grids

In a checkout, install optional readers in the client environment. The `native` extra provides the pinned S1/S2 reader and the raster stack for HLS. The `s5p` extra adds the S5P library. These readers are separate from provider command environments. Register the inputs you have, substituting their real paths.

```sh
python -m pip install ".[native,s5p]"
grits init cubes
grits --workspace cubes catalog add s1 S1_ROOT
grits --workspace cubes catalog add s2 S2_ROOT
grits --workspace cubes catalog add scl SCL_ROOT
grits --workspace cubes catalog add hls HLS_monthly.zarr
grits --workspace cubes catalog add s5p DATA/catalog/PLAN_ID.parquet
grits --workspace cubes catalog list
```

Use catalog roots for S1, S2 and SCL. For a relocated pair, pass `--old-roots OLD_S2 OLD_SCL` when adding `scl` after `s2`. Match the two published paths in `companion.json` exactly. Use the writer's Zarr, Xarray and numcodecs versions. The reader verifies the binding and files.

```sh
grits --workspace cubes query --lon 113.971149 --lat 22.527422 --window-m 270 --tile 49QHE --track 49QHE_ASCENDING_TK11 --start 2025-12-01 --end 2026-01-01 --variables s1.vv s1.vh s2.ndvi --coverage
```

| Variable | Reference and quality rule | Returned support |
| --- | --- | --- |
| `s1.vv`, `s1.vh` | Choose one MGRS tile and monthly track. Use the paired valid mask and finite dB. | First day labels the month |
| `s2.ndvi` | Paired 10 m red/NIR and 20 m SCL. Nearest SCL classes 4, 5 and 6. Apply scale and offset, exclude nodata and negative reflectance, require positive band sum. | UTC scene date |
| `hls.ndvi` | A 30 m monthly store with NDVI, valid_obs and data_source. Check observation threshold, source mask and NDVI range. | Existing monthly composite |
| `s5p.no2` | OFFL tropospheric column at one 0.01° centre cell regardless of width. Register the catalog file under its data root or a folder containing catalog.parquet. Keep valid zero and negative readings. | Per pass in mol m⁻² |

For projected rasters zero width means the containing cell. Other widths must span an odd number of cells up to 101 per side on each grid. The reader centres the square on the selected cell and refuses tile crossings. Check the reported bounds before comparing footprints. The median is reported when at least 80% of cells pass. Keep HLS monthly composites separate from the case's monthly summaries of individual scenes.

```python
from grits_agent import GRiTS

db = GRiTS("cubes")
point = db.point(113.971149, 22.527422, 270)
variables = ["s2.ndvi", "hls.ndvi"]
print(db.compare(point, "2017-01-01", "2026-01-01", variables, tile="49QHE"))
```

Shared and union months use accepted labels in the requested interval. A partial first month may exclude a label on day one. A missing input prevents reporting a multi-source intersection.

## Case exports

```sh
grits series --demo
grits series --demo --month 2025-12
grits series --input EXPORTS --overlap s2 hls
grits --workspace study catalog add case EXPORTS
grits --workspace study series --local --overlap s1 s2 ntl s3 era5 hls s5p
```

The first two commands are synthetic. The rest require trusted local exports, described in [case methods](SHENZHEN.md#run-the-example). The installed `grits shenzhen` uses only the two published flags.

| File | Input for the fixed case |
| --- | --- |
| `fine.json`, `landsat.json`, `context.json` | Output of the three [example exporters](../examples/shenzhen_bay) |
| `extra-qc.json` | Arrays `l30`, `s30`, `s5p` of objects with `sensor`, UTC `day`, `accepted`, `value`. HLS requires 65 of 81 cells. S5P uses one cell on days 1–5 in mol m⁻². Use null on rejection. |
| `planet.json` | Selected 2025 scenes with `date`, `pixels`, `usable`. At least 80% must be usable. |
| `lidar.json` | GEDI02_A, ATL08 or GLAH14 with `year` and `scene_rows`. Each row starts with a timezone-aware timestamp. Count distinct UTC days. |
| `phenocam.json` | Station snapshot with `snapshot`, `records`, `valid`, `scene_n`. A screened total of zero is a result. |

See `grits_agent.series.synthetic()` for the structures. The reducer combines HLS scene medians by month and scales S5P window medians to µmol m⁻². Recreating those reductions requires the local exports.

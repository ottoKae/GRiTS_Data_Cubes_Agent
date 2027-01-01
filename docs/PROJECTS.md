# GRiTS Project and Explorer

[Home](../README.md) · [简体中文](PROJECTS.zh-CN.md) · [Regional grids](REGIONS.md) · [Products and access](USAGE.md#online)

A project is one local workspace with a fixed region, UTC interval, variables and cumulative product budget. Use the CLI from a shell or import `Project` in an ordinary Python program. Neither route requires a language model, MCP, cloud agent or running server.

## Interactive Explorer

Install `.[regions]` in a Python 3.12 environment and start the local UI. The UI, CLI and ordinary Python scripts share the same projects, quality checks and product limits. All three work without an AI model.

```sh
grits explorer grits-projects
```

The browser opens automatically. New projects go in the first directory, which defaults to `grits-projects` under the current directory. Repeat `--catalog-root PATH` to add read-only folders. Use `--no-open` to print a private local link, or `--port` to choose a port. Keep the terminal open. Press Ctrl+C to stop the service.

### Local cubes

* Use **Add folder** to select a trusted project, native archive or parent folder. The picker uses Tk. Use `--catalog-root` if the picker is unavailable. Only the chosen locations and their immediate children are checked. A complete archive appears once.
* Select a project or registered named region for maps, playback, time series, a monthly QC calendar and CSV export. Point cubes show observations at the original coordinates. In an empty library you can create a synthetic five-year demo.
* Select a native archive, review its dates, tile or orbit, then choose a small area and **Build offline**. The original files stay in place. Pair S2 with its SCL companion. Catalogue entries describe metadata. Check actual observations for quality. For S1 and S2 archives install the `native` extra. Landsat, NTL and S3 each have a matching reader extra.
* **Download for this area** starts a separate project. To fill gaps in an existing project with remaining credit, open it as the writable folder or an immediate child and choose **Check gaps**. Synthetic projects stay offline.

### Download

1. Draw on the coordinate grid or current project preview, enter WGS84 bounds, or load a GeoJSON polygon. A collection lets you select an individual district. Maps are for orientation. **Online map** requests visible tiles from [OpenStreetMap](https://www.openstreetmap.org/copyright).
2. Select sources and variables. Both dates in the UI are inclusive UTC days. Explorer adds one day to the last date for the project's exclusive end. S1 and HLS downloads require whole calendar months. Expand the tile and track options if needed.
3. Set the cumulative project limit and choose **Search online**. Catalogue services can receive search bounds or tiles, dates and products. Check candidates, grids and dates. Range reads may have no advance size estimate. For more than 128 initial work units, narrow the interactive request or use the scripts below.
4. Prepare the selected independent tools, for example with `grits install s2 --apply`. Starting Explorer with `--allow-install` also offers separate confirmation for a pinned software installation. Software traffic is separate. For NTL or S3, also install the matching reader extra in the app's Python environment. Configure [product credentials](USAGE.md#online) locally.
5. Select jobs, set one limit across the selection and choose **Review download**. Only the final confirmation starts the transfer. Previews expire after 30 minutes and are single-use. Explorer rechecks the catalogue and remaining budget. For multiple jobs, **Stop after this job** preserves completed registrations.

Choose **View cube** to see the result. Closing a tab leaves the task running while the terminal stays open. Reopen and refresh the library for completed work. Check receipts and outstanding reservations before retrying. See [security and privacy](../SECURITY.md#interactive-explorer).

## Open your first map

Use Python 3.12. From a checkout run `python -m pip install ".[regions]"`, or install the package from [the README](../README.md#quick-start). The following commands run offline in an empty folder. The five years of synthetic S2, HLS and S1 labels illustrate gaps and quality checks. Keep the demo separate from real work.

```sh
grits project demo field
grits project status field
grits explore field
grits project series field --variable s2.ndvi --csv field/ndvi.csv
```

Select a variable and, where offered, a grid or orbit. Choose an observation on the curve or move with the arrow keys. The map, valid count and median follow that selection. The month strip can also select an empty month. The CSV button beside the variable selector exports the current series. The CLI exports all grids, with one row per observation. Both exports include the grid ID, CRS, step and step unit (degrees or metres). For a headless machine use `grits explore field --no-open` or `grits project report field --output field/grits-explorer.html`. Open the generated file in a browser. Reports are snapshots. Regenerate after a build and choose a new file name.

## Define a region once

For a fresh project, try a small WGS84 rectangle in Shenzhen Bay. The order is west, south, east, north. The example covers November 2025. The start is inclusive and the end is exclusive. This step makes no external request.

```sh
grits project init bay --bbox 113.9702 22.5269 113.9723 22.5280 --start 2025-11-01 --end 2025-12-01 --sources s2 hls --tile 49QHE --budget-mib 100
grits project plan bay
```

Replace the rectangle with `--geojson zone.geojson`, `--geojson districts.geojson --field code --admin 001` or `--region bay` in a workspace with a saved boundary. Properties are discarded. For explicit measurements replace `--sources` and its values with `--variables s2.ndvi s1.vv`. With S1, specify a matching tile and orbit such as `--tile 49QHE --track 49QHE_ASCENDING_TK11` when required. Use complete UTC months for S1 and HLS transfers.

| Source | Default keys | Native support |
| --- | --- | --- |
| `s1` | `s1.vv s1.vh` | Monthly RTC, one orbit per series |
| `s2` | `s2.ndvi` | L2A scene with SCL |
| `hls` | `hls.ndvi` | Monthly reflectance composite |
| `landsat` | `landsat.ndvi` | Collection 2 L2 scene |
| `ntl` | `ntl.a2` | Daily radiance, 10° file tile |
| `s3` | `s3.lst` | Surface temperature by pass and phase, 1° source cell |
| `era5` | `era5.t2m` | 2 m air temperature, hourly nodes |

One-off point and window queries remain available through [`grits query`](USAGE.md). The seven project sources cover a subset of the 12 tool profiles. A checked catalogue, a working reader, and a downloadable product are different capabilities.

## Download without AI

**1. Review software and access.** Use `grits install s2` to inspect a pin and `grits install s2 --apply` to install that producer in an independent environment. Install only your selected producers. S2 reads public HTTPS assets. S1, HLS and Black Marble need Earthdata access. For NTL and S3 regional reads also install the corresponding reader extras. Check [provider setup, credentials and limits](USAGE.md#build-and-register) and [point product access](USAGE.md#point-cube). Keep credentials out of YAML, prompts, scripts and logs.

**2. Check metadata.** Use the online option only if the public services may receive the selected bounding boxes or grid locations, dates and products. It saves a private preview. Check the source, scope, dates, number of candidates, provider status, size basis and any minimum limit. Check `incomplete_jobs` and `jobs_for_review` separately. A partial lookup has no total transfer estimate. A reference size for a full scene can differ greatly from a range read.

```sh
grits project plan bay --online
```

**3. Authorize an exact job.** Replace `JOB_ID` with one reviewed ID. The example allows at most 32 MiB for that call. The client rechecks inventory, product revisions, geometry and candidates before running the producer. After verification it registers Zarr v3 and Parquet locally. Refresh the preview after a registration or configuration change. There is no automatic approval.

```sh
grits project download bay --confirm JOB_ID --max-mib 32
grits project status bay
grits explore bay
```

**Plain Python.** Use the same project in a notebook, batch program or the [standalone example](../examples/project_download.py). Run the online step only after deciding to disclose the search parameters. Inspect each job before the separate confirmation call.

```python
from grits_agent import Project

p = Project("bay")
preview = p.plan(online=True)
for job in preview["jobs"]:
    print(job.get("job_id"), job["source"], job["status"], job.get("estimated_bytes"))
    print(job["scope"], job.get("minimum_mib"), job.get("next"))
```

```python
approved_id = input("Reviewed job ID: ").strip()
receipt = p.download(approved_id, max_mib=32)
print(receipt["budget"])
print(p.series("s2.ndvi")[:1])
print(p.report())
```

Or run the example from a checkout. The first line stays local. The next two steps perform the same preview and confirmation as above. Choose one route for a given job.

```sh
python examples/project_download.py bay
python examples/project_download.py bay --online
python examples/project_download.py bay --confirm JOB_ID --max-mib 32
```

## Resume, update and check the result

For existing archives, [register the input directories](REGIONS.md#build-from-existing-archives) in the project workspace. Use `grits --workspace bay catalog add …` for each reader. Saved inputs stay in place. Only the selected spatial subsets are materialized. Use a short local path on Windows, particularly for native producer tasks.

```sh
grits project build bay
grits project update bay --end 2026-01-01
grits project status bay
grits project series bay --csv bay/observations.csv
```

In Python use `p.build()`, `p.update(end="2026-01-01")`, `p.status()` and `p.series(csv_path="bay/observations.csv")`. The equivalent constructor for a **new** folder is shown below.

```python
from grits_agent import GRiTS, Project

p = Project.create(
    "bay-python", GRiTS.bbox(113.9702, 22.5269, 113.9723, 22.5280),
    "2025-11-01", "2025-12-01", sources=["s2", "hls"], tile="49QHE", budget_mib=100
)
print(p.plan()["tasks"])
```

* `plan` checks local inputs as well as registered results. `status` counts registered observations only. A previous online preview is dated and can go stale.
* `build` resumes at verified local checkpoints. `update` rescans inputs, including late arrivals. It can extend the exclusive end, even if the new interval is empty. Neither command downloads data. If a stored observation conflicts with a new value, inspect the input versions and keep them in separate projects.
* Work is partitioned by product, time and, for large regions, geographic sections. S3 and ERA5 use monthly intervals. Other sources use calendar years. Keep the source tile, orbit, processing, day/night phase and region section separate. A section median cannot be averaged into a whole-region median.
* Explorer keeps every time label. Maps use a common display scale per variable and may show only selected dates and a stride of native pixels. Empty months and failed medians stay blank. The stored arrays retain their original resolution. Monthly coverage counts a month once if any matching grid has a value. For hourly completeness check `labelled_hours` against `expected_hours`. Annual composites have one time label per product year.
* `budget_mib` in `project.yaml` defaults to zero. Set it explicitly before a new preview. Multiple distinct IDs can share one `--max-mib` or `p.download(ids, max_mib=...)` limit. Earlier successful jobs stay registered if a later job becomes stale or fails. Review a fresh plan before retrying. The ledger under `.grits/` reserves each cap before transfer and accounts for verified bytes or producer reservations. Unknown use stays reserved. Only whole MiB can be authorized. The ledger covers product transfers through this workspace, including direct confirmed queries. Metadata, software installation, disk usage, separate provider commands and billing are outside this limit.
* Keep `project.yaml`, the entire `.grits/` tree, CSV files and HTML reports private. They can contain locations and values. Back them up together. An offline snapshot embeds its own map information. See [security and privacy](../SECURITY.md).

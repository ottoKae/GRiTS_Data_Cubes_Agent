# Query a local data cube

[Home](../README.md) · [简体中文](USAGE.zh-CN.md) · [AI clients](AGENT.md) · [Shenzhen Bay methods](SHENZHEN.md) · [Regional cubes](REGIONS.md) · [Projects and Explorer](PROJECTS.md)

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

## Update installed tools

Each producer publishes independently. The Agent ships one [reviewed set of revisions](../src/grits_agent/versions.json). Upgrade the Agent in your Python environment first, keeping your chosen extras such as `[agent,landsat,ntl,s3,era5]` in the package name. The last line below installs software. Run it only after reviewing the preview.

```sh
python -m pip install --upgrade "grits-data-cubes-agent @ https://github.com/ottoKae/GRiTS_Data_Cubes_Agent/archive/refs/heads/main.zip"
grits update
grits update --profile thermal
grits update --profile thermal --apply
```

`grits update` and Python's `GRiTS.updates()` compare local environment names, markers and command files against the bundled revisions offline. They do not execute providers or check for newer commits. Choose specific IDs, a profile or all tools by default.

| State | Effect of `--apply` |
| --- | --- |
| `current` | Keep the matching environment. `grits run` verifies the installed package version before execution. |
| `change_required` | Install the selected revision and extras alongside prior environments. |
| `not_installed` | Skip it. Use `grits install ID --apply` for first use. |
| `incomplete` | Stop before changing the selected tools. Inspect the target folder and move an incomplete install aside before retrying. |

An update follows the Agent's pins, even when they select an older version. It leaves checkout branches, unrelated environments and data cubes in place. For reproducibility, keep the Agent commit, the plan and your dependency versions. Reinstall the earlier Agent with the same extras to select its previous pins. [Maintainer workflow](specification/README.md#review-provider-updates)

**Check archive compatibility separately.** For paired S2 and SCL inputs, `catalog list` exposes `reader_issues`. A `reader_version_mismatch` in this report or `query --plan` identifies the required and installed Zarr, Xarray and numcodecs versions that differ. A null version is missing or cannot be displayed safely. Verify the SCL producer record and use its tested environment or a separate compatible environment. The original reader still checks bindings and artifact integrity. No search is proposed for a blocked input.

## Plan a search

An initialized empty workspace is enough to preview a request. This example checks nine years at one Shenzhen Bay coordinate. It does not use the published S2/HLS flags as local measurements.

```sh
grits init study-plan
grits --workspace study-plan query --lon 113.971149 --lat 22.527422 --start 2017-01-01 --end 2026-01-01 --variables landsat.ndvi ntl.a2 s3.lst era5.t2m --plan
```

On an empty workspace, each variable reports `missing_input` and `check_registration`. The basis is `request_only`. The 108 calendar months, 3,287 days and 78,888 hours describe the request. No remote availability has been checked.

**Check existing holdings first.** Replace the path placeholders below. Discovery examines a selected archive or its immediate children. It never registers a path or searches recursively. It recognises native input signatures and the table header. Parquet metadata requires `pyarrow`. Confirm each candidate and explicitly register the correct version, including any [additional batches](#one-point-four-sources). Repeat the same query.

```sh
grits catalog discover ARCHIVE
grits catalog discover DATA_FOLDER --children
grits --workspace study-plan catalog add ntl A2_BATCH
grits --workspace study-plan catalog list
```

`catalog list` separates registered inputs, local `variables` and all `plannable` keys. In Python, use `GRiTS.discover(path)`, `client.inventory()` and `client.acquisition_plan(point, start, end, variables)`. Omitting the variable list selects only local variables. Name missing variables explicitly to plan for them.

| Time bin | Interpretation of an empty bin |
| --- | --- |
| ERA5 hour, A1/A2 day | No local label for this UTC hour or day. |
| S1 and HLS month label | No first-of-month label in the requested interval. |
| A3 full month, A4 full year | No label in a complete calendar period. Ignore partial calendar edges when assessing gaps. Keep the actual composite bounds when interpreting records. |
| S2, Landsat, S3 and S5P scene month | No local record for the selected point in the requested part of this month. Search for candidates without inferring a scene count. |

`accepted_bins` have at least one accepted value, including zero. `qc_only_bins` contain records but none passed. Only `empty_bins` can lead to a search. A `pass` describes returned records. Empty time bins can still exist when every record passes. Tables and series explicitly marked synthetic never generate searches. Resolve ambiguous selections, unavailable inputs or a missing SCL layer first. Check `outside_grid` against the selected tile, track and footprint. The offline planner skips temporal counts and searches for that variable.

`searches` groups matching products and time windows, using UTC `[start, end_exclusive)`. Each entry gives a provider revision, access requirements and a help command. These windows are provisional. Check the source catalogue, date conventions, area, access, volume and fees before approving any download. The offline planner does not contact providers, estimate charges, run commands or modify data. After a producer builds a new batch, register the intended set in a fresh workspace and repeat the check.

## Online

**Start with a point, UTC dates and explicit variable keys.** `--plan` stays offline. `--online` checks the same registrations, then sends the requested product and missing intervals to public catalogues. Depending on the service, it also sends the point or the surrounding cell. Use zero width for a point. For a [regional request](REGIONS.md) a catalogue can receive the search bounds. For sensitive locations keep the query offline. No account is needed for this metadata check.

```sh
grits init study
grits --workspace study catalog list
grits --workspace study query --lon 113.971149 --lat 22.527422 --start 2025-12-01 --end 2026-01-01 --variables ntl.a2 s3.lst era5.t2m --online
```

If you have local cubes, [register them first](#plan-a-search). An empty workspace checks the requested period only. It cannot establish that no files exist elsewhere. The planner skips QC-only bins, tables, synthetic series and blocked readers. For NTL, S3, ERA5 or S5P outside a registered grid it can check a new location, marked `outside_registered_grid`. A scene month with one record is occupied. This check cannot find every missing pass inside it.

### Read the result

`series` describes local evidence. `searches` shows the proposed windows, access requirements and pinned commits. `jobs` describes the online check for each product and window. Identical requests such as red and NDVI for the same Landsat product share a search. S1 and HLS split at year boundaries to preserve the requested months. The table describes the default handoff. To automate construction, see [Build and register](#build-and-register).

| Tool | Public lookup and size basis | What one confirmation does |
| --- | --- | --- |
| NTL | [NASA CMR](https://cmr.earthdata.nasa.gov/search/site/docs/search/api.html), VNP46A1–A4 collection 002. HDF5 files for the native 10° tile | Fetch the listed files through Earthdata Cloud using the provider’s local netrc credentials and byte limit |
| S3 | [Planetary Computer](https://planetarycomputer.microsoft.com/docs/quickstarts/reading-stac/), NTC products intersecting the 1° cell. Five core files per product | Recreate the inventory, compare names, sizes and checksums, then run a capped download |
| S1 | NASA CMR, OPERA RTC bursts covering the point, VV + VH TIFFs | Check a monthly tile config with `doctor`. Tile processing can read additional bursts |
| S2 | [Earth Search](https://earth-search.aws.element84.com/v1/collections/sentinel-2-c1-l2a), red, NIR and SCL assets | Validate the spectral pipeline offline. The reader still needs its separately published SCL companion |
| HLS | NASA CMR, complete L30 and S30 v2 granules | Search scenes for one tile. Selected bands may transfer fewer bytes |
| Landsat | Planetary Computer, C2 L2 or MSS L1. Decoded full-scene reference planes only | Fetch grid metadata and freeze a tile manifest. COG ranges and compression determine actual transfer |
| ERA5 | [NCAR GDEX](https://gdex.ucar.edu/datasets/d633000/), global monthly surface files. Hours refer to file intervals | Plan a small NCSS subset around the point. The global file size does not measure the subset |
| S5P | [Copernicus Data Space](https://documentation.dataspace.copernicus.eu/APIs/OData.html), OFFL NO₂ L2 passes. `reference_only` even with zero hits | Use the configured Earth Engine project for [L3 inventory](https://developers.google.com/earth-engine/datasets/catalog/COPERNICUS_S5P_OFFL_L3_NO2). This consumes project quota. Review `plan/plan.json` and its separate native ID |

* `candidates` counts catalogue items. `distinct_dates` counts their UTC start dates. For ERA5 use `candidate_hours` by variable. Shorten the interval or select a subset of variables if the files cover only part of the request. A match does not guarantee a valid pixel. `no_matches` applies only to the filters and period checked. An `incomplete` job has no count or confirmation ID. Retry with a smaller interval if needed. A request accepts up to 64 search windows and each paged lookup reads up to 64 pages.
* For native satellite products, `candidate_bins` and `unmatched_bins` use the same units as the local check. `unmatched_windows` lists the first 12 gaps with no catalogue candidate and `additional_windows` gives the remaining count. The S5P proxy cannot establish L3 gaps.
* `known_bytes` sums items with a catalogue size for the stated assets. `estimated_bytes` is `null` when the total is unknown or no lookup ran. Keep `reference_bytes` separate. Transfer overhead, retries, build space and fees are outside these figures. `estimated_cost` stays `null`.
* Where tiles overlap, `tile_options` gives counts and bytes for each choice. The selected transfer estimate stays unknown until you choose. Repeat with `--tile 49QHE`, for example. Default S1 and Landsat handoffs require an MGRS tile. For multiple S1 orbits choose an offered direction and number, e.g. `--track 49QHE_ASCENDING_TK11`. Verify the selected tile covers the point. Full-tile plans may include more than the point lookup. Complete the last calendar month before handing off S1 or HLS.

### Confirm one job

Review `source`, `revision`, dates, grid, `size_basis`, `action` and any `provider_args`. Verify access rights and charges. The lookup can use local readers to check coverage. It never installs software or transfers product data. If needed, [install just that tool](#choose-tools). To approve, repeat the same query with `--confirm JOB_ID`. Use the exact ID from the reviewed job. For `action=download` also set `--max-mib` to your own positive limit, at least `minimum_mib`. One MiB is 1,048,576 bytes. Each job has its own product transfer budget.

The example below **can download real files** once both placeholders are replaced. Use it only for a reviewed NTL or S3 job from the query above.

```sh
grits --workspace study query --lon 113.971149 --lat 22.527422 --start 2025-12-01 --end 2026-01-01 --variables ntl.a2 s3.lst era5.t2m --online --confirm JOB_ID --max-mib LIMIT
```

For the six default planning actions omit `--max-mib`. `prepared` means the native step finished. Inspect its output and the proposed `after_review` arguments before running any further command with `grits run ID -- ...` from the job directory. No other step runs automatically. S5P needs the native plan ID for its download.

The Agent rebuilds the plan and checks the selected job against the workspace, local evidence, parameters, provider revision and live file list. A changed job needs fresh approval. It never executes saved JSON. Each job uses a new `.grits/requests/JOB_ID/` with a private review, step logs and a success receipt. An existing directory blocks replay. Check partial transfers and the provider's resume rules before retrying. For completed NTL or S3 downloads use the offline build command below.

```python
from grits_agent import GRiTS

db = GRiTS("study")
point = db.point(113.971149, 22.527422)
variables = ["ntl.a2", "s3.lst", "era5.t2m"]
plan = db.online_plan(point, "2025-12-01", "2026-01-01", variables)
for job in plan["jobs"]:
    print(job["source"], job["status"], job["estimated_bytes"], job.get("job_id"))
```

After human review, Python callers can repeat the arguments with `db.handoff(..., job_id=reviewed_id, max_mib=approved_limit)` for one bounded transfer. Keep confirmation out of unattended loops. The [optional MCP tool](AGENT.md#online) only returns plans.

## Build and register

**Working with a region?** See [rectangles, administrative features and GeoJSON](REGIONS.md). A boundary replaces the coordinate arguments. Use `--build` alone to subset registered grids offline. The examples below select a point.

Use `--online --build` to plan a point series or gridded archive. Set the width to zero. **A coordinate selects the grid.** A native batch can contain many more cells than the selected point. The Agent preserves the three producers’ own Zarr v3 stores, Parquet catalogues and provenance.

| Job | Product coverage | Verification before registration |
| --- | --- | --- |
| NTL · `ntl.a1` to `ntl.a4` | One 10° Black Marble tile at 15″. A1 and A2 are daily, A3 monthly and A4 annual. Use complete periods for composites. | Rebuild and replay the HDF5 inputs and check the catalogue and time labels. Requires [Earthdata Login](https://urs.earthdata.nasa.gov/) and the provider’s local [netrc](https://urs.earthdata.nasa.gov/documentation/for_users/data_access/curl_and_wget). |
| S3 · `s3.lst` | Five SLSTR core files per NTC product intersecting the 1° cell. Retain native measurements and a 0.01° LST grid in K. | Reconcile the inventory and checksums, then replay all overpasses. Uncovered cells and rejected measurements remain distinct. |
| ERA5 · `t2m`, `d2m`, `u10`, `v10`, `sp`, `msl` with the `era5.` prefix | One NCAR GDEX NCSS subset on the native 0.25° grid. Read the nearest node by UTC hour. | Check source identities, product manifests and complete hourly axes for every variable. A missing hour prevents registration. A non-finite value stays null. |

**1. Preview one day.** Use an initialized private workspace on a filesystem with hard links. Keep Windows paths short. S3 limits the batch path including `cube` to 158 UTF-16 code units. Check disk space for raw files, staging and the finished cube.

```sh
grits --workspace study query --lon 113.971149 --lat 22.527422 --start 2025-11-14 --end 2025-11-15 --variables ntl.a2 s3.lst era5.t2m --online --build
```

Review a single `build_native_cube` job. NTL and ERA5 split at year boundaries. ERA5 requests at most a month per variable at a time, serially. Allow at least a minute per successful NCSS request. Its `reference_bytes` describes the global monthly source. The subset size remains unknown until transfer. Only complete source windows receive a job ID.

**2. Install the selected provider** if needed. For example, `grits install era5 --apply` downloads software into its own environment. NTL and S3 use `ntl` and `s3`. The base client can reuse those readers when its own optional libraries are absent.

**3. Approve one job.** Replace `JOB_ID` and `MIB` only after checking access, coverage, storage, quotas and costs. **The next command transfers product data.** Use the exact preview arguments. A changed local inventory or catalogue requires a fresh preview.

```sh
grits --workspace study query --lon 113.971149 --lat 22.527422 --start 2025-11-14 --end 2025-11-15 --variables ntl.a2 s3.lst era5.t2m --online --build --confirm JOB_ID --max-mib MIB
```

Use an integer of at least `minimum_mib`. NTL reports `transferred_bytes`. S3 reports `reserved_bytes` for product requests. ERA5 reports product chunks written across the job in `transferred_bytes`. It needs at least 2 MiB and holds one 1 MiB chunk in reserve. A job can stop before reaching the specified limit. Catalogue pages, authentication, protocol overhead, disk use and separate jobs have their own costs.

**4. Read offline.** Only `status=registered` means the batch passed verification. Read the same point or another cell within the archive. Remove `--coverage` for values. Use `--compare` for overlapping accepted months. Registration does not imply every value passed QC.

```sh
grits --workspace study catalog list
grits --workspace study query --lon 113.971149 --lat 22.527422 --start 2025-11-14 --end 2025-11-15 --variables ntl.a2 s3.lst era5.t2m --coverage
```

For all seven sources, use whole UTC months and select one S1 track. The four [point products](#point-cube) use `build_point_cube` and remain tied to the exact coordinate. S5P has a separate inventory workflow.

```sh
grits --workspace study query --lon 113.971149 --lat 22.527422 --start 2025-11-01 --end 2025-12-01 --variables s1.vv s1.vh s2.ndvi hls.ndvi landsat.red landsat.ndvi ntl.a2 s3.lst era5.t2m --tile 49QHE --track 49QHE_ASCENDING_TK11 --online --build
```

**Finish an existing download without network access.** Run `grits --workspace study catalog build JOB_ID` or `db.build(job_id)` on a completed Agent NTL or S3 download, or an ERA5 plan with verified local subsets or products. Keep the original inventory, raw files, provider receipts and matching software revision. An older NTL job must fit one calendar year. An incomplete transfer needs separate review. This command never starts or resumes a transfer.

Work is retained in `.grits/requests/JOB_ID/`. NTL and S3 write `cube/` and ERA5 writes `data/`. `receipt.json` records the handoff. `registration.json` records verification and checksums. The index under `.grits/batches/` becomes visible only after verification. Repeating `catalog build` on a registered job checks its digest. Additional batches leave manual registrations in place. Do not register the same observations twice.

In Python pass `build=True` to both `db.online_plan(...)` and `db.handoff(..., job_id=reviewed_id, max_mib=approved_limit)`. Use `db.timeseries(...)` after registration. Keep `point_cube=True` for a point-only preview. The two options are mutually exclusive.

## Point cube

Use this path for a **single WGS84 coordinate**. Keep the default width of zero. Each product contributes the native cell containing that point. Cell boundaries and observation times can differ, even at the same nominal resolution. Use the regular provider workflow above for larger windows or tiles.

**1. Preview without fetching pixels.** This sends the point, date range and product choices to the public catalogues. UTC dates include the start and exclude the end. S1 and HLS require complete calendar months. The example selects one tile and one S1 orbit. Omit the track to review the available orbits.

```sh
grits init study
grits --workspace study query --lon 113.971149 --lat 22.527422 --start 2025-11-01 --end 2025-12-01 --variables s1.vv s1.vh s2.ndvi hls.ndvi landsat.red landsat.ndvi --tile 49QHE --track 49QHE_ASCENDING_TK11 --online --point-cube
```

Choose one `action=build_point_cube` job. Check `source`, dates, `tile`, `track`, `bands`, `asset_count`, `requires` and `revision`. Landsat uses the original scene grid and needs no tile selection. For S2 or HLS overlap, select one offered tile. A catalogue match says nothing about clouds at the point.

**2. Authorize one transfer.** Install only the selected tool in its own environment. For example, `grits install hls --apply` installs the HLS software. S1 and HLS need [NASA Earthdata Login](https://urs.earthdata.nasa.gov/) and a local [netrc entry](https://urs.earthdata.nasa.gov/documentation/for_users/data_access/curl_and_wget) for `urs.earthdata.nasa.gov`. Use `~/.netrc` or an absolute local path in `NETRC`. Windows also supports `_netrc`. S2 uses public HTTPS. The Landsat tool requests temporary [Planetary Computer access](https://planetarycomputer.microsoft.com/docs/concepts/sas/). Keep credentials out of prompts and commands.

Replace `JOB_ID` with the reviewed identifier and `MIB` with your positive integer limit. **This command downloads product data.** Review each additional job separately. A changed catalogue or local inventory can require a new preview.

```sh
grits --workspace study query --lon 113.971149 --lat 22.527422 --start 2025-11-01 --end 2025-12-01 --variables s1.vv s1.vh s2.ndvi hls.ndvi landsat.red landsat.ndvi --tile 49QHE --track 49QHE_ASCENDING_TK11 --online --point-cube --confirm JOB_ID --max-mib MIB
```

The worker reads compressed GeoTIFF blocks covering the point. `estimated_bytes=null` means block sizes are unknown. `reference_bytes` describes the catalogue assets or decoded planes. One limit covers all requested product ranges, including headers inside the TIFFs and all quality layers. Catalogue traffic, login, signing, network overhead and any new attempt have separate costs. There is no automatic retry or whole-file fallback. The cap applies to one job. Track cumulative usage separately.

| Output | Cell, time and quality rule |
| --- | --- |
| `s1.vv`, `s1.vh` | OPERA RTC, 30 m. Keep finite, positive VV/VH pairs on one orbit. Take the monthly median of linear burst samples per polarization, then convert to dB. |
| `s2.ndvi` | L2A at 10 m per scene. Scale B04 and B08 using the catalogue. Require nonnegative, non-fill values and a covering 20 m SCL cell in classes 4, 5 or 6. |
| `hls.ndvi` | L30 and S30 at 30 m. Drop fill and Fmask bits 1, 2 and 3. Require at least three valid pairs per month. Form NDVI from median red (B04) and NIR (L30 B05 or S30 B8A). |
| `landsat.red`, `landsat.ndvi` | Collection 2 L2, 30 m per scene. Exclude fill, QA_PIXEL bits 0–5 and nonzero QA_RADSAT. Keep scaled reflectance in [0, 1]. |
| `landsat.mss_red_dn` | MSS L1, 60 m per scene. Keep red DN separately. Exclude fill and nonzero QA_RADSAT. |

NDVI requires a positive denominator. Monthly labels use the first UTC day of the month. The point calculation uses original product cells and can differ from a resampled tile mosaic.

**3. Read the registered cube offline.** After `status=registered`, omit the online flags. Once two or more sources are registered, compare their accepted months. The last command checks all six example variables, so missing inputs stay visible.

```sh
grits --workspace study catalog list
grits --workspace study query --lon 113.971149 --lat 22.527422 --start 2025-11-01 --end 2025-12-01 --coverage
grits --workspace study query --lon 113.971149 --lat 22.527422 --start 2025-11-01 --end 2025-12-01 --variables s1.vv s1.vh s2.ndvi hls.ndvi landsat.red landsat.ndvi --tile 49QHE --track 49QHE_ASCENDING_TK11 --compare
```

Remove `--coverage` to inspect the values and `cells`. Use the exact same coordinates. QC failures have `value=null` and count as observed labels. Gap planning works by month for these sources. One scene in a month does not establish complete scene coverage. Use a narrower date range to check other scene dates.

Each job writes a separate `.grits/requests/JOB_ID/cube.zarr` in Zarr v3. Arrays use `(time, lat, lon)` with one requested position, units and a `_valid` mask. The `observations` group holds raw cell values and acquisition times. Root attributes link scene IDs, cell grids, calibration, QC rules, revision and series. Monthly arrays include observation and contributing counts. The worker reads back the arrays before the Agent publishes a registration in `.grits/points/`. Local queries verify the cube digest and read the series from metadata. Keep the workspace private on a filesystem supporting hard links.

If the transfer stops, inspect the private `review.json` and `transfer.json` under `.grits/requests/`. A failed worker leaves a separate failed attempt without a registration. Review the remaining allowance before confirming again. Successful cubes remain separate and appear together in a query. Existing native registrations stay intact. Avoid duplicate labels from different archives in the same workspace.

Python uses `point_cube=True` on both `db.online_plan(...)` and `db.handoff(..., job_id=reviewed_id, max_mib=approved_limit)`. Use ordinary `db.timeseries(...)` or `db.compare(...)` after registration. MCP exposes previews and reads only.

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
* Each workspace stores local paths in `.grits/`, one manual registration per input kind alongside separate automatic batches. Keep this directory private. Register trusted, stable files. Use a new workspace for conflicting versions. Tables and case files are limited to 32 MiB each.

Omit `--variables` for a point and date query across all registered variables. Supply the exact 90 m width for this table. Projected rasters default to the containing cell. S1 and S2 select a unique matching tile automatically. Ambiguous tiles or tracks produce `needs_selection` and choices. Specify `--tile` or `--track` and query again. A projected grid that misses part of the window gives `outside_grid`.

## One point, four sources

Start with trusted **local** archives built by the individual tools. The client reads each in place. Replace the four path placeholders below. Install only the extras you need. The ERA5 reader opens surface Zarr subsets directly and needs no download client.

```sh
python -m pip install "grits-data-cubes-agent[landsat,ntl,s3,era5] @ https://github.com/ottoKae/GRiTS_Data_Cubes_Agent/archive/refs/heads/main.zip"
grits init cubes
grits --workspace cubes catalog add landsat TILE_DIRECTORY
grits --workspace cubes catalog add ntl A2_BATCH
grits --workspace cubes catalog add s3 SLSTR_BATCH
grits --workspace cubes catalog add era5 ERA5_ROOT
grits --workspace cubes catalog list
grits --workspace cubes query --lon 113.971149 --lat 22.527422 --start 2025-12-01 --end 2026-01-01 --variables landsat.ndvi ntl.a2 s3.lst era5.t2m --coverage
```

Check the variable names in `catalog list`. Omit `--variables` and its list to use all available keys. With no width the same WGS84 point selects one cell or node per source. For this example the selected ERA5 node is 114° E, 22.5° N. The input dates are UTC labels in `[start, end)`. The measurements come from your workspace. The public Shenzhen Bay case has a separate sampling calendar and supplies no native cubes.

| Input | What to register | Variable and time support |
| --- | --- | --- |
| `landsat` | One MGRS tile directory with `tm-l2/30m.zarr`, `etm-l2/30m.zarr`, `oli-l2/30m.zarr` or `mss-l1/60m.zarr`, or a single such store. Keep the adjacent commit ledger and referenced provenance. Use a completed snapshot. | `landsat.red` and `landsat.ndvi` per L2 scene, dimensionless. `landsat.mss_red_dn` returns L1 red DN at the centre cell. |
| `ntl` | NTL-GRiTS native v3 batch with `catalog.parquet` and `hNNvNN/cube.zarr`. Each batch has one VNP46 Collection 002 product. | `ntl.a1` daily at-sensor, `ntl.a2` daily BRDF-corrected, `ntl.a3` monthly and `ntl.a4` annual radiance, in nW cm⁻² sr⁻¹. Check the actual `period_start` and `period_end_exclusive`. |
| `s3` | S3-GRiTS LST v2 batch with `catalog.parquet` and `cube.zarr`. | `s3.lst` in K on the 0.01° target grid. Each pass carries phase, satellite and available uncertainty in K. The pass start determines selection. The point timestamp can differ. |
| `era5` | ERA5-GRiTS root with `catalog.parquet` and its surface analysis stores inside the root. | Hourly `era5.t2m` and `era5.d2m` in K, `era5.u10` and `era5.v10` in m s⁻¹, `era5.sp` and `era5.msl` in Pa. |

For multiple manual NTL, S3 or ERA5 batches use `--also` **during the initial registration**. Python accepts `db.add("ntl", first, also=[second])`. At a shared location the client rejects duplicate periods, passes or ERA5 hours, incompatible grids and mixtures of simulated and observed S3 batches.

```sh
grits --workspace cubes catalog add ntl A2_2024 --also A2_2025 --also A3_2025
grits --workspace cubes catalog add s3 PASS_BATCH_1 --also PASS_BATCH_2
grits --workspace cubes catalog add era5 ERA5_2024 --also ERA5_2025
```

```python
from grits_agent import GRiTS

db = GRiTS("cubes")
point = db.point(113.971149, 22.527422)
dates = ("2025-12-01", "2026-01-01")
variables = ["landsat.ndvi", "ntl.a2", "s3.lst", "era5.t2m"]

print(db.coverage(point, *dates, variables)["series"])
print(db.compare(point, *dates, variables))
for key, series in db.timeseries(point, *dates, variables)["series"].items():
    print(key, series["status"], series.get("unit"), series.get("records", [])[:2])
```

### Read the results

* **Landsat.** Select the native cells in column, row order. Require stored presence and validity for the measurement and both QA bands. Require `QA_RADSAT = 0`. For L2, clear bits 0–5 of `QA_PIXEL` are required. Apply scale and offset first and keep reflectances in [0, 1]. Compute each cell's NDVI with a positive NIR plus red denominator before taking the window median. For MSS, exclude fill using bit 0. Its DN has no cloud-free or reflectance guarantee. [USGS quality bands](https://www.usgs.gov/landsat-missions/landsat-collection-2-quality-assessment-bands)
* **Night lights.** Select the containing 15″ cell. A1 and A2 require finite nonnegative radiance, confident clear night, at least medium mask quality, and no shadow, cirrus or snow/ice flags. A1 requires `QF_DNB = 0`. A2 requires mandatory QA and snow flags of zero and uses the direct retrieval only. A3 and A4 use the snow-free all-angle composite with quality zero and a positive non-fill count. Select by the product label. An annual record contributes only its label month in `compare`. [NASA Black Marble](https://viirsland.gsfc.nasa.gov/Products/NASA/BlackMarble.html)
* **SLSTR.** `uncovered` counts passes that missed the cell. A covered cell failing the producer's valid mask returns a null value. Inspect `synthetic`, `phase` and `uncertainty_k` before interpretation.
* **ERA5.** Find the nearest global 0.25° node, then require that node in the archive. Ties favor the lowest global row then column. `missing_hours` counts absent UTC hours out of `expected_hours`. A stored nonfinite reading counts as rejected. Duplicate hours are an error. The client never fills missing observations.

`--coverage` returns counts without the records. For the accepted UTC label months, `--compare` reports `shared` and `union`. A month can qualify with one accepted label per source even when observation dates differ or many hours are missing. A partial date interval may exclude a composite labeled on the first of the month. S3 surface temperature and ERA5 2 m air temperature represent distinct quantities.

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

For S1, S2, HLS and Landsat L2, zero width means the containing cell. Other widths must span an odd number of cells up to 101 per side on each grid. The reader centres the square on the selected cell and refuses tile crossings. Check the reported bounds before comparing footprints. The median is reported when at least 80% of cells pass. Keep HLS monthly composites separate from the case's monthly summaries of individual scenes.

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

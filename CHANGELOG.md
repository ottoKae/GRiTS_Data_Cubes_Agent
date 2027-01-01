# Changes

## 0.1.0rc10

* Add [interactive Explorer](docs/PROJECTS.md#interactive-explorer). Browse local projects, named regions, point observations and compatible native archives. Open additional read-only folders without moving data.
* Draw a rectangle or import a polygon, preview online catalogues and confirm selected jobs under a shared limit. Registered results open in the same library. A stop request takes effect between jobs.
* Share map playback, quality states, monthly coverage and CSV export between the live UI and the portable `grits explore` snapshot. Keep the local service separate from the read-only MCP interface.

## 0.1.0rc9

* Create a [local project](docs/PROJECTS.md) with a saved region, UTC dates, variables and a cumulative transfer budget. Python and the CLI can check inventory, preview catalogues, confirm jobs, build, resume and update without an AI host.
* Add [GRiTS Explorer](docs/PROJECTS.md#open-your-first-map), a self-contained bilingual HTML snapshot with native-grid previews, observation values, QC, monthly coverage and CSV export. Include an offline five-year synthetic demo.
* Keep MCP optional and read-only. A connected project exposes `project_status` with coverage counts and budget summaries. Add an AI-free installation and Explorer smoke test to each client platform.

## 0.1.0rc8

* Add [regional cubes](docs/REGIONS.md) for S1, S2, HLS, Landsat, Black Marble, S3 and ERA5. Select a rectangle, administrative feature, Polygon or MultiPolygon. Reuse a named boundary from Python, the CLI or read-only MCP.
* Keep source coordinates and time labels. Write checked Zarr v3 groups, centre and quality masks, a per-grid Parquet index and immutable batch registrations. Distinguish empty spatial support from missing and rejected observations.
* Check local gaps per native tile before optional online lookup. Bind confirmation to the selected geometry, jobs and transfer limit. A polygon can use capped COG reads or verified native batches. Point-only archives remain point-only.
* Accept UTC timestamps with a space between date and time in local scene catalogues.

## 0.1.0rc7

* Add [seven-source build previews](docs/USAGE.md#build-and-register) with `--online --build` and Python `build=True`. Confirm one job with a positive MiB limit. Existing default workflows and `--point-cube` stay available.
* Build and verify native NTL, S3 and ERA5 Zarr v3 and Parquet products in pinned environments. Preserve raw inputs, QC, time supports and manual registrations. Use `catalog build JOB_ID` to finish verified local downloads offline.
* Combine ERA5 batches by native node and UTC hour. Reject duplicate hours and check full coverage before automatic publication. Handle long Windows staging paths and enforce the S3 path limit before transfer.
* Keep MCP read-only. The optional online tool previews the new jobs without accepting confirmation or download arguments.

## 0.1.0rc6

* Add [bounded point cubes](docs/USAGE.md#point-cube) for S1, S2, HLS and Landsat. Preview each product, confirm one job with a positive MiB limit and sample native science and quality layers. Existing provider workflows remain available.
* Verify the Zarr v3 values, quality masks, timestamps and native cell metadata before local registration. Query the same point offline and compare accepted months. Preserve QC rejections and failed transfer receipts.
* Offer point previews on opt-in MCP servers. Confirmation and execution stay in the CLI and Python client.

## 0.1.0rc5

* Add [opt-in public catalogue searches](docs/USAGE.md#online) for the 19 point variables from eight independent tools. Local coverage and QC determine which time windows are queried. Partial responses, reference products and unknown transfer sizes stay explicit.
* Recheck one reviewed job against the workspace, product revision and current catalogue. Delegate bounded Black Marble or SLSTR downloads to the pinned provider. The six other providers receive plans, searches or preflights for further review.
* Keep the regular CLI and MCP queries offline. An explicitly enabled workspace server can look up metadata but cannot approve or execute a job.

## 0.1.0rc4

* Keep producer repositories independent. Compare local installations to the Agent's pins with `grits update`. Explicit updates create missing target environments alongside previous installations.
* Inspect a selected input or its immediate children with `grits catalog discover`. Registration remains an explicit local action. Report S2 quality companion version mismatches before proposing searches.
* Add [offline acquisition planning](docs/USAGE.md#plan-a-search) to Python, the CLI and workspace MCP. Plans distinguish empty time bins, QC failures, missing registrations and unresolved selections. They never start remote searches or downloads.
* Check upstream package versions, Python requirements, commands and extras from [committed metadata](docs/specification/README.md#review-provider-updates). Prepare a single reviewed public revision and test it in an Agent PR.

## 0.1.0rc3

* Query Landsat L2 red reflectance and NDVI, MSS L1 red DN, Black Marble A1–A4 radiance, Sentinel-3 SLSTR LST and six ERA5 hourly surface variables through the same Python, CLI and read-only MCP interface.
* Discover supported variables from the registered archives. Combine explicitly selected NTL or S3 batches, with checks for overlapping observations and incompatible grids or processing.
* Keep overpass phase, uncertainty, composite time bounds and missing analysis hours separate. The [point query guide](docs/USAGE.md#one-point-four-sources) explains coverage and monthly comparisons.
* Exercise the four producers together with synthetic inputs. The bundled Shenzhen Bay flags and default MCP permissions are unchanged.

## 0.1.0rc2

* Install the published extras for AEF, PlanetScope, night lights, PhenoCam, ERA5 and Sentinel-5P. These include the spatial libraries used by the AEF point and grid commands.
* Separate installations with different extras. Existing base environments remain on disk.
* Check both AEF extraction commands in the producer compatibility job without accessing Earth Engine.

## 0.1.0rc1

* Introduced a Python client, the `grits` command and a read-only MCP server for GRiTS Data Cubes. The [original Resolver](https://github.com/ottoKae/GRiTS-Resolver) remains separately addressable.
* Pinned twelve independent provider packages and added explicit, isolated installs by tool or task.
* Added registered local workspaces, UTC queries, quality counts and calendar comparisons for tables and selected S1, S2, HLS and S5P products.
* Extended the Shenzhen Bay exercise to nine series and three coverage checks. The [two monthly indicators](src/grits_agent/shenzhen.csv) reproduce 89 of 108 months offline.
* Included the [Codex skill](.agents/skills/grits-agent/SKILL.md), bilingual guides and the source [attribution](NOTICE.md).

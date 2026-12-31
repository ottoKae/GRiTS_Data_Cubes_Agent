# Changes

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

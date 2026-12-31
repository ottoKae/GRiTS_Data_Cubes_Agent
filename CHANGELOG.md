# Changes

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

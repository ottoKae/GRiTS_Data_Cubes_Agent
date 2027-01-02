<p align="center">
  <img src="assets/grits-data-cubes.svg" width="313" alt="GRiTS Data Cubes">
</p>
<h1 align="center">GRiTS Agent</h1>
<p align="center">
  <strong>Build and analyze local time series from multiple Earth observation sources</strong><br>
  <em>AI-ready, AI-optional.</em>
</p>
<p align="center">
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&amp;logoColor=white" width="95" alt="Python 3.12"></a>
  <a href="#ai-agent"><img src="https://img.shields.io/badge/MCP-read--only-117971" width="99" alt="MCP read-only"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GRiTS%20NC-355977" width="113" alt="Noncommercial"></a>
</p>

<p align="center"><a href="README.zh-CN.md">简体中文</a> · <strong>English</strong></p>

<p align="center"><a href="#shenzhen-bay-time-series">Shenzhen Bay</a> · <a href="#six-core-technologies">Tech</a> · <a href="#three-ways-to-use-grits">Interfaces</a> · <a href="#choose-a-data-tool">12 tools</a> · <a href="#quick-start">Start</a><br><a href="docs/PROJECTS.md">Explorer</a> · <a href="docs/REGIONS.md">Regions</a> · <a href="#ai-agent">AI Agent</a> · <a href="docs/specification/README.md">Spec</a> · <a href="docs/LICENSING.md">License</a></p>

🤖 **Name a place, time range and variable.** Your assistant can query shared data or plan downloads if you opt in.<br>
🛰️ **Build local cubes.** Choose from seven sources and confirm download limits in [Explorer](docs/PROJECTS.md#interactive-explorer), Python or the CLI.<br>
📈 **Track change.** Check quality and export point or regional time series to CSV. Every step works without AI.

## Shenzhen Bay time series

**Shenzhen Bay through 12 tools.** Landsat shows the coastline on selected dates from 1973 to 2025. Follow the crosshair through 108 months in 2017–2025. The S2 sample yielded NDVI in 58 months. HLS added 31 more, bringing the total to **89 months** with at least one usable reading.

<p align="center">
  <a href="assets/shenzhen-series.png">
    <picture>
      <source media="(max-width: 600px)" srcset="assets/shenzhen-series-mobile.png">
      <img src="assets/shenzhen-series.png" width="100%" alt="Landsat views of Shenzhen Bay and eight time series. S2 and HLS together cover 89 months. Below are 23 PlanetScope selections, GEDI and ATL08 observation days, and a PhenoCam check with no station in the view.">
    </picture>
  </a>
</p>

**Legend**　The crosshair marks a 270 m square. The NDVI rows share a scale. They are summarized separately because HLS also uses Sentinel-2 imagery. The last four rows sample days 1–5 of each month on their respective grids. A cross below a plot marks a rejected sample. An open circle marks a month with no record.

**Coverage**　Eleven tools contributed observations, reanalysis data or sample counts. The lower panels count selected PlanetScope scenes in 2025 and days with laser observations in 2021 by month. The PhenoCam inventory has no station inside the 15.36 km square.

[All 12 checks](docs/SHENZHEN.md) · [Three maps of the patch](docs/SHENZHEN.md#inside-the-270-m-square) · [Offline notebook](examples/shenzhen_bay.ipynb) · [Full size](assets/shenzhen-series.png)

USGS Landsat. NASA OPERA, HLS, Black Marble and lidar products. Planet Labs scene selection and PhenoCam Network sites. Contains modified Copernicus Sentinel data 2017–2025 and modified Copernicus Climate Change Service information 2017–2025. The AlphaEarth Foundations Satellite Embedding dataset is produced by Google and Google DeepMind. [Sources and credits](docs/SHENZHEN.md#credits)

## How GRiTS Agent works

### Why we built GRiTS

Drawing a box around Shenzhen Bay is easy. Tracking vegetation there over nine years means repeatedly finding images, locating the same patch and screening out clouds and bad observations. When you switch products or a colleague repeats your analysis, those choices matter.

GRiTS (Gridded Time Series) organizes repeated observations by grid cell and time. Researchers can inspect results on a map. Scripts and AI assistants can read the records directly, including units, quality flags and sources, without navigating the interface.

### Six core technologies

1. **On-demand transfers.** Check local coverage before searching online. S1, S2, HLS and Landsat support block reads from Cloud Optimized GeoTIFFs (COGs). Nighttime lights use whole tiles.
2. **Chunked processing.** Split the region and time interval into jobs suited to each product. After an interruption, [reuse verified chunks](docs/PROJECTS.md#resume-update-and-check-the-result) and finish the remaining work.
3. **Memory management.** Limit the cells in a read window and the samples in a monthly stack. Oversized jobs prompt you to split the request.
4. **Gridded time series.** Sample the same boundary on each product’s [reference grid](#data-cube-structure). Regional cubes store arrays as `time × y × x` and retain each source’s spatial scale and time labels.
5. **Quality control.** Separate coverage and validity masks distinguish uncovered cells, rejected observations and valid zeros. [See the Shenzhen Bay criteria](#data-quality-and-time-series).
6. **Metadata management.** The [regional Parquet index](docs/REGIONS.md#open-the-output) maps variables, grids and times to Zarr v3 arrays. Units, source records and checksums let you trace each result.

### Three ways to use GRiTS

| Use | 🖥️ Human | 🐍 Programming | 🤖 AI Agent |
| --- | --- | --- | --- |
| Via | [Explorer](docs/PROJECTS.md#interactive-explorer) | [Python](#usage-examples), [CLI](#quick-start) | Chat via [MCP](#ai-agent) |
| Best for | Maps and plots | Precise control, batch runs | Turn a goal into a plan |
| Tasks | Select an area, plot trends | Build cubes, run experiments | Find data, check gaps |
| LLM? | No | No | Yes |
| Data | Shared | Shared | Opt-in |

Select an area in Explorer and extract time series in Python without a large language model (LLM). With permission, an AI assistant can check coverage and quality in the same project through read-only MCP. You approve downloads.

### From project to local cubes

```mermaid
flowchart TD
    U["Explorer · Python · CLI"] --> P["GRiTS Project<br/>project.yaml"]
    P --> F["Check local coverage and QC"]
    F --> B["Build from local archives"]
    F -. "Online opt-in" .-> O["Catalogue preview"]
    O -. "Confirm IDs and cap" .-> R["Independent tools<br/>Download and build"]
    B --> L[("Verified local cubes<br/>Zarr v3 · Parquet")]
    R --> L
    L --> Q["Series by grid and time"]
    Q --> E["Explorer<br/>Map and time series"]
    Q --> V["Python · CSV"]
    A["Optional AI assistant"] -->|"Read-only MCP"| Q
    classDef hub fill:#ffede0,stroke:#d96916,color:#5b2d00,stroke-width:2px
    classDef read fill:#e6f5f4,stroke:#14857d,color:#114640
    classDef build fill:#eaf2fc,stroke:#426ba6,color:#172f56
    class P,E hub
    class U,F,Q,V read
    class O,R,B,L,A build
```

**One project, independent tools.** Save the region, UTC interval, variables and budget in `project.yaml`. The dashed arrows mark two separate decisions to search online and to approve transfers. Each of the 12 tools has its own repository. Install only the tools you need at their [tested revisions](src/grits_agent/versions.json).

| Task | Available in this version |
| --- | --- |
| [Manage a project](docs/PROJECTS.md) | Save a boundary, track a cumulative product budget, resume verified chunks and export maps and series without a server |
| Manage tools | 12 tools, seven task profiles and separate environments. [Preview updates](docs/USAGE.md#update-installed-tools) with `grits update` |
| Find gaps | [Check local coverage](docs/USAGE.md#plan-a-search) for 19 variables, then [search public catalogues](docs/USAGE.md#online) for empty bins |
| [Build regional cubes](docs/REGIONS.md) | Use one boundary across seven sources. Keep each grid and inspect counts, medians and masks by time and grid |
| Build point series | [S1, S2, HLS and Landsat](docs/USAGE.md#point-cube) share a per-job limit across science and quality bands. Read each Zarr v3 series at the requested coordinate |
| Build gridded archives | [NTL, S3 and ERA5](docs/USAGE.md#build-and-register) create Zarr v3 and Parquet with their own tools. Verify the output, register it automatically and query other cells inside its footprint |
| Check the published example | 108 monthly S2 and HLS flags per source. No account, imagery or AI model required |
| Read eight native archives | S1 VV/VH, S2 NDVI with SCL, HLS NDVI, S5P OFFL NO₂, Landsat red and NDVI, Black Marble A1–A4 radiance, S3 land surface temperature and ERA5 hourly surface fields |
| Bring other series | Register a [small table](docs/USAGE.md#bring-a-table) with explicit units, spatial support, validity counts and dates |

[Review provider updates](docs/specification/README.md#review-provider-updates) · [Add a provider](docs/specification/README.md#add-an-independent-tool) · [Archive of the original S1/S2 reader](https://github.com/ottoKae/GRiTS-Resolver)

## Choose a data tool

Each of the 12 tools works on its own. Choose a variable, time scale and spatial unit, then follow the project link for access requirements and examples.

[Data Cube Specification v0.1 draft](docs/specification/README.md) · [Machine-readable directory](src/grits_agent/tools.json)

[Imagery](#surface-imagery) · [Environment](#temperature-and-environment) · [Land features](#phenology-height-and-embeddings)

### Surface imagery

| Tool and task | Data, grid and access |
| --- | --- |
| [S1-GRiTS](https://github.com/ottoKae/S1-GRiTS/blob/main/README.md)<br>Radar | Group OPERA RTC-S1 by MGRS tile and track. Read scene or monthly VV and VH from Zarr. Public ASF access. |
| [S2-GRiTS](https://github.com/ottoKae/S2-GRiTS/blob/main/README.md)<br>Multispectral scenes | Sentinel-2 L2A by MGRS tile. Keep 10, 20 and 60 m groups and SCL in Zarr. Earth Search needs no login. |
| [LandSat-GRiTS](https://github.com/ottoKae/LandSat-GRiTS/blob/main/README.md)<br>Long image records | Archive Landsat scenes in Zarr by MGRS extent. Distinguish 60 m MSS L1 from 30 m multispectral L2. Planetary Computer is available. Optional AWS access may incur fees. |
| [HLS-GRiTS](https://github.com/ottoKae/HLS-GRiTS/blob/main/README.md)<br>Harmonized optical data | NASA HLS L30 and S30 harmonize Landsat and Sentinel-2 at 30 m. Read MGRS scenes or monthly composites as GeoTIFF or Zarr. Earthdata Login required. |
| [PS-GRiTS](https://github.com/ottoKae/PS-GRiTS/blob/main/README_EN.md)<br>PlanetScope | Archive PSScene TIFFs by acquisition and Basemaps by period and native quad. Planet credentials are required. Check licenses and quotas. |

### Temperature and environment

| Tool and task | Data, grid and access |
| --- | --- |
| [S3-GRiTS](https://github.com/ottoKae/S3-GRiTS/blob/main/README.md)<br>Surface temperature | Track Sentinel-3 SLSTR by pass. Keep ~1 km swath records in Parquet and 0.01° target cells in Zarr. Anonymous Planetary Computer downloads. |
| [ERA5-GRiTS](https://github.com/ottoKae/ERA5-GRiTS/blob/main/README_EN.md)<br>Hourly weather | Read ERA5 reanalysis from NSF NCAR GDEX at 0.25° in Zarr. Query 2 m air temperature or wind by UTC hour. No CDS account required. |
| [NTL-GRiTS](https://github.com/ottoKae/NTL-GRiTS/blob/main/README.md)<br>Nighttime lights | Keep NASA Black Marble A1–A4 on the native 15″ grid in Zarr. Choose daily at-sensor or corrected radiance, monthly or annual composites. Earthdata Login for downloads. |
| [S5P-GRiTS](https://github.com/ottoKae/S5P-GRiTS/blob/main/README.md)<br>Atmosphere and clouds | Archive Sentinel-5P L3 passes as 1° windows in Zarr with 0.01° sampling. NO₂, SO₂, CO, absorbing aerosol index and cloud fraction. Requires an authorized Earth Engine project. |

### Phenology, height and embeddings

| Tool and task | Data, grid and access |
| --- | --- |
| [PhenoCam-GRiTS](https://github.com/ottoKae/PhenoCam-GRiTS/blob/main/README.md)<br>Ground phenology | Follow daily greenness by site, camera view and ROI. Link photos and masks. Network is open. Protected ORNL files require Earthdata Login. |
| [LiDAR-GRiTS](https://github.com/ottoKae/LiDAR-GRiTS/blob/main/README.md)<br>Canopy and terrain | Select by MGRS. Keep GEDI footprints, ATL08 segments and GLAS shots in annual GeoParquet. Public CMR search, Earthdata Login for downloads. |
| [AEF-GRiTS](https://github.com/ottoKae/AEF-GRiTS/blob/main/README.md)<br>Surface features | Google Satellite Embedding V1 encodes 64 features per 10 m UTM pixel per year. Use Parquet points or Zarr and GeoTIFF grids. Requires an authorized Earth Engine project for retrieval. |

## Data cube structure

A raster observation has a time label, a row and a column on a declared grid. Sensor-specific axes such as track and band stay with the source. A station, a laser footprint and a weather node retain their own geometry. A shared coordinate can select all three without making them the same area.

| Reference | Window at the Shenzhen Bay point | Time label |
| --- | --- | --- |
| S1 · MGRS 49QHE, ascending track 11 | 9 × 9 cells at 30 m | Calendar month |
| S2 · same MGRS square | 27 × 27 cells at 10 m, SCL at 20 m | Scene in UTC |
| HLS · same square | 9 × 9 cells at 30 m | Scene in the example, month for the native reader |
| S5P · 0.01° L3 grid | One cell containing the centre | Pass in UTC |
| Landsat · MGRS 49QHE | L2 at 30 m, MSS L1 at 60 m | Scene time. MSS returns red DN separately |
| NTL · 15″ Black Marble grid | Tile h29v06, row 1793, column 953 | A1/A2 day, A3 month, A4 year |
| S3 · 0.01° SLSTR target grid | 113.97–113.98° E, 22.52–22.53° N | Overpass start, with day or night phase when known |
| ERA5 · 0.25° grid | Nearest node at 114° E, 22.5° N | UTC hour |

**Regional cubes retain each source grid.** The same boundary selects different numbers of pixel centres or weather nodes. Each grid stores values and masks as `time × y × x`. The Parquet index points to a Zarr v3 group and time position.

## Data quality and time series

The example accepts a patch when at least 80% of its cells pass the source checks. For S2 this means at least 584 of 729 cells. For HLS it means 65 of 81. The published comparison counts months with at least one accepted scene. The HLS monthly cube applies its own compositing rules and can give a different answer.

Keep a missing input, an empty time slot and a rejected observation separate. A valid zero remains zero. A monthly match says nothing about same-day coverage or measurement independence. [Sampling and quality rules](docs/SHENZHEN.md)

## Quick start

**Open a five-year demo.** Use Python 3.12 in a fresh environment. The `regions` extra includes the local readers for the demo. This example needs no AI model, MCP server, data account or internet connection after installation.

```sh
python -m pip install "grits-data-cubes-agent[regions] @ https://github.com/ottoKae/GRiTS_Data_Cubes_Agent/archive/refs/heads/main.zip"
grits project demo field
grits explorer --catalog-root field
```

In **Local cubes**, play the five years of **synthetic** observations, switch grids or export a time series. In **Download**, draw a rectangle or load a GeoJSON boundary, search online and confirm a capped transfer. [Explorer setup and data access](docs/PROJECTS.md#interactive-explorer)

Use `grits explore field` for a portable offline snapshot or `grits shenzhen` for the published Shenzhen Bay quality flags.

**Start a real project** with a small rectangle. These two steps save the boundary, UTC dates and a cumulative 100 MiB ceiling, then check local gaps offline.

```sh
grits project init bay --bbox 113.9702 22.5269 113.9723 22.5280 --start 2025-11-01 --end 2025-12-01 --sources s2 hls --tile 49QHE --budget-mib 100
grits project plan bay
```

**Download without AI.** With permission to share search bounds, dates and products, use `grits project plan bay --online` for metadata. [Install the selected producer, review a job and confirm a cap](docs/PROJECTS.md#download-without-ai) in Python or the CLI. Product credentials and terms still apply.

## Usage examples

**Read the demo with plain Python.** Run this from the parent of `field`. The rows keep the native unit, grid ID, valid and covered counts, and nulls for rejected observations.

```python
from grits_agent import Project

project = Project("field")
print(project.status()["series"]["s2.ndvi"])
rows = project.series("s2.ndvi")
print(rows[0]["stamp"], rows[0]["value"], rows[0]["valid"])
```

**Synthetic result.** Of 60 months, 55 passed quality checks, three failed and two have no record. That leaves 58 entries in `rows`, three with `None` for `value`.

[Python download example](examples/project_download.py) · [Reuse archives, update a project and export results](docs/PROJECTS.md)

**Reproduce the coverage result** from the [released flags](src/grits_agent/shenzhen.csv). Only month and two pass indicators are included.

```python
from grits_agent import GRiTS

client = GRiTS()
counts = client.shenzhen()
print(counts["both"], counts["s2_only"], counts["hls_only"], counts["neither"])
# 53 5 31 19
print(counts["any_pass"], counts["expected"])
# 89 108
```

**One point, four time series.** [Register your own local cubes](docs/USAGE.md#one-point-four-sources) to check Landsat vegetation, night lights, surface temperature and 2 m air temperature. These example coordinates use the Shenzhen Bay location. The installation includes only the two published monthly flag series for this site.

```sh
grits --workspace cubes query --lon 113.971149 --lat 22.527422 --start 2025-12-01 --end 2026-01-01 --variables landsat.ndvi ntl.a2 s3.lst era5.t2m --coverage
```

The query includes 1 December and excludes 1 January. Replace `--coverage` with `--plan` to review gaps or `--compare` for shared months. Remove it for observations. Omit `--variables` to query all registered measurements. [Compare S2 and HLS](docs/USAGE.md#native-grids)

**One region, three sources.** Install the [`regions` extra](docs/REGIONS.md) and try this offline plan in a new workspace. Bounds are west, south, east, north.

```sh
grits init districts
grits --workspace districts region add bay --bbox 113.96 22.49 114.01 22.54
grits --workspace districts query --region bay --start 2025-11-14 --end 2025-11-15 --variables ntl.a2 s3.lst era5.t2m --plan
```

This box contains 144 night-light cell centres, 25 S3 cell centres and one ERA5 node. Those counts describe the grids. Availability and quality are separate checks. [Select a district, use GeoJSON and open a cube](docs/REGIONS.md)

For full-resolution point and region jobs, see [point builds](docs/USAGE.md#point-cube) and [native grid downloads](docs/USAGE.md#build-and-register).

## AI Agent

Optional. Installing the `agent` extra enables natural-language queries. A connected project can expose `project_status`. Confirm transfers in Explorer, Python or the CLI. MCP stays read-only.

Ask an MCP-capable assistant *“How many months did HLS add to the Shenzhen Bay S2 sample? Show the overlap and the gaps.”* Its `shenzhen_coverage` tool recomputes **31 additional months**, 53 shared months and 19 gaps.

```sh
python -m pip install "grits-data-cubes-agent[agent] @ https://github.com/ottoKae/GRiTS_Data_Cubes_Agent/archive/refs/heads/main.zip"
codex mcp add grits -- grits mcp
```

The assistant interprets your question. GRiTS provides read-only tools and a query prompt. By default the server exposes only bundled metadata, the released flags and synthetic examples. [Online planning](docs/AGENT.md#online) requires explicit opt-in. With a workspace connected, try *“For the saved bay boundary, show coverage and valid cell counts by source.”*

[Configure the client and interpreter path](docs/AGENT.md) · [Codex skill](.agents/skills/grits-agent/SKILL.md)

## Documentation and citation

[Local queries](docs/USAGE.md) · [AI setup](docs/AGENT.md) · [Data contract](docs/specification/README.md) · [Citation](CITATION.cff) · [Changes](CHANGELOG.md) · [Security](SECURITY.md)

Independent noncommercial research, teaching and personal study are free under the [GRiTS Noncommercial Software License 1.0](LICENSE). **Commercial use and paid delivery are prohibited.** Earlier grants and third-party terms remain in force. Cite each data source separately. [License guide](docs/LICENSING.md) · [Credits](NOTICE.md)

# GRiTS tools for an AI assistant

[Home](../README.md) · [简体中文](AGENT.zh-CN.md) · [Local workspace](USAGE.md) · [Security](../SECURITY.md) · [Projects and Explorer](PROJECTS.md)

## Connect one client

In a trusted checkout, install the MCP extra with Python 3.12. These commands assume that the host can find the same environment's `grits` executable. If it cannot, use the printed interpreter path in place of `grits mcp` followed by `-I -B -m grits_agent mcp`.

```sh
python -m pip install ".[agent]"
python -c "import sys; print(sys.executable)"
codex mcp add grits -- grits mcp
codex mcp get grits
```

Start a fresh client session. The [Codex skill](../.agents/skills/grits-agent/SKILL.md) is included in this checkout. If working elsewhere, install this skill in the intended project's skills directory. The MCP tools also work without the skill. [Codex MCP configuration](https://developers.openai.com/codex/mcp) · [Agent skills](https://developers.openai.com/codex/skills)

For another host, register the same interpreter and arguments using its stdio settings. A host model plans the calls. The server uses the local Python client, with no model key, prompt parser or AI service of its own. The host's own pricing and data handling still apply.

## Try a question

> How many additional months does HLS cover in the Shenzhen Bay S2 sample from 2017 through 2025? What is still missing?

Call `shenzhen_coverage` with `start="2017-01"` and `stop="2026-01"`. The result has 58 S2 months, 84 HLS months and 53 in common. HLS adds 31, so 89 of 108 months pass and 19 have no accepted scene. These are published flags. HLS may reuse S2 scenes. Do not infer daily coincidence or NDVI values.

| Default tool | What it can establish |
| --- | --- |
| `search_products` | English keyword or tool ID, reference grid, units, access and checks. No local or online inventory. |
| `shenzhen_coverage` | Counts from the two real monthly indicators. Set `details=true` for labels. |
| `demo_series`, `demo_overlap` | **Synthetic** status and overlap in November and December 2025. |
| `software_plan` | Software versions and commands for selected IDs or a profile. No installation. |

The `investigate` prompt guides a host from product discovery to evidence. All tools are read-only. Registration, arbitrary paths, program execution, orders and writes are outside this MCP interface.

## Optional workspace

Only an operator who is allowed to share results with the host should add a second, local server. First [register trusted inputs](USAGE.md). Substitute the absolute paths, quoting paths with spaces.

```sh
codex mcp add grits-local -- /absolute/path/to/python -I -B -m grits_agent --workspace /absolute/path/to/study mcp
```

This adds `local_catalog`, `query_series` and `local_case` for that workspace. Start with coverage and check spatial support. Ask for records only when authorized. The service omits source IDs and raw paths. It may send coordinates, variable names, units, coverage, dates and values to the host. Requests for more than 250 records per variable must use a narrower interval. Use the CLI for detailed provenance or errors. Keep all credentials, private identifiers and paths out of metadata.

`needs_selection` asks for a tile or track. `outside_grid` means the required window, cell or global weather node falls outside the archive. `missing_input` needs registration or an export. `outside_sample` is outside the case period. `no_record` means no observation. `rejected` means records exist but none passed. `partial` indicates a mixture of accepted and unavailable records or expected slots. `pass` may include zero. ERA5 also reports expected and missing UTC hours. Other local series count returned records. S3 separately counts passes without coverage.

In a workspace with `project.yaml`, `project_status` also provides read-only counts by label month, QC totals and a budget summary. This tool omits the project name and geometry. Other connected workspace tools may return locations and values. [Create projects, download, update and export in Python or the CLI](PROJECTS.md) without configuring MCP.

### Ask about one point

*“At 113.971149° E, 22.527422° N from 1 December 2025 to 1 January 2026 exclusive, which months have Landsat NDVI, corrected night lights, surface temperature and 2 m air temperature? Show the quality counts first.”*

Check `local_catalog` for `landsat.ndvi`, `ntl.a2`, `s3.lst` and `era5.t2m`. Call `query_series` with `window_m=0` and `view="coverage"`, then `view="compare"`. State which archives are missing. Keep day and night passes separate when interpreting LST. A shared month only requires one accepted label per series. Request at most ten days of detailed hourly data at a time. [Reader rules and registration](USAGE.md#one-point-four-sources)

### Plan missing coverage

*“Before downloading anything, check the same location for 2017–2025. Which time windows should I investigate for each product?”*

Check `local_catalog.reader_issues` for S2/SCL version mismatches. Describe them separately from data gaps and leave environment changes to the user. Use `local_catalog.plannable` to select explicit keys even for absent inputs. Set `query_series(view="plan")` with UTC dates `2017-01-01` to `2026-01-01` exclusive. Report local registrations, selection issues, QC-only bins and proposed windows separately. For scenes, an empty month warrants a catalogue check. Never infer archive completeness, remote availability, file counts, prices or download approval. Split requests with over 250 windows. The host cannot discover paths, change registrations or run the suggested provider help commands through MCP. [Planning rules](USAGE.md#plan-a-search)

### Ask about a region

Install the [`regions` extra](REGIONS.md) for the server. The workspace owner can save a district locally. Inspect `regions`, `regional_batches` and native sources through `local_catalog`.

*“For the saved bay boundary on 14 November 2025, check night lights and air temperature. Show coverage first, then valid counts per grid. Stay offline.”*

Call `query_series` with `region="bay"`, `variables=["ntl.a2","era5.t2m"]`, `start="2025-11-14"` and `end="2025-11-15"`. Use `view="coverage"` first, then `view="records"` if needed. Alternatively give `bbox=[113.96,22.49,114.01,22.54]` in place of the name. Omit point arguments. Report `total`, `covered`, `valid` and the median separately by grid, identifying partial intersections and missing nodes. The tool accepts no file path and cannot write to the workspace.

## Online

With consent to disclose the search extent, pass `region` or `bbox` and `build=true` to `online_plan` for a regional preview. Keep boundary edits, confirmation and writes in the CLI or Python.

*“For the public Shenzhen Bay point at 113.971149° E, 22.527422° N, check registered A2 night lights and S3 surface temperature for December 2025. You may query public metadata for the gaps. Show the catalogue, scope and MiB per job. Stop before downloading.”*

Only enable this workspace service if the host may send coordinates or grid cells, dates and products to public catalogues. The name below keeps the ordinary offline service unchanged.

```sh
codex mcp add grits-online -- /absolute/path/to/python -I -B -m grits_agent --workspace /absolute/path/to/study mcp --online
```

Call `online_plan` with `variables=["ntl.a2","s3.lst"]`, `start="2025-12-01"` and `end="2026-01-01"`. This tool checks local evidence first. Keep unknown sizes, reference-only products and incomplete results separate. Report the actual action offered by each provider. A plan ID does not grant permission. The server cannot confirm a job, install tools or download data. Let the user review and confirm through the [CLI or Python](USAGE.md#online). If the tool is absent, stay with the offline plan.

For a [seven-source preview](USAGE.md#build-and-register), use `build=true` and a zero-width point. For example, *“Preview A2 night lights, SLSTR LST and ERA5 air temperature at the Shenzhen Bay point on 14 November 2025. Show the footprint, candidate count and limit requirements. Stop before downloading.”* Select `ntl.a2`, `s3.lst`, `era5.t2m` and use 15 November as the exclusive end. Contrast the three spatial supports. ERA5 `reference_bytes` describes a global file. An hourly subset can have an unknown transfer size. After the operator confirms a job outside MCP, check `local_catalog` and call `query_series`. Report uncovered passes, rejected labels and missing hours separately.

For a point-only plan, set `point_cube=true` to preview an [S1, S2, HLS or Landsat point cube](USAGE.md#point-cube). Try *“Check VV, VH and HLS NDVI at this Shenzhen Bay point for November 2025. List candidate orbits and access requirements. Stop before downloading.”* Explain `reference_bytes` and keep unknown transfer sizes `null`. Leave confirmation and the per-job limit to the user. After registration, call `query_series` with the same coordinates and `window_m=0`. Report accepted records, gaps and shared months separately.

## Disconnect

To disconnect a server, use `codex mcp remove grits`, `codex mcp remove grits-local` or `codex mcp remove grits-online` for the chosen name. This leaves the cubes and Python environments untouched.

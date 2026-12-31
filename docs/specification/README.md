# GRiTS Data Cube Specification v0.1

[Series guide](../../README.md) · [简体中文](README.zh-CN.md) · [JSON Schema](../../src/grits_agent/cube.schema.json) · [12 product profiles](../../src/grits_agent/tools.json)

**Working draft.** A product profile tells a reader how a collection organizes place, time and measurements. The schema validates one profile. The directory contains one representative profile per tool. It describes the data families, not every product variant or a particular user's inventory.

[See the architecture in the README](../../README.md#how-grits-agent-works)

## What a profile describes

Every profile declares `version`, `id`, `repository` and `access`, plus seven sections.

| Section | Required in a profile | Check in a concrete archive |
| --- | --- | --- |
| `spatial` | Reference and observation support | For grids, CRS, affine transform, axis order, shape and cell edges or centers. For sites, beams and swaths, native geometry, ID and location uncertainty where known. |
| `temporal` | Period and clock | Timestamp or interval, calendar and zone. Preserve the acquisition time as well as the selection or composite label. |
| `variables` | At least one name and unit | Band order, dtype, fill, scale, offset, units after decoding and the order of transformations. |
| `quality` | Screening rule and missing-value convention | Retain masks, flag meanings, eligible counts, denominators and reasons for exclusion. |
| `provenance` | Product and source identity | Collection version, scene or granule IDs, processing version, selection settings and checksums where available. |
| `storage` | Representation | Read the source catalog, keys, group names, chunking and completion markers before selecting a window. |
| `update` | Logical key and revision policy | Verify the source revision. Keep an audit record when substituting a revised observation. Check for incomplete writes and duplicate keys. |

A **profile** helps select a product. An **archive** supplies the exact coordinates, values and source records. Passing the schema check alone cannot certify data integrity, physical units or co-registration. The draft does not require an extra file in any existing archive.

## Comparing records

1. Locate a footprint or point in the declared reference. For north-up raster windows, document `(row, column, height, width)` from zero and outer edges in west, south, east, north order. Check all four edges before claiming equal spatial support.
2. Keep separate time axes. Use explicit half-open intervals `[start, end)` for queries. Convert source-specific inclusive bounds at the service boundary. Preserve a camera's local standard time and the year support of an embedding.
3. Apply per-product quality rules before reduction. If a comparison requires a common pixel set, state how it is constructed. Return the number of qualifying cells and the denominator even when no value is reported.
4. Join only under an explicit rule, such as the same scene ID, overlap of periods, or a nearest time with a tolerance. Report the original IDs, times and offsets. Record any resampling method.
5. Retain the source representation. An MGRS tile can index a lidar shot without turning it into a raster pixel. A 0.25° air temperature node can provide regional context without acquiring a 10 m footprint.

## Validate the directory

Run from the repository root in a Python 3.12 environment with the development dependencies.

```sh
python -m pip install ".[dev]"
python examples/series.py --find temperature
```

```python
import json
from pathlib import Path
from jsonschema import Draft202012Validator

folder = Path("src/grits_agent")
schema = json.loads((folder / "cube.schema.json").read_text(encoding="utf-8"))
profiles = json.loads((folder / "tools.json").read_text(encoding="utf-8"))
Draft202012Validator.check_schema(schema)
validator = Draft202012Validator(schema)
for profile in profiles:
    validator.validate(profile)
print(len(profiles))
```

The [offline checks](../../tests/test_series_guide.py) also verify unique IDs, bilingual project links, example windows and gap handling. The [Shenzhen Bay case](../SHENZHEN.md) includes nine series and three ancillary coverage checks. Access and reuse conditions remain with the individual projects and providers.

## Review provider updates

**Release each provider independently. Review compatibility in the Agent.** Producers own discovery, authentication, cube construction, schema versions, QC and their own tests. The Agent owns the query interface, readers and [versions.json](../../src/grits_agent/versions.json). Releasing a provider, adopting it and rebuilding data are separate decisions.

Run the [maintainer script](../../scripts/providers.py) at the Agent repository root with Python 3.12 and Git. It requires no provider installations. The first command inspects committed HEADs in sibling checkouts. The others contact public main branches for all tools or for two selected tools.

```sh
python scripts/providers.py --root ..
python scripts/providers.py --github
python scripts/providers.py --github ntl s3
```

If a local folder has a different name, add `--checkout ntl=PATH_TO_CHECKOUT` once per override. Relative paths start at the current working directory. `metadata_modified=true` flags uncommitted package metadata. Version checks still use the committed files. Keep local reports private.

The script reads project metadata at full 40- or 64-character commits. For HLS and NTL it reads literal versions from source without importing producer code. Review each repository separately.

| State | Maintainer action |
| --- | --- |
| `pinned` | Keep the matching commit. |
| `revision_changed` | Inspect the diff even though the package version is unchanged. With local history, `readme_only=true` identifies README changes that can leave a pin in place. |
| `version_changed` | Review release notes, schema changes and migration requirements before adopting a release. |
| `review_contract` | Review the package name, Python constraints, commands, extras and version. Resolve interface changes first. |
| `unavailable` | Check connectivity, checkout and version sources. Keep the current pin until verified. |

Adopt **one reviewed public commit at a time**. For this NTL example, replace `FULL_COMMIT` with the verified full commit. Use a clean Agent branch and a dedicated test environment.

```sh
python scripts/providers.py --github --prepare ntl@FULL_COMMIT
git diff -- src/grits_agent/versions.json pyproject.toml
python -m pip install ".[dev,agent]"
python -m pytest -q -p no:cacheprovider tests/test_client.py tests/test_planning.py tests/test_updates.py tests/test_mcp.py
```

`--prepare` checks public main and the interface again, then edits the local Agent registry and corresponding direct reader dependency where applicable. Review again if main has moved. It never edits producer repositories, commits, pushes or publishes. A metadata match qualifies a revision for testing.

Verify the producer's installation and commands in isolation. Run the affected miniature producer, native reader and regression tests. Compare existing cubes for spatial reference, units, time labels, masks and missing values. Document and test any required schema migration separately. Merge the Agent PR after compatibility checks before users [update their tools](../USAGE.md#update-installed-tools). Roll back by restoring the tested Agent and its pins, preserving the original data.

## Add an independent tool

1. Maintain the producer, packaging, license and QC in its own repository. Select a tested public commit.
2. Add a validated profile to [tools.json](../../src/grits_agent/tools.json) and the matching ID, package, version, full commit, Python constraint, required installation extras and commands to [versions.json](../../src/grits_agent/versions.json). Update both directories in the READMEs and the tool count. The CLI, MCP and Python share these files.
3. Test the plan, install and help command in a fresh environment. Add a [task profile](../../src/grits_agent/manager.py) only if useful. Users can select the new provider after updating the Agent without configuring another MCP server.
4. Start with the [table contract](../USAGE.md#bring-a-table). For direct access add a reader and tiny producer-written fixtures. Verify the grid origin, units, time boundaries, validity and gaps. State the limits of real and synthetic checks separately.

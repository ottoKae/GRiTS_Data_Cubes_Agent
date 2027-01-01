"""Command line for local GRiTS workflows."""

import argparse
import json
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from . import GRiTS, manager, series
from .client import KINDS


def _boundary_options(command, *, saved=False):
    choice = command.add_mutually_exclusive_group(required=not saved)
    choice.add_argument("--bbox", nargs=4, type=float, metavar=("WEST", "SOUTH", "EAST", "NORTH"))
    choice.add_argument("--geojson", type=Path, help="Local WGS84 polygon or FeatureCollection")
    if saved:
        choice.add_argument("--region", help="Name saved with region add")
    command.add_argument("--admin", help="Exact property value selecting a single administrative feature")
    command.add_argument("--field", help="Property used by --admin (default name)")


def _boundary(client, args):
    if args.geojson is not None:
        return client.geojson(args.geojson, admin=args.admin, field=args.field)
    if args.admin is not None or args.field is not None:
        raise ValueError("Use --admin and --field with --geojson")
    if args.bbox is not None:
        return client.bbox(*args.bbox)
    if getattr(args, "region", None) is not None:
        return client.region(args.region)
    return None


def _projects(sub):
    project = sub.add_parser(
        "project", allow_abbrev=False, help="Manage a local data cube project without a model or server"
    )
    actions = project.add_subparsers(dest="step", required=True)

    def command(name, help_text, parent=actions):
        parser = parent.add_parser(name, help=help_text, description=help_text, allow_abbrev=False)
        parser.add_argument("folder", type=Path, nargs="?", help="Project folder (or pass --workspace)")
        return parser

    create = command("init", "Save a local boundary, UTC interval, variables and cumulative product cap")
    _boundary_options(create, saved=True)
    create.add_argument("--name")
    create.add_argument("--start", required=True, help="First UTC day, YYYY-MM-DD")
    create.add_argument("--end", required=True, help="Exclusive UTC end, YYYY-MM-DD")
    keys = create.add_mutually_exclusive_group(required=True)
    keys.add_argument("--variables", nargs="+", help="Explicit regional keys such as s2.ndvi s1.vv")
    keys.add_argument("--sources", nargs="+", help="Defaults for s1 s2 hls landsat ntl s3 era5")
    create.add_argument("--tile")
    create.add_argument("--track")
    create.add_argument(
        "--budget-mib", type=int, default=0, help="Project transfer ceiling in MiB (default 0)"
    )
    command("demo", "Create an offline, synthetic five-year project in an empty folder")
    plan = command("plan", "Check local gaps without downloading data")
    plan.add_argument("--online", action="store_true", help="Also request public catalogue metadata")
    download = command("download", "Recheck confirmed jobs, transfer, verify and register their cubes")
    download.add_argument("--confirm", nargs="+", metavar="JOB_ID", required=True)
    download.add_argument("--max-mib", type=int, required=True, help="Total transfer cap for this call")
    command("status", "Show registered coverage, quality and remaining transfer budget")
    command("build", "Build offline from registered archives and resume verified chunks")
    update = command("update", "Rescan local archives for new observations without downloading")
    update.add_argument("--end", help="Extend to this exclusive UTC date")
    rows = command("series", "Export registered observations with native units, grid and QC counts")
    rows.add_argument("--variable")
    rows.add_argument("--csv", type=Path, help="New local CSV file (default JSON to stdout)")
    report = command("report", "Write a self-contained, offline GRiTS Explorer HTML snapshot")
    app = sub.add_parser(
        "explorer", allow_abbrev=False, help="Browse local cubes and download into new projects"
    )
    app.add_argument("folder", type=Path, nargs="?", help="Writable library (default ./grits-projects)")
    app.add_argument(
        "--catalog-root",
        type=Path,
        action="append",
        default=[],
        help="Read-only input or directory (repeatable)",
    )
    app.add_argument(
        "--allow-install", action="store_true", help="Offer separately confirmed pinned tool setup"
    )
    app.add_argument("--port", type=int, default=0, help="Loopback port (default: automatically assigned)")
    app.add_argument("--lang", choices=["en", "zh"], default="en")
    app.add_argument(
        "--no-open", action="store_true", help="Print the local session link without launching a browser"
    )
    explore = command("explore", "Create and open a local GRiTS Explorer snapshot", sub)
    explore.add_argument("--no-open", action="store_true", help="Write the file without opening a browser")
    for action in (report, explore):
        action.add_argument("--output", type=Path, help="New local .html path")
        action.add_argument("--lang", choices=["en", "zh"], default="en")


def _project(args):
    from .project import Project

    if args.workspace is not None and args.folder is not None:
        raise ValueError("Specify the project folder once, as a positional argument or with --workspace")
    folder = args.workspace or args.folder
    step = "explore" if args.action == "explore" else args.step
    if step in ("init", "demo") and folder is None:
        raise ValueError("Specify a project folder to create")
    if step == "init":
        area = _boundary(GRiTS(folder), args)
        if area is None:
            raise ValueError("Use --bbox, --geojson or --region")
        return Project.create(
            folder,
            args.region or area,
            args.start,
            args.end,
            args.variables,
            sources=args.sources,
            tile=args.tile,
            track=args.track,
            budget_mib=args.budget_mib,
            name=args.name,
        ).config
    if step == "demo":
        return Project.demo(folder).status()
    project = Project(folder or Path.cwd())
    match step:
        case "plan":
            return project.plan(online=args.online)
        case "download":
            return project.download(args.confirm, max_mib=args.max_mib)
        case "build":
            return project.build()
        case "update":
            return project.update(end=args.end)
        case "status":
            return project.status()
        case "series":
            return project.series(args.variable, csv_path=args.csv)
        case "report" | "explore":
            path = project.report(args.output, language=args.lang)
            result = {"report": str(path)}
            if step == "explore" and not args.no_open:
                import webbrowser

                result["opened"] = webbrowser.open(path.as_uri())
            return result


def parser():
    p = argparse.ArgumentParser(
        prog="grits", description="Explore GRiTS Data Cubes and query registered data."
    )
    try:
        release = version("grits-data-cubes-agent")
    except PackageNotFoundError:
        release = "source checkout"
    p.add_argument("--version", action="version", version=release)
    p.add_argument("--workspace", type=Path, help="Explicit workspace (no automatic discovery)")
    sub = p.add_subparsers(dest="action", required=True)

    lookup = sub.add_parser("tools", help="Search product profiles offline")
    lookup.add_argument("term", nargs="?", default="")
    lookup.add_argument("--source")
    bay = sub.add_parser("shenzhen", help="Count 2017–2025 UTC months from the published S2/HLS flags")
    bay.add_argument("--start", default="2017-01")
    bay.add_argument("--stop", default="2026-01", help="Exclusive YYYY-MM")
    bay.add_argument("--details", action="store_true")

    case = sub.add_parser("series", help="Read synthetic or local Shenzhen Bay case exports")
    origin = case.add_mutually_exclusive_group(required=True)
    origin.add_argument("--demo", action="store_true", help="Two synthetic months")
    origin.add_argument("--local", action="store_true", help="Explicitly registered case exports")
    origin.add_argument("--input", type=Path, help="Directory containing case exports")
    case.add_argument("--month")
    case.add_argument("--source", choices=series.SERIES)
    case.add_argument("--records", action="store_true")
    case.add_argument("--overlap", nargs="+", choices=series.MONTHLY)

    for action, help_text in (
        ("install", "Plan isolated installs for selected providers."),
        ("update", "Compare managed environments with bundled pins. Defaults to all providers."),
    ):
        command = sub.add_parser(action, help=help_text)
        command.add_argument("sources", nargs="*")
        command.add_argument("--profile", choices=[*manager.PROFILES, "all"])
        command.add_argument(
            "--apply", action="store_true", help="Install software after reviewing the preview"
        )
    run = sub.add_parser("run", help="Invoke a provider explicitly. Its own permissions and charges apply.")
    run.add_argument(
        "--command", help="Executable from the plan, required for providers with several commands"
    )
    run.add_argument("source")
    run.add_argument("args", nargs=argparse.REMAINDER)

    sub.add_parser("init", help="Initialize a local workspace").add_argument("folder", type=Path)
    catalog = sub.add_parser("catalog", help="Inspect or register local inputs")
    operations = catalog.add_subparsers(dest="operation", required=True)
    operations.add_parser("list")
    operations.add_parser(
        "build", help="Verify and register an existing NTL, S3 or ERA5 job offline"
    ).add_argument("job_id", metavar="JOB_ID")
    discover = operations.add_parser("discover", help="Identify candidate inputs without registering them")
    discover.add_argument("root", type=Path)
    discover.add_argument(
        "--children", action="store_true", help="Inspect direct children instead of the root"
    )
    add = operations.add_parser("add")
    add.add_argument("kind", choices=KINDS)
    add.add_argument("root", type=Path)
    add.add_argument(
        "--also", type=Path, action="append", help="Additional ntl, s3 or era5 batch. Repeat as needed."
    )
    add.add_argument("--old-roots", nargs=2, metavar=("OLD_S2", "OLD_SCL"), help="Relocated scl only")

    region = sub.add_parser("region", help="Save or list reusable local boundaries")
    boundaries = region.add_subparsers(dest="operation", required=True)
    create = boundaries.add_parser("add", allow_abbrev=False)
    create.add_argument("name")
    _boundary_options(create)
    boundaries.add_parser("list")
    query = sub.add_parser(
        "query", allow_abbrev=False, help="Query registered series by point or region and UTC date range"
    )
    _boundary_options(query, saved=True)
    query.add_argument("--lon", type=float)
    query.add_argument("--lat", type=float)
    query.add_argument(
        "--window-m", default=0, type=int, help="Full window width in metres, zero for one cell"
    )
    query.add_argument("--start", required=True, help="Inclusive YYYY-MM-DD")
    query.add_argument("--end", required=True, help="Exclusive YYYY-MM-DD")
    query.add_argument(
        "--variables", nargs="+", help="Specific source.variable keys. Defaults to all registered variables."
    )
    query.add_argument("--tile")
    query.add_argument("--track")
    detail = query.add_mutually_exclusive_group()
    detail.add_argument("--compare", action="store_true", help="Compare UTC months of accepted labels")
    detail.add_argument("--coverage", action="store_true", help="Omit records")
    detail.add_argument(
        "--plan", action="store_true", help="Report local gaps and catalogue search windows offline"
    )
    detail.add_argument(
        "--online", action="store_true", help="Check public metadata for empty bins of explicit variables"
    )
    method = query.add_mutually_exclusive_group()
    method.add_argument(
        "--build",
        action="store_true",
        help="Build a region from registered grids offline, or preview a capped build with --online",
    )
    method.add_argument(
        "--point-cube",
        action="store_true",
        help="Review bounded S1/S2/HLS/Landsat point sampling, Zarr build and registration with --online",
    )
    query.add_argument("--confirm", metavar="JOB_ID", help="Recheck and run one reviewed --online job")
    query.add_argument("--max-mib", type=int, help="Required transfer limit for a confirmed download")
    _projects(sub)
    mcp = sub.add_parser("mcp", allow_abbrev=False, help="Serve read-only tools over stdio")
    mcp.add_argument("--online", action="store_true", help="Expose public metadata lookup in this workspace")
    return p


def dispatch(args):
    client = GRiTS(args.workspace)
    match args.action:
        case "explorer":
            from .explorer_server import serve

            if args.workspace and args.folder:
                raise ValueError("Specify the writable library only once")
            return serve(
                args.folder or args.workspace or Path("grits-projects"),
                args.catalog_root,
                port=args.port,
                language=args.lang,
                launch=not args.no_open,
                allow_install=args.allow_install,
            )
        case "project" | "explore":
            return _project(args)
        case "tools":
            return client.tools(args.term, args.source)
        case "shenzhen":
            return client.shenzhen(args.start, args.stop, details=args.details)
        case "series":
            if args.input is None:
                return client.case(
                    mode="synthetic" if args.demo else "local",
                    month=args.month,
                    source=args.source,
                    details=args.records,
                    overlap=args.overlap,
                )
            data = series.local_inputs(args.input)
            if args.overlap:
                if args.month or args.source or args.records:
                    raise ValueError("Use overlap separately")
                return series.overlap(data, args.overlap, mode="local")
            return series.report(
                data, mode="local", month=args.month, source=args.source, details=args.records
            )
        case "install":
            action = manager.install if args.apply else manager.plan
            return action(args.sources, args.profile)
        case "update":
            action = manager.update if args.apply else manager.updates
            return action(args.sources, args.profile)
        case "run":
            raise SystemExit(manager.run(args.source, args.command, args.args))
        case "init":
            return GRiTS(args.folder).init()
        case "catalog":
            if args.operation == "discover":
                return client.discover(args.root, args.children)
            if args.operation == "build":
                return client.build(args.job_id)
            if args.operation == "list":
                return client.inventory()
            return client.add(args.kind, args.root, old_roots=args.old_roots, also=args.also)
        case "region":
            if args.operation == "list":
                return client.regions()
            return client.add_region(args.name, _boundary(client, args))
        case "query":
            if client.workspace is None:
                raise ValueError("Pass --workspace before query")
            aoi = _boundary(client, args)
            regional = aoi is not None
            if regional:
                if args.lon is not None or args.lat is not None or args.window_m or args.point_cube:
                    raise ValueError("Choose a point or one region, without a point window")
            else:
                if args.lon is None or args.lat is None:
                    raise ValueError("Specify both --lon and --lat or one region")
                aoi = client.point(args.lon, args.lat, args.window_m)
            if args.build and not args.online:
                if not regional:
                    raise ValueError("--build requires --online for a point")
                if args.compare or args.plan or args.coverage:
                    raise ValueError("Use --build separately from read-only views")
            if args.point_cube and not args.online:
                raise ValueError("--point-cube requires --online")
            if (args.confirm is not None or args.max_mib is not None) and not args.online:
                raise ValueError("--confirm and --max-mib require --online")
            if args.max_mib is not None and args.confirm is None:
                raise ValueError("--max-mib requires a reviewed --confirm JOB_ID")
            action = client.build_region if regional and args.build else client.timeseries
            options = {"point_cube": args.point_cube, "build": args.build} if args.online else {}
            if args.confirm is not None:
                action = client.handoff
                options.update(job_id=args.confirm, max_mib=args.max_mib)
            elif args.online:
                action = client.online_plan
            elif args.plan:
                action = client.acquisition_plan
            elif args.compare:
                action = client.compare
            elif args.coverage:
                action = client.coverage
            return action(
                aoi,
                args.start,
                args.end,
                args.variables,
                tile=args.tile,
                track=args.track,
                **options,
            )
        case "mcp":
            from .server import build_server

            build_server(client, online=args.online).run(transport="stdio")


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        result = dispatch(args)
        if result is not None:
            print(json.dumps(result, allow_nan=False, indent=2))
    except ImportError as exc:
        sys.exit(f"Missing optional dependency {exc.name}. Check the reader extras in docs/USAGE.md.")
    except (OSError, KeyError, TypeError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        sys.exit(f"grits: {exc}")

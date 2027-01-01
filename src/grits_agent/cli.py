"""Command line for local GRiTS workflows."""

import argparse
import json
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from . import GRiTS, manager, series
from .client import KINDS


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

    query = sub.add_parser(
        "query", allow_abbrev=False, help="Query registered series by a point and a UTC date range"
    )
    query.add_argument("--lon", required=True, type=float)
    query.add_argument("--lat", required=True, type=float)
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
        help="Review a bounded build and automatic registration for seven sources with --online",
    )
    method.add_argument(
        "--point-cube",
        action="store_true",
        help="Review bounded S1/S2/HLS/Landsat point sampling, Zarr build and registration with --online",
    )
    query.add_argument("--confirm", metavar="JOB_ID", help="Recheck and run one reviewed --online job")
    query.add_argument("--max-mib", type=int, help="Required transfer limit for a confirmed download")
    mcp = sub.add_parser("mcp", allow_abbrev=False, help="Serve read-only tools over stdio")
    mcp.add_argument("--online", action="store_true", help="Expose public metadata lookup in this workspace")
    return p


def dispatch(args):
    client = GRiTS(args.workspace)
    match args.action:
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
        case "query":
            if client.workspace is None:
                raise ValueError("Pass --workspace before query")
            if args.build and not args.online:
                raise ValueError("--build requires --online")
            if args.point_cube and not args.online:
                raise ValueError("--point-cube requires --online")
            if (args.confirm is not None or args.max_mib is not None) and not args.online:
                raise ValueError("--confirm and --max-mib require --online")
            if args.max_mib is not None and args.confirm is None:
                raise ValueError("--max-mib requires a reviewed --confirm JOB_ID")
            action = client.timeseries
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
                client.point(args.lon, args.lat, args.window_m),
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

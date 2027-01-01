"""Review a local project's gaps and download one approved job using ordinary Python."""

import argparse
import json

from grits_agent import Project


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("folder", help="Folder created with grits project init")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--online", action="store_true", help="Check public metadata for local gaps")
    action.add_argument("--confirm", metavar="JOB_ID", help="Recheck and execute one previously reviewed job")
    parser.add_argument("--max-mib", type=int, help="Required with --confirm")
    args = parser.parse_args()
    if (args.confirm is None) != (args.max_mib is None):
        parser.error("Use --confirm and --max-mib together")

    project = Project(args.folder)
    if args.confirm is not None:
        receipt = project.download(args.confirm, max_mib=args.max_mib)
        print(json.dumps(receipt, indent=2))
        print("Explorer", project.report())
        return

    plan = project.plan(online=args.online)
    for task in plan["tasks"]:
        for key, info in task["series"].items():
            print(
                key,
                task["start"],
                task["end"],
                info.get("empty_bins", "?"),
                "empty bins",
                task.get("next", info["next"]),
            )
    print(
        json.dumps({"budget": plan["budget"], "providers": plan["providers"], "jobs": plan["jobs"]}, indent=2)
    )


if __name__ == "__main__":
    main()

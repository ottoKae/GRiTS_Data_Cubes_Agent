"""Compare independent producer commits. Never import or run producer code."""

import argparse
import json
import os
import re
import subprocess
import tomllib
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "src" / "grits_agent"
REVISION = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
VERSION_FILES = {"hls": "src/hlsgrits/__version__.py", "ntl": "nltgrits/__init__.py"}


def git(*args, cwd=None):
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_NO_LAZY_FETCH": "1", "GIT_OPTIONAL_LOCKS": "0"}
    return (
        subprocess.run(
            ["git", "-c", "credential.helper=", "-c", "http.extraHeader=", *args],
            cwd=cwd,
            env=env,
            capture_output=True,
            check=True,
            timeout=40,
        )
        .stdout.decode("utf-8")
        .strip()
    )


def metadata(repo, folder):
    """Pin all metadata reads in this check to one commit."""
    if not re.fullmatch(r"https://github\.com/ottoKae/[\w-]+-GRiTS", repo):
        raise ValueError("Unexpected repository")
    if folder is None:
        revision = git("ls-remote", "--exit-code", repo, "refs/heads/main").split()[0]

        def read(path):
            url = f"https://raw.githubusercontent.com/ottoKae/{repo.rsplit('/', 1)[1]}/{revision}/{path}"
            limit = 256 * 1024
            for attempt in range(2):
                try:
                    with urlopen(url, timeout=25) as response:
                        size = response.headers.get("Content-Length")
                        data = response.read(limit + 1)
                    if len(data) > limit:
                        raise ValueError("Provider metadata too large")
                    if size is not None and len(data) != int(size):
                        raise OSError("Truncated metadata")
                    return data.decode("utf-8-sig")
                except (OSError, HTTPException):
                    if attempt:
                        raise

    else:
        top, revision = git("rev-parse", "--show-toplevel", "HEAD", cwd=folder).splitlines()
        if Path(top).resolve() != folder.resolve():
            raise ValueError("Expected an independent Git checkout")

        def read(path):
            return git("show", f"{revision}:{path}", cwd=folder)

    if not REVISION.fullmatch(revision):
        raise ValueError("Invalid commit ID")
    return revision, read


def inspect(key, spec, repo, folder):
    row = {"id": key, "version": spec["version"], "revision": spec["revision"]}
    try:
        rev, read = metadata(repo, folder)
        if folder is not None:
            files = ["pyproject.toml"]
            if key in VERSION_FILES:
                files.append(VERSION_FILES[key])
            row["metadata_modified"] = bool(git("status", "--porcelain", "--", *files, cwd=folder))
        project = tomllib.loads(read("pyproject.toml"))["project"]
        version = project.get("version")
        if not version and key in VERSION_FILES and "version" in project.get("dynamic", []):
            source = read(VERSION_FILES[key])
            (version,) = re.findall(r"""^__version__\s*=\s*["']([\w.+-]+)["']""", source, re.MULTILINE)
        row.update(candidate=rev, candidate_version=version)
        checks = {
            "package": project["name"] == spec["package"],
            "version": isinstance(version, str) and bool(re.fullmatch(r"[0-9][a-zA-Z0-9.+!-]*", version)),
            "python": project.get("requires-python") == spec["python"],
            "commands": set(spec["commands"]) <= project.get("scripts", {}).keys(),
            "extras": set(spec.get("extras", [])) <= project.get("optional-dependencies", {}).keys(),
        }
        issues = [k for k, ok in checks.items() if not ok]
        if rev == spec["revision"] and version != spec["version"]:
            issues.append("pinned_version")
        if issues:
            return dict(row, state="review_contract", issues=issues)
        if rev == spec["revision"]:
            return dict(row, state="pinned")
        if folder is not None:
            try:
                paths = git(
                    "diff",
                    "--no-ext-diff",
                    "--name-only",
                    "--no-renames",
                    spec["revision"],
                    rev,
                    "--",
                    cwd=folder,
                ).splitlines()
            except subprocess.CalledProcessError:
                row["readme_only"] = None  # A shallow checkout may lack the pinned commit.
            else:
                row["readme_only"] = bool(paths) and set(paths) <= {
                    "README.md",
                    "README.zh-CN.md",
                    "README_EN.md",
                }
        return dict(row, state="revision_changed" if version == spec["version"] else "version_changed")
    except (
        OSError,
        HTTPException,
        subprocess.SubprocessError,
        KeyError,
        ValueError,
        TypeError,
        AttributeError,
        IndexError,
    ) as e:
        return dict(row, state="unavailable", error=type(e).__name__)


def prepare(row, expected, repo, registry, project):
    """Edit the Agent checkout only, after explicit review of a public main commit."""
    if row["state"] not in ("revision_changed", "version_changed") or row["candidate"] != expected:
        raise ValueError("Expected a reviewed, unchanged public candidate with matching interfaces")
    key = row["id"]
    versions = json.loads(registry.read_text(encoding="utf-8"))
    spec = versions[key]
    if (spec["revision"], spec["version"]) != (row["revision"], row["version"]):
        raise ValueError("Registry changed during review")
    source = project.read_text(encoding="utf-8")
    extras = tomllib.loads(source)["project"]["optional-dependencies"]
    if key in extras and any(" @ " in dep for dep in extras[key]):
        before = f"{spec['package']} @ {repo}/archive/{spec['revision']}.zip"
        if before not in extras[key] or source.count(before) != 1:
            raise ValueError("Review the reader dependency manually")
        source = source.replace(before, before.replace(spec["revision"], expected))
        project.write_text(source, encoding="utf-8", newline="\n")
    spec.update(version=row["candidate_version"], revision=expected)
    registry.write_text(json.dumps(versions, indent=2) + "\n", encoding="utf-8", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--root", type=Path, help="Parent of local checkouts, committed HEAD only")
    source.add_argument("--github", action="store_true", help="Check public main and read immutable metadata")
    parser.add_argument("ids", nargs="*", help="Default: all registered tools")
    parser.add_argument("--prepare", metavar="ID@COMMIT", help="Update one reviewed pin in this checkout")
    parser.add_argument(
        "--checkout",
        action="append",
        default=[],
        metavar="ID=PATH",
        help="Override a local checkout path with --root",
    )
    args = parser.parse_args()
    profiles = json.loads((REGISTRY / "tools.json").read_text(encoding="utf-8"))
    repos = {p["id"]: p["repository"] for p in profiles}
    registry = REGISTRY / "versions.json"
    pins = json.loads(registry.read_text(encoding="utf-8"))
    selected = list(dict.fromkeys(args.ids or pins))
    if args.prepare is not None:
        key, _, expected = args.prepare.partition("@")
        if not args.github or args.ids or not REVISION.fullmatch(expected):
            parser.error("Use --github --prepare ID@FULL_COMMIT without positional IDs")
        selected = [key]
    if not set(selected) <= pins.keys() or pins.keys() != repos.keys():
        parser.error("Check provider IDs and registry alignment")

    folders = {}
    for value in args.checkout:
        name, _, path = value.partition("=")
        if args.github or name not in selected or name in folders or not path:
            parser.error("Use --checkout ID=PATH once per selected local tool with --root")
        folders[name] = Path(path)

    def check(key):
        repo = repos[key]
        folder = folders.get(key, args.root / repo.rsplit("/", 1)[1]) if args.root else None
        return inspect(key, pins[key], repo, folder)

    with ThreadPoolExecutor(max_workers=3) as pool:
        rows = list(pool.map(check, selected))
    if args.prepare is not None:
        try:
            prepare(rows[0], expected, repos[key], registry, ROOT / "pyproject.toml")
        except ValueError as error:
            parser.error(str(error))
        rows[0]["prepared"] = True
    print(json.dumps(rows, indent=2))
    return int(any(r["state"] in ("review_contract", "unavailable") for r in rows))


if __name__ == "__main__":
    raise SystemExit(main())

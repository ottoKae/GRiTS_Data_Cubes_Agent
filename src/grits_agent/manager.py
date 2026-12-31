"""A pinned tool registry. Installation and execution are human CLI actions only."""

import json
import os
import subprocess
import sys
import venv
from pathlib import Path

from .series import CATALOG, tools

PROFILES = {
    "optical": ("s2", "landsat", "hls"),
    "thermal": ("s3", "era5"),
    "urban": ("s1", "s2", "landsat", "ntl"),
    "radar": ("s1",),
    "forest": ("s1", "s2", "hls", "lidar", "aef"),
    "atmosphere": ("s5p", "era5"),
    "phenology": ("hls", "s2", "phenocam"),
}


def plan(sources=(), profile=None):
    """Resolve only bundled software references, never an external manifest or user URL."""
    builds = json.loads(CATALOG.with_name("versions.json").read_text(encoding="utf-8"))
    if profile is not None:
        if sources or profile not in (*PROFILES, "all"):
            raise ValueError("Choose tool IDs or one registered profile")
        sources = builds if profile == "all" else PROFILES[profile]
    if not sources or not set(sources) <= builds.keys():
        raise ValueError("Choose one or more registered tool IDs")
    registry = {p["id"]: p for p in tools()}
    return [
        dict(id=key, repository=registry[key]["repository"], **builds[key]) for key in dict.fromkeys(sources)
    ]


def _directory(spec):
    # A previous base install can expose console scripts without their optional libraries.
    key = "+".join([spec["revision"], *spec.get("extras", [])])
    return Path.home() / ".grits" / "providers" / spec["id"] / key


def _requirement(spec):
    package = spec["package"]
    if spec.get("extras"):
        package += "[" + ",".join(spec["extras"]) + "]"
    return f"{package} @ {spec['repository']}/archive/{spec['revision']}.zip"


def _bin(folder, name):
    return folder / ("Scripts" if os.name == "nt" else "bin") / (name + (".exe" if os.name == "nt" else ""))


def _check(folder, spec):
    if not all(_bin(folder, name).is_file() for name in spec["commands"]):
        raise ValueError("Missing provider executable. Check the isolated installation.")
    cmd = "import importlib.metadata as m,sys;print(m.version(sys.argv[1]))"
    installed = subprocess.check_output(
        [_bin(folder, "python"), "-I", "-c", cmd, spec["package"]], text=True
    ).strip()
    if installed != spec["version"]:
        raise ValueError("Installed provider version disagrees with the registry")


def install(sources=(), profile=None):
    """Explicitly install immutable source revisions into separate Python environments."""
    results = []
    for spec in plan(sources, profile):
        folder = _directory(spec)
        marker = folder / ".grits-ready"
        if not marker.is_file():
            if folder.exists():
                raise ValueError(
                    f"Incomplete environment at {folder}. Inspect and move it aside before retrying."
                )
            folder.mkdir(parents=True, exist_ok=False)
            venv.EnvBuilder(with_pip=True).create(folder)
            subprocess.run(
                [
                    _bin(folder, "python"),
                    "-I",
                    "-m",
                    "pip",
                    "--isolated",
                    "--disable-pip-version-check",
                    "--no-input",
                    "install",
                    _requirement(spec),
                ],
                check=True,
                stdout=sys.stderr,
            )
            _check(folder, spec)
            marker.write_text(spec["revision"], encoding="ascii")
        else:
            if marker.read_text(encoding="ascii") != spec["revision"]:
                raise ValueError("Provider revision marker disagrees with the plan")
            _check(folder, spec)
        results.append({"id": spec["id"], "version": spec["version"], "commands": spec["commands"]})
    return results


def run(source, command, args):
    (spec,) = plan([source])
    commands = spec["commands"]
    if not command and len(commands) == 1:
        (command,) = commands
    if command not in commands:
        raise ValueError("Choose --command from " + ", ".join(commands))
    folder = _directory(spec)
    marker = folder / ".grits-ready"
    if not marker.is_file() or marker.read_text(encoding="ascii") != spec["revision"]:
        raise ValueError(f"Install {source} before running it")
    _check(folder, spec)
    return subprocess.run([_bin(folder, command), *args], check=False).returncode

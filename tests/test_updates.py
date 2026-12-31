"""Exercise offline user updates and the independent maintainer checkout workflow."""

import json
import runpy
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from grits_agent import GRiTS, manager

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "providers.py"
REGISTRY = ROOT / "src" / "grits_agent" / "versions.json"


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    assert Path.home() == tmp_path


def mark(spec):
    path = manager._directory(spec)
    path.mkdir(parents=True)
    (path / ".grits-ready").write_text(spec["revision"], encoding="ascii")
    for command in ("python", *spec["commands"]):
        exe = manager._bin(path, command)
        exe.parent.mkdir(exist_ok=True)
        exe.touch()  # A preview must never try to execute even the interpreter.
    return path


def test_only_existing_managed_tools_are_updated(isolated, monkeypatch):
    first, second = GRiTS.plan(["s1", "ntl"])
    current = mark(first)
    old = mark({**second, "extras": []})
    mark({**second, "revision": "f" * 64})
    unrelated = old.parent / "notes"
    unrelated.mkdir()
    (unrelated / ".grits-ready").touch()
    before = GRiTS.updates()
    by_id = {r["id"]: r for r in before}
    assert len(before) == 12 and by_id["s1"]["state"] == "current"
    assert by_id["ntl"]["state"] == "change_required" and len(by_id["ntl"]["installed"]) == 2
    assert by_id["ntl"]["target"].endswith("+download")
    assert by_id["era5"]["state"] == "not_installed"
    preview = subprocess.check_output([sys.executable, "-I", "-B", "-m", "grits_agent", "update"])
    assert json.loads(preview) == before
    assert manager.update(profile="optical")["updated"] == []
    calls = []

    def install(selected):
        calls.append(selected)
        for spec in GRiTS.plan(selected):
            mark(spec)

    monkeypatch.setattr(manager, "install", install)
    assert manager.update()["updated"] == ["ntl"]
    assert manager.update()["updated"] == []
    assert calls == [["ntl"]]
    assert old.exists() and current.exists() and unrelated.exists()
    assert GRiTS.updates(["ntl"])[0]["state"] == "current"


def test_interrupted_target_blocks_apply_before_installing_anything(isolated):
    s1, s2 = GRiTS.plan(["s1", "s2"])
    mark({**s1, "revision": "d" * 40})
    path = mark(s2)
    (path / ".grits-ready").write_text("wrong")
    assert GRiTS.updates(["s2"])[0]["state"] == "incomplete"
    with pytest.raises(ValueError, match="incomplete"):
        manager.update()
    assert not manager._directory(s1).exists()
    assert (path / ".grits-ready").read_text() == "wrong"


def test_installed_registry_agrees_with_checkout_and_optional_readers():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    extras = project["optional-dependencies"]
    pins = json.loads(REGISTRY.read_text(encoding="utf-8"))
    for p in GRiTS.plan(profile="all"):
        key = p["id"]
        assert pins[key] == {k: v for k, v in p.items() if k not in ("id", "repository")}
        if key in {"s5p", "ntl", "landsat", "s3"}:
            assert extras[key] == [f"{p['package']} @ {p['repository']}/archive/{p['revision']}.zip"]


@pytest.mark.parametrize("key", ["ntl", "hls"])
def test_check_committed_dynamic_versions_without_importing_producers(tmp_path, key):
    script = runpy.run_path(str(SCRIPT))
    (spec,) = GRiTS.plan([key])
    directory = tmp_path / ("custom" if key == "ntl" else spec["repository"].split("/")[-1])
    directory.mkdir()

    def git(*args):
        subprocess.run(
            [
                "git",
                "-c",
                "user.name=Test",
                "-c",
                "user.email=fixture@localhost",
                "-c",
                "commit.gpgSign=false",
                *args,
            ],
            cwd=directory,
            check=True,
            capture_output=True,
        )

    git("init", "-q")
    source = directory / script["VERSION_FILES"][key]
    source.parent.mkdir(parents=True)
    source.write_text('__version__ = "9.9.0"\nraise AssertionError("must not execute")\n')
    project = directory / "pyproject.toml"
    project.write_text(f"""[project]
name = "{spec["package"]}"
dynamic = ["version"]
requires-python = "{spec["python"]}"
[project.scripts]
{spec["commands"][0]} = "demo:main"
[project.optional-dependencies]
download = []
""")
    git("add", ".")
    git("commit", "-qm", "Test upstream")
    source.write_text('__version__ = "dirty"\n')
    args = [sys.executable, "-I", "-B", SCRIPT, "--root", tmp_path, key]
    if key == "ntl":
        args += ["--checkout", f"ntl={directory}"]
    payload = subprocess.check_output(args)
    (row,) = json.loads(payload)
    assert row["state"] == "version_changed" and row["candidate_version"] == "9.9.0"
    assert row["metadata_modified"]
    git("restore", ".")
    (directory / "README.md").write_text("Docs")
    git("add", "README.md")
    git("commit", "-qm", "Update docs")
    pin = dict(spec, version="9.9.0", revision=row["candidate"])
    change = script["inspect"](key, pin, spec["repository"], directory)
    assert change["state"] == "revision_changed" and change["readme_only"]
    assert not change["metadata_modified"]
    project.write_text(project.read_text().replace(spec["commands"][0] + " =", "different ="))
    git("commit", "-qam", "Changed contract")
    blocked = script["inspect"](key, pin, spec["repository"], directory)
    assert blocked["state"] == "review_contract" and "commands" in blocked["issues"]


def test_prepare_changes_only_the_selected_agent_pin_and_its_reader(tmp_path):
    prepare = runpy.run_path(str(SCRIPT))["prepare"]
    (spec,) = GRiTS.plan(["ntl"])
    registry = tmp_path / "versions.json"
    registry.write_bytes(REGISTRY.read_bytes())
    project = tmp_path / "pyproject.toml"
    project.write_bytes((ROOT / "pyproject.toml").read_bytes())
    old = project.read_text(encoding="utf-8")
    candidate = "a" * 64
    row = dict(spec, candidate=candidate, candidate_version="9.0", state="version_changed")
    with pytest.raises(ValueError, match="unchanged"):
        prepare(row, "b" * 64, spec["repository"], registry, project)
    assert registry.read_bytes() == REGISTRY.read_bytes() and project.read_text(encoding="utf-8") == old
    prepare(row, candidate, spec["repository"], registry, project)
    pins = json.loads(REGISTRY.read_bytes())
    pins["ntl"].update(version="9.0", revision=candidate)
    assert json.loads(registry.read_bytes()) == pins
    assert project.read_text(encoding="utf-8") == old.replace(spec["revision"], candidate)

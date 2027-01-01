"""Account for confirmed product transfers, including direct queries in a project."""

import sqlite3
from contextlib import closing, contextmanager

from .point_cube import _local

MIB = 2**20


@contextmanager
def _ledger(folder, *, write=False):
    path = _local(folder / "transfers.sqlite")
    try:
        mode = "rw" if write else "ro"
        with closing(sqlite3.connect(f"{path.as_uri()}?mode={mode}", uri=True)) as db, db:
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db
    except sqlite3.Error as exc:
        raise ValueError("Check the project's local transfer ledger") from exc


def initialize(folder):
    path = _local(folder / "transfers.sqlite")
    with path.open("xb"):
        pass
    with _ledger(folder, write=True) as db:
        db.execute(
            "CREATE TABLE charges (id INTEGER PRIMARY KEY, job TEXT NOT NULL, "
            "bytes INTEGER NOT NULL CHECK(bytes >= 0), state TEXT NOT NULL)"
        )


def _totals(db, ceiling):
    charged, pending, count = db.execute(
        "SELECT coalesce(sum(bytes),0),coalesce(sum(CASE WHEN state='held' THEN bytes END),0),"
        "count(*) FROM charges"
    ).fetchone()
    return {
        "limit_mib": ceiling,
        "charged_bytes": charged,
        "held_bytes": pending,
        "remaining_bytes": max(0, ceiling * MIB - charged),
        "attempts": count,
    }


def summary(folder, ceiling):
    with _ledger(folder) as db:
        return _totals(db, ceiling)


def reserve(folder, job_id, max_mib):
    """Commit the full cap before starting the producer. A crash cannot free an unknown transfer."""
    if not (folder / "transfers.sqlite").exists() and not (folder.parent / "project.yaml").exists():
        return None
    from .project import Project

    project = Project(folder.parent)
    with _ledger(folder, write=True) as db:
        totals = _totals(db, project.config["budget_mib"])
        if type(max_mib) is not int or not 1 <= max_mib <= totals["remaining_bytes"] // MIB:
            left = totals["remaining_bytes"] // MIB
            raise ValueError(f"Project transfer budget has {left} whole MiB left. Review project.yaml.")
        return db.execute(
            "INSERT INTO charges (job, bytes, state) VALUES (?, ?, 'held')", (job_id, max_mib * MIB)
        ).lastrowid


def settle(folder, debit, receipt):
    if debit is None:
        return
    field = "reserved_bytes" if "reserved_bytes" in receipt else "transferred_bytes"
    count = receipt[field]
    if type(count) is not int or count < 0:
        raise ValueError("Invalid project transfer receipt")
    with _ledger(folder, write=True) as db:
        updated = db.execute(
            "UPDATE charges SET bytes=?,state=? WHERE id=? AND state='held' AND job=? AND bytes>=?",
            (count, field, debit, receipt["job_id"], count),
        )
        if not updated.rowcount:
            raise ValueError("Transfer disagrees with the project reservation")

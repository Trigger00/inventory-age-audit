"""Append new events and publish the changed items' projections atomically."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable
from pathlib import Path

from .model import InvalidLedger, Movement, allocate

SQL = Path(__file__).resolve().parents[1] / "sql"


def connect(path: str | Path = ":memory:") -> sqlite3.Connection:
    db = sqlite3.connect(path, isolation_level=None, timeout=10)
    db.executescript((SQL / "schema.sql").read_text(encoding="utf-8"))
    return db


def reconcile(db: sqlite3.Connection) -> dict:
    rows = db.execute((SQL / "reconcile.sql").read_text(encoding="utf-8"))
    return {
        kind: {"keys": keys, "mismatches": bad, "difference": delta}
        for kind, keys, bad, delta in rows
    }


def _rebuild(db: sqlite3.Connection, item: str, version: int) -> None:
    rows = db.execute(
        """SELECT event, item, minute, src, dst, units
           FROM movements WHERE item=? ORDER BY minute""",
        (item,),
    )
    stock, sales = allocate(Movement(*row) for row in rows)
    db.execute("INSERT INTO revisions VALUES (?,?)", (item, version))
    db.executemany(
        "INSERT INTO remaining VALUES (?,?,?,?,?,?,?)",
        (
            (item, version, site, p.path[0], p.path[-1], p.units, json.dumps(p.path))
            for site, p in stock
        ),
    )
    db.executemany(
        "INSERT INTO consumed VALUES (?,?,?,?,?)",
        ((item, version, *row) for row in sales),
    )


def publish(db: sqlite3.Connection, incoming: Iterable[Movement]) -> dict:
    """Deduplicate by stable event ID. Changed payloads require manual review.

    A write lock serializes writers. The batch, original events, projections and
    reconciliation become visible together. An all-duplicate retry is a no-op.
    """
    db.execute("BEGIN IMMEDIATE")
    try:
        last = db.execute("SELECT COALESCE(MAX(version), 0) FROM batches").fetchone()[0]
        version = last + 1
        db.execute("INSERT INTO batches VALUES (?,0,0,0)", (version,))
        touched = set()
        added = duplicates = 0
        for movement in incoming:
            row = movement.row()
            try:
                changed = db.execute(
                    """INSERT INTO movements VALUES (?,?,?,?,?,?,?)
                       ON CONFLICT(event) DO NOTHING""",
                    (*row, version),
                ).rowcount
            except sqlite3.IntegrityError as exc:
                raise InvalidLedger(
                    f"Invalid or ambiguous event {movement.event}"
                ) from exc
            if changed:
                added += 1
                touched.add(movement.item)
                continue
            known = db.execute(
                "SELECT event,item,minute,src,dst,units FROM movements WHERE event=?",
                (movement.event,),
            ).fetchone()
            if row != known:
                raise InvalidLedger(f"Conflicting payload for {movement.event}")
            duplicates += 1

        if not touched:
            db.rollback()
            return {
                "version": last,
                "inserted": 0,
                "duplicates": duplicates,
                "rebuilt": 0,
            }

        for item in sorted(touched):
            _rebuild(db, item, version)
        checks = reconcile(db)
        if any(c["mismatches"] for c in checks.values()):
            raise InvalidLedger(f"Quantity mismatch: {checks}")
        db.execute(
            "UPDATE batches SET inserted=?,duplicates=?,items=? WHERE version=?",
            (added, duplicates, len(touched), version),
        )
        db.commit()
        return {
            "version": version,
            "inserted": added,
            "duplicates": duplicates,
            "rebuilt": len(touched),
        }
    except BaseException:
        db.rollback()
        raise

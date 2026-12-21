"""Run the demo or validate a delivery in a local ledger."""

from __future__ import annotations

import argparse
import csv
import json
from contextlib import closing
from pathlib import Path

from .model import InvalidLedger, Movement
from .store import connect, publish, reconcile
from .study import run, write


def read_csv(path):
    fields = ["event", "item", "minute", "src", "dst", "units"]
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        if next(reader, None) != fields:
            raise InvalidLedger(f"Required header: {','.join(fields)}")
        for n, row in enumerate(reader, start=2):
            try:
                event, item, minute, src, dst, units = [v.strip() for v in row]
                yield Movement(
                    event, item, int(minute), src or None, dst or None, int(units)
                )
            except ValueError as exc:
                raise InvalidLedger(f"Line {n}: {exc}") from exc


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    tasks = parser.add_subparsers(dest="action", required=True)
    example = tasks.add_parser("demo", help="reproduce the synthetic inventory audit")
    example.add_argument("--out", type=Path, default=Path("build"))
    example.add_argument(
        "--db", default=":memory:", help="optional new SQLite database"
    )
    delivery = tasks.add_parser("ingest", help="apply one CSV delivery atomically")
    delivery.add_argument("csv", type=Path)
    delivery.add_argument("--db", required=True, help="SQLite database")
    args = parser.parse_args(argv)
    with closing(connect(args.db)) as db:
        try:
            if args.action == "ingest":
                result = {
                    "batch": publish(db, read_csv(args.csv)),
                    "checks": reconcile(db),
                }
            else:
                report = run(db)
                write(report, args.out)
                result = {
                    k: v for k, v in report.items() if k not in ("after", "before")
                }
        except (ValueError, OSError) as exc:
            parser.error(str(exc))
    print(json.dumps(result, indent=2))

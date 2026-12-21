"""Reproducible experiment and compact aggregates for the interactive report."""

from __future__ import annotations

import json
from collections import Counter
from contextlib import closing
from datetime import timedelta
from itertools import chain
from pathlib import Path

from .sample import DAY, END, ITEMS, SEED, START, deliveries
from .store import SQL, connect, publish, reconcile


def histogram(db, version):
    sql = (SQL / "age.sql").read_text(encoding="utf-8")
    first, local = Counter(), Counter()
    held = 0
    examples = []
    for item, site, units, path, true_age, site_age in db.execute(
        sql, {"day": DAY, "version": version}
    ):
        if not 0 <= site_age <= true_age <= DAY:
            raise ValueError("Age outside the audit period")
        if not site.startswith("Shop-"):
            continue
        first[true_age] += units
        local[site_age] += units
        held += units
        if item == "P0001" and len(json.loads(path)) == 3:
            examples.append((true_age - site_age, units, path))
    if not examples:
        raise ValueError("The simulation requires a two-hop example")
    _, quantity, path = max(examples)
    route = []
    for event in json.loads(path):
        minute, site = db.execute(
            "SELECT minute,dst FROM movements WHERE event=?", (event,)
        ).fetchone()
        route.append(
            {
                "id": event,
                "site": site,
                "day": (START + timedelta(days=minute // 1440)).isoformat(),
                "age": DAY - minute // 1440,
            }
        )
    return {
        "shop_units": held,
        "receipt": [first[i] for i in range(DAY + 1)],
        "arrival": [local[i] for i in range(DAY + 1)],
        "example": {"item": "P0001", "units": quantity, "route": route},
    }


def count_aged(snapshot, threshold):
    if type(threshold) is not int or not 0 <= threshold <= DAY:
        raise ValueError("Threshold must be inside the study window")
    origin = sum(snapshot["receipt"][threshold:])
    arrival = sum(snapshot["arrival"][threshold:])
    return {"receipt": origin, "arrival": arrival, "missed": origin - arrival}


def canonical(db):
    """Compare the full lot and sales allocations, excluding batch metadata."""
    stock = db.execute(
        "SELECT item,site,receipt,arrival,units,path FROM stock ORDER BY 1,2,3,4,5,6"
    ).fetchall()
    sold = db.execute(
        "SELECT item,receipt,sale,units FROM sold ORDER BY 1,2,3,4"
    ).fetchall()
    return stock, sold


def run(db):
    if db.execute("SELECT COUNT(*) FROM batches").fetchone()[0]:
        raise ValueError("Choose an empty database to reproduce this study")
    first, late = deliveries()
    base = publish(db, first)
    before = histogram(db, base["version"])
    correction = publish(db, late)
    retry = publish(db, late)
    after = histogram(db, correction["version"])
    if before != histogram(db, base["version"]):
        raise RuntimeError("The correction changed the old snapshot")
    if retry["inserted"] or retry["version"] != correction["version"]:
        raise RuntimeError("Repeated delivery changed the batch version")
    with closing(connect()) as reference:
        # Same allocation rule, but a single clean pass and a different order.
        publish(
            reference, sorted(set(chain(first, late)), key=lambda e: (e.item, e.minute))
        )
        observed = canonical(db)
        if observed != canonical(reference):
            raise RuntimeError("Incremental replay differed from a full rebuild")

    return {
        "start": START.isoformat(),
        "end": END.isoformat(),
        "products": ITEMS,
        "seed": SEED,
        "movements": base["inserted"] + correction["inserted"],
        "first": base,
        "correction": correction,
        "retry": retry,
        "checks": reconcile(db),
        "threshold": 60,
        "aged": count_aged(after, 60),
        "open_parcels": len(observed[0]),
        "sale_allocations": len(observed[1]),
        "full_replay_equal": True,
        "original_preserved": True,
        "before": before,
        "after": after,
    }


def write(report, folder: Path):
    folder.mkdir(parents=True, exist_ok=True)
    result = json.dumps(report, indent=2, sort_keys=True)
    (folder / "audit.json").write_text(result + "\n", encoding="utf-8")
    template = Path(__file__).with_name("report.html").read_text(encoding="utf-8")
    data = json.dumps(report, separators=(",", ":"), sort_keys=True).replace(
        "<", "\\u003c"
    )
    (folder / "index.html").write_text(
        template.replace("@@REPORT@@", data), encoding="utf-8"
    )

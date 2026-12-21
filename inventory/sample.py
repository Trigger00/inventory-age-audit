"""Artificial stock movements. No business data, network calls or random files."""

from datetime import date, timedelta
from random import Random

from .model import Movement

END = date(2025, 6, 30)
DAY = 159
START = END - timedelta(days=DAY)
ITEMS = 500
SEED = 314159


def deliveries(items=ITEMS):
    """Two warehouses. Each product takes one of twelve routes through two stores."""
    rng = Random(SEED)
    early, late = [], []

    for i in range(items):
        item = f"P{i + 1:04d}"
        warehouse = f"DC-{1 + i % 2:02d}"
        store = f"Shop-{1 + i % 12:02d}"
        branch = f"Shop-{1 + (i + 5) % 12:02d}"
        ship_rate = rng.randint(45, 87)
        local_rate = rng.randint(24, 68)
        branch_rate = rng.randint(34, 90)
        for cycle in range(40):
            base = cycle * 4 * 1440
            supply = rng.randint(50, 110)
            dispatch = supply * (ship_rate + rng.randint(-3, 3)) // 100
            retail = dispatch * (local_rate + rng.randint(-2, 2)) // 100
            onward = dispatch * rng.randint(12, 23) // 100
            sold = max(1, onward * (branch_rate + rng.randint(-3, 3)) // 100)
            moves = [
                (480, None, warehouse, supply),
                (1440 + 510, warehouse, store, dispatch),
                (2880 + 540, store, None, retail),
                (2880 + 720, store, branch, onward),
                (4320 + 600, branch, None, sold),
            ]
            for seq, (offset, src, dst, units) in enumerate(moves):
                key = f"{item}-{cycle:02d}-{seq}"
                event = Movement(key, item, base + offset, src, dst, units)
                delayed = i % 20 == 0 and cycle == 20 and seq == 0
                (late if delayed else early).append(event)

    # The first delivery includes exact retries and is out of event-time order.
    early.extend(early[: items * 4])
    rng.shuffle(early)
    return early, late

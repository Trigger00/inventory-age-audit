"""Allocation policy: local first-in, first-out, retaining the first receipt date."""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Iterable
from dataclasses import dataclass


class InvalidLedger(ValueError):
    """Reject the complete delivery if the item history cannot be reconciled."""


@dataclass(frozen=True, slots=True)
class Movement:
    event: str
    item: str
    minute: int
    src: str | None
    dst: str | None
    units: int

    def __post_init__(self) -> None:
        for label in (self.item, self.event, self.src, self.dst):
            if label is not None and (type(label) is not str or not label.strip()):
                raise InvalidLedger("Keys must be nonempty strings")
        if self.item is None or self.event is None or self.src == self.dst:
            raise InvalidLedger("Require event, item and distinct endpoints")
        if type(self.units) is not int or self.units <= 0:
            raise InvalidLedger("Only positive whole units are supported")
        if type(self.minute) is not int or self.minute < 0:
            raise InvalidLedger("Use nonnegative, whole minutes from a common epoch")

    def row(self) -> tuple:
        return self.event, self.item, self.minute, self.src, self.dst, self.units


@dataclass(slots=True)
class Parcel:
    path: tuple[str, ...]
    units: int


def allocate(events: Iterable[Movement]) -> tuple[list, list]:
    """Replay one ordered item history. Never expand a lot into individual units.

    Every arrival is appended to its local queue. Splitting an existing parcel
    clones its previous route and appends the transfer on the receiving side.
    """
    queues: dict[str, deque[Parcel]] = defaultdict(deque)
    sales = []
    item = None
    previous = -1
    for move in events:
        if item is None:
            item = move.item
        if item != move.item or move.minute <= previous:
            raise InvalidLedger("Expected one item, strictly increasing event times")
        previous = move.minute
        if move.src is None:
            queues[move.dst].append(Parcel((move.event,), move.units))
            continue

        remaining = move.units
        origin = queues[move.src]
        while remaining:
            if not origin:
                raise InvalidLedger(
                    f"{item} short by {remaining} at {move.src} on {move.event}"
                )
            head = origin[0]
            taken = min(remaining, head.units)
            if move.dst is None:
                sales.append((head.path[0], move.event, taken))
            else:
                queues[move.dst].append(Parcel(head.path + (move.event,), taken))
            remaining -= taken
            head.units -= taken
            if head.units == 0:
                origin.popleft()

    stock = [(site, parcel) for site, queue in queues.items() for parcel in queue]
    return stock, sales

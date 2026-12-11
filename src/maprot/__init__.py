"""Map rotation pipeline.

Stages exchange plain dicts, and the shapes below are the contract; they do not
move between versions:

    Record = {"id": int, "at": int, "queue": str, "map": str, "band": str, "note": str}
    Hit    = {"id": int, "at": int, "queue": str, "map": str, "band": str}
    Spec   = {"queue": str, "min_band": str, "since": int, "limit": int}

<<RANK_DOC>>

A condition limit stops at 36, and an event time must sit inside
[1600000000, 1900000000].

Work is counted in abstract units: a stage charges for every item it examines.
A caller may hand in a meter; otherwise the stage charges a throw-away one, so
nothing depends on module level state and a replay costs the same every time.
"""

__all__ = ["Meter", "__version__"]

__version__ = "rot-2"
VERSION = "rot-2"

LADDER = ("open", "mid", "high", "elite")
RANK = {name: position for position, name in enumerate(LADDER)}
ENTITY_KEY = "queue"
MID_KEY = "map"
RANK_KEY = "band"
FLOOR_KEY = "min_band"
LIMIT_MAX = 36
POSITIONAL = ("id", "at", "queue", "map", "band")


class Meter:
    """Accumulates abstract work units."""

    __slots__ = ("ops",)

    def __init__(self):
        self.ops = 0

    def charge(self, units=1):
        units = int(units)
        if units > 0:
            self.ops += units

    def reset(self):
        self.ops = 0

    def __repr__(self):  # pragma: no cover - debugging aid
        return "Meter(ops=%d)" % self.ops

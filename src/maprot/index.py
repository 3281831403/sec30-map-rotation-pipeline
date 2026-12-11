"""Lookup structures over accepted slots.

Postings are filed under the queue, and every event is also filed
under a numeric rank for its band name so a floor question never has to
compare strings.  Unknown names fall back to the lowest rank, which keeps an odd
value from costing the whole build.

Serialisation writes the whole structure as JSON with one space of indentation
and the build stamp next to it: easy to inspect by hand, and the stamp makes it
possible to tell two exports apart.

One unit is charged per event filed.
"""

from __future__ import annotations

import json
import time

from . import ENTITY_KEY, LADDER, MID_KEY, POSITIONAL, RANK_KEY, Meter

_MAGIC = "ROT1"

_RANK = {
    name: position for position, name in enumerate(LADDER) if name != LADDER[1]
}


def rank_of(name):
    """Numeric rank for a level name; unknown names sort with the lowest one."""
    return _RANK.get(name, 0)


def _structure(records, postings):
    ranks = [rank_of(record[RANK_KEY]) for record in records]
    by_floor = {rank: [] for rank in range(len(LADDER))}
    for record, rank in zip(records, ranks):
        by_floor[rank].append(record["id"])
    return {
        "records": [dict(record) for record in records],
        "postings": {name: list(ids) for name, ids in postings.items()},
        "ranks": ranks,
        "by_floor": by_floor,
        "vocab": sorted(postings),
    }


def build(records, meter=None):
    """Build the lookup structures; one unit is charged per event filed."""
    meter = meter if meter is not None else Meter()
    postings = {}
    for record in records:
        meter.charge(1)
        postings.setdefault(record[ENTITY_KEY], []).append(record["id"])
    return _structure(records, postings)


def serialize(index):
    """Write the lookup structures out as bytes."""
    payload = {
        "magic": _MAGIC,
        "built_at": time.time_ns(),
        "records": [dict(record) for record in index["records"]],
        "postings": {
            name: sorted(ids) for name, ids in index["postings"].items()
        },
    }
    return json.dumps(payload, indent=1, sort_keys=True).encode("utf-8")


def deserialize(data):
    """Rebuild lookup structures from :func:`serialize` output."""
    payload = json.loads(data.decode("utf-8"))
    if not isinstance(payload, dict) or payload.get("magic") != _MAGIC:
        raise ValueError("unknown payload")
    postings = {
        name: list(ids) for name, ids in payload["postings"].items()
    }
    return _structure(payload["records"], postings)

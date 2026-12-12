"""Lookup structures over accepted slots.

Each accepted event is filed under its queue.  A queue's posting list is kept
in answer order (newest event time first, id breaking ties) alongside a
parallel list of the negated event times, so a window question locates its
cutoff with a binary search instead of a scan.  Every event is also given its
numeric band rank and filed under a rank bucket for floor questions.

Serialisation is a compact, fully deterministic JSON document: dictionaries
are emitted with sorted keys, lists carry one entry per accepted record, and
no wall clock stamp is written, so two builds of the same batch produce byte
identical output and ``serialize(deserialize(data)) == data``.

One unit is charged per event filed.
"""

from __future__ import annotations

import bisect
import json

from . import ENTITY_KEY, LADDER, MID_KEY, RANK_KEY, Meter

_MAGIC = "ROT1"

_RANK = {name: position for position, name in enumerate(LADDER)}


def rank_of(name):
    """Numeric rank for a level name; unknown names sort with the lowest one."""
    return _RANK.get(name, 0)


def _structure(records, postings, queue_ats, vocab, maps):
    """Assemble the immutable lookup structure from already ordered pieces."""
    ranks = [rank_of(record[RANK_KEY]) for record in records]
    by_floor = {rank: [] for rank in range(len(LADDER))}
    for record, rank in zip(records, ranks):
        by_floor[rank].append(record["id"])
    return {
        "records": records,
        "postings": postings,
        "queue_ats": queue_ats,
        "ranks": ranks,
        "by_floor": by_floor,
        "vocab": vocab,
        "maps": maps,
    }


def build(records, meter=None):
    """Build the lookup structures; one unit is charged per event filed."""
    meter = meter if meter is not None else Meter()
    grouped = {}
    for record in records:
        meter.charge(1)
        grouped.setdefault(record[ENTITY_KEY], []).append(
            (-record["at"], record["id"])
        )
    postings = {}
    queue_ats = {}
    for queue, pairs in grouped.items():
        pairs.sort()
        ids = [identifier for _, identifier in pairs]
        postings[queue] = ids
        queue_ats[queue] = [-neg_at for neg_at, _ in pairs]
    vocab = sorted(grouped)
    maps = sorted({record[MID_KEY] for record in records})
    return _structure(records, postings, queue_ats, vocab, maps)


def serialize(index):
    """Write the lookup structures out as deterministic compact bytes."""
    queues = list(index["vocab"])
    maps = list(index["maps"])
    queue_pos = {name: position for position, name in enumerate(queues)}
    map_pos = {name: position for position, name in enumerate(maps)}
    compact_records = [
        [
            record["at"],
            queue_pos[record[ENTITY_KEY]],
            map_pos[record[MID_KEY]],
            rank_of(record[RANK_KEY]),
        ]
        for record in index["records"]
    ]
    payload = {
        "magic": _MAGIC,
        "maps": maps,
        "postings": {
            name: list(index["postings"][name]) for name in queues
        },
        "queues": queues,
        "records": compact_records,
    }
    return json.dumps(
        payload, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def deserialize(data):
    """Rebuild lookup structures from :func:`serialize` output."""
    payload = json.loads(data.decode("utf-8"))
    if not isinstance(payload, dict) or payload.get("magic") != _MAGIC:
        raise ValueError("unknown payload")
    queues = payload["queues"]
    maps = payload["maps"]
    records = []
    for identifier, entry in enumerate(payload["records"]):
        at, queue_pos, map_pos, _rank = entry
        records.append(
            {
                "id": identifier,
                "at": at,
                ENTITY_KEY: queues[queue_pos],
                MID_KEY: maps[map_pos],
                RANK_KEY: LADDER[_rank],
            }
        )
    postings = {
        name: list(ids) for name, ids in payload["postings"].items()
    }
    queue_ats = {
        name: [records[identifier]["at"] for identifier in ids]
        for name, ids in postings.items()
    }
    return _structure(records, postings, queue_ats, list(queues), list(maps))


def window_cutoff(index, queue, since):
    """Number of the queue's postings whose event time is at least ``since``."""
    ats = index["queue_ats"].get(queue)
    if not ats:
        return 0
    neg_ats = [-at for at in ats]
    return bisect.bisect_right(neg_ats, -since)

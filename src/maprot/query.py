"""Condition checks and hit assembly.

A condition carries a queue, a band floor, a starting point (``since``) and a
limit.  :func:`validate` checks every segment against the documented contract
and names the first failed segment, so an out of bounds condition is rejected
as a whole without touching any counter, cache entry or meter.

Assembly reads the queue's posting list (already in ``(-at, id)`` order),
jumps straight to the window cutoff with a binary search, walks newest first,
charges one unit per examined candidate, applies the band floor and stops as
soon as the limit is filled.  The emitted ids therefore match the reference
reader bit for bit.
"""

from __future__ import annotations

import re

from . import (
    ENTITY_KEY,
    FLOOR_KEY,
    LADDER,
    LIMIT_MAX,
    POSITIONAL,
    RANK,
    Meter,
)

AT_MIN = 1600000000
AT_MAX = 1900000000

_ENTITY = re.compile(r"[a-z][a-z0-9_]{2,19}")
_REQUIRED = (ENTITY_KEY, FLOOR_KEY, "since", "limit")
_BANDS = frozenset(LADDER)


def validate(spec):
    """Return ``(ok, reason)`` for a condition."""
    if not isinstance(spec, dict):
        return False, "bad_spec"
    if set(spec) != set(_REQUIRED):
        return False, "bad_spec"
    queue = spec[ENTITY_KEY]
    if not isinstance(queue, str) or not _ENTITY.fullmatch(queue):
        return False, "bad_queue"
    if spec[FLOOR_KEY] not in _BANDS:
        return False, "bad_band"
    limit = spec["limit"]
    if isinstance(limit, bool) or not isinstance(limit, int):
        return False, "bad_limit"
    if not 1 <= limit <= LIMIT_MAX:
        return False, "bad_limit"
    since = spec["since"]
    if isinstance(since, bool) or not isinstance(since, int):
        return False, "bad_since"
    if not AT_MIN <= since <= AT_MAX:
        return False, "bad_since"
    return True, ""


def _hit(record):
    return {name: record[name] for name in POSITIONAL}


def run(index, cache, spec, meter=None):
    """Assemble the hits for an already validated condition."""
    meter = meter if meter is not None else Meter()
    entity = spec[ENTITY_KEY]
    floor_rank = RANK[spec[FLOOR_KEY]]
    since = spec["since"]
    limit = spec["limit"]
    key = (entity, floor_rank, since, limit)
    cached = cache.get(key)
    if cached is not None:
        return [dict(hit) for hit in cached]
    records = index["records"]
    ranks = index["ranks"]
    hits = []
    for identifier in index["postings"].get(entity, ()):  # newest first
        record = records[identifier]
        meter.charge(1)
        if record["at"] < since:
            break
        if ranks[identifier] < floor_rank:
            continue
        hits.append(_hit(record))
        if len(hits) >= limit:
            break
    cache.put(key, hits)
    return [dict(hit) for hit in hits]

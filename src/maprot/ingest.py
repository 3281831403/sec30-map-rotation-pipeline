"""Intake for one pipe separated line per slot.

Every line is validated against the documented segment contract before it is
accepted:

* exactly five pipe separated segments (``bad_fields``);
* a ten digit event time inside ``[AT_MIN, AT_MAX]`` (``bad_at``);
* a queue name matching ``[a-z][a-z0-9_]{2,19}`` (``bad_queue``);
* a map name matching ``[a-z][a-z0-9-]{2,27}`` (``bad_map``);
* a band name from the ladder (``bad_band``);
* a note that is neither blank nor longer than ``NOTE_MAX`` characters once
  whitespace is folded (``empty_note`` / ``long_note``).

The first failed check earns the line's single reject reason, so the reason
counts always add up to the number of rejected lines.  Accepted notes are
stored with their whitespace folded, exactly as the reference reader sees
them.  One unit is charged per examined line.
"""

from __future__ import annotations

import re

from . import LADDER, Meter

DELIM = "|"
FIELDS = 5
AT_MIN = 1600000000
AT_MAX = 1900000000
NOTE_MAX = 120

_AT = re.compile(r"[0-9]{10}\Z")
_ENTITY = re.compile(r"[a-z][a-z0-9_]{2,19}")
_MID = re.compile(r"[a-z][a-z0-9-]{2,27}")
_BANDS = frozenset(LADDER)


def _record(parts):
    """Turn one validated split line into a record."""
    at_text, entity, mid, rank, note = parts
    return {
        "at": int(at_text),
        "queue": entity,
        "map": mid,
        "band": rank,
        "note": " ".join(note.split()),
    }


def _reject(reasons, reason):
    reasons[reason] = reasons.get(reason, 0) + 1


def parse_lines(lines, meter=None):
    """Split raw lines into validated records.

    Returns ``(records, reasons)``; ids are assigned in acceptance order
    starting at 0.  One unit is charged per examined line, rejected or not.
    """
    meter = meter if meter is not None else Meter()
    records = []
    reasons = {}
    for line in lines:
        meter.charge(1)
        text = line.strip() if isinstance(line, str) else ""
        parts = text.split(DELIM)
        if len(parts) != FIELDS:
            _reject(reasons, "bad_fields")
            continue
        at_text, entity, mid, rank, note = parts
        if not _AT.match(at_text) or not AT_MIN <= int(at_text) <= AT_MAX:
            _reject(reasons, "bad_at")
            continue
        if not _ENTITY.fullmatch(entity):
            _reject(reasons, "bad_queue")
            continue
        if not _MID.fullmatch(mid):
            _reject(reasons, "bad_map")
            continue
        if rank not in _BANDS:
            _reject(reasons, "bad_band")
            continue
        folded = " ".join(note.split())
        if not folded:
            _reject(reasons, "empty_note")
            continue
        if len(folded) > NOTE_MAX:
            _reject(reasons, "long_note")
            continue
        fields = _record(parts)
        fields["id"] = len(records)
        records.append(fields)
    return records, reasons

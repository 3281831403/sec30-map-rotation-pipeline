"""Print the current value of every counted target next to its threshold.

Run from the repository root::

    python tools/bench.py

The batch is generated here, so the numbers move only when the implementation
moves.  Every line is one target: current value, comparison, threshold, verdict.
"""

from __future__ import annotations

import gc
import json
import random
import re
import sys
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from maprot import Meter, index, pipeline  # noqa: E402

CAPACITY = 8
CORPUS = 280
BATCH_BAD = 14
QUERIES = 28
LARGE_CORPUS = 2800
LARGE_BAD = 140
LARGE_QUERIES = 280

ACC_MIN = 0.95
QUERY_OPS_MAX = 1011
QUERY_OPS_ONE_MAX = 969
WARM_RATIO_MAX = 0.05
INDEX_BYTES_MAX = 15311
BUILD_OPS_MAX = 2044
LARGE_QUERY_OPS_MAX = 91700
LARGE_MEMORY_MAX = 2538060
ACCEPTED_EXPECT = 266
FIELD_COUNT = 11


DELIM = "|"
FIELDS = 5
AT_MIN = 1600000000
AT_MAX = 1900000000
NOTE_MAX = 120
MID_MIN = 0
MID_MAX = 0
LIMIT_MAX = 36
ENTITY_KEY = "queue"
MID_KEY = "map"
RANK_KEY = "band"
FLOOR_KEY = "min_band"
WINDOW_KEY = "since"
VERSION = "rot-2"
POSITIONAL = ("id", "at", "queue", "map", "band")
ENTITIES = ("queue_aurora", "queue_boreal", "queue_cinder", "queue_delta", "queue_ember", "queue_frost", "queue_gale", "queue_hollow")
ITEMS = ("dust-basin", "iron-pass", "kelp-row", "lumen-falls", "moss-gate", "night-quay", "opal-drift", "pike-run", "quartz-mile", "reed-hollow", "salt-flats", "tundra-gap", "umber-vale", "vesta-rim", "wake-isle", "xenon-pier", "yarrow-bend", "zephyr-cut")
VOCAB = ("draft", "rotation", "pool", "bracket", "warmup", "vote", "veto", "timer", "slot", "lobby", "roster", "scrim", "seed", "tier", "reset", "sample", "cover", "watch", "audit", "review", "cascade", "switch", "shuffle", "shift")
LADDER = ("open", "mid", "high", "elite")
WEIGHTS = (0.34, 0.28, 0.24, 0.14)
RANK = {name: position for position, name in enumerate(LADDER)}
POISON_ENTITY = "queue_poison"
WINDOW_POINTS = (1700003000, 1700001000, 1600000000)

_AT = re.compile(r"[0-9]{10}\Z")
_ENTITY = re.compile(r"[a-z][a-z0-9_]{2,19}")
_MID = re.compile(r"[a-z][a-z0-9-]{2,27}")


def row(at, entity, mid, rank, note="rotation ready"):
    return "%d|%s|%s|%s|%s" % (at, entity, mid, rank, note)


def crafted_lines():
    """Eight events for one queue; the newest half sits below the floor."""
    entity = ENTITIES[2]
    rows = []
    for position in range(8):
        at = 1700000000 + 100 - position * 10
        rank = LADDER[0] if position < 4 else LADDER[-1]
        rows.append(row(at, entity, ITEMS[position], rank))
    return rows


def bad_lines():
    """Ten lines that must not survive intake."""
    return [
        "not-a-record-line",
        "1700000000|queue_aurora|dust-basin",
        "1700000000|queue_aurora|dust-basin|open|rotation ready|extra",
        "170000000|queue_aurora|dust-basin|open|rotation ready",
        "1500000000|queue_aurora|dust-basin|open|rotation ready",
        "1950000000|queue_aurora|dust-basin|open|rotation ready",
        "1700000x00|queue_aurora|dust-basin|open|rotation ready",
        "|queue_aurora|dust-basin|open|rotation ready",
        "1700000000|QUEUE_AURORA|dust-basin|open|rotation ready",
        "1700000000|9queue|dust-basin|open|rotation ready",
    ]


def malformed_24():
    """Twenty four malformed lines paired with the reason each one earns."""
    entity = ENTITIES[0]
    mid = ITEMS[0]
    return [
        ("not-a-record-line", "bad_fields"),
        ("1700000000|queue_aurora|dust-basin", "bad_fields"),
        ("1700000000|queue_aurora|dust-basin|open|rotation ready|extra", "bad_fields"),
        ("170000000|queue_aurora|dust-basin|open|rotation ready", "bad_at"),
        ("1500000000|queue_aurora|dust-basin|open|rotation ready", "bad_at"),
        ("1950000000|queue_aurora|dust-basin|open|rotation ready", "bad_at"),
        ("1700000x00|queue_aurora|dust-basin|open|rotation ready", "bad_at"),
        ("|queue_aurora|dust-basin|open|rotation ready", "bad_at"),
        ("1700000000|QUEUE_AURORA|dust-basin|open|rotation ready", "bad_queue"),
        ("1700000000|9queue|dust-basin|open|rotation ready", "bad_queue"),
        ("1700000000|ab|dust-basin|open|rotation ready", "bad_queue"),
        ("1700000000|zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz|dust-basin|open|rotation ready", "bad_queue"),
        ("1700000000|queue_aurora|Dust-Basin|open|rotation ready", "bad_map"),
        ("1700000000|queue_aurora|dust_basin|open|rotation ready", "bad_map"),
        ("1700000000|queue_aurora|dust basin|open|rotation ready", "bad_map"),
        ("1700000000|queue_aurora|zzzzzzzzzzzzzzzzzzzzzzzzzzzzzz|open|rotation ready", "bad_map"),
        ("1700000000|queue_aurora|dust-basin|retired|rotation ready", "bad_band"),
        ("1700000000|queue_aurora|dust-basin||rotation ready", "bad_band"),
        ("1700000000|queue_aurora|dust-basin|Open|rotation ready", "bad_band"),
        ("1700000000|queue_aurora|dust-basin|open|", "empty_note"),
        ("1700000000|queue_aurora|dust-basin|open|   ", "empty_note"),
        ("1700000000|queue_aurora|dust-basin|open|	", "empty_note"),
        ("1700000000|queue_aurora|dust-basin|open|xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx", "long_note"),
        ("1700000000|queue_aurora|dust-basin|open|word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word ", "long_note")
    ]


def malformed_7():
    """Seven malformed lines of mixed shape."""
    entity = ENTITIES[0]
    mid = ITEMS[0]
    return [
        "broken-line-without-separators",
        "1700000000|%s|%s|%s" % (entity, mid, LADDER[0]),
        "170000000|%s|%s|%s|note" % (entity, mid, LADDER[0]),
        "1700000000|%s|%s|%s|note" % (entity.upper(), mid, LADDER[0]),
        "1700000000|%s|%s|retired|note" % (entity, mid),
        "1700000000|%s|%s|%s|" % (entity, mid, LADDER[0]),
        "1700000000|%s|%s|%s|" % (entity, mid, LADDER[0]) + "q" * (120 + 10),
    ]


def malformed_5():
    """Five rejected lines, every one of them carrying the poison queue."""
    poison = POISON_ENTITY
    mid = ITEMS[0]
    return [
        "170000000|%s|%s|%s|note" % (poison, mid, LADDER[0]),
        "1700000000|%s|%s|%s|note" % (poison.upper(), mid, LADDER[0]),
        "1700000000|%s|%s|retired|note" % (poison, mid),
        "1700000000|%s|%s|%s|" % (poison, mid, LADDER[0]),
        "1700000000|%s|%s|%s|note|extra" % (poison, mid, LADDER[0]),
    ]


def extreme_lines():
    """Four accepted boundary rows and eight rejected ones."""
    entity = ENTITIES[3]
    good = [
        row(AT_MIN, entity, ITEMS[0], LADDER[-1]),
        row(AT_MAX, entity, ITEMS[-1], LADDER[0]),
        row(AT_MIN, ENTITIES[4], ITEMS[0], LADDER[1]),
        row(AT_MAX, ENTITIES[5], ITEMS[-1], LADDER[2]),
    ]
    bad = [
        row(AT_MIN - 1, entity, ITEMS[0], LADDER[0]),
        row(AT_MAX + 1, entity, ITEMS[0], LADDER[0]),
        "1700000000|%s|%s|%s|note" % (entity.upper(), ITEMS[0], LADDER[0]),
        "1700000000|%s|%s|retired|note" % (entity, ITEMS[0]),
        "not-a-record-line",
        "1700000000|%s|%s|%s" % (entity, ITEMS[0], LADDER[0]),
        "1700000000|%s|%s|%s|note|extra" % (entity, ITEMS[0], LADDER[0]),
        "1700000000|%s|%s|%s|" % (entity, ITEMS[0], LADDER[0]) + "x" * (120 + 10),
    ]
    return good, bad


def make_lines(seed, n):
    """Deterministic batch of well formed lines."""
    rng = random.Random(seed)
    at = 1700000000
    lines = []
    for _ in range(n):
        at += rng.randint(17, 57)
        rank = rng.choices(LADDER, weights=WEIGHTS)[0]
        entity = rng.choice(ENTITIES)
        mid = rng.choice(ITEMS)
        note = "%s %s rotation ready" % (rng.choice(VOCAB), rng.choice(VOCAB))
        lines.append(row(at, entity, mid, rank, note))
    return lines


def batch_with_rejects(seed, total, bad):
    """A batch of ``total`` lines that carries ``bad`` malformed ones."""
    good = make_lines(seed, total - bad)
    half = len(good) // 2
    pool = bad_lines()
    noisy = [pool[position % len(pool)] for position in range(bad)]
    return good[:half] + noisy + good[half:]


def parse_reference(lines):
    """Independent reading of a batch, used as ground truth."""
    records = []
    for line in lines:
        if not isinstance(line, str):
            continue
        parts = line.strip().split(DELIM)
        if len(parts) != FIELDS:
            continue
        at_text, entity, mid_text, rank, note = parts
        if not _AT.match(at_text):
            continue
        if not AT_MIN <= int(at_text) <= AT_MAX:
            continue
        if not _ENTITY.fullmatch(entity):
            continue
        if not _MID.fullmatch(mid_text):
            continue

        if rank not in RANK:
            continue
        text = " ".join(note.split())
        if not text or len(text) > NOTE_MAX:
            continue
        records.append(
            {
                "id": len(records),
                "at": int(at_text),
                ENTITY_KEY: entity,
                MID_KEY: mid_text,
                RANK_KEY: rank,
                "note": text,
            }
        )
    return records


def reference_hits(records, spec):
    floor = RANK[spec[FLOOR_KEY]]
    hits = [
        {name: record[name] for name in POSITIONAL}
        for record in records
        if record[ENTITY_KEY] == spec[ENTITY_KEY]
        and RANK[record[RANK_KEY]] >= floor
        and record["at"] >= spec["since"]
    ]
    hits.sort(key=lambda item: (-item["at"], item["id"]))
    return hits[: spec["limit"]]


def make_specs(seed, n, limit=5):
    rng = random.Random(seed)
    return [
        {
            ENTITY_KEY: rng.choice(ENTITIES),
            FLOOR_KEY: rng.choice(LADDER),
            "since": rng.choice(WINDOW_POINTS),
            "limit": limit,
        }
        for _ in range(n)
    ]


def busiest_entity(records):
    counts = {}
    for record in records:
        counts[record[ENTITY_KEY]] = counts.get(record[ENTITY_KEY], 0) + 1
    return max(sorted(counts), key=lambda name: counts[name])


def f1(got, want):
    got_ids = {hit["id"] for hit in got}
    want_ids = {hit["id"] for hit in want}
    if not want_ids:
        return 1.0 if not got_ids else 0.0
    if not got_ids:
        return 0.0
    common = len(got_ids & want_ids)
    if not common:
        return 0.0
    precision = common / len(got_ids)
    recall = common / len(want_ids)
    return 2 * precision * recall / (precision + recall)


def ids(hits):
    return [hit["id"] for hit in hits]


def key_of(spec):
    return (spec[ENTITY_KEY], spec[FLOOR_KEY], spec["since"], spec["limit"])


def rows():
    out = []
    lines = batch_with_rejects(1400 + 41, CORPUS, BATCH_BAD)
    reference = parse_reference(lines)

    build_meter = Meter()
    state = pipeline.build(lines, capacity=CAPACITY, meter=build_meter)
    out.append(("ingest+build ops", build_meter.ops, "<=", BUILD_OPS_MAX))

    report = pipeline.summarize(state)
    out.append(("accepted count", report.get("accepted"), "==", ACCEPTED_EXPECT))
    out.append(("rejected count", report.get("rejected"), "==", BATCH_BAD))
    out.append(("summary fields", len(report), "==", FIELD_COUNT))

    try:
        data = index.serialize(state["index"])
        out.append(("serialized bytes", len(data), "<=", INDEX_BYTES_MAX))
    except Exception as exc:
        out.append(("serialized bytes", repr(exc)[:20], "<=", INDEX_BYTES_MAX))

    scores = []
    for spec in make_specs(1400 + 101, QUERIES):
        got = pipeline.search(state, spec).get("hits", [])
        scores.append(f1(got, reference_hits(reference, spec)))
    out.append(("mean f1", round(sum(scores) / len(scores), 4), ">=", ACC_MIN))

    ops_lines = batch_with_rejects(1400 + 21, CORPUS, BATCH_BAD)
    state2 = pipeline.build(ops_lines, capacity=CAPACITY)
    for spec in make_specs(1400 + 31, QUERIES):
        pipeline.search(state2, spec)
    out.append(("query ops", state2["meter"].ops, "<=", QUERY_OPS_MAX))

    state3 = pipeline.build(ops_lines, capacity=CAPACITY)
    for spec in make_specs(1400 + 32, QUERIES, limit=1):
        pipeline.search(state3, spec)
    out.append(("query ops (limit 1)", state3["meter"].ops, "<=", QUERY_OPS_ONE_MAX))

    large_lines = batch_with_rejects(1400 + 71, LARGE_CORPUS, LARGE_BAD)
    large_reference = parse_reference(large_lines)
    large_state = pipeline.build(large_lines, capacity=CAPACITY)
    large_specs = make_specs(1400 + 201, LARGE_QUERIES)
    large_scores = [
        f1(pipeline.search(large_state, spec).get("hits", []),
           reference_hits(large_reference, spec))
        for spec in large_specs
    ]
    out.append(("10x mean f1", round(sum(large_scores) / len(large_scores), 4), ">=", ACC_MIN))
    out.append(("10x query ops", large_state["meter"].ops, "<=", LARGE_QUERY_OPS_MAX))

    memory_lines = batch_with_rejects(1400 + 72, LARGE_CORPUS, LARGE_BAD)
    memory_specs = make_specs(1400 + 202, LARGE_QUERIES)
    gc.collect()
    tracemalloc.start()
    try:
        memory_state = pipeline.build(memory_lines, capacity=CAPACITY)
        for spec in memory_specs[:100]:
            pipeline.search(memory_state, spec)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    out.append(("10x peak memory", peak, "<=", LARGE_MEMORY_MAX))

    state4 = pipeline.build(lines, capacity=CAPACITY)
    warm_specs = [
        {
            ENTITY_KEY: ENTITIES[position % 3],
            FLOOR_KEY: LADDER[(position // 3) % len(LADDER)],
            "since": WINDOW_POINTS[1],
            "limit": 5,
        }
        for position in range(8)
    ]
    before = state4["meter"].ops
    first = [pipeline.search(state4, spec).get("hits", []) for spec in warm_specs]
    first_cost = state4["meter"].ops - before
    before = state4["meter"].ops
    second = [pipeline.search(state4, spec).get("hits", []) for spec in warm_specs]
    second_cost = state4["meter"].ops - before
    ratio = 1.0 if not first_cost else second_cost / first_cost
    out.append(("warm/cold ops ratio", round(ratio, 3), "<=", WARM_RATIO_MAX))
    warm_wrong = sum(
        1
        for spec, hits in zip(warm_specs, second)
        if f1(hits, reference_hits(reference, spec)) < 1.0
    )
    out.append(("warm answers wrong", warm_wrong, "==", 0))

    cold = pipeline.build(lines, capacity=CAPACITY)
    mismatches = 0
    for spec in make_specs(1400 + 105, 12):
        want = reference_hits(reference, spec)
        a = pipeline.search(cold, spec).get("hits", [])
        b = pipeline.search(cold, spec).get("hits", [])
        if a != b or f1(a, want) < 1.0:
            mismatches += 1
    out.append(("consistency mismatches", mismatches, "==", 0))

    malformed_state = pipeline.build(bad_lines())
    bad_report = pipeline.summarize(malformed_state)
    out.append(("malformed rejected", bad_report.get("rejected"), "==", len(bad_lines())))

    probe = pipeline.build(make_lines(1400 + 22, 60), capacity=CAPACITY)
    snapshot = (pipeline.text(probe), index.serialize(probe["index"]))
    invalid = [
        {ENTITY_KEY: ENTITIES[0].upper(), FLOOR_KEY: LADDER[0], WINDOW_KEY: WINDOW_POINTS[2], "limit": 5},
        {ENTITY_KEY: ENTITIES[0], FLOOR_KEY: "retired", WINDOW_KEY: WINDOW_POINTS[2], "limit": 5},
        {ENTITY_KEY: ENTITIES[0], FLOOR_KEY: LADDER[0], WINDOW_KEY: WINDOW_POINTS[2], "limit": 0},
        {ENTITY_KEY: ENTITIES[0], FLOOR_KEY: LADDER[0], WINDOW_KEY: WINDOW_POINTS[2], "limit": 37},
        {ENTITY_KEY: ENTITIES[0], FLOOR_KEY: LADDER[0], WINDOW_KEY: WINDOW_POINTS[2], "limit": True},
        {ENTITY_KEY: ENTITIES[0], FLOOR_KEY: LADDER[0], WINDOW_KEY: WINDOW_POINTS[2], "limit": "5"},
        {ENTITY_KEY: "", FLOOR_KEY: LADDER[0], WINDOW_KEY: WINDOW_POINTS[2], "limit": 5},
        {ENTITY_KEY: 7, FLOOR_KEY: LADDER[0], WINDOW_KEY: WINDOW_POINTS[2], "limit": 5},
        {ENTITY_KEY: ENTITIES[0], FLOOR_KEY: LADDER[0], WINDOW_KEY: "1900000000", "limit": 5},
        {ENTITY_KEY: ENTITIES[0], FLOOR_KEY: LADDER[0], "limit": 5},
        {ENTITY_KEY: ENTITIES[0], FLOOR_KEY: LADDER[0], WINDOW_KEY: WINDOW_POINTS[2], "limit": 5, "extra": 1},
        "not a condition",
    ]
    leaked = 0
    for spec in invalid:
        try:
            answer = pipeline.search(probe, spec)
            if answer.get("ok"):
                leaked += 1
        except Exception:
            leaked += 1
    out.append(("bad requests accepted", leaked, "==", 0))
    moved = 0
    try:
        if (pipeline.text(probe), index.serialize(probe["index"])) != snapshot:
            moved = 1
    except Exception:
        moved = 1
    out.append(("rejected state untouched", moved, "==", 0))

    one = pipeline.build(make_lines(1400 + 23, 200), capacity=CAPACITY)
    two = pipeline.build(make_lines(1400 + 23, 200), capacity=CAPACITY)
    same_bytes = index.serialize(one["index"]) == index.serialize(two["index"])
    out.append(("identical bytes", 1 if same_bytes else 0, "==", 1))
    same_text = pipeline.text(one) == pipeline.text(two)
    out.append(("identical summary", 1 if same_text else 0, "==", 1))
    return out


def main():
    print("%-24s %14s %5s %-12s %s" % ("target", "value", "", "threshold", "verdict"))
    failures = 0
    try:
        measured = rows()
    except Exception as exc:  # pragma: no cover - the initial build can raise
        print("measurement failed: %r" % (exc,))
        return 1
    for name, value, op, limit in measured:
        if op == "<=":
            ok = value <= limit
        elif op == ">=":
            ok = value >= limit
        else:
            ok = value == limit
        failures += 0 if ok else 1
        print(
            "%-24s %14s %5s %-12s %s"
            % (name, value, "", op + " " + str(limit), "PASS" if ok else "FAIL")
        )
    print("\n%d/%d targets met" % (len(measured) - failures, len(measured)))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())

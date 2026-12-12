"""Extra checks for requirements not directly covered by tools/bench.py."""

from __future__ import annotations

import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))

from maprot import index, pipeline  # noqa: E402
import bench  # noqa: E402


def build_ref(lines):
    return bench.parse_reference(lines)


def main():
    failures = []

    def check(name, cond):
        print(("PASS" if cond else "FAIL"), name)
        if not cond:
            failures.append(name)

    # 1. bit-exact ids vs reference for every capacity, two arrival orders
    lines = bench.batch_with_rejects(1400 + 41, bench.CORPUS, bench.BATCH_BAD)
    reference = build_ref(lines)
    specs = bench.make_specs(1400 + 101, bench.QUERIES)
    for capacity in (0, 1, 3, 8):
        state = pipeline.build(lines, capacity=capacity)
        ok = True
        for spec in specs:
            got = [h["id"] for h in pipeline.search(state, spec)["hits"]]
            want = [h["id"] for h in bench.reference_hits(reference, spec)]
            if got != want:
                ok = False
                break
        check(f"cap={capacity} bit-exact ids", ok)

    # 2. shuffled arrival order: ids renumber by arrival, but answer maps match
    rng = random.Random(99)
    shuffled = lines[:]
    rng.shuffle(shuffled)
    ref2 = build_ref(shuffled)
    state_sh = pipeline.build(shuffled, capacity=8)
    ok = all(
        [h["id"] for h in pipeline.search(state_sh, s)["hits"]]
        == [h["id"] for h in bench.reference_hits(ref2, s)]
        for s in specs
    )
    check("shuffled arrival order bit-exact", ok)

    # 3. different access orders leave identical answers
    base = pipeline.build(lines, capacity=3)
    order_a = specs[:]
    order_b = specs[::-1]
    ans_a = {bench.key_of(s): [h["id"] for h in pipeline.search(base, s)["hits"]]
             for s in order_a}
    other = pipeline.build(lines, capacity=3)
    ans_b = {bench.key_of(s): [h["id"] for h in pipeline.search(other, s)["hits"]]
             for s in order_b}
    check("access order independence", ans_a == ans_b)

    # 4. mutated returned list does not affect the next query
    probe = pipeline.build(lines, capacity=8)
    spec = specs[0]
    first = pipeline.search(probe, spec)["hits"]
    first.append({"id": 999999, "at": 1, "queue": "x", "map": "y", "band": "open"})
    first.clear()
    second = pipeline.search(probe, spec)["hits"]
    want = bench.reference_hits(reference, spec)
    check("returned list mutation isolated", second == want)

    # 5. rejected rows never leak; reason counts sum to the rejected sample
    m24 = bench.malformed_24()
    bad24 = [line for line, _ in m24]
    state24 = pipeline.build(bad24)
    rep24 = pipeline.summarize(state24)
    check("24 malformed all rejected", rep24["rejected"] == 24 and rep24["accepted"] == 0)
    check("reason counts sum to 24", sum(rep24["reject_reasons"].values()) == 24)
    check("each line earns its documented reason",
          all(rep24["reject_reasons"].get(reason, 0) >= 1
              for _, reason in m24))

    # 6. out of bounds queries do not move any counter / export / text
    guard = pipeline.build(lines, capacity=8)
    before_text = pipeline.text(guard)
    before_bytes = index.serialize(guard["index"])
    before_stats = dict(guard["stats"])
    before_cache = guard["cache"].stats()
    oob = [
        {"queue": "queue_aurora", "min_band": "open", "since": 1599999999, "limit": 5},
        {"queue": "queue_aurora", "min_band": "open", "since": 1900000001, "limit": 5},
        {"queue": "queue_aurora", "min_band": "open", "since": "1600000000", "limit": 0},
        {"queue": "queue_aurora", "min_band": "open", "since": "1600000000", "limit": 37},
        {"queue": "queue_aurora", "min_band": "open", "since": "1600000000", "limit": True},
        {"queue": "queue_aurora", "min_band": "open", "since": "1600000000", "limit": "5"},
        {"queue": "queue_aurora", "min_band": "elite", "since": "1600000000", "limit": 5, "x": 1},
        42,
        None,
    ]
    all_refused = all(pipeline.search(guard, s)["ok"] is False for s in oob)
    check("all oob queries refused", all_refused)
    check("stats untouched by refusals", guard["stats"] == before_stats)
    check("cache untouched by refusals", guard["cache"].stats() == before_cache)
    check("text untouched by refusals", pipeline.text(guard) == before_text)
    check("export untouched by refusals", index.serialize(guard["index"]) == before_bytes)
    check("query meter untouched by refusals", guard["meter"].ops == 0)

    # 7. replay determinism: identical bytes and summary text twice
    one = pipeline.build(lines, capacity=8)
    two = pipeline.build(lines, capacity=8)
    check("replay export byte-identical",
          index.serialize(one["index"]) == index.serialize(two["index"]))
    check("replay summary text identical", pipeline.text(one) == pipeline.text(two))
    data = index.serialize(one["index"])
    restored = index.deserialize(data)
    check("serialize(deserialize(x)) == x", index.serialize(restored) == data)

    # 8. restored index answers the same ids for 20 queries
    rest_state = pipeline.build(lines, capacity=8)
    rest_state["index"] = restored
    ok = all(
        [h["id"] for h in pipeline.search(rest_state, s)["hits"]]
        == [h["id"] for h in bench.reference_hits(reference, s)]
        for s in specs[:20]
    )
    check("restored export answers identically (20 queries)", ok)

    # 9. 10x scale counts and exact ids
    large = bench.batch_with_rejects(1400 + 71, bench.LARGE_CORPUS, bench.LARGE_BAD)
    large_ref = build_ref(large)
    ls = pipeline.build(large, capacity=8)
    lr = pipeline.summarize(ls)
    check("10x accepted 2660", lr["accepted"] == 2660)
    check("10x rejected 140", lr["rejected"] == 140)
    check("10x reason sum 140", sum(lr["reject_reasons"].values()) == 140)
    ok = all(
        [h["id"] for h in pipeline.search(ls, s)["hits"]]
        == [h["id"] for h in bench.reference_hits(large_ref, s)]
        for s in bench.make_specs(1400 + 201, 40)
    )
    check("10x bit-exact ids (40 sampled queries)", ok)

    # 10. build budget does not spend query budget and vice versa
    bm = __import__("maprot").Meter()
    st = pipeline.build(lines, capacity=8, meter=bm)
    build_ops = bm.ops
    for s in specs:
        pipeline.search(st, s)
    check("build/query meters separate", build_ops == 546 and st["meter"].ops > 0
          and bm.ops == build_ops)

    print()
    if failures:
        print("%d FAILURES: %s" % (len(failures), failures))
        return 1
    print("all extra checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

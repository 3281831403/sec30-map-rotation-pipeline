"""Run summary.

The summary is the only thing most operators look at, so it stays small and
flat: intake counters, distinct entity vocabulary, request and cache tallies,
and the build version.  Nothing wall clock based is rendered: the summary for
the same batch must be identical byte for byte on a replay, and a rejected
condition never reaches the counters so a refusal leaves the text untouched.
"""

from __future__ import annotations

import json

from . import VERSION


def build(state):
    """Collect the counters for a run."""
    stats = state["stats"]
    cache_stats = state["cache"].stats()
    return {
        "accepted": int(stats.get("accepted", 0)),
        "rejected": int(stats.get("rejected", 0)),
        "reject_reasons": dict(stats.get("reject_reasons", {})),
        "records": len(state["records"]),
        "queues": len(state["index"].get("vocab", ())),
        "maps": len(state["index"].get("maps", ())),
        "requests": int(stats.get("requests", 0)),
        "hits": int(stats.get("hits", 0)),
        "cache_hits": int(cache_stats["hits"]),
        "cache_misses": int(cache_stats["misses"]),
        "version": VERSION,
    }


def render(report):
    """Render a summary as deterministic text."""
    return json.dumps(report, indent=1, sort_keys=True)

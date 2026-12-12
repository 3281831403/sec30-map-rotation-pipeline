"""Bounded store for assembled hit lists.

The store is keyed by an opaque key the caller builds.  When the store is full
one resident is dropped so a burst of distinct conditions cannot grow it
without bound.  Eviction follows strict least recently used order, which makes
every admission and eviction independent of arrival order, dict hashing and
the random module: the same sequence of conditions always leaves the same
resident set on every run and every capacity.

A capacity of zero holds nothing.  Stored lists are copied on the way in and
the way out, so a caller mutating a returned answer can never reach the next
caller's result.
"""

from __future__ import annotations

from collections import OrderedDict


class Cache:
    """A small key/value store with a bounded resident count."""

    def __init__(self, capacity=8):
        self.capacity = max(0, int(capacity))
        self._data = OrderedDict()
        self.hits = 0
        self.misses = 0

    def get(self, key):
        if key in self._data:
            self.hits += 1
            self._data.move_to_end(key)
            return [dict(hit) for hit in self._data[key]]
        self.misses += 1
        return None

    def put(self, key, value):
        stored = [dict(hit) for hit in value]
        if key in self._data:
            self._data.move_to_end(key)
            self._data[key] = stored
            return
        if self.capacity == 0:
            return
        if len(self._data) >= self.capacity:
            self._data.popitem(last=False)
        self._data[key] = stored

    def stats(self):
        return {
            "hits": self.hits,
            "misses": self.misses,
            "size": len(self._data),
        }

    def keys(self):
        return sorted(repr(key) for key in self._data)

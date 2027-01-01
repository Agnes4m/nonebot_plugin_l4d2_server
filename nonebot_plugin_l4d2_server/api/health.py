"""Bounded, in-memory observations of actual status requests."""

import time
from collections import OrderedDict, deque

from ..config import config


class Health:
    def __init__(self, limit: int):
        self.limit = self.ceiling = limit
        self.samples = OrderedDict()
        self.snapshots = OrderedDict()

    def record(self, key, server=None, reason=""):
        history = self.samples.setdefault(key, deque(maxlen=30))
        self.samples.move_to_end(key)
        history.append((reason, getattr(server, "ping", None)))
        if len(self.samples) > 2048:
            self.samples.popitem(last=False)
        if config.l4_stale_ttl and not reason and server is not None:
            self.snapshots[key] = (
                time.monotonic(),
                server.server_name,
                server.map_name,
                server.player_count,
                server.max_players,
            )
            self.snapshots.move_to_end(key)
            if len(self.snapshots) > 2048:
                self.snapshots.popitem(last=False)

    def summary(self, key):
        rows = self.samples.get(key)
        if not rows:
            return "暂无实测"
        failures = [reason for reason, _ in rows if reason]
        pings = [p for reason, p in rows if not reason and p is not None]
        latency = f"{1000 * sum(pings) / len(pings):.0f} ms" if pings else "—"
        return (
            f"成功 {len(rows) - len(failures)}/{len(rows)} "
            f"({1 - len(failures) / len(rows):.0%}) · 平均 {latency}"
            + (f" · 最近失败 {failures[-1]}" if failures else "")
        )

    def adjust(self, total, failed, slow):
        if total < 8 or not self.ceiling:
            return
        if failed * 4 >= total or slow * 2 >= total:
            self.limit = max(min(4, self.ceiling), self.limit * 3 // 4)
        elif failed * 10 <= total:
            self.limit = min(self.ceiling, self.limit + 2)

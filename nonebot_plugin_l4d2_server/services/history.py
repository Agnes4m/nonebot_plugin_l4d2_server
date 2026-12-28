"""A2S 历史持久化（SQLite）+ Wipe 检测。

每个订阅组的 A2S 巡检结果会落 ``<data_dir>/history.db``（Python 3.12+
自带 ``sqlite3``，零新依赖）。派生三种能力：

- 热力图查询：``heatmap(server, days=7) -> list[(weekday, hour, avg_count)]``
- Wipe 检测：``detect_wipe(server, current_map) -> str | None``，与上一次
  记录的 map 不一致时返回旧 map 名（即「重置前的章节」），配合
  ``favorites`` 推送给订阅者。
- 阈值智能通知：见 ``services/favorite.py`` 的 ``_maybe_threshold_alert``。
"""

from __future__ import annotations

import asyncio
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Iterable

from nonebot.log import logger

from ..config import config

_DDL = """
CREATE TABLE IF NOT EXISTS a2s_history (
    timestamp   INTEGER NOT NULL,
    host        TEXT    NOT NULL,
    port        INTEGER NOT NULL,
    server_name TEXT,
    map_name    TEXT,
    player_count INTEGER NOT NULL,
    max_players  INTEGER NOT NULL,
    ping        INTEGER,
    PRIMARY KEY (host, port, timestamp)
);
CREATE INDEX IF NOT EXISTS idx_hp_ts
    ON a2s_history(host, port, timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_ts
    ON a2s_history(timestamp DESC);
"""

_lock = threading.Lock()
_conn: sqlite3.Connection | None = None


def _db_path() -> Path:
    """``<data_dir>/history.db``；目录由 path_resolver 保证存在。"""
    return config.data_dir / "history.db"


def _conn_lazy() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        path = _db_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        _conn = sqlite3.connect(str(path), check_same_thread=False)
        _conn.executescript(_DDL)
        _conn.commit()
    return _conn


def close() -> None:
    """Release the database handle before shutdown or a data directory change."""
    global _conn
    with _lock:
        if _conn is not None:
            _conn.close()
            _conn = None


def record(
    *,
    host: str,
    port: int,
    server_name: str | None,
    map_name: str | None,
    player_count: int,
    max_players: int,
    ping: int | None,
    timestamp: int | None = None,
) -> None:
    """写一条历史记录。timestamp 默认 ``time.time()``。"""
    if timestamp is None:
        timestamp = int(time.time())
    _insert(
        [
            (
                timestamp,
                host,
                port,
                server_name,
                map_name,
                player_count,
                max_players,
                ping,
            ),
        ],
    )


def _insert(rows: list[tuple]) -> None:
    if not rows:
        return
    with _lock:
        try:
            with _conn_lazy() as conn:
                conn.executemany(
                    "INSERT OR REPLACE INTO a2s_history "
                    "(timestamp, host, port, server_name, map_name, "
                    "player_count, max_players, ping) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    rows,
                )
        except sqlite3.Error as exc:
            logger.warning(f"[l4] 写入 {len(rows)} 条历史记录失败：{exc}")


async def record_batch(samples: Iterable[tuple[str, int, Any]]) -> None:
    """One timestamp and one transaction per poll. A2S reports ping in seconds."""
    timestamp = int(time.time())
    rows = []
    for host, port, server in samples:
        ping = getattr(server, "ping", None)
        rows.append(
            (
                timestamp,
                host,
                port,
                str(getattr(server, "server_name", "") or ""),
                str(getattr(server, "map_name", "") or ""),
                int(getattr(server, "player_count", 0) or 0),
                int(getattr(server, "max_players", 0) or 0),
                round(ping * 1000) if ping and ping > 0 else None,
            ),
        )
    await asyncio.to_thread(_insert, rows)


def latest_map(host: str, port: int) -> str | None:
    """上一次记录的 ``map_name``；无记录返回 None。"""
    with _lock:
        conn = _conn_lazy()
        row = conn.execute(
            "SELECT map_name FROM a2s_history "
            "WHERE host=? AND port=? "
            "ORDER BY timestamp DESC LIMIT 1",
            (host, port),
        ).fetchone()
    return row[0] if row else None


def detect_wipe(host: str, port: int, current_map: str | None) -> str | None:
    """地图变化检测：返回 ``(旧 map, 新 map)`` 字符串；未变化返回 None。

    返回的字符串形如 ``"c1m1_highway → c1m2_streets"``。
    """
    if not current_map:
        return None
    previous = latest_map(host, port)
    if not previous or previous == current_map:
        return None
    return f"{previous} → {current_map}"


def heatmap(
    host: str,
    port: int,
    days: int = 7,
) -> list[tuple[int, int, float, int]]:
    """返回 ``[(weekday 0-6, hour 0-23, avg_player_count, sample_count)]``。

    0 = 周一，6 = 周日。``sample_count`` 是该 (weekday, hour) 内的样本数，
    样本太少（<3）时 ``avg_player_count`` 也置 0 以避免误导。
    """
    cutoff = int(time.time()) - days * 86400
    with _lock:
        conn = _conn_lazy()
        rows = conn.execute(
            "SELECT timestamp, player_count FROM a2s_history "
            "WHERE host=? AND port=? AND timestamp>=?",
            (host, port, cutoff),
        ).fetchall()

    buckets: dict[tuple[int, int], list[int]] = {}
    for ts, pc in rows:
        lt = time.localtime(ts)
        key = (lt.tm_wday, lt.tm_hour)
        buckets.setdefault(key, []).append(pc)

    out: list[tuple[int, int, float, int]] = []
    for wd in range(7):
        for h in range(24):
            samples = buckets.get((wd, h), [])
            # 样本不足 3 个的格子置 0，避免个别采样误导
            avg = sum(samples) / len(samples) if len(samples) >= 3 else 0.0
            out.append((wd, h, avg, len(samples)))
    return out


def series(
    host: str,
    port: int,
    days: int = 7,
    *,
    online_only: bool = True,
) -> list[tuple[int, int]]:
    """返回 ``[(timestamp, player_count)]``，按时间升序，供趋势图用。

    ``online_only=True``（默认）只取 ``max_players>0`` 的样本 —— 离线那一刻
    的 0 人不代表「服里没人」，画进折线会把线拽到底，应该留成断点。
    """
    cutoff = int(time.time()) - days * 86400
    sql = (
        "SELECT timestamp, player_count FROM a2s_history "
        "WHERE host=? AND port=? AND timestamp>=?"
    )
    if online_only:
        sql += " AND max_players>0"
    sql += " ORDER BY timestamp ASC"
    with _lock:
        conn = _conn_lazy()
        rows = conn.execute(sql, (host, port, cutoff)).fetchall()
    return [(int(r[0]), int(r[1])) for r in rows]


def _group_samples(
    hosts: Iterable[tuple[str, int]],
    days: int,
    *,
    online_only: bool,
) -> list[tuple[int, str, int, int]]:
    """取组内所有服在窗口内的样本 ``(ts, host, port, player_count)``。"""
    pairs = [(str(h), int(p)) for h, p in hosts]
    if not pairs:
        return []
    cutoff = int(time.time()) - days * 86400
    keys = [f"{h}:{p}" for h, p in pairs]
    placeholders = ",".join("?" * len(keys))
    sql = (
        "SELECT timestamp, host, port, player_count FROM a2s_history "
        f"WHERE timestamp>=? AND host||':'||port IN ({placeholders})"
    )
    if online_only:
        sql += " AND max_players>0"
    with _lock:
        conn = _conn_lazy()
        rows = conn.execute(sql, (cutoff, *keys)).fetchall()
    return [(int(r[0]), str(r[1]), int(r[2]), int(r[3])) for r in rows]


def group_heatmap(
    hosts: Iterable[tuple[str, int]],
    days: int = 7,
) -> list[tuple[int, int, float, int]]:
    """组维度热力图：每 (星期, 小时) 格子的组内在线总人数。

    为避免热服加密采样（每 5 分钟一次）把同一台服的多个样本重复计入，
    先对每台服在该格子内取平均，再把各服相加。``sample_count`` 记的是
    参与求和的服务器数。只统计在线样本（离线时的 0 人不代表「没人玩」）。
    """
    samples = _group_samples(hosts, days, online_only=True)
    per_server: dict[tuple[int, int, str, int], list[int]] = {}
    for ts, host, port, pc in samples:
        lt = time.localtime(ts)
        per_server.setdefault((lt.tm_wday, lt.tm_hour, host, port), []).append(pc)

    totals: dict[tuple[int, int], list[int]] = {}
    for (wd, hour, _host, _port), pcs in per_server.items():
        totals.setdefault((wd, hour), []).append(int(sum(pcs) / len(pcs)))

    out: list[tuple[int, int, float, int]] = []
    for wd in range(7):
        for hour in range(24):
            servers = totals.get((wd, hour), [])
            avg = float(sum(servers)) if len(servers) >= 2 else 0.0
            out.append((wd, hour, avg, len(servers)))
    return out


def group_series(
    hosts: Iterable[tuple[str, int]],
    days: int = 7,
    *,
    bucket_seconds: int = 3600,
) -> list[tuple[int, int]]:
    """组维度趋势：按 1 小时桶聚合组内在线总人数 ``[(桶起始时间, 总人数)]``。

    每台服在桶内先取平均再求和，避免热服加密采样的多个样本被重复计入；
    只取 ``max_players>0`` 的在线样本，按桶起始时间升序返回。
    """
    bucket = max(60, int(bucket_seconds))
    samples = _group_samples(hosts, days, online_only=True)
    per_bucket: dict[int, dict[tuple[str, int], list[int]]] = {}
    for ts, host, port, pc in samples:
        b = (ts // bucket) * bucket
        per_bucket.setdefault(b, {}).setdefault((host, port), []).append(pc)

    out: list[tuple[int, int]] = []
    for b in sorted(per_bucket):
        per_server = per_bucket[b]
        total = sum(int(sum(pcs) / len(pcs)) for pcs in per_server.values())
        out.append((b, total))
    return out


def top_maps(
    hosts: Iterable[tuple[str, int]],
    days: int = 7,
    limit: int = 10,
) -> list[tuple[str, int, int, float]]:
    """按地图统计热度：``[(map_name, 服务器数, 样本数, 平均人数)]``。

    只统计 ``max_players>0`` 的在线样本（离线记录的 ``map_name`` 是「无」，
    算进来会让「无」永远排第一）。``hosts`` 限定组内服务器，避免把已删组
    的历史也算进去。按「使用该地图的服务器数」降序，其次样本数。
    """
    pairs = [(str(h), int(p)) for h, p in hosts]
    if not pairs or limit <= 0:
        return []
    cutoff = int(time.time()) - days * 86400
    keys = [f"{h}:{p}" for h, p in pairs]
    placeholders = ",".join("?" * len(keys))
    sql = (
        "SELECT map_name, "
        "COUNT(DISTINCT host||':'||port) AS servers, "
        "COUNT(*) AS samples, "
        "AVG(player_count) AS avg_pc "
        "FROM a2s_history "
        f"WHERE timestamp>=? AND max_players>0 AND host||':'||port IN ({placeholders}) "
        "AND map_name IS NOT NULL AND map_name<>'' AND map_name<>'无' "
        "GROUP BY map_name "
        "ORDER BY servers DESC, samples DESC LIMIT ?"
    )
    with _lock:
        conn = _conn_lazy()
        rows = conn.execute(sql, (cutoff, *keys, int(limit))).fetchall()
    return [(str(r[0]), int(r[1]), int(r[2]), float(r[3] or 0.0)) for r in rows]


def purge_older_than(days: int) -> int:
    """删除 ``timestamp < now - days*86400`` 的记录；返回删除条数。"""
    cutoff = int(time.time()) - days * 86400
    with _lock:
        conn = _conn_lazy()
        cur = conn.execute(
            "DELETE FROM a2s_history WHERE timestamp<?",
            (cutoff,),
        )
        conn.commit()
        return cur.rowcount


def recent_active_hosts(seconds: int) -> list[tuple[str, int]]:
    """返回最近 ``seconds`` 秒内**有过玩家**的 (host, port)。

    用于「热服加密采样」：热力图需要有人时段的高密度样本，但全量加密采样
    会把离线服也一起查一遍。只挑最近确实有人的服，采样成本跟着热度走。
    ``seconds <= 0`` 返回空列表（等于关闭该能力）。
    """
    if seconds <= 0:
        return []
    cutoff = int(time.time()) - seconds
    with _lock:
        conn = _conn_lazy()
        rows = conn.execute(
            "SELECT DISTINCT host, port FROM a2s_history "
            "WHERE timestamp>=? AND player_count>0 AND max_players>0",
            (cutoff,),
        ).fetchall()
    return [(str(r[0]), int(r[1])) for r in rows]

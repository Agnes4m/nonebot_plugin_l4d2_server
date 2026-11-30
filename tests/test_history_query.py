"""``services.history`` 的趋势 / 热门地图查询（用临时 SQLite）。"""

from __future__ import annotations

import time

import pytest

import nonebot_plugin_l4d2_server.services.history as history


@pytest.fixture()
def tmp_db(tmp_path, monkeypatch):
    """把 history 指到临时库，避免污染真实 data_dir。"""
    monkeypatch.setattr(history, "_conn", None)
    monkeypatch.setattr(history, "_db_path", lambda: tmp_path / "history.db")
    yield
    monkeypatch.setattr(history, "_conn", None)


def _seed(rows: list[tuple]) -> None:
    for ts, host, port, name, map_name, pc, mp in rows:
        history.record(
            host=host,
            port=port,
            server_name=name,
            map_name=map_name,
            player_count=pc,
            max_players=mp,
            ping=20,
            timestamp=ts,
        )


@pytest.mark.usefixtures("tmp_db")
def test_series_returns_ordered_online_only() -> None:
    now = int(time.time())
    _seed(
        [
            (now - 300, "1.1.1.1", 27015, "服A", "c1m1", 4, 8),
            (now - 200, "1.1.1.1", 27015, "服A", "c1m1", 0, 0),  # 离线，不该进图
            (now - 100, "1.1.1.1", 27015, "服A", "c1m1", 7, 8),
        ],
    )
    points = history.series("1.1.1.1", 27015, days=1)
    assert [pc for _, pc in points] == [4, 7]
    assert points[0][0] < points[1][0]


@pytest.mark.usefixtures("tmp_db")
def test_series_empty_for_unknown_host() -> None:
    assert history.series("9.9.9.9", 27015, days=7) == []


@pytest.mark.usefixtures("tmp_db")
def test_series_respects_day_window() -> None:
    now = int(time.time())
    _seed(
        [
            (now - 86400 * 10, "1.1.1.1", 27015, "服A", "c1m1", 3, 8),
            (now - 100, "1.1.1.1", 27015, "服A", "c1m1", 5, 8),
        ],
    )
    assert len(history.series("1.1.1.1", 27015, days=7)) == 1
    assert len(history.series("1.1.1.1", 27015, days=30)) == 2


@pytest.mark.usefixtures("tmp_db")
def test_group_series_averages_each_server_then_sums() -> None:
    """同一台服在同一小时被采多次时先取平均，再与别的服相加。"""
    now = int(time.time())
    hour = (now - 100) // 3600 * 3600
    _seed(
        [
            (hour + 10, "1.1.1.1", 27015, "A", "c1m1", 4, 8),
            (hour + 20, "1.1.1.1", 27015, "A", "c1m1", 6, 8),  # A 平均 5
            (hour + 30, "2.2.2.2", 27015, "B", "c1m1", 3, 8),  # B 3
            (hour + 40, "3.3.3.3", 27015, "C", "c1m1", 0, 0),  # 离线，忽略
        ],
    )
    points = history.group_series(
        [("1.1.1.1", 27015), ("2.2.2.2", 27015), ("3.3.3.3", 27015)],
        days=1,
    )
    assert len(points) == 1
    assert points[0][0] == hour
    assert points[0][1] == 8  # 5 + 3，离线服不计


@pytest.mark.usefixtures("tmp_db")
def test_group_series_empty_for_unknown_hosts() -> None:
    assert history.group_series([("9.9.9.9", 27015)], days=7) == []


@pytest.mark.usefixtures("tmp_db")
def test_group_heatmap_sums_distinct_servers() -> None:
    now = int(time.time())
    lt = time.localtime(now)
    _seed(
        [
            (now - 100, "1.1.1.1", 27015, "A", "c1m1", 4, 8),
            (now - 90, "2.2.2.2", 27015, "B", "c1m1", 3, 8),
            # 同一台服同一格子再采一次：先平均，不能当成两台服
            (now - 80, "1.1.1.1", 27015, "A", "c1m1", 6, 8),
        ],
    )
    cells = history.group_heatmap(
        [("1.1.1.1", 27015), ("2.2.2.2", 27015)],
        days=1,
    )
    cell = cells[lt.tm_wday * 24 + lt.tm_hour]
    assert cell[2] == 8  # A 平均 5 + B 3
    assert cell[3] == 2  # 参与求和的服务器数


@pytest.mark.usefixtures("tmp_db")
def test_top_maps_groups_and_orders() -> None:
    now = int(time.time())
    _seed(
        [
            (now - 300, "1.1.1.1", 27015, "A", "c1m1_highway", 4, 8),
            (now - 300, "1.1.1.1", 27016, "B", "c1m1_highway", 2, 8),
            (now - 200, "1.1.1.1", 27017, "C", "c2m1_streets", 6, 8),
            # 离线样本（map_name='无'）不该出现
            (now - 100, "1.1.1.1", 27018, "D", "无", 0, 0),
        ],
    )
    rows = history.top_maps(
        [
            ("1.1.1.1", 27015),
            ("1.1.1.1", 27016),
            ("1.1.1.1", 27017),
            ("1.1.1.1", 27018),
        ],
        days=7,
    )
    maps = [r[0] for r in rows]
    assert "无" not in maps
    assert maps[0] == "c1m1_highway"  # 2 台服，排第一
    assert rows[0][1] == 2  # 服务器数
    assert rows[0][2] == 2  # 样本数


@pytest.mark.usefixtures("tmp_db")
def test_top_maps_filters_to_given_hosts() -> None:
    now = int(time.time())
    _seed(
        [
            (now - 300, "1.1.1.1", 27015, "A", "c1m1_highway", 4, 8),
            (now - 300, "2.2.2.2", 27015, "B", "c9m9_dead", 4, 8),
        ],
    )
    rows = history.top_maps([("1.1.1.1", 27015)], days=7)
    assert [r[0] for r in rows] == ["c1m1_highway"]


@pytest.mark.usefixtures("tmp_db")
def test_top_maps_empty_input() -> None:
    assert history.top_maps([], days=7) == []
    assert history.top_maps([("1.1.1.1", 27015)], days=7, limit=0) == []

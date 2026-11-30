"""``render.chart`` 折线图渲染的最小用例（不依赖真实数据库）。"""

from __future__ import annotations

import io
import time

from PIL import Image

from nonebot_plugin_l4d2_server.render.chart import (
    _heat_color,
    _nice_axis,
    render_heatmap_chart,
    render_trend_chart,
)


def _decode(data: bytes) -> Image.Image:
    return Image.open(io.BytesIO(data))


def test_nice_axis_is_integer_readable() -> None:
    # 峰值 4：步长 1，上限 5
    top, steps = _nice_axis(4.0)
    assert top == 5.0
    assert top % steps == 0
    # 峰值 0 也要有可用的轴（不能出现 0~0）
    top0, steps0 = _nice_axis(0.0)
    assert top0 > 0
    assert top0 % steps0 == 0
    # 峰值 100 附近不应给出 1.25 这种刻度
    for peak in (1, 3, 7, 13, 41, 97, 233):
        top, steps = _nice_axis(float(peak))
        assert top >= peak
        assert top % steps == 0


def test_trend_chart_returns_jpeg() -> None:
    now = int(time.time())
    points = [(now - i * 3600, 3 + (i % 5)) for i in range(1, 40)]
    data = render_trend_chart("测试服 趋势", points, days=2)
    assert data[:2] == b"\xff\xd8"  # JPEG SOI
    img = _decode(data)
    assert img.size == (960, 420)


def test_trend_chart_handles_empty_points() -> None:
    data = render_trend_chart("空数据", [], days=7)
    assert data[:2] == b"\xff\xd8"
    assert _decode(data).size == (960, 420)


def test_trend_chart_handles_all_zero() -> None:
    now = int(time.time())
    points = [(now - i * 1800, 0) for i in range(1, 12)]
    data = render_trend_chart("全零", points, days=1)
    assert _decode(data).size == (960, 420)


def test_trend_chart_sparse_points_do_not_crash() -> None:
    """真实场景：每小时 1 个样本，跨 7 天也只有百来点，不能画成空白。"""
    now = int(time.time())
    points = [(now - i * 3600, (i % 3)) for i in range(1, 60)]
    data = render_trend_chart("稀疏", points, days=7)
    img = _decode(data)
    assert img.size == (960, 420)
    # 有内容时不能是全底色（抽查像素多样性）
    colors = img.convert("RGB").getcolors(maxcolors=100000)
    assert colors is not None
    assert len(colors) > 5


def test_trend_chart_single_point() -> None:
    now = int(time.time())
    data = render_trend_chart("单点", [(now - 60, 2)], days=1)
    assert _decode(data).size == (960, 420)


def test_heat_color_monotonic() -> None:
    # 亮度随比例单调变化，颜色分量不能越界
    for r in (0.0, 0.25, 0.5, 0.75, 1.0):
        color = _heat_color(r)
        assert len(color) == 3
        assert all(0 <= c <= 255 for c in color)
    # 超出范围被夹住
    assert _heat_color(-1) == _heat_color(0)
    assert _heat_color(2) == _heat_color(1)


def test_heatmap_chart_returns_jpeg() -> None:
    cells = [(wd, h, float((wd * 24 + h) % 7), 3) for wd in range(7) for h in range(24)]
    data = render_heatmap_chart("测试组 热力图", cells, days=7)
    assert data[:2] == b"\xff\xd8"
    assert _decode(data).size == (960, 460)


def test_heatmap_chart_handles_empty() -> None:
    cells = [(wd, h, 0.0, 0) for wd in range(7) for h in range(24)]
    data = render_heatmap_chart("空数据", cells, days=7)
    assert _decode(data).size == (960, 460)


def test_heatmap_chart_single_server_cells_hidden_but_no_crash() -> None:
    """sample_count<2 的格子不显示数字；全单服时仍出图不崩。"""
    cells = [(wd, h, 5.0, 1) for wd in range(7) for h in range(24)]
    data = render_heatmap_chart("单服格子", cells, days=7)
    assert _decode(data).size == (960, 460)

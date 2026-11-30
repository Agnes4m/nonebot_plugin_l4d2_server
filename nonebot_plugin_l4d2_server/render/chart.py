"""纯 PIL 折线图：服务器在线人数趋势。

不依赖 litehtml：图表用 PIL 直接画，出图稳定、耗时可控（<50ms），
也不会和组查询抢 ``_render_lock``。
"""

from __future__ import annotations

import io
import time
from datetime import datetime

from PIL import Image, ImageDraw

from ..consts import JPEG_QUALITY
from .fonts import core_font

# 画布尺寸
CHART_W = 960
CHART_H = 420
MARGIN_L = 56
MARGIN_R = 28
MARGIN_T = 76
MARGIN_B = 54

BG_COLOR = (32, 36, 44)
GRID_COLOR = (58, 64, 76)
AXIS_COLOR = (120, 128, 142)
TEXT_COLOR = (226, 232, 240)
SUB_TEXT_COLOR = (150, 158, 172)
LINE_COLOR = (94, 200, 160)
FILL_COLOR = (94, 200, 160, 46)
EMPTY_TEXT = (130, 138, 152)


def _nice_axis(peak: float, steps: int = 5) -> tuple[float, int]:
    """挑一个好读的 y 轴：``(上限, 分几格)``，保证每格都是整数。

    直接用 ``peak/4`` 会得到 1.25 这种刻度，``%.0f`` 打出来就是
    ``5 4 2 1 0``（甚至 1 1 0 0 0）。这里把步长先取整到
    1/2/5/10/20/25/50/100...，再反推上限。
    """
    peak = max(1.0, peak)
    raw = peak / steps
    for base in (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000):
        if raw <= base:
            return float(base * steps), steps
    step = int(raw) + 1
    return float(step * steps), steps


def _fmt_ts(ts: int, with_date: bool) -> str:
    dt = datetime.fromtimestamp(ts)
    return dt.strftime("%m-%d %H:%M") if with_date else dt.strftime("%H:%M")


def render_trend_chart(
    title: str,
    points: list[tuple[int, int]],
    *,
    days: int = 7,
) -> bytes:
    """把 ``[(timestamp, player_count)]`` 画成折线图，返回 JPEG 字节。

    x 轴按时间戳线性映射，不做等宽分桶 —— 采样密度可以是 1 分钟一次，
    也可以是一小时一次，图上都能正确对齐；相邻两点间隔超过「中位间隔 ×3」
    就断开，避免把「没采到」的地方连成一条假曲线。
    """
    now = int(time.time())
    start = now - days * 86400

    img = Image.new("RGB", (CHART_W, CHART_H), BG_COLOR)
    draw = ImageDraw.Draw(img)
    title_font = core_font(24)
    label_font = core_font(15)
    tick_font = core_font(14)

    draw.text((MARGIN_L, 26), title, font=title_font, fill=TEXT_COLOR)
    span_text = f"最近 {days} 天"
    if points:
        span_text += f" · {len(points)} 个样本"
    else:
        span_text += " · 无数据"
    draw.text((MARGIN_L, 54), span_text, font=label_font, fill=SUB_TEXT_COLOR)

    plot_x0 = MARGIN_L
    plot_y0 = MARGIN_T
    plot_x1 = CHART_W - MARGIN_R
    plot_y1 = CHART_H - MARGIN_B
    plot_w = plot_x1 - plot_x0
    plot_h = plot_y1 - plot_y0

    # y 轴刻度
    peak = max((pc for _, pc in points), default=0)
    y_max, y_steps = _nice_axis(float(peak))
    for i in range(y_steps + 1):
        ratio = i / y_steps
        y = plot_y1 - int(plot_h * ratio)
        draw.line([(plot_x0, y), (plot_x1, y)], fill=GRID_COLOR, width=1)
        text = f"{y_max * ratio:.0f}"
        bbox = tick_font.getbbox(text)
        draw.text(
            (plot_x0 - 10 - (bbox[2] - bbox[0]), y - 8),
            text,
            font=tick_font,
            fill=AXIS_COLOR,
        )

    # x 轴时间标签
    x_ticks = 5
    for i in range(x_ticks + 1):
        ratio = i / x_ticks
        x = plot_x0 + int(plot_w * ratio)
        draw.line([(x, plot_y1), (x, plot_y1 + 6)], fill=AXIS_COLOR, width=1)
        ts = start + int((now - start) * ratio)
        label = _fmt_ts(ts, with_date=days > 1)
        bbox = tick_font.getbbox(label)
        draw.text(
            (x - (bbox[2] - bbox[0]) // 2, plot_y1 + 12),
            label,
            font=tick_font,
            fill=AXIS_COLOR,
        )

    if not points:
        msg = "这段时间还没有采到样本"
        bbox = label_font.getbbox(msg)
        draw.text(
            (
                plot_x0 + (plot_w - (bbox[2] - bbox[0])) // 2,
                plot_y0 + (plot_h - (bbox[3] - bbox[1])) // 2,
            ),
            msg,
            font=label_font,
            fill=EMPTY_TEXT,
        )
    elif peak == 0:
        msg = "有样本，但这段时间一直没人"
        bbox = label_font.getbbox(msg)
        draw.text(
            (
                plot_x0 + (plot_w - (bbox[2] - bbox[0])) // 2,
                plot_y0 + (plot_h - (bbox[3] - bbox[1])) // 2,
            ),
            msg,
            font=label_font,
            fill=EMPTY_TEXT,
        )
    else:
        # 直接按时间戳定位，不做等宽分桶。
        #
        # 早先按「天数 → 固定桶数」画，7 天 336 桶、真实采样每小时 1 个，
        # 每个样本都孤立在一个空桶里，图上是零散的孤点（甚至什么都看不到）。
        # 这里改成：x 由时间戳线性映射，相邻两点的时间间隔不超过
        # ``max_gap`` 才连线，超过就断开 —— 天然适配任意采样密度。
        span = max(1, now - start)

        def _coord(ts: int, value: float) -> tuple[int, int]:
            x = plot_x0 + int((ts - start) / span * plot_w)
            y = plot_y1 - int(plot_h * min(1.0, value / y_max))
            return x, y

        ordered = sorted(points)
        gaps = [
            ordered[i][0] - ordered[i - 1][0]
            for i in range(1, len(ordered))
            if ordered[i][0] > ordered[i - 1][0]
        ]
        if gaps:
            gaps.sort()
            median_gap = gaps[len(gaps) // 2]
        else:
            median_gap = span // 24
        # 采样间隔的 3 倍以内视为「连续」；下限 60 秒，避免密集采样时
        # 因为一点抖动就断线。
        max_gap = max(median_gap * 3, 60)

        segments: list[list[tuple[int, int]]] = []
        current: list[tuple[int, int]] = []
        prev_ts: int | None = None
        for ts, pc in ordered:
            if prev_ts is not None and ts - prev_ts > max_gap:
                if len(current) >= 2:
                    segments.append(current)
                elif current:
                    segments.append([current[0], current[0]])
                current = []
            current.append(_coord(ts, pc))
            prev_ts = ts
        if len(current) >= 2:
            segments.append(current)
        elif current:
            segments.append([current[0], current[0]])

        for seg in segments:
            if seg[0] == seg[-1]:
                # 孤立单点：画个圆点，否则 1 个样本的服图表全空
                x, y = seg[0]
                draw.ellipse([x - 3, y - 3, x + 3, y + 3], fill=LINE_COLOR)
                continue
            # 面积填充：PIL 没有 alpha 混合的 polygon，用半透明蒙版单独合成
            area = [*seg, (seg[-1][0], plot_y1), (seg[0][0], plot_y1)]
            mask = Image.new("L", (CHART_W, CHART_H), 0)
            ImageDraw.Draw(mask).polygon(area, fill=40)
            overlay = Image.new("RGB", (CHART_W, CHART_H), LINE_COLOR)
            img.paste(overlay, (0, 0), mask)
            draw.line(seg, fill=LINE_COLOR, width=2)

        # 样本太少（<3 段点）时在图里补一句说明，避免用户以为是 bug
        total_points = sum(len(seg) for seg in segments)
        if total_points < 6:
            note = f"样本较少（{len(ordered)} 个），曲线仅供参考"
            bbox = tick_font.getbbox(note)
            draw.text(
                (plot_x0 + 8, plot_y0 + 6),
                note,
                font=tick_font,
                fill=EMPTY_TEXT,
            )

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=JPEG_QUALITY)
    return buf.getvalue()


# ---- 热力图（7×24 色块矩阵）----

HEATMAP_H = 460
_HM_MARGIN_L = 62
_HM_MARGIN_R = 24
_HM_MARGIN_T = 96
_HM_CELL_H = 40
_HM_GAP = 2

_HEAT_STOPS = (
    (0.0, (44, 52, 64)),
    (0.25, (52, 110, 130)),
    (0.5, (70, 180, 140)),
    (0.75, (200, 200, 90)),
    (1.0, (240, 120, 70)),
)

_WEEKDAYS = ("一", "二", "三", "四", "五", "六", "日")


def _heat_color(ratio: float) -> tuple[int, int, int]:
    """人数比例 → 热力渐变色（暗蓝灰 → 青绿 → 黄 → 橙红）。"""
    ratio = max(0.0, min(1.0, ratio))
    for i in range(1, len(_HEAT_STOPS)):
        p1, c1 = _HEAT_STOPS[i - 1]
        p2, c2 = _HEAT_STOPS[i]
        if ratio <= p2:
            t = (ratio - p1) / (p2 - p1) if p2 > p1 else 0.0
            return tuple(int(c1[j] + (c2[j] - c1[j]) * t) for j in range(3))
    return _HEAT_STOPS[-1][1]


def render_heatmap_chart(
    title: str,
    cells: list[tuple[int, int, float, int]],
    *,
    days: int = 7,
) -> bytes:
    """把 168 个 (星期, 小时, 人数, 服务器数) 格子画成热力图，返回 JPEG。

    颜色深表示人数少、亮表示人多；单台服的格子（sample_count<2）不显示，
    避免个别样本误导。全空时给出文字说明而不是一张空图。
    """
    img = Image.new("RGB", (CHART_W, HEATMAP_H), BG_COLOR)
    draw = ImageDraw.Draw(img)
    title_font = core_font(24)
    label_font = core_font(15)
    tick_font = core_font(13)

    vmax = max((avg for _, _, avg, _ in cells if avg > 0), default=0.0)
    draw.text((_HM_MARGIN_L, 22), title, font=title_font, fill=TEXT_COLOR)
    draw.text(
        (_HM_MARGIN_L, 54),
        f"最近 {days} 天 · 周几 × 小时 · 整组在线总人数（max={vmax:.0f}）",
        font=label_font,
        fill=SUB_TEXT_COLOR,
    )

    grid_x0 = _HM_MARGIN_L
    grid_x1 = CHART_W - _HM_MARGIN_R
    grid_y0 = _HM_MARGIN_T
    cell_w = (grid_x1 - grid_x0) / 24

    # 顶部小时刻度（每 2 小时标一次）
    for hour in range(0, 24, 2):
        x = grid_x0 + int((hour + 1) * cell_w)
        label = f"{hour:02d}"
        bbox = tick_font.getbbox(label)
        draw.text(
            (x - (bbox[2] - bbox[0]) // 2, grid_y0 - 26),
            label,
            font=tick_font,
            fill=AXIS_COLOR,
        )

    # 7×24 色块
    for wd in range(7):
        row_y = grid_y0 + wd * _HM_CELL_H
        label = f"周{_WEEKDAYS[wd]}"
        bbox = label_font.getbbox(label)
        draw.text(
            (grid_x0 - 12 - (bbox[2] - bbox[0]), row_y + (_HM_CELL_H - 16) // 2),
            label,
            font=label_font,
            fill=AXIS_COLOR,
        )
        for hour in range(24):
            _wd, _hour, avg, sample_count = cells[wd * 24 + hour]
            gx0 = grid_x0 + int(hour * cell_w)
            gx1 = grid_x0 + int((hour + 1) * cell_w)
            gy0 = row_y
            gy1 = row_y + _HM_CELL_H
            ratio = (avg / vmax) if vmax > 0 else 0.0
            color = _heat_color(ratio)
            draw.rectangle(
                [gx0 + _HM_GAP, gy0 + _HM_GAP, gx1 - _HM_GAP, gy1 - _HM_GAP],
                fill=color,
            )
            if sample_count >= 2 and avg >= 1:
                num = f"{avg:.0f}"
                nb = tick_font.getbbox(num)
                # 亮色块上用深色字，暗色块上用浅色字
                text_color = (24, 28, 34) if ratio > 0.55 else TEXT_COLOR
                draw.text(
                    (gx0 + (cell_w - (nb[2] - nb[0])) / 2, gy0 + (_HM_CELL_H - 13) / 2),
                    num,
                    font=tick_font,
                    fill=text_color,
                )

    # 底部图例渐变条
    legend_y = HEATMAP_H - 46
    legend_w = (grid_x1 - grid_x0) // 2
    steps = 60
    for i in range(steps):
        x = grid_x0 + int(legend_w * i / steps)
        draw.rectangle(
            [x, legend_y, x + legend_w // steps + 1, legend_y + 12],
            fill=_heat_color(i / (steps - 1)),
        )
    draw.text((grid_x0 - 12, legend_y - 2), "少", font=tick_font, fill=AXIS_COLOR)
    draw.text(
        (grid_x0 + legend_w + 8, legend_y - 2),
        f"多 {vmax:.0f} 人",
        font=tick_font,
        fill=AXIS_COLOR,
    )

    if vmax <= 0:
        msg = "这段时间还没有采到足够的样本（单台服的格子不显示）"
        bbox = label_font.getbbox(msg)
        draw.text(
            (
                grid_x0 + ((grid_x1 - grid_x0) - (bbox[2] - bbox[0])) // 2,
                grid_y0 + (7 * _HM_CELL_H) // 2,
            ),
            msg,
            font=label_font,
            fill=EMPTY_TEXT,
        )

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=JPEG_QUALITY)
    return buf.getvalue()

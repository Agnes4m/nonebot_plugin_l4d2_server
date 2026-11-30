"""A2S 历史查询命令（均为整组维度）。

- ``l4热力图 <组> [天数]``：按周几 × 小时网格展示整组在线总人数。
- ``l4趋势 <组> [天数]``：把整组在线总人数画成折线图，看出「几点人多」
  以及某天是否异常。数据来源 ``services.history`` 的 SQLite。
- ``l4热门地图 [组] [天数]``：按地图统计组内的使用热度排行。
"""

from __future__ import annotations

from nonebot.adapters import Message
from nonebot.params import CommandArg
from nonebot.plugin import on_command
from nonebot_plugin_alconna import UniMessage

from ..registry import registry
from ..render.chart import render_heatmap_chart, render_trend_chart
from ..services import history
from ..services.errors import L4Error, L4InvalidInputError, L4NotFoundError

# 三个历史查询都是只读的，和 l4find 一样不设权限门槛。
l4_heatmap = on_command(
    "l4热力图",
    aliases={"l4_heatmap", "l4heatmap"},
)
l4_trend = on_command(
    "l4趋势",
    aliases={"l4_trend", "l4trend", "l4趋势图"},
)
l4_top_maps = on_command(
    "l4热门地图",
    aliases={"l4_topmaps", "l4topmaps", "l4地图排行"},
)


def _resolve_group(
    args: Message,
    command: str = "l4热力图",
) -> tuple[str, list[tuple[str, int]], int]:
    """返回 ``(组名, 组内 (host,port) 列表, 天数)``；参数不对抛 ``L4Error``。"""
    text = args.extract_plain_text().strip()
    parts = text.split()
    if not parts:
        raise L4InvalidInputError(f"用法：{command} <组名> [天数]")
    tag = parts[0]
    servers = registry.get(tag)
    if not servers:
        raise L4NotFoundError(f"组「{tag}」不存在或为空")
    host_pairs = [
        (str(entry["host"]), int(entry["port"]))
        for entry in servers
        if entry.get("host") and entry.get("port") and int(entry["port"]) > 0
    ]
    if not host_pairs:
        raise L4NotFoundError(f"组「{tag}」里没有可用的服务器")

    days = 7
    if len(parts) >= 2:
        try:
            days = int(parts[1])
        except ValueError as exc:
            raise L4InvalidInputError(f"无效的天数：{parts[1]}") from exc
        if days < 1 or days > 30:
            raise L4InvalidInputError("天数应在 1-30 之间")
    return tag, host_pairs, days


@l4_heatmap.handle()
async def _(args: Message = CommandArg()) -> None:
    try:
        tag, host_pairs, days = _resolve_group(args)
    except L4Error as exc:
        await UniMessage.text(str(exc)).finish()
        return

    cells = history.group_heatmap(host_pairs, days=days)
    pic = render_heatmap_chart(
        f"{tag}组在线热力图（{len(host_pairs)} 台）",
        cells,
        days=days,
    )
    await UniMessage.image(raw=pic).finish()


@l4_trend.handle()
async def _(args: Message = CommandArg()) -> None:
    try:
        tag, host_pairs, days = _resolve_group(args, "l4趋势")
    except L4Error as exc:
        await UniMessage.text(str(exc)).finish()
        return

    points = history.group_series(host_pairs, days=days)
    if not points:
        await UniMessage.text(
            f"{tag}组最近 {days} 天没有在线记录。\n"
            "趋势图需要 A2S 历史巡检采到样本（L4_HISTORY_INTERVAL / "
            "L4_HISTORY_HOT_INTERVAL），刚部署或服务器长期离线时会是空的。",
        ).finish()
        return

    pic = render_trend_chart(
        f"{tag}组在线人数趋势（{len(host_pairs)} 台）",
        points,
        days=days,
    )
    await UniMessage.image(raw=pic).finish()


@l4_top_maps.handle()
async def _(args: Message = CommandArg()) -> None:
    text = args.extract_plain_text().strip()
    parts = text.split()
    tag = parts[0] if parts else ""
    days = 7
    if len(parts) >= 2:
        try:
            days = int(parts[1])
        except ValueError:
            await UniMessage.text(f"无效的天数：{parts[1]}").finish()
            return
        if days < 1 or days > 90:
            await UniMessage.text("天数应在 1-90 之间").finish()
            return

    if not tag:
        # 不传组名时统计全部组，但要在提示里说清楚统计范围
        host_pairs: list[tuple[str, int]] = []
        for group in registry.group_names:
            for entry in registry.get(group) or []:
                host, port = entry.get("host"), entry.get("port")
                if host and port and int(port) > 0:
                    host_pairs.append((host, int(port)))
        scope = "全部组"
    else:
        servers = registry.get(tag)
        if not servers:
            await UniMessage.text(f"组「{tag}」不存在或为空").finish()
            return
        host_pairs = [
            (entry["host"], int(entry["port"]))
            for entry in servers
            if entry.get("host") and entry.get("port") and int(entry["port"]) > 0
        ]
        scope = f"组「{tag}」"

    rows = history.top_maps(host_pairs, days=days, limit=10)
    if not rows:
        await UniMessage.text(
            f"{scope} 最近 {days} 天没有地图记录（需要 A2S 历史巡检采到在线样本）",
        ).finish()
        return

    lines = [f"{scope} 最近 {days} 天地图热度（按使用服务器数）："]
    for i, (map_name, servers_n, samples, avg) in enumerate(rows, start=1):
        lines.append(
            f"{i}. {map_name}  {servers_n} 台 / {samples} 样本 / 均 {avg:.1f} 人",
        )
    await UniMessage.text("\n".join(lines)).finish()

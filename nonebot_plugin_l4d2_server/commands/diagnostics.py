"""Admin-only status and maintenance commands."""

from nonebot.adapters.onebot.v11 import Message
from nonebot.params import CommandArg
from nonebot.permission import SUPERUSER
from nonebot.plugin import on_command
from nonebot_plugin_alconna import UniMessage

from ..api import L4API
from ..messages import split_message
from ..render.server_list import clear_render_cache
from ..services import diagnostics, server_query

status = on_command("l4诊断", aliases={"l4运行状态"}, permission=SUPERUSER)
sources = on_command("l4来源列表", aliases={"l4来源详情"}, permission=SUPERUSER)
clear = on_command("l4缓存清理", permission=SUPERUSER)


@status.handle()
async def _(args: Message = CommandArg()) -> None:
    try:
        lines = diagnostics.status_lines(args.extract_plain_text().strip())
    except (ValueError, OSError) as exc:
        lines = [f"读取状态失败：{exc}"]
    for chunk in split_message(lines):
        await UniMessage.text(chunk).send()


@sources.handle()
async def _(args: Message = CommandArg()) -> None:
    try:
        lines = diagnostics.source_lines(args.extract_plain_text().strip())
    except (ValueError, OSError) as exc:
        lines = [f"读取来源失败：{exc}"]
    for chunk in split_message(lines):
        await UniMessage.text(chunk).send()


@clear.handle()
async def _() -> None:
    L4API.clear_cache()
    server_query.clear_snapshots()
    clear_render_cache()
    await UniMessage.text(
        "已清空服务器状态、离线记录、DNS、列表快照和列表图片缓存",
    ).finish()

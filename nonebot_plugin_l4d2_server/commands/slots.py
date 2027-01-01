"""OneBot group vacancy commands."""

import time

from nonebot.adapters.onebot.v11 import GroupMessageEvent, Message
from nonebot.params import CommandArg
from nonebot.plugin import on_command
from nonebot_plugin_alconna import UniMessage

from ..messages import split_message
from ..services import slots

wait = on_command("l4等位", aliases={"l4蹲位"})
stop = on_command("l4取消等位")
listing = on_command("l4等位列表")


def owner(event: GroupMessageEvent):
    return str(event.self_id), event.group_id, event.user_id


@wait.handle()
async def _(event: GroupMessageEvent, args: Message = CommandArg()):
    parts = args.extract_plain_text().split()
    if len(parts) == 1:
        parts.append("1")
    if len(parts) != 2 or not parts[1].isdecimal() or len(parts[1]) > 3:
        await UniMessage.text("用法：l4等位 云1 [空位数]").finish()
        return
    await UniMessage.text(
        slots.subscribe(owner(event), parts[0], int(parts[1])),
    ).finish()


@stop.handle()
async def _(event: GroupMessageEvent, args: Message = CommandArg()):
    count = slots.cancel(owner(event), args.extract_plain_text().strip())
    await UniMessage.text(
        f"已取消 {count} 条等位提醒" if count else "没有匹配的等位提醒",
    ).finish()


@listing.handle()
async def _(event: GroupMessageEvent):
    rows = [
        f"{it.label} · {it.seats} 个空位 · 剩余 {max(1, int(it.expires - time.time()))} 秒"
        for it in slots.pending()
        if it.owner == owner(event)
    ]
    for chunk in split_message(rows or ["你在本群没有等位提醒"]):
        await UniMessage.text(chunk).send()

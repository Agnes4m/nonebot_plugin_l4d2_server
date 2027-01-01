"""Query commands: help, group/server/ip queries, player search."""

from __future__ import annotations

import time
from typing import Optional

from nonebot import get_driver
from nonebot.adapters import Event, Message
from nonebot.consts import CMD_ARG_KEY, CMD_KEY, PREFIX_KEY
from nonebot.log import logger
from nonebot.params import CommandArg, CommandStart, RawCommand
from nonebot.plugin import on_command
from nonebot.typing import T_State
from nonebot_plugin_alconna import UniMessage

from ..config import config
from ..http_helpers import split_maohao
from ..messages import Gm, Sm, split_message
from ..registry import registry
from ..render import build_help_image
from ..services import server_query, watch

l4_help = on_command("l4_help", aliases={"l4help", "l4d2帮助"})
l4_list_all_servers = on_command("l4_all", aliases={"l4all", "l4全服"})
l4_connect_server = on_command("l4_connect", aliases={"connect", "l4连接"})
l4_find_player = on_command(
    "l4_find_player",
    aliases={"l4find", "l4查找"},
)


# anne / <tag> matcher is rebuilt dynamically by `refresh_server_command_rule`.
l4_request = on_command("anne", priority=10)


# 「云全」：组名后跟这个字显示全部服务器（默认只显示有人的）。
SHOW_ALL_SUFFIX = "全"


async def _server_command_filter(state: T_State) -> bool:
    """规则层过滤：服务器组指令后只能为空、纯数字或已知筛选词。

    比如「云」「云1」「云12」「云全」通过；「云云」「云abc」「云1a」拒绝，
    不会进入 ``l4_request`` handler。配合 ``CommandRule`` 一起使用。
    """
    prefix_info = state.get(PREFIX_KEY)
    if not prefix_info:
        return False
    if prefix_info.get(CMD_KEY) is None:
        return False
    cmd_arg = prefix_info.get(CMD_ARG_KEY)
    if cmd_arg is None:
        return True
    arg_text = cmd_arg.extract_plain_text().strip()
    return (
        not arg_text
        or arg_text.isdigit()
        or arg_text == SHOW_ALL_SUFFIX
        or arg_text in server_query.GROUP_MODES
    )


def refresh_server_command_rule() -> None:
    """Update ``l4_request`` rule so all known group tags are accepted.

    不用 ``rule.command()`` 重建：它每次都会把全部前缀重新插入全局 TrieRule，
    对已存在的前缀触发 "Duplicated prefix rule" 告警。这里改为幂等写入前缀
    树（同键覆盖，值相同），再挂 ``CommandRule`` + 数字后缀过滤，行为一致
    且无告警。

    每次重载服务器组后调用；顺带补注册 tj / zl / kl（「云」组是运行中才
    加进来的情况，不用重启）。
    """
    from nonebot.rule import TRIE_VALUE, CommandRule, Rule, TrieRule

    from ..enable_rule import with_enable_guard
    from .admin import register_picker_handlers

    starts = get_driver().config.command_start or {""}
    cmds = [(c,) for c in registry.commands]
    for cmd in cmds:
        for start in starts:
            TrieRule.prefix[f"{start}{cmd[0]}"] = TRIE_VALUE(start, cmd)
    # 直接赋值会覆盖 enable_rule 叠上的总开关，所以这里显式再叠一次。
    l4_request.rule = with_enable_guard(
        Rule(CommandRule(cmds), _server_command_filter),
    )
    register_picker_handlers()


@l4_help.handle()
async def _help_handler(args: Message = CommandArg()) -> None:
    parts = args.extract_plain_text().split()
    text = "--text" in parts
    page = " ".join(p for p in parts if p != "--text") or "玩家"
    if page not in {"玩家", "管理"}:
        await UniMessage.text("用法：l4d2帮助 [玩家/管理] [--text]").finish()
        return
    out = await build_help_image(page, as_text=text or not config.l4_image)
    if isinstance(out, bytes):
        await UniMessage.image(raw=out).send()
    else:
        await UniMessage.text(out).send()


async def _register_watch_if_offline(
    event: Event,
    command: str,
    server_id: str,
    msg: str | bytes,
) -> None:
    """查单体服务器时若它离线，登记恢复提醒（会 @ 发起人）。

    只在「查了单台、且这台确实不在线」时登记 —— 用户主动关心过才通知，
    不做全服订阅（那是 ``l4_favorite`` 的职责）。
    """
    if not isinstance(msg, str) or not msg.startswith(Sm.server_outtime):
        return
    if int(config.l4_watch_interval) <= 0:
        return
    endpoint = server_query.find_endpoint(command, server_id)
    if endpoint is None:
        return
    host, port = endpoint
    gid = int(getattr(event, "group_id", 0) or 0)
    uid = int(getattr(event, "user_id", 0) or 0)
    if gid <= 0 or uid <= 0:
        return
    try:
        added = await watch.add_watch(
            host=host,
            port=port,
            target_group_id=gid,
            user_id=uid,
            label=f"{command}{server_id}",
        )
    except Exception as exc:
        logger.warning(f"[l4] 登记恢复提醒失败 {host}:{port}: {exc}")
        return
    if added:
        minutes = max(1, int(config.l4_watch_interval) // 60)
        logger.debug(
            f"[l4] 已登记恢复提醒 {command}{server_id} ({host}:{port})，"
            f"每 {minutes} 分钟复查一次",
        )


@l4_request.handle()
async def _server_query_handler(
    event: Event,
    start: str = CommandStart(),
    command: str = RawCommand(),
    args: Message = CommandArg(),
) -> None:
    logger.info(f"[l4]开始执行请求: {command}")
    if start:
        command = command.replace(start, "")
    if command == "anne":
        command = "云"

    raw: Optional[str] = args.extract_plain_text().strip()
    if raw in server_query.GROUP_MODES:
        await _send_group(command, mode=raw)
        return
    if raw == SHOW_ALL_SUFFIX:
        await _send_group(command, show_all=True)
        return

    server_id: Optional[str] = raw if raw and raw.isdigit() else None

    if raw and not server_id:
        logger.info(Gm.no_id)
        return

    if server_id is None:
        await _send_group(command)
        return

    msg, connect = await server_query.numbered_reply(
        command,
        server_id,
        is_img=config.l4_image,
    )
    if msg is None:
        await UniMessage.text(Sm.server_outtime).finish()
        return

    await _register_watch_if_offline(event, command, server_id, msg)

    logger.info(f"{Gm.outputing_group} {server_id}")

    await _send_single(msg, connect)


async def _send_single(msg: str | bytes, connect: str | None = None) -> bool:
    parts = [msg]
    if isinstance(msg, bytes) and connect:
        parts.append(connect)
    for index, part in enumerate(parts, 1):
        out = (
            UniMessage.image(raw=part)
            if isinstance(part, bytes)
            else UniMessage.text(part)
        )
        try:
            await out.send()
        except Exception as exc:
            logger.warning(
                f"[l4] 单服查询结果第 {index} 条发送失败，停止发送: {type(exc).__name__}",
            )
            return False
    return True


async def _send_group(command: str, *, show_all: bool = False, mode: str = "") -> None:
    """整组查询：一页一张图逐条发送，某条发送失败不影响后面的页。

    默认只列有人的服务器，``show_all``（「云全」）列全部。
    """
    logger.info(Gm.outputing_group)
    started = time.perf_counter()
    sent = failed = 0
    async for part in server_query.iter_group_output(
        command,
        is_img=config.l4_image,
        show_all=show_all,
        mode=mode,
    ):
        out = (
            UniMessage.image(raw=part)
            if isinstance(part, bytes)
            else UniMessage.text(part)
        )
        sending = time.perf_counter()
        try:
            await out.send()
        except Exception as exc:
            failed += 1
            logger.warning(
                f"[l4] {command} 组查询第 {sent + failed} 条消息发送失败: {exc!r}",
            )
        else:
            sent += 1
        finally:
            now = time.perf_counter()
            logger.info(
                f"[l4] {command} page={sent + failed} send_ms={(now - sending) * 1000:.0f} elapsed_ms={(now - started) * 1000:.0f}",
            )
    if not sent and not failed:
        await UniMessage.text(f"组「{command}」暂无服务器").finish()
    if failed:
        await UniMessage.text(
            f"⚠️ {command} 有 {failed} 条消息发送失败，可稍后重试，"
            f"或用 {command}<序号> 查单台",
        ).send()


@l4_list_all_servers.handle()
async def _all_servers_handler(args: Message = CommandArg()) -> None:
    raw = args.extract_plain_text().strip() or "1"
    if not raw.isdecimal() or len(raw) > 8:
        await UniMessage.text("用法：l4all [页码]").finish()
        return
    text = await server_query.get_all_server_detail(int(raw))
    for chunk in split_message(text.splitlines()) or [Sm.no_get]:
        await UniMessage.text(chunk).send()


async def _register_watch_for_ip(event: Event, ip: str, out: str | bytes) -> None:
    """``connect`` 指令查离线服务器时同样登记恢复提醒。"""
    if not isinstance(out, str) or not out.startswith(Sm.server_outtime):
        return
    if int(config.l4_watch_interval) <= 0:
        return
    host, port = split_maohao(ip)
    if not host or port <= 0:
        return
    gid = int(getattr(event, "group_id", 0) or 0)
    uid = int(getattr(event, "user_id", 0) or 0)
    if gid <= 0 or uid <= 0:
        return
    try:
        await watch.add_watch(
            host=host,
            port=port,
            target_group_id=gid,
            user_id=uid,
            label=f"connect {host}:{port}",
        )
    except Exception as exc:
        logger.warning(f"[l4] 登记恢复提醒失败 {host}:{port}: {exc}")


@l4_connect_server.handle()
async def _connect_handler(event: Event, args: Message = CommandArg()) -> None:
    ip = args.extract_plain_text()
    if ip:
        out = await server_query.get_ip_server(ip)
        if await _send_single(out):
            await _register_watch_for_ip(event, ip, out)


@l4_find_player.handle()
async def _find_player_handler(event: Event, args: Message = CommandArg()) -> None:
    tokens = args.extract_plain_text().split()
    if tokens and tokens[0] in {"--提醒", "--取消", "--列表"}:
        from nonebot.adapters.onebot.v11 import GroupMessageEvent

        from ..services import friends
        from .slots import owner

        if not isinstance(event, GroupMessageEvent):
            await UniMessage.text("找人提醒仅支持 OneBot V11 群聊").finish()
            return
        await UniMessage.text(friends.manage(owner(event), tokens)).finish()
        return
    page = 1
    plain = "--text" in tokens
    if plain:
        tokens.remove("--text")
    if len(tokens) >= 2 and tokens[-2] == "-p":
        if not tokens[-1].isdecimal() or len(tokens[-1]) > 8:
            await UniMessage.text(
                "用法：l4find [组名] 玩家名 [-p 页码] [--text]",
            ).finish()
            return
        page = int(tokens[-1])
        tokens = tokens[:-2]
        plain = True
    if not tokens:
        await UniMessage.text(Gm.add_name).finish()
        return
    group = (
        tokens.pop(0) if len(tokens) > 1 and tokens[0] in registry.group_names else None
    )
    out = await server_query.find_players(" ".join(tokens), group, page, plain=plain)
    if isinstance(out, bytes):
        await UniMessage.image(raw=out).send()
    else:
        for chunk in split_message(out.splitlines()):
            await UniMessage.text(chunk).send()

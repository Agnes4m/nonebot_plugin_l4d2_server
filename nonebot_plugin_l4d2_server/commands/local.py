"""Local L4D2 server commands: list / upload / rename / delete VPK maps."""

from __future__ import annotations

import asyncio
import contextlib
from pathlib import Path

from nonebot.adapters import Bot, Event, Message
from nonebot.log import logger
from nonebot.params import CommandArg
from nonebot.plugin import on_command
from nonebot_plugin_alconna import UniMessage
from nonebot_plugin_waiter import prompt

from ..config import config
from ..messages import Wm, split_message
from ..render.server_card import render_text_card
from ..services import local_server as svc_local
from ..services import map_upload
from ..services.errors import (
    L4Error,
    L4InvalidInputError,
    L4NotFoundError,
)
from ..services.workshop import (
    WorkshopTaskResult,
    download_many,
    parse_workshop_ids,
)

if not config.l4_local:
    logger.warning(
        "未填写本地服务器路径,如果想要使用本地服务器功能,请填写本地服务器路径",
    )

search_map = on_command(
    "l4本地地图",
    aliases={"l4_map", "l4map", "l4地图查询"},
    priority=20,
    block=True,
)
l4_map_upload = on_command(
    "l4本地上传",
    aliases={"l4_map_upload", "l4upload"},
    priority=5,
    block=True,
    permission=config.l4_permission_set,
)
l4_map_change = on_command(
    "l4本地改名",
    aliases={"l4_map_change", "l4mapchange"},
    priority=20,
    block=True,
    permission=config.l4_permission_set,
)
l4_map_delete = on_command(
    "l4本地删除",
    aliases={"l4_map_delete", "l4mapdel"},
    priority=20,
    block=True,
    permission=config.l4_permission_set,
)


# ---------- helpers ----------


def _require_local_paths() -> None:
    """未配置本地服务器路径时抛 ``L4InvalidInputError``。"""
    if not svc_local.has_local_paths():
        raise L4InvalidInputError(
            "未填写本地服务器路径,如果想要使用本地服务器功能,请填写本地服务器路径",
        )


def _require_addons() -> "Path":
    """未配置 / ``l4_map_index`` 越界时抛 ``L4InvalidInputError``。"""
    addons = svc_local.addons_dir(config.l4_map_index)
    if addons is None:
        raise L4InvalidInputError("未配置有效的本地服务器路径")
    return addons


def _resolve_vpk(addons: "Path", index: int, *, action: str) -> str:
    """按序号拿 VPK 文件名；越界 / 空集抛 L4Error。

    ``action`` 用于错误文案（"重命名" / "删除"）。
    """
    vpk_list = svc_local.list_vpk_files(addons)
    if not vpk_list:
        raise L4NotFoundError(f"未找到可{action}的VPK文件")
    if not 1 <= index <= len(vpk_list):
        raise L4InvalidInputError(
            f"{action}失败：输入的地图序号无效（1-{len(vpk_list)}）",
        )
    return vpk_list[index - 1]


async def _reply_error(exc: L4Error) -> None:
    await UniMessage.text(str(exc)).finish()


# ---------- handlers ----------


@search_map.handle()
async def _() -> None:
    try:
        _require_local_paths()
        vpk_list = svc_local.list_vpks(config.l4_map_index)
        if not vpk_list:
            raise L4NotFoundError("未找到可用的VPK文件")
        lines = [f"{i + 1}、{name}" for i, name in enumerate(vpk_list)]
    except L4Error as exc:
        await _reply_error(exc)
        return
    await _send_maps(lines)


async def _send_maps(lines: list[str]) -> None:
    images = config.l4_image
    chunks = (
        part
        for start in range(0, len(lines), 36)
        for part in split_message(lines[start : start + 36], max_chars=1200)
    )
    for chunk in chunks:
        if images:
            try:
                pic = await asyncio.to_thread(
                    render_text_card, "服务器地图", chunk.splitlines(),
                )
                await asyncio.wait_for(UniMessage.image(raw=pic).send(), timeout=15)
                continue
            except Exception as exc:
                logger.warning(f"[l4] 地图列表图片失败，改用文字 {type(exc).__name__}")
                images = False
        await UniMessage.text(chunk).send()


@l4_map_upload.handle()
async def _upload(bot: Bot, event: Event) -> None:
    try:
        _require_local_paths()
        addons = _require_addons()
        name, url = await map_upload.receive(bot, event)
    except L4Error as exc:
        await _reply_error(exc)
        return

    await l4_map_upload.send("已收到文件,开始下载")
    try:
        new_files = await svc_local.download_and_extract(addons, name, url)
    except L4Error as exc:
        await _reply_error(exc)
        return
    if new_files:
        msg_lines = "安装完成，新增以下 VPK 文件\n" + "\n".join(
            f"{i + 1}、{n}" for i, n in enumerate(new_files)
        )
        for chunk in split_message(msg_lines.splitlines()):
            await UniMessage.text(chunk).send()
    else:
        await UniMessage.text(
            "没有新增有效 VPK，已跳过同名文件",
        ).finish()


async def _parse_change_args(raw: str, *, is_delete: bool) -> tuple[int, str] | None:
    if not raw.strip():
        hint = "地图序号" if is_delete else "地图序号和新名称，以空格隔开"
        response = await prompt(f"请输入{hint}，回复 0 取消", timeout=60)
        raw = response.extract_plain_text() if response else "0"
    parts = raw.strip().split(maxsplit=1)
    if parts == ["0"]:
        await UniMessage.text("已取消操作").send()
        return None
    if (
        len(parts) != (1 if is_delete else 2)
        or not parts[0].isdecimal()
        or len(parts[0]) > 9
    ):
        await UniMessage.text("参数无效，请检查地图序号和名称").send()
        return None
    return int(parts[0]), "" if is_delete else parts[1]


@l4_map_change.handle()
async def _(args: Message = CommandArg()) -> None:
    parsed = await _parse_change_args(args.extract_plain_text(), is_delete=False)
    if not parsed:
        return
    index, new_name = parsed
    try:
        _require_local_paths()
        addons = _require_addons()
        old = _resolve_vpk(addons, index, action="重命名")
        success = await svc_local.rename_vpk(addons, old, new_name)
    except L4Error as exc:
        await _reply_error(exc)
        return
    await UniMessage.text("重命名成功" if success else "重命名失败").finish()


@l4_map_delete.handle()
async def _(args: Message = CommandArg()) -> None:
    parsed = await _parse_change_args(args.extract_plain_text(), is_delete=True)
    if not parsed:
        return
    index, _ = parsed
    try:
        _require_local_paths()
        addons = _require_addons()
        item = svc_local.snapshot(addons, index)
        old = item.name
        reply = await prompt(
            f"服务器 {config.l4_map_index + 1} · {addons.parent.parent.name}\n地图 {index} · {old} · {item.size:,} 字节\n60 秒内回复「确认删除」，其他回复或超时取消。",
            timeout=60,
        )
        answer = reply.extract_plain_text().strip() if reply else ""
        if answer != "确认删除" or addons != _require_addons():
            await UniMessage.text("已取消删除").finish()
            return
        success = await svc_local.confirm_delete(addons, index, item, answer)
    except L4Error as exc:
        await _reply_error(exc)
        return
    await UniMessage.text(
        f"已删除地图:{old}" if success else "删除失败",
    ).finish()


ws_download = on_command(
    "l4创意工坊",
    priority=20,
    permission=config.l4_permission_set,
    block=True,
)


_STATUS_EMOJI = {
    "ok": "✅",
    "duplicate": "♻️",
    "invalid": "⚠️",
    "download_failed": "❌",
}


@ws_download.handle()
async def _(args: Message = CommandArg()) -> None:
    """批量创意工坊下载。

    用法：
      - 命令后直接跟多个 ID 或 URL，逗号/空格/换行分隔，例如
        ``l4创意工坊 123,456 789`` 或 ``l4创意工坊 https://...id=123 456``
      - 不带参数时走 waiter 提示一次输入
    """
    arg = args.extract_plain_text().strip()
    if not arg:
        arg_msg = await prompt(
            "请输入创意工坊id/url，支持多个（逗号/空格/换行分隔）",
            timeout=60,
        )
        if arg_msg is None:
            await UniMessage.text("操作已超时，已取消").finish()
        arg = arg_msg.extract_plain_text().strip()

    try:
        ids = parse_workshop_ids(arg)
    except L4Error as exc:
        await _reply_error(exc)
        return
    if not ids:
        await UniMessage.text("未解析到任何有效 id").finish()

    await UniMessage.text(
        f"开始下载 {len(ids)} 个地图，并发={config.l4_workshop_concurrency}",
    ).send()

    async def _report(r: WorkshopTaskResult) -> None:
        emoji = _STATUS_EMOJI.get(r.status, "❓")
        title = f" {r.title}" if r.title else ""
        err = f" ({r.error})" if r.error else ""
        await UniMessage.text(f"{emoji} {r.item_id}{title} {r.status}{err}").send()

    results = await download_many(
        ids,
        config.l4_map_index,
        on_progress=_report,
    )

    ok = sum(1 for r in results if r.status == "ok")
    duplicate = sum(1 for r in results if r.status == "duplicate")
    failed = sum(1 for r in results if r.status in ("download_failed", "invalid"))

    summary = Wm.workshop_summary.format(
        total=len(results),
        ok=ok,
        duplicate=duplicate,
        failed=failed,
    )
    await UniMessage.text(summary).send()

    # 成功项逐个发送文件
    for r in results:
        if r.status == "ok" and r.path is not None and r.title:
            with contextlib.suppress(Exception):
                await UniMessage.file(path=r.path, name=f"{r.title}.vpk").send()

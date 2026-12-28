"""SourceBans management commands: add / reload / list / remove / export."""

from __future__ import annotations

import ujson as json
from nonebot.adapters.onebot.v11 import Message
from nonebot.params import CommandArg
from nonebot.permission import SUPERUSER
from nonebot.plugin import on_command
from nonebot_plugin_alconna import UniMessage

from ..commands.query import (
    refresh_server_command_rule,
)
from ..messages import split_message
from ..services import sourceban
from ..store import groups as groups_store
from ..store import pages as pages_store

l4_add_ban = on_command(
    "l4_add_ban",
    aliases={"l4addban", "l4添加组", "l4添加ban"},
    permission=SUPERUSER,
)
l4_reload_groups = on_command(
    "l4_reload_groups",
    aliases={"l4reloadsb", "l4刷新组"},
    permission=SUPERUSER,
)
l4_list_groups = on_command(
    "l4_list_groups",
    aliases={"l4listgroup", "l4listgroups", "l4列组"},
    permission=SUPERUSER,
)
l4_remove_group = on_command(
    "l4_remove_group",
    aliases={"l4delgroup", "l4删除组"},
    permission=SUPERUSER,
)
l4_remove_page = on_command(
    "l4_remove_page",
    aliases={"l4delpage", "l4删除页", "l4解绑来源"},
    permission=SUPERUSER,
)
l4_export_group = on_command(
    "l4_export_group",
    aliases={"l4exportgroup", "l4导出组"},
    permission=SUPERUSER,
)
l4_export_groups = on_command(
    "l4_export_groups",
    aliases={"l4exportgroups", "l4导出全部组"},
    permission=SUPERUSER,
)


l4_bind = on_command("l4绑定来源", permission=SUPERUSER)
l4_preview = on_command("l4预览组", permission=SUPERUSER)
l4_update = on_command("l4更新组", permission=SUPERUSER)


@l4_bind.handle()
async def _(args: Message = CommandArg()) -> None:
    parts = args.extract_plain_text().strip().split()
    if len(parts) != 2:
        await UniMessage.text("用法：l4绑定来源 <已有组名> <URL>").finish()
    try:
        result = await sourceban.preview_source(*parts, bind=True)
    except Exception as exc:
        result = f"绑定失败：{exc}"
    await UniMessage.text(result).finish()


@l4_preview.handle()
async def _(args: Message = CommandArg()) -> None:
    tag = args.extract_plain_text().strip()
    if not tag:
        await UniMessage.text("用法：l4预览组 <组名>").finish()
    try:
        result = await sourceban.preview_source(tag)
    except Exception as exc:
        result = f"预览失败：{exc}"
    await UniMessage.text(result).finish()


@l4_update.handle()
async def _(args: Message = CommandArg()) -> None:
    tag = args.extract_plain_text().strip()
    if not tag or len(tag.split()) != 1:
        await UniMessage.text("用法：l4更新组 <组名>").finish()
    await _refresh(tag)


@l4_add_ban.handle()
async def _(args: Message = CommandArg()) -> None:
    text = args.extract_plain_text().strip()
    if not text:
        await UniMessage.text(
            "用法：l4_add_ban <组名> [SourceBans URL]",
        ).finish()
    parts = text.split(None, 1)
    tag = parts[0]
    url = parts[1] if len(parts) > 1 else None
    await _refresh(tag, url)


async def _refresh(tag: str, url: str | None = None) -> None:
    try:
        page = url or await pages_store.get_page(tag)
    except (ValueError, OSError) as exc:
        await UniMessage.text(f"来源配置读写失败：{exc}").finish()
        return
    if not page:
        await UniMessage.text(
            f"未在 sb_pages.json 找到组「{tag}」的 URL；请执行：l4addban {tag} <URL>",
        ).finish()
    try:
        servers = await sourceban.refresh_group_from_url(
            tag,
            page,
            bind=bool(url),
            tracked=not url,
        )
    except Exception as exc:
        await UniMessage.text(f"❌ {tag} 刷新失败：{exc}").finish()
    refresh_server_command_rule()
    await UniMessage.text(
        f"✅ 已更新（{tag}，共 {len(servers)} 台）",
    ).finish()


@l4_reload_groups.handle()
async def _() -> None:
    try:
        pages = await pages_store.load_pages()
    except (ValueError, OSError) as exc:
        await UniMessage.text(f"来源配置读写失败：{exc}").finish()
        return
    if not pages:
        await UniMessage.text(
            "sb_pages.json 为空，先用：l4addban <组名> <URL>",
        ).finish()
    ok, fails = await sourceban.refresh_all_pages()
    refresh_server_command_rule()
    msg_lines = [f"✅ 刷新完成：成功 {ok} 个组。"]
    if fails:
        msg_lines.append("❌ 失败：\n" + "\n".join(fails))
    await UniMessage.text("\n".join(msg_lines)).send()


@l4_list_groups.handle()
async def _() -> None:
    names = await groups_store.list_groups()
    if not names:
        await UniMessage.text("暂无服务器组。").finish()
    lines = ["现有服务器组："]
    for name in names:
        items = await groups_store.get_group(name)
        lines.append(f"{name}（{len(items)}）")
    for chunk in split_message(lines):
        await UniMessage.text(chunk).send()


@l4_remove_group.handle()
async def _(args: Message = CommandArg()) -> None:
    tag = args.extract_plain_text().strip()
    if not tag:
        await UniMessage.text("用法：l4delgroup <组名>").finish()
    try:
        group_deleted, page_deleted = sourceban.delete_group(tag)
    except (ValueError, OSError) as exc:
        await UniMessage.text(f"删除失败：{exc}").finish()
        return
    if not group_deleted and not page_deleted:
        await UniMessage.text("未找到该组文件或 URL 记录").finish()
        return
    if group_deleted:
        # 文件删了内存里还留着的话，这个组指令会一直能查到直到重启
        await sourceban.reload_registry()
        refresh_server_command_rule()
    parts = []
    if group_deleted:
        parts.append("服务器组文件")
    if page_deleted:
        parts.append("SourceBans URL")
    await UniMessage.text("✅ 已删除 " + "、".join(parts)).send()


@l4_remove_page.handle()
async def _(args: Message = CommandArg()) -> None:
    tag = args.extract_plain_text().strip()
    if not tag:
        await UniMessage.text("用法：l4delpage <组名>").finish()
    try:
        ok = await pages_store.del_page(tag)
    except (ValueError, OSError) as exc:
        await UniMessage.text(f"来源配置读写失败：{exc}").finish()
        return
    await UniMessage.text(
        "✅ 已解绑来源，保留本地服务器列表" if ok else "未找到该组的 URL",
    ).finish()


def _export_lines(data: dict[str, list[dict]]) -> list[str]:
    """导出用 JSON，一台服一行：上百台时按行切成多条消息也不会把条目切断。"""
    lines = ["{"]
    for gi, (tag, items) in enumerate(data.items()):
        lines.append(f"{json.dumps(tag, ensure_ascii=False)}: [")
        lines.extend(
            "    "
            + json.dumps(item, ensure_ascii=False)
            + ("," if i < len(items) - 1 else "")
            for i, item in enumerate(items)
        )
        lines.append("]," if gi < len(data) - 1 else "]")
    lines.append("}")
    return lines


@l4_export_group.handle()
async def _(args: Message = CommandArg()) -> None:
    tag = args.extract_plain_text().strip()
    if not tag:
        await UniMessage.text("用法：l4exportgroup <组名>").finish()
    items = await groups_store.get_group(tag)
    if not items:
        await UniMessage.text("未找到该组。").finish()
    for chunk in split_message(_export_lines({tag: items})):
        await UniMessage.text(chunk).send()


@l4_export_groups.handle()
async def _() -> None:
    data = await groups_store.export_all()
    if not data:
        await UniMessage.text("暂无服务器组。").finish()
    for chunk in split_message(_export_lines(data)):
        await UniMessage.text(chunk).send()

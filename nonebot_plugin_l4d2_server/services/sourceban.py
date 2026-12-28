"""Validate, compare and persist server groups and their sources."""

from __future__ import annotations

import asyncio
from typing import List

from nonebot.log import logger

from ..api import L4API, SourceBansInfo
from ..config import config
from ..registry import _normalize_server_entry, registry
from ..store import groups as groups_store
from ..store import pages as pages_store
from ..store import transaction
from . import blocklist
from .errors import L4NotFoundError


async def refresh_group_from_url(
    tag: str,
    url: str,
    *,
    reload: bool = True,
    bind: bool = False,
    tracked: bool = False,
) -> List[SourceBansInfo]:
    """Scrape a SourceBans URL and persist as ``tag``'s server list.

    抓到 0 台时报错且不写盘：SourceBans 挂了 / 返回错误页时解析结果是空列表，
    照写会把整组清空。``reload=False`` 给批量刷新用，由调用方最后统一重载。
    """
    root = config.data_dir
    path = transaction.group_file(root, tag)
    previous = pages_store.read_pages().get(tag)
    before = path.read_bytes() if path.is_file() else None
    servers = await L4API.get_sourceban(tag, url)
    if not servers:
        raise L4NotFoundError(f"没从 {url} 解析到服务器，已保留原有列表")
    pages = pages_store.read_pages()
    if (path.read_bytes() if path.is_file() else None) != before:
        raise ValueError("抓取期间本地组已修改，本次刷新取消")
    if pages.get(tag) != previous or (tracked and pages.get(tag) != url):
        raise ValueError("来源已变更，本次刷新取消")
    if bind and previous is None and (path.exists() or registry.get(tag) is not None):
        raise ValueError("已有同名手写组，请使用其他组名")
    if bind:
        group = await groups_store.prepare_group(tag, servers)
        pages[tag] = url
        transaction.commit(root, tag, group, pages)
    else:
        await groups_store.set_group(tag, servers)
    logger.success(f"已更新 {path.name}（共 {len(servers)} 台）")
    if reload:
        await reload_registry()
    return servers


def delete_group(tag: str) -> tuple[bool, bool]:
    root = config.data_dir
    path = transaction.group_file(root, tag)
    pages = pages_store.read_pages()
    existed = path.is_file()
    tracked = pages.pop(tag, None) is not None
    if existed or tracked:
        transaction.commit(root, tag, None, pages)
    return existed, tracked


async def refresh_all_pages() -> tuple[int, list[str]]:
    """并发刷新 ``sb_pages.json`` 里所有 URL。

    并发上限复用 ``config.l4_a2s_concurrency``（语义一致：都是对外部 HTTP 抓取
    限流）。单个组失败不阻塞其他组，失败信息汇总到返回列表。全部写盘后只
    重载一次内存。
    """
    pages = await pages_store.load_pages()
    if not pages:
        return 0, []

    sem = asyncio.Semaphore(max(1, int(config.l4_a2s_concurrency)))

    async def _one(tag: str, url: str) -> tuple[str, str | None]:
        async with sem:
            try:
                await refresh_group_from_url(tag, url, reload=False, tracked=True)
            except Exception as exc:
                logger.warning(f"SourceBans 刷新失败 [{tag}]: {exc}")
                return tag, f"{tag}: {exc}"
            else:
                return tag, None

    results = await asyncio.gather(*[_one(t, u) for t, u in pages.items()])
    await reload_registry()
    failures = [m for _, m in results if m is not None]
    ok = sum(1 for _, m in results if m is None)
    return ok, failures


async def reload_registry() -> None:
    """Re-scan server JSON files into the in-memory registry.

    顺带清空 A2S 结果缓存、重新读取屏蔽词表，刷新后的第一次查询直接拿最新状态。
    """
    await registry.load_all()
    from .server_query import clear_snapshots

    L4API.clear_cache()
    clear_snapshots()
    blocklist.reload_words()


def register_anne_alias() -> None:
    """Always-available ``anne`` command alias."""
    registry.add_command("anne")


async def preview_source(
    tag: str,
    url: str | None = None,
    *,
    bind: bool = False,
) -> str:
    """Compare by server ID. A binding changes only the source map."""
    path = transaction.group_file(config.data_dir, tag)
    if not path.is_file():
        raise ValueError("本地没有该组文件，请先用 l4添加组 导入")
    before = path.read_bytes()
    previous = pages_store.read_pages().get(tag)
    if bind and not url:
        raise ValueError("请提供来源网址")
    url = url or previous
    if not url:
        raise ValueError("该组还没有绑定来源")
    entries = await L4API.get_sourceban(tag, url)
    if not entries:
        raise ValueError("来源没有有效服务器，未修改数据")
    current = await groups_store.get_group(tag)
    proposed = (await groups_store.prepare_group(tag, entries))[tag]
    old = {}
    for idx, item in enumerate(current, 1):
        row = _normalize_server_entry(item, idx)
        if row is None or row["id"] in old:
            raise ValueError("本地列表有无效地址或重复编号，无法比较")
        old[row["id"]] = row["ip"]
    new = {str(row["id"]): row["ip"] for row in proposed}
    changed = sum(old[k] != new[k] for k in old.keys() & new.keys())
    pages = pages_store.read_pages()
    if pages.get(tag) != previous or path.read_bytes() != before:
        raise ValueError("抓取期间来源或服组发生变化，请重试")
    if bind:
        pages[tag] = url
        await pages_store.save_pages(pages)
    title = "已绑定来源，列表未改动" if bind else "更新预览，未写入"
    return (
        f"{tag} · {title}\n{len(old)} → {len(new)} 台（按编号比较）\n"
        f"新增 {len(new.keys() - old.keys())}，移除 {len(old.keys() - new.keys())}，地址变更 {changed}\n"
        f"发送 l4更新组 {tag} 将重新抓取并替换列表"
    )

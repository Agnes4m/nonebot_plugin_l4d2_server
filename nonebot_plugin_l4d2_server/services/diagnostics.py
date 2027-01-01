"""Read-only diagnostics. Never expose URL credentials or query strings."""

from __future__ import annotations

import platform
from importlib.metadata import PackageNotFoundError, version
from urllib.parse import urlsplit

from ..api import L4API
from ..config import config
from ..jobs import JOBS
from ..registry import registry
from ..render.engine import resolve_engine
from ..store.pages import read_pages
from ..version import __version__


def source_lines(tag: str = "") -> list[str]:
    pages = read_pages()
    names = set(registry.group_names) | pages.keys()
    if tag and tag not in names:
        return [f"未找到组「{tag}」，请检查组名或发送 l4列组"]
    lines = []
    for name in [tag] if tag else sorted(names):
        entries = registry.get(name)
        size = "未加载" if entries is None else f"{len(entries)} 台"
        host = "手写组，未绑定"
        if name in pages:
            try:
                host = urlsplit(pages[name]).hostname or "来源格式异常"
            except ValueError:
                host = "来源格式异常"
        lines.append(f"{name} · {size} · {host}")
    return lines or ["暂无服务器组"]


def status_lines(tag: str = "") -> list[str]:
    from nonebot_plugin_apscheduler import scheduler

    try:
        a2s_version = version("python-a2s")
    except PackageNotFoundError:
        a2s_version = "缺少版本信息"
    active = [label for key, label in JOBS.items() if scheduler.get_job(key)]
    stats = " / ".join(f"{key} {value}" for key, value in L4API.cache_stats().items())
    lines = [
        f"L4D2 {__version__} · Python {platform.python_version()} · python-a2s {a2s_version}",
        f"出图 {resolve_engine() if config.l4_image else '已关闭'} · 组超时 {config.l4_group_timeout:g}s",
        f"已加载 {len(registry.group_names)} 组",
        f"缓存 · {stats}",
        f"快扫并发 {L4API.health.limit}/{L4API.health.ceiling}",
        f"最近整组 · {L4API.last_batch}",
        f"最近单服错误 · {L4API.last_error}",
        "已注册任务 · " + ("、".join(active) or "无"),
    ]
    if tag:
        lines.extend(source_lines(tag))
        for row in registry.get(tag) or []:
            key = (row["host"], int(row["port"]))
            lines.append(f"{tag}{row['id']} · {L4API.health.summary(key)}")
    return lines

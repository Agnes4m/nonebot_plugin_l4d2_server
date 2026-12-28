"""SourceBans URL map 持久化（``sb_pages.json``）。

``config.data_dir / sb_pages.json``，内容 ``{"组名": "https://sb.example.com/"}``。
"""

from __future__ import annotations

import json
from pathlib import Path

from ..config import config
from ..consts import SB_PAGES_FILENAME
from .transaction import atomic, encode


def pages_file() -> Path:
    """sb_pages.json 路径：``config.data_dir / SB_PAGES_FILENAME``。"""
    return config.data_dir / SB_PAGES_FILENAME


def read_pages() -> dict[str, str]:
    target = pages_file()
    if not target.exists():
        return {}
    try:
        data = json.loads(target.read_bytes())
    except ValueError as exc:
        raise ValueError("sb_pages.json 无法解析，请检查配置") from exc
    if not isinstance(data, dict) or not all(isinstance(v, str) for v in data.values()):
        raise ValueError("sb_pages.json 格式错误，已停止写入")
    return data


async def load_pages() -> dict[str, str]:
    return read_pages()


async def save_pages(pages: dict[str, str]) -> None:
    atomic(pages_file(), encode(pages))


async def get_page(tag: str) -> str | None:
    return (await load_pages()).get(str(tag))


async def set_page(tag: str, url: str) -> None:
    """Add or replace ``tag``'s URL."""
    tag = str(tag).strip()
    pages = await load_pages()
    pages[tag] = url.strip()
    await save_pages(pages)


async def del_page(tag: str) -> bool:
    """Remove ``tag``. Returns True if it was present."""
    pages = await load_pages()
    if tag in pages:
        del pages[tag]
        await save_pages(pages)
        return True
    return False

"""Favorite subscriptions and notification snapshots."""

from __future__ import annotations

import asyncio
from pathlib import Path

import aiofiles
import ujson as json
from nonebot.log import logger

from ..config import config
from ..consts import FAVORITES_FILENAME, NOTIFY_STATE_FILENAME
from .transaction import atomic, encode

# ---------------- 存储路径 ----------------


def _favorites_path() -> Path:
    return config.data_dir / FAVORITES_FILENAME


def _state_path() -> Path:
    return config.data_dir / NOTIFY_STATE_FILENAME


async def _ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


# ---------------- favorites.json ----------------


async def load_favorites() -> list[dict]:
    await _ensure_parent(_favorites_path())
    p = _favorites_path()
    if not p.is_file():
        return []
    async with aiofiles.open(p, "r", encoding="utf-8") as f:
        text = await f.read()
    try:
        data = json.loads(text or "[]")
        return data if isinstance(data, list) else []
    except Exception as exc:
        logger.warning(f"[l4] 解析 favorites.json 失败: {exc}")
        return []


async def save_favorites(items: list[dict]) -> None:
    await _ensure_parent(_favorites_path())
    await asyncio.to_thread(atomic, _favorites_path(), encode(items))


# ---------------- notify_state.json ----------------


async def load_state() -> dict[str, dict]:
    await _ensure_parent(_state_path())
    p = _state_path()
    if not p.is_file():
        return {}
    async with aiofiles.open(p, "r", encoding="utf-8") as f:
        text = await f.read()
    try:
        data = json.loads(text or "{}")
        return data if isinstance(data, dict) else {}
    except Exception as exc:
        logger.warning(f"[l4] 解析 notify_state.json 失败: {exc}")
        return {}


async def save_state(state: dict[str, dict]) -> None:
    await _ensure_parent(_state_path())
    await asyncio.to_thread(atomic, _state_path(), encode(state))

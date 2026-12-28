"""Legacy layout migration (runs once at startup).

Handles three old shapes under ``config.data_dir``:
1. ``<data>/l4d2/<tag>.json`` → moved up to ``<data>/<tag>.json``
2. ``<data>/l4d2.json`` with server data (list values) → split into per-tag files
3. ``<data>/l4d2.json`` with URL map (string values) → merged into ``sb_pages.json``

URL maps and server data are distinguished by inspecting the value types.
"""

from __future__ import annotations

import json
from pathlib import Path

from nonebot.log import logger

from ..consts import LEGACY_GROUP_SUBDIR, LEGACY_URL_FILENAME
from ..registry import _normalize_server_entry
from ..store import pages, transaction


def _looks_like_url_map(payload: object) -> bool:
    """True when every value is a non-empty string (a URL)."""
    if not isinstance(payload, dict) or not payload:
        return False
    return all(isinstance(v, str) and v.strip() for v in payload.values())


def _looks_like_servers(payload: object) -> bool:
    """True when any value is a list or dict (server data)."""
    if not isinstance(payload, dict) or not payload:
        return False
    return any(isinstance(v, (list, dict)) for v in payload.values())


def _primary_dir() -> Path:
    from ..config import config

    return config.data_dir


def _legacy_url_file() -> Path:
    return _primary_dir() / LEGACY_URL_FILENAME


def _legacy_group_dir() -> Path:
    return _primary_dir() / LEGACY_GROUP_SUBDIR


def migrate_legacy_layout() -> None:
    """Idempotently migrate legacy storage layouts. Safe to call repeatedly."""
    transaction.recover(_primary_dir())
    _migrate_legacy_group_dir()
    _migrate_cached_sources()
    _migrate_legacy_url_file()


def _migrate_cached_sources() -> None:
    """Import 1.1.x source/cache pairs without adopting manual groups."""
    root = _primary_dir()
    cfg = root / "config.json"
    cache = root / "sourceban-cache.json"
    if not cfg.is_file() and not cache.is_file():
        return
    source = cfg if cfg.is_file() else _legacy_url_file()
    try:
        urls = json.loads(source.read_bytes()) if source.is_file() else {}
        if urls and not _looks_like_url_map(urls):
            return
        rows = json.loads(cache.read_bytes()) if cache.is_file() else {}
        if not isinstance(rows, dict) or not isinstance(urls, dict):
            return
        current = pages.read_pages()
        for tag, url in urls.items():
            if tag in current or transaction.group_file(root, tag).exists():
                continue
            records = rows.get(tag, [])
            if isinstance(records, list) and records:
                items = _legacy_items(records)
                if items:
                    current[tag] = url
                    transaction.commit(root, tag, {tag: items}, current)
                    continue
            current[tag] = url
        transaction.atomic(pages.pages_file(), transaction.encode(current))
        if source.is_file():
            _rename_to_backup(source)
        if cache.is_file():
            _rename_to_backup(cache)
    except (OSError, ValueError) as exc:
        logger.warning(f"旧服组缓存迁移失败，已保留原文件: {exc}")


def _migrate_legacy_url_file() -> None:
    legacy_url = _legacy_url_file()
    if not legacy_url.is_file():
        return

    try:
        payload = json.loads(legacy_url.read_text("utf-8") or "{}")
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning(f"旧版 {legacy_url.name} 解析失败: {exc}")
        return

    if _looks_like_url_map(payload):
        try:
            _merge_url_map_into_pages(payload)
        except (ValueError, OSError) as exc:
            logger.warning(f"保留旧配置，合并失败: {exc}")
            return
        _rename_to_backup(legacy_url)
        return

    if _looks_like_servers(payload):
        assert isinstance(payload, dict)
        try:
            _split_servers_into_per_tag_files(payload)
        except (ValueError, OSError) as exc:
            logger.warning(f"保留旧配置，迁移失败: {exc}")
            return
        _rename_to_backup(legacy_url)


def _merge_url_map_into_pages(entries: dict) -> None:
    """Merge ``{tag: url}`` entries into ``sb_pages.json``."""
    current = pages.read_pages()
    for tag, url in entries.items():
        if (
            tag.strip()
            and url.strip()
            and not transaction.group_file(_primary_dir(), tag).exists()
        ):
            current.setdefault(tag.strip(), url.strip())
    transaction.atomic(pages.pages_file(), transaction.encode(current))
    logger.success(f"已将 {len(entries)} 个 URL 映射合并到 sb_pages.json")


def _legacy_items(servers: list) -> list[dict]:
    items = []
    highest = 0
    for idx, raw in enumerate(servers, 1):
        entry = _normalize_server_entry(raw, idx, max_existing_id=highest)
        if entry:
            highest = max(highest, int(entry["id"]))
            items.append(entry)
    return items


def _split_servers_into_per_tag_files(entries: dict) -> None:
    """Split ``{tag: [servers]}`` into one file per tag."""
    primary = _primary_dir()
    migrated = 0
    for tag, servers in entries.items():
        if not isinstance(tag, str) or not isinstance(servers, list):
            continue
        target = transaction.group_file(primary, tag)
        if target.exists():
            continue
        items = _legacy_items(servers)
        if not items:
            continue
        transaction.atomic(target, transaction.encode({tag: items}))
        migrated += 1
    if migrated:
        logger.success(f"已从旧版 l4d2.json 迁移 {migrated} 个服务器组")


def _migrate_legacy_group_dir() -> None:
    legacy_group = _legacy_group_dir()
    if not legacy_group.is_dir():
        return
    primary = _primary_dir()
    moved = 0
    for old_file in legacy_group.glob("*.json"):
        if old_file.name == "l4d2.json":
            try:
                payload = json.loads(old_file.read_bytes())
                if _looks_like_servers(payload):
                    _split_servers_into_per_tag_files(payload)
                    _rename_to_backup(old_file)
            except (ValueError, OSError) as exc:
                logger.warning(f"旧手写组保留在原处: {exc}")
            continue
        target = primary / old_file.name
        if target.exists():
            continue
        try:
            old_file.rename(target)
            moved += 1
        except OSError as exc:
            logger.warning(f"迁移 {old_file} 到 {target} 失败: {exc}")
    if moved:
        logger.success(f"已从旧版 l4d2/ 目录迁移 {moved} 个文件")
    try:
        if not any(legacy_group.iterdir()):
            legacy_group.rmdir()
    except OSError:
        pass


def _rename_to_backup(path: Path) -> None:
    backup = path.with_suffix(path.suffix + ".bak")
    index = 1
    while backup.exists():
        backup = path.with_suffix(f"{path.suffix}.bak.{index}")
        index += 1
    try:
        path.rename(backup)
    except OSError as exc:
        logger.warning(f"无法将 {path.name} 重命名为备份: {exc}")

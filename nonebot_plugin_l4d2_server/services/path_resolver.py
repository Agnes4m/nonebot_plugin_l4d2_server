"""插件数据目录：唯一规定路径是 ``<cwd>/data/nonebot_plugin_l4d2_server/``。

不管 ``localstore_use_cwd`` 设的是什么（True/False），都走 cwd-based 路径。
``get_plugin_data_dir()`` 用调用栈反推 ``plugin.id_``，本插件作为
``from . import services`` 子插件加载时，它会把数据写到
``<base>/<plugin>/services/``，并且 ``BASE_DATA_DIR`` 在
``localstore_use_cwd=False`` 时退回到 ``user_data_dir("nonebot2")``
= ``~/.local/share/nonebot2/``，跟用户预期的 cwd-relative 路径不一致。

所以本插件**直接拼 ``Path.cwd() / "data"``**，不依赖 localstore 的解析逻辑。

首次启动优先迁移工作目录 data/L4D2，再检查 services 和插件自带数据。
"""

from __future__ import annotations

import shutil
from pathlib import Path

from nonebot.log import logger

# 插件根（带 ``pyproject.toml`` 的目录），用于定位待迁移的旧数据。
_PLUGIN_ROOT = Path(__file__).parent.parent.parent

_data_dir: Path | None = None


def data_dir() -> Path:
    """唯一规定路径：``<cwd>/data/nonebot_plugin_l4d2_server/``。

    不用 ``nonebot_plugin_localstore.BASE_DATA_DIR`` / ``get_plugin_data_dir()``：
    那个会被 ``localstore_use_cwd`` 切到 ``~/.local/share/nonebot2/``，
    也会被 caller-plugin 解析污染到 ``services/`` 子目录。
    """
    global _data_dir
    if _data_dir is None:
        _data_dir = Path.cwd() / "data" / "nonebot_plugin_l4d2_server"
        _data_dir.mkdir(parents=True, exist_ok=True)
    return _data_dir


def migrate_legacy() -> bool:
    """Copy legacy data once. Generated help assets do not count as groups."""
    target = data_dir()
    marker = target / ".legacy-imported"
    if marker.exists() or any(target.glob("*.json")) or (target / "l4d2").exists():
        return False
    candidates = [
        target.parent / "L4D2",
        target / "services",
        _PLUGIN_ROOT / "data" / "L4D2",
    ]
    if target.parent != Path.cwd() / "data":
        candidates = candidates[:2]
    for legacy in candidates:
        if not legacy.is_dir() or not any(legacy.iterdir()):
            continue
        moved = 0
        for item in legacy.iterdir():
            dest = target / item.name
            if dest.exists() or item.is_symlink():
                continue
            try:
                if item.is_dir():
                    shutil.copytree(item, dest)
                else:
                    shutil.copy2(item, dest)
                moved += 1
            except OSError as exc:
                logger.warning(f"[l4] 迁移 {item} 失败: {exc}")
        logger.success(f"[l4] 迁移 {moved} 项：{legacy} → {target}")
        if moved:
            marker.touch()
            return True
    return False

"""Local L4D2 server: map listing / archive extraction / rename / delete. + ``server/local/utils.py`` (excluding
workshop download, which lives in ``services/workshop.py``).
"""

from __future__ import annotations

import asyncio
import contextlib
import shutil
import subprocess
import zipfile
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from aiohttp import ClientError
from nonebot.log import logger

from ..config import config
from ..http_helpers import stream_download
from .errors import L4InvalidInputError

SUPPORTED_EXTENSIONS = (".zip", ".7z", ".rar")

_local_path_cache: list[Path] | None = None


def _get_local_paths() -> list[Path]:
    """Resolve ``config.l4_local`` entries to their ``left4dead2`` subdirs."""
    global _local_path_cache
    if _local_path_cache is not None:
        return _local_path_cache

    paths: list[Path] = []
    for entry in config.l4_local:
        path = Path(entry)
        if path.is_dir():
            for sub in path.iterdir():
                if sub.name == "left4dead2" and sub.is_dir():
                    paths.append(sub)
    _local_path_cache = paths
    logger.debug(f"本地服务器路径列表: {_local_path_cache}")
    return _local_path_cache


def _sort_key(name: str) -> tuple[int | float, str]:
    """Numeric prefix sort: '1foo.vpk' before '10foo.vpk'."""
    num = ""
    for char in name:
        if char.isdigit():
            num += char
        elif num:
            break
    return (int(num) if num else float("inf"), name)


def list_vpks(server_index: int) -> list[str]:
    """VPK files under the given server index's ``addons`` dir."""
    local_paths = _get_local_paths()
    try:
        addons = local_paths[server_index] / "addons"
    except IndexError:
        logger.warning("本地服务器路径无效")
        return []

    if not addons.is_dir():
        return []
    return list_vpk_files(addons)


def has_local_paths() -> bool:
    return bool(_get_local_paths())


def addons_dir(server_index: int) -> Path | None:
    local_paths = _get_local_paths()
    try:
        addons = local_paths[server_index] / "addons"
    except IndexError:
        return None
    return addons if addons.is_dir() else None


# ---------- archive extraction ----------


def check_name(name: str) -> None:
    if not name or name in {".", ".."} or any(c in name for c in "/\\:\0"):
        raise L4InvalidInputError("请输入有效的文件名")


def _unpack(download: Path, stage: Path) -> None:
    ext = download.suffix.lower()
    if ext == ".zip":
        with zipfile.ZipFile(download) as zf:
            for member in zf.infolist():
                if member.is_dir() or not member.filename.lower().endswith(".vpk"):
                    continue
                name = member.filename.replace("\\", "/").split("/")[-1]
                if not member.flag_bits & 0x800:
                    with contextlib.suppress(UnicodeError):
                        name = name.encode("cp437").decode("gbk")
                check_name(name)
                target = stage / name
                if not target.exists():
                    with zf.open(member) as src, target.open("xb") as dst:
                        shutil.copyfileobj(src, dst)
    else:
        tool = shutil.which("7zz") or shutil.which("7z") or shutil.which("7za")
        if not tool:
            raise L4InvalidInputError(
                "缺少 7-Zip，请将 7z 或 7zz 加入 PATH，或改用 ZIP/VPK",
            )
        subprocess.run(
            [tool, "e", "-aos", "-y", "-r", "-i!*.vpk", str(download.resolve())],
            cwd=stage,
            check=True,
            timeout=120,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
        )


def _install(download: Path, addons: Path) -> list[str]:
    stage = download.parent / "maps"
    stage.mkdir()
    if download.suffix.lower() == ".vpk":
        download.rename(stage / download.name)
    else:
        _unpack(download, stage)
    added = []
    for item in sorted(stage.iterdir()):
        if (
            item.is_symlink()
            or not item.is_file()
            or item.suffix.lower() != ".vpk"
            or not item.stat().st_size
        ):
            continue
        check_name(item.name)
        target = addons / item.name
        try:
            target.hardlink_to(item)
        except FileExistsError:
            continue
        except OSError:
            # Filesystems without hard links still get exclusive creation.
            try:
                with item.open("rb") as src, target.open("xb") as dst:
                    try:
                        shutil.copyfileobj(src, dst)
                        dst.flush()
                    except OSError:
                        dst.close()
                        target.unlink(missing_ok=True)
                        raise
            except FileExistsError:
                continue
        added.append(item.name)
    return added


async def download_and_extract(addons: Path, name: str, url: str) -> list[str]:
    check_name(name)
    if Path(name).suffix.lower() not in (*SUPPORTED_EXTENSIONS, ".vpk"):
        raise L4InvalidInputError("仅支持 VPK、ZIP、7z 和 RAR 文件")
    try:
        with TemporaryDirectory(dir=addons) as tmp:
            download = Path(tmp) / name
            await asyncio.wait_for(stream_download(url, download), timeout=120)
            task = asyncio.create_task(asyncio.to_thread(_install, download, addons))
            try:
                return await asyncio.shield(task)
            except asyncio.CancelledError:
                await task
                raise
    except (asyncio.TimeoutError, subprocess.TimeoutExpired) as exc:
        raise L4InvalidInputError("下载或解包超时") from exc
    except (
        OSError,
        ClientError,
        subprocess.CalledProcessError,
        zipfile.BadZipFile,
        RuntimeError,
    ) as exc:
        raise L4InvalidInputError(f"地图安装失败：{exc}") from exc


@dataclass(frozen=True)
class MapSnapshot:
    name: str
    size: int
    modified: int
    inode: int


def snapshot(addons: Path, index: int) -> MapSnapshot:
    names = list_vpk_files(addons)
    if not 1 <= index <= len(names):
        raise L4InvalidInputError("地图序号无效，请重新查询")
    name = names[index - 1]
    try:
        stat = (addons / name).stat()
    except OSError as exc:
        raise L4InvalidInputError("文件已变化，请重新查询") from exc
    return MapSnapshot(name, stat.st_size, stat.st_mtime_ns, stat.st_ino)


async def confirm_delete(
    addons: Path,
    index: int,
    expected: MapSnapshot,
    answer: str,
) -> bool:
    if answer.strip() != "确认删除":
        return False
    if snapshot(addons, index) != expected:
        raise L4InvalidInputError("地图文件或序号已变化，已取消删除")
    return await delete_vpk(addons, expected.name)


def list_vpk_files(addons: Path) -> list[str]:
    return sorted(
        (
            p.name
            for p in addons.iterdir()
            if p.is_file() and not p.is_symlink() and p.suffix.lower() == ".vpk"
        ),
        key=_sort_key,
    )


# ---------- rename / delete ----------


async def rename_vpk(addons: Path, old: str, new: str) -> bool:
    check_name(new)
    if not new.lower().endswith(".vpk"):
        new += ".vpk"
    check_name(old)
    src = addons / old
    dst = addons / new
    try:
        if not src.exists():
            logger.error(f"文件 {old} 不存在")
            return False
        dst.hardlink_to(src)
        src.unlink()
        logger.info(f"文件 {old} 已重命名为 {new}")
    except FileExistsError as exc:
        raise L4InvalidInputError("同名地图已存在，取消重命名") from exc
    except PermissionError:
        logger.error(f"没有权限重命名 {old}")
        return False
    except Exception as exc:
        logger.error(f"重命名 {old} 失败: {exc}")
        return False
    else:
        return True


async def delete_vpk(addons: Path, name: str) -> bool:
    check_name(name)
    target = addons / name
    try:
        if not target.exists():
            logger.error(f"文件 {name} 不存在")
            return False
        target.unlink()
        logger.info(f"文件 {name} 已删除")
    except PermissionError:
        logger.error(f"没有权限删除 {name}")
        return False
    except Exception as exc:
        logger.error(f"删除 {name} 失败: {exc}")
        return False
    else:
        return True

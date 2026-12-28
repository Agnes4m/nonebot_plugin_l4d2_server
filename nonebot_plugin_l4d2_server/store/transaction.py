"""Small JSON files. One bot process owns a data directory.

Commit without yielding between replacements. A pending journal means that
the previous process stopped before commit and startup must restore both files.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from ..consts import NON_GROUP_FILENAMES, SB_PAGES_FILENAME

JOURNAL = ".sourceban.pending"


def group_file(root: Path, tag: str) -> Path:
    name = f"{tag.strip()}.json"
    if (
        not tag.strip()
        or any(c in tag for c in "/\\:\0")
        or name.casefold() in NON_GROUP_FILENAMES
    ):
        raise ValueError("组名为空、包含路径或与系统配置重名")
    return root / name


def atomic(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        except OSError:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def encode(data: dict | list) -> bytes:
    return (json.dumps(data, ensure_ascii=False, indent=4) + "\n").encode()


def recover(root: Path) -> None:
    journal = root / JOURNAL
    if not journal.exists():
        return
    state = json.loads(journal.read_bytes())
    for path, key in [
        (group_file(root, state["tag"]), "group"),
        (root / SB_PAGES_FILENAME, "pages"),
    ]:
        old = state[key]
        if old is None:
            path.unlink(missing_ok=True)
        elif not path.exists() or path.read_bytes() != old.encode():
            atomic(path, old.encode())
    journal.unlink()


def commit(root: Path, tag: str, group: dict | None, pages: dict) -> None:
    recover(root)
    path = group_file(root, tag)
    sources = root / SB_PAGES_FILENAME
    journal = root / JOURNAL

    def snapshot(p: Path) -> str | None:
        return p.read_bytes().decode() if p.exists() else None

    atomic(
        journal,
        encode({"tag": tag, "group": snapshot(path), "pages": snapshot(sources)}),
    )
    try:
        if group is None:
            path.unlink(missing_ok=True)
        else:
            atomic(path, encode(group))
        atomic(sources, encode(pages))
        journal.unlink()
    except OSError:
        recover(root)
        raise

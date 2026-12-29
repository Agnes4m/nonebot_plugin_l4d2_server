"""Stable entry point for game queries and web sources."""

from hashlib import sha256
from pathlib import Path

import a2s as a2s
from nonebot.log import logger

from . import query
from .sourceban import SourceClient
from .workshop import WorkshopClient


def _query_diagnostics() -> str:
    path = query.__file__
    try:
        data = Path(path).read_bytes()
        source = f"bytes={len(data)} sha256={sha256(data).hexdigest()}"
    except (OSError, TypeError) as exc:
        source = f"read_error={exc!r}"
    return (
        f"[l4] {query.__name__} file={path} {source} "
        f"QueryClient={hasattr(query, 'QueryClient')}"
    )


try:
    from .query import QueryClient
    from .query import _empty_source_info as _empty_source_info
    from .query import _offline_result as _offline_result
except ImportError as exc:
    raise ImportError(_query_diagnostics()) from exc

logger.opt(lazy=True).debug("{}", _query_diagnostics)


class L4D2Api(QueryClient, SourceClient, WorkshopClient):
    """Keep the original public query interface."""


L4API = L4D2Api()

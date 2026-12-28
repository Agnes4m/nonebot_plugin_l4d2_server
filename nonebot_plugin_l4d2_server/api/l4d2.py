"""Stable entry point for game queries and web sources."""

import a2s as a2s

from .query import QueryClient
from .query import _empty_source_info as _empty_source_info
from .query import _offline_result as _offline_result
from .sourceban import SourceClient
from .workshop import WorkshopClient


class L4D2Api(QueryClient, SourceClient, WorkshopClient):
    """Keep the original public query interface."""


L4API = L4D2Api()

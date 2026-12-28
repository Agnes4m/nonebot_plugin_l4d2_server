"""Parse Anne, SourceBans and JSON server lists."""

from __future__ import annotations

import json
import re
from typing import List
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from ..http_helpers import split_maohao
from .http import WebClient
from .models import SourceBansInfo
from .sources import ANNE_IP


def _anne_servers(page: BeautifulSoup) -> list[SourceBansInfo]:
    """One primary address per cloud ID, independent of occupancy and relay links."""
    cards = page.select("[data-ip-card]")
    summary = page.select_one("#ipFilterSummary")
    if summary:
        total = re.search(r"/\s*(\d+)", summary.get_text(strip=True))
        if total and int(total[1]) != len(cards):
            raise ValueError("Anne 页面未完整加载，保留原有列表")
    entries = {}
    addresses = set()
    for card in cards:
        number = str(card.get("data-num", "")).strip()
        addr = str(card.get("data-addr", "")).strip()
        host, port = split_maohao(addr)
        if (
            not number.isdecimal()
            or int(number) < 1
            or ":" not in addr
            or not host
            or not 0 < port <= 65535
        ):
            raise ValueError("Anne 服务器卡片缺少有效编号或主入口")
        key = int(number)
        if key in entries or (host, port) in addresses:
            raise ValueError("Anne 页面存在重复编号或主入口")
        entries[key] = (host, port)
        addresses.add((host, port))
    return [
        SourceBansInfo(index=i, id=str(key), host=host, port=port)
        for i, (key, (host, port)) in enumerate(sorted(entries.items()))
    ]


class SourceClient(WebClient):
    async def get_sourceban(
        self,
        _tag: str = "云",
        url: str = ANNE_IP,
    ) -> List[SourceBansInfo]:
        """Read a SourceBans++ HTML page or grouped JSON server list."""
        if not url.startswith(("http://", "https://")):
            url = "http://" + url
        parsed = urlsplit(url)
        anne = parsed.hostname == "anne.trygek.com" and parsed.path in (
            "",
            "/",
            "/index.php",
            "/ip.php",
        )
        resp = await self._request(url=ANNE_IP if anne else url, expect_json=False)
        if not isinstance(resp, BeautifulSoup):
            return []
        if anne:
            return _anne_servers(resp)

        servers: List[SourceBansInfo] = []
        text = resp.get_text().strip()
        if text.startswith(("{", "[")):
            payload = json.loads(text)
            if isinstance(payload, dict):
                if _tag in payload:
                    payload = payload[_tag]
                elif len(payload) == 1:
                    # The remote group may be named Anne while the local tag is 云.
                    payload = next(iter(payload.values()))
            if not isinstance(payload, list):
                return []
            seen_ips: set[str] = set()
            seen_ids: set[int] = set()
            for entry in payload:
                server_id = int(entry["id"])
                ip = entry["ip"].strip()
                host, port = split_maohao(ip)
                if server_id <= 0 or not host or not 0 < port <= 65535:
                    raise ValueError("SourceBans JSON 包含无效的服务器编号或地址")
                if ip in seen_ips:
                    continue
                if server_id in seen_ids:
                    raise ValueError("SourceBans JSON 包含重复的服务器编号")
                seen_ips.add(ip)
                seen_ids.add(server_id)
                servers.append(
                    SourceBansInfo(
                        index=len(servers),
                        host=host,
                        port=port,
                        id=str(server_id),
                    ),
                )
            return servers

        tbody = resp.select_one("tbody")
        if tbody is None:
            return []

        seen_ips = set()
        for tr in tbody.select("tr"):
            td_tags = tr.find_all("td")
            if len(td_tags) < 5:
                continue
            host, port = split_maohao(td_tags[4].text.strip())
            ip = f"{host}:{port}"
            if not host or not 0 < port <= 65535 or ip in seen_ips:
                continue
            seen_ips.add(ip)
            # HTML has no explicit display ID: number the current unique rows.
            index = len(servers)
            servers.append(
                SourceBansInfo(index=index, host=host, port=port, id=str(index + 1)),
            )
        return servers

"""Offline list benchmark. Run with the bot's Python and installed plugin."""

from __future__ import annotations

import argparse
import asyncio
import os
import socket
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import nonebot
from nonebot.adapters.onebot.v11 import Adapter


async def benchmark(mode: str):
    from nonebot_plugin_l4d2_server.api import l4d2
    from nonebot_plugin_l4d2_server.config import config
    from nonebot_plugin_l4d2_server.services import server_query as query

    config.l4_simple_list = mode == "pil"
    config.l4_render_engine = "litehtml"
    hosts = ["a.test"] * 44 + ["b.test"] * 20 + ["c.test"] * 8 + ["192.0.2.10"] * 56
    query.registry.set_group(
        "演示",
        [{"id": str(i + 1), "ip": f"{h}:{27000 + i}"} for i, h in enumerate(hosts)],
    )
    calls = {"dns": 0, "info": 0, "players": 0}

    async def dns(_host, _port, **_kw):
        calls["dns"] += 1
        await asyncio.sleep(0.05)
        return [(socket.AF_INET, socket.SOCK_DGRAM, 0, "", ("192.0.2.1", 0))]

    async def status(addr, **_kw):
        calls["info"] += 1
        await asyncio.sleep(0.04)
        obj = l4d2._empty_source_info()  # noqa: SLF001 - offline SourceInfo fixture
        obj.server_name = f"测试服 {addr[1] - 26999}"
        obj.map_name = "c1m1_hotel"
        obj.player_count = 4
        obj.max_players = 8
        return obj

    async def players(*_a, **_kw):
        calls["players"] += 1
        return []

    with (
        patch.object(asyncio.get_running_loop(), "getaddrinfo", dns),
        patch.object(l4d2.a2s, "ainfo", status),
        patch.object(l4d2.a2s, "aplayers", players),
    ):
        for label in ("cold", "warm"):
            started = time.perf_counter()
            first = None
            pages = 0
            size = 0
            async for part in query.iter_group_output("演示", is_img=mode != "text"):
                if first is None:
                    first = time.perf_counter() - started
                pages += 1
                size += len(part if isinstance(part, bytes) else part.encode())
            print(
                f"{label} mode={mode} first={first:.3f}s total={time.perf_counter() - started:.3f}s parts={pages} bytes={size} {calls}",
            )
        if calls != {"dns": 3, "info": 128, "players": 0}:
            raise RuntimeError("检查测试环境中的 L4 配置或缓存时效")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("text", "pil", "litehtml"), default="pil")
    args = parser.parse_args()
    cwd = Path.cwd()
    with tempfile.TemporaryDirectory() as tmp:
        os.chdir(tmp)
        try:
            nonebot.init(
                _env_file=None,
                localstore_use_cwd=True,
                l4_a2s_cache_ttl=300,
                l4_dns_ttl=120,
                l4_list_player_limit=50,
                l4_image_page_size=30,
                l4_a2s_probe_concurrency=16,
                l4_image_max_servers=0,
                l4_group_timeout=10,
                l4_a2s_probe_timeout=1,
            )
            nonebot.get_driver().register_adapter(Adapter)
            if not nonebot.load_plugin("nonebot_plugin_l4d2_server"):
                raise RuntimeError("无法加载 L4D2 插件")
            asyncio.run(benchmark(args.mode))
        finally:
            os.chdir(cwd)


if __name__ == "__main__":
    main()

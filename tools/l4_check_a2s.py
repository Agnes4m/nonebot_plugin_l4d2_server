"""Run in the bot's environment. Only uses UDP on localhost."""

import asyncio
import inspect
import struct
import sys
from importlib import metadata
from importlib.util import find_spec


class LocalServer(asyncio.DatagramProtocol):
    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data, peer):
        if data.startswith(b"\xff" * 4 + b"TSource Engine Query\0"):
            self.transport.sendto(
                b"\xff" * 4
                + b"I\x11Local test\0c1m1_hotel\0left4dead2\0Left 4 Dead 2\0"
                + struct.pack("<HBBB", 550, 2, 8, 0)
                + b"dl\x00\x012.2.0.0\0\0",
                peer,
            )


async def check():
    import a2s

    print("a2s:", a2s.__file__, "ainfo:", inspect.signature(a2s.ainfo))
    loop = asyncio.get_running_loop()
    print("loop:", type(loop))
    transport, _ = await loop.create_datagram_endpoint(
        LocalServer,
        local_addr=("127.0.0.1", 0),
    )
    try:
        addr = transport.get_extra_info("sockname")
        info = await asyncio.wait_for(a2s.ainfo(addr, timeout=2.5, encoding="utf8"), 3)
        info.steam_id = 0
        if (info.server_name, info.max_players) != ("Local test", 8):
            raise RuntimeError("Unexpected response", info)
        print("PASS localhost A2S_INFO", info.player_count, "/", info.max_players)
    finally:
        transport.close()


if __name__ == "__main__":
    print(sys.executable, sys.version)
    print("plugin:", find_spec("nonebot_plugin_l4d2_server"))
    for name in ("python-a2s", "a2s", "nonebot-plugin-l4d2-server", "uvloop"):
        try:
            print(name, metadata.version(name))
        except metadata.PackageNotFoundError:
            print(name, "no distribution metadata")
    asyncio.run(check())
    if find_spec("uvloop"):
        import uvloop

        if hasattr(uvloop, "run"):
            uvloop.run(check())
        else:
            uvloop.install()
            asyncio.run(check())

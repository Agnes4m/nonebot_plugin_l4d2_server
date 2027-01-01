"""Offline acceptance tests for persistence, maps and multi-server queries."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zipfile import ZipFile

import pytest

from nonebot_plugin_l4d2_server.api import l4d2
from nonebot_plugin_l4d2_server.registry import ServerRegistry
from nonebot_plugin_l4d2_server.services import local_server as maps
from nonebot_plugin_l4d2_server.services import migrate, sourceban
from nonebot_plugin_l4d2_server.services import server_query as query
from nonebot_plugin_l4d2_server.services.errors import L4InvalidInputError
from nonebot_plugin_l4d2_server.store import pages
from nonebot_plugin_l4d2_server.store import transaction as tx


async def test_source_rollback_and_restart(data_dir, monkeypatch):
    tag = "临时"
    path = data_dir / "临时.json"
    original = b'{"\\u4e34\\u65f6":["10.0.0.1:27015"]}\r\n'
    path.write_bytes(original)
    monkeypatch.setattr(
        sourceban.L4API,
        "get_sourceban",
        AsyncMock(return_value=["10.0.0.2:27015"]),
    )
    with pytest.raises(ValueError, match="手写"):
        await sourceban.refresh_group_from_url(
            tag,
            "https://new.invalid",
            bind=True,
            reload=False,
        )
    assert path.read_bytes() == original
    await pages.set_page(tag, "https://old.invalid")
    real = tx.atomic

    def fail(p, data):
        if p == pages.pages_file():
            raise OSError("disk full")
        real(p, data)

    with monkeypatch.context() as patch:
        patch.setattr(tx, "atomic", fail)
        with pytest.raises(OSError, match="disk full"):
            await sourceban.refresh_group_from_url(
                tag,
                "https://new.invalid",
                bind=True,
                reload=False,
            )
        with pytest.raises(OSError, match="disk full"):
            sourceban.delete_group(tag)
    assert path.read_bytes() == original
    assert await pages.get_page(tag) == "https://old.invalid"
    (data_dir / tx.JOURNAL).write_bytes(
        tx.encode(
            {
                "tag": tag,
                "group": original.decode(),
                "pages": pages.pages_file().read_bytes().decode(),
            },
        ),
    )
    path.write_text("{}", encoding="utf8")
    migrate.migrate_legacy_layout()
    registry = ServerRegistry()
    await registry.load_all()
    assert registry.get(tag)[0]["host"] == "10.0.0.1"
    assert path.read_bytes() == original
    assert sourceban.delete_group(tag) == (True, True)
    assert not path.exists() and not await pages.get_page(tag)


async def test_migrate_in_event_loop(data_dir):
    await pages.set_page("cloud", "new")
    legacy = data_dir / "l4d2.json"
    legacy.write_text('{"cloud":"old","extra":"other"}', encoding="utf8")
    migrate.migrate_legacy_layout()
    assert pages.read_pages() == {"cloud": "new", "extra": "other"}
    assert not legacy.exists()


async def test_delete_snapshot(tmp_path):
    path = tmp_path / "2.vpk"
    path.write_bytes(b"original")
    item = maps.snapshot(tmp_path, 1)
    assert not await maps.confirm_delete(tmp_path, 1, item, "")
    assert not await maps.confirm_delete(tmp_path, 1, item, "取消")
    other = tmp_path / "1.vpk"
    other.write_bytes(b"other")
    with pytest.raises(L4InvalidInputError):
        await maps.confirm_delete(tmp_path, 1, item, "确认删除")
    with pytest.raises(L4InvalidInputError):
        await maps.rename_vpk(tmp_path, "2.vpk", "1")
    assert path.read_bytes() == b"original"
    assert other.read_bytes() == b"other"
    path.write_bytes(b"modified content")
    with pytest.raises(L4InvalidInputError):
        await maps.confirm_delete(tmp_path, 2, item, "确认删除")
    assert await maps.confirm_delete(
        tmp_path,
        2,
        maps.snapshot(tmp_path, 2),
        "确认删除",
    )
    assert not path.exists()


async def test_install_maps(tmp_path, monkeypatch):
    async def download(_url, path):
        if path.suffix == ".zip":
            with ZipFile(path, "w") as z:
                z.writestr("1.vpk", b"duplicate")
                z.writestr("nested/新地图.vpk", b"new")
                z.writestr("description.txt", b"ignored")
        else:
            path.write_bytes(b"original")
        return "ok"

    monkeypatch.setattr(maps, "stream_download", download)
    assert await maps.download_and_extract(tmp_path, "1.vpk", "url") == ["1.vpk"]
    assert await maps.download_and_extract(tmp_path, "maps.zip", "url") == [
        "新地图.vpk",
    ]
    assert await maps.download_and_extract(tmp_path, "maps.zip", "url") == []
    assert (tmp_path / "1.vpk").read_bytes() == b"original"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["1.vpk", "新地图.vpk"]


@pytest.mark.parametrize("ext", [".7z", ".rar"])
async def test_unpacker(tmp_path, monkeypatch, ext):
    async def download(_url, path):
        path.write_bytes(b"archive")
        return "ok"

    monkeypatch.setattr(maps, "stream_download", download)
    monkeypatch.setattr(maps.shutil, "which", lambda _: None)
    with pytest.raises(L4InvalidInputError, match="7-Zip"):
        await maps.download_and_extract(tmp_path, "map" + ext, "url")
    assert not list(tmp_path.iterdir())

    def unpack(cmd, *, cwd, **kwargs):
        assert cmd[1] == "e" and kwargs["check"]
        (cwd / "new.vpk").write_bytes(b"new")

    monkeypatch.setattr(maps.shutil, "which", lambda _: "7z")
    monkeypatch.setattr(maps.subprocess, "run", unpack)
    assert await maps.download_and_extract(tmp_path, "map" + ext, "url") == ["new.vpk"]


async def test_download_timeout(tmp_path, monkeypatch):
    monkeypatch.setattr(
        maps,
        "stream_download",
        AsyncMock(side_effect=asyncio.TimeoutError),
    )
    with pytest.raises(L4InvalidInputError, match="超时"):
        await maps.download_and_extract(tmp_path, "map.zip", "url")
    assert not list(tmp_path.iterdir())


async def test_fifty_servers(monkeypatch):
    reg = ServerRegistry()
    reg.set_group(
        "云",
        [{"id": str(100 + i), "ip": f"10.0.0.{i}:27015"} for i in range(1, 51)],
    )
    api = l4d2.L4D2Api()
    api._probe_timeout = 1
    api._probe_passes = 1
    api._probe_sem = asyncio.Semaphore(4)
    calls = active = peak = 0

    async def probe(ip, **_kw):
        nonlocal calls, active, peak
        calls += 1
        active += 1
        peak = max(active, peak)
        await asyncio.sleep(0)
        active -= 1
        if int(ip[0].split(".")[-1]) % 10 == 0:
            raise asyncio.TimeoutError
        info = l4d2._empty_source_info()
        info.server_name = "test"
        info.max_players = 8
        info.player_count = 0
        return info

    monkeypatch.setattr(l4d2.a2s, "ainfo", probe)
    monkeypatch.setattr(query, "registry", reg)
    monkeypatch.setattr(query, "L4API", api)
    first, second = await asyncio.gather(
        query.query_group_servers("云"),
        query.query_group_servers("云"),
    )
    assert peak <= 4 and calls == 50
    assert first[0]["server"] is not second[0]["server"]
    assert [s["id_"] for s in first if s["server"].max_players] == [
        str(100 + i) for i in range(1, 51) if i % 10
    ]
    assert "无响应 5 台" in await query.get_all_server_detail()


async def test_page_and_find(monkeypatch):
    monkeypatch.setattr(query.config, "l4_text_page_size", 1)
    monkeypatch.setattr(query, "registry", SimpleNamespace(group_names=["云", "海"]))

    async def fake(group, *, want_players):
        return [
            {
                "server": SimpleNamespace(max_players=8, player_count=1),
                "player": [SimpleNamespace(name="Tester")] if want_players else [],
                "id_": "33",
                "name": group + "服",
            },
        ]

    monkeypatch.setattr(query, "query_group_servers", fake)
    assert "海33" in await query.find_players("test", None, 2, plain=True)
    assert "云33" not in await query.find_players("test", None, 2, plain=True)
    assert "海 |" in await query.get_all_server_detail(2)
    assert "页码超出" in await query.get_all_server_detail(3)


async def test_legacy_sources_and_manual_groups(tmp_path, monkeypatch):
    from nonebot_plugin_l4d2_server.services import path_resolver

    target = tmp_path / "data" / "nonebot_plugin_l4d2_server"
    (target / "help").mkdir(parents=True)
    old = target.parent / "L4D2"
    manual = old / "l4d2" / "manual.json"
    manual.parent.mkdir(parents=True)
    manual.write_bytes(b'{"manual":[{"id":"57","ip":"10.0.0.1:27015"}]}')
    (old / "config.json").write_bytes(b'{"manual":"old","remote":"url"}')
    (old / "sourceban-cache.json").write_bytes(
        b'{"remote":[{"id":42,"host":"10.0.0.2"}],"removed":["ignored"]}',
    )
    monkeypatch.setattr(path_resolver, "_data_dir", target)
    assert path_resolver.migrate_legacy()
    migrate.migrate_legacy_layout()
    assert (target / "manual.json").read_bytes() == manual.read_bytes()
    assert pages.read_pages() == {"remote": "url"}
    registry = ServerRegistry()
    await registry.load_all()
    assert registry.get("remote")[0]["id"] == "42"
    assert registry.get("remote")[0]["ip"] == "10.0.0.2:20715"
    assert registry.get("removed") is None
    assert not path_resolver.migrate_legacy()


async def test_interrupted_workshop(tmp_path, monkeypatch):
    from nonebot_plugin_l4d2_server.services import workshop

    monkeypatch.setattr(workshop, "addons_dir", lambda _: tmp_path)
    monkeypatch.setattr(
        workshop,
        "fetch_info",
        AsyncMock(
            return_value={"filename": "map.vpk", "title": "map", "file_url": "url"},
        ),
    )

    async def interrupted(_url, path):
        path.write_bytes(b"part")
        raise OSError("interrupted")

    monkeypatch.setattr(workshop, "stream_download", interrupted)
    result = await workshop.download_many(["123"], 0)
    assert result[0].status == "download_failed"
    assert not list(tmp_path.iterdir())


async def test_cancel_does_not_cancel_shared_batch(monkeypatch):
    api = l4d2.L4D2Api()
    start = asyncio.Event()
    release = asyncio.Event()

    async def fetch(*_):
        start.set()
        await release.wait()
        return [l4d2._offline_result(0)]

    monkeypatch.setattr(api, "_fetch_batch", fetch)
    ips = [("10.0.0.1", 27015)]
    a = asyncio.create_task(api.a2s_info_batch(ips))
    b = asyncio.create_task(api.a2s_info_batch(ips))
    await start.wait()
    a.cancel()
    with pytest.raises(asyncio.CancelledError):
        await a
    release.set()
    assert len(await b) == 1
    assert not api._inflight


async def test_refresh_during_local_edit(data_dir, monkeypatch):
    target = data_dir / "group.json"
    await pages.set_page("group", "url")

    async def fetch(*_):
        target.write_bytes(b'{"group":["local"]}')
        return ["10.0.0.2:27015"]

    monkeypatch.setattr(sourceban.L4API, "get_sourceban", fetch)
    with pytest.raises(ValueError, match="已修改"):
        await sourceban.refresh_group_from_url("group", "url", tracked=True)
    assert target.read_bytes() == b'{"group":["local"]}'


async def test_unreadable_sources(data_dir):
    path = data_dir / "sb_pages.json"
    path.write_bytes(b"{")
    with pytest.raises(ValueError, match="sb_pages"):
        await pages.set_page("new", "url")
    assert path.read_bytes() == b"{"


async def test_preview_bind_manual_group(data_dir, monkeypatch):
    from nonebot_plugin_l4d2_server.api import SourceBansInfo
    from nonebot_plugin_l4d2_server.services.diagnostics import source_lines

    group = data_dir / "云.json"
    original = '{"云":["192.0.2.1:27015","192.0.2.2:27015"]}'.encode()
    group.write_bytes(original)
    entries = [
        SourceBansInfo(index=i, id=str(n), host=f"192.0.2.{n + 4}", port=27015)
        for i, n in enumerate([1, 3])
    ]
    monkeypatch.setattr(
        sourceban.L4API,
        "get_sourceban",
        AsyncMock(return_value=entries),
    )
    url = "https://example.invalid/list?token=hidden"
    await pages.set_page("云服", "https://other.invalid/")
    msg = await sourceban.preview_source("云", url, bind=True)
    assert "新增 1，移除 1，地址变更 1" in msg
    assert "未写入" in await sourceban.preview_source("云")
    assert pages.read_pages() == {"云服": "https://other.invalid/", "云": url}
    assert "example.invalid" in source_lines("云")[0]
    assert "hidden" not in source_lines("云")[0]
    assert await pages.del_page("云")
    assert group.read_bytes() == original


async def test_failed_preview_preserves_binding(data_dir, monkeypatch):
    (data_dir / "云.json").write_text('{"云":[]}', encoding="utf8")
    await pages.set_page("云", "https://old.invalid/")
    monkeypatch.setattr(sourceban.L4API, "get_sourceban", AsyncMock(return_value=[]))
    with pytest.raises(ValueError, match="有效服务器"):
        await sourceban.preview_source("云", "https://new.invalid/", bind=True)
    assert await pages.get_page("云") == "https://old.invalid/"


async def test_ordered_and_regular_share_work(monkeypatch):
    api = l4d2.L4D2Api()
    targets = [("192.0.2.1", 27015), ("192.0.2.2", 27016)]
    fetch = AsyncMock(return_value=[l4d2._offline_result(i) for i in range(2)])
    monkeypatch.setattr(api, "_fetch_batch", fetch)
    regular, ordered = await asyncio.gather(
        api.a2s_info_batch(targets),
        api.a2s_info_batch_ordered(targets),
    )
    fetch.assert_awaited_once()
    assert [(host, port) for host, port, *_ in ordered] == targets
    assert regular[0][0] is not ordered[0][2]


async def test_disabled_plugin_does_not_schedule(monkeypatch):
    from nonebot_plugin_l4d2_server import jobs

    monkeypatch.setattr(jobs.config, "l4_enable", False)
    start = AsyncMock()
    monkeypatch.setattr(jobs, "register_warmup", start)
    await jobs.start_jobs()
    start.assert_not_awaited()


async def test_favorite_files(data_dir):
    from nonebot_plugin_l4d2_server.store import favorites

    records = [{"tag": "云", "server_id": "57"}]
    await favorites.save_favorites(records)
    await favorites.save_state({"云": {"online": True}})
    assert await favorites.load_favorites() == records
    assert await favorites.load_state() == {"云": {"online": True}}
    assert len(list(data_dir.glob("*.json"))) == 2


@pytest.mark.parametrize(
    ("page", "sample"),
    [("玩家", "l4查找 云 小明"), ("管理", "l4预览组 云")],
)
async def test_help_pages(page, sample, tmp_path, monkeypatch):
    from io import BytesIO

    from PIL import Image

    from nonebot_plugin_l4d2_server.render import help as guide

    monkeypatch.chdir(tmp_path)
    data = await guide.build_help_image(page)
    assert isinstance(data, bytes)
    with Image.open(BytesIO(data)) as im:
        assert im.width == 1000
        assert 1200 < im.height < 2200
        im.verify()
    assert not (tmp_path / "data").exists()
    text = await guide.build_help_image(page, as_text=True)
    assert sample in text and "l4delban" not in text

    def unavailable(*_args):
        raise OSError("no font")

    monkeypatch.setattr(guide, "_render", unavailable)
    assert await guide.build_help_image(page) == text


async def test_issue44_group_upload(tmp_path, monkeypatch):
    from nonebot.adapters.onebot.v11 import GroupUploadNoticeEvent

    from nonebot_plugin_l4d2_server.services import map_upload

    event = GroupUploadNoticeEvent(
        time=1,
        self_id=12,
        post_type="notice",
        notice_type="group_upload",
        group_id=42,
        user_id=9,
        file={"name": "demo.vpk", "size": 8, "busid": 11, "id": "file"},
    )
    bot = SimpleNamespace(
        call_api=AsyncMock(return_value={"url": "https://example.invalid/file"}),
    )
    assert map_upload.accepts(bot, event, bot, event)
    for update in [{"group_id": 41}, {"user_id": 8}]:
        assert not map_upload.accepts(bot, event, bot, event.model_copy(update=update))
    assert not map_upload.accepts(bot, event, object(), event)
    name, url = await map_upload.source(bot, event)
    bot.call_api.assert_awaited_once_with(
        "get_group_file_url", group_id=42, file_id="file", busid=11,
    )

    async def download(_url, path):
        path.write_bytes(b"test vpk")

    monkeypatch.setattr(maps, "stream_download", download)
    assert await maps.download_and_extract(tmp_path, name, url) == ["demo.vpk"]
    assert (tmp_path / "demo.vpk").read_bytes() == b"test vpk"
    bot.call_api.return_value = {}
    with pytest.raises(L4InvalidInputError, match="直链"):
        await map_upload.source(bot, event)

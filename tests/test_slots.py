from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from nonebot_plugin_l4d2_server.registry import ServerRegistry
from nonebot_plugin_l4d2_server.services import slots

OWNER = ("123", 100, 11)


@pytest.fixture
def bot(data_dir, monkeypatch):
    assert slots._path().is_relative_to(data_dir)
    registry = ServerRegistry()
    registry.set_group("云", [{"id": "1", "ip": "demo.invalid:27015"}])
    monkeypatch.setattr(slots, "registry", registry)
    bot = SimpleNamespace(send_group_msg=AsyncMock())
    monkeypatch.setattr(slots, "get_bots", lambda: {"123": bot})
    monkeypatch.setattr(slots.config, "l4_image", False)
    server = SimpleNamespace(server_name="测试服", max_players=4, player_count=2)
    bot.server = server
    bot.query = AsyncMock(return_value=[("demo.invalid", 27015, server, [])])
    monkeypatch.setattr(slots.L4API, "a2s_info_batch_ordered", bot.query)
    return bot


async def test_same_group_gets_one_alert(bot):
    slots.subscribe(OWNER, "云1", 2)
    slots.subscribe(("123", 100, 12), "云1", 1)
    await slots.check()
    assert bot.send_group_msg.await_count == 2
    msg = bot.send_group_msg.await_args_list[0].kwargs["message"]
    assert [seg.data["qq"] for seg in msg if seg.type == "at"] == ["11", "12"]
    assert not slots.pending()


async def test_shared_query_and_one_shot(bot):
    slots.subscribe(OWNER, "云1", 2)
    slots.subscribe(("123", 100, 12), "云1", 3)
    slots.subscribe(("123", 101, 11), "云1", 1)
    await slots.check()
    bot.query.assert_awaited_once_with([("demo.invalid", 27015)], want_players=False)
    assert [it.user for it in slots.pending()] == [12]
    assert bot.send_group_msg.await_count == 4
    assert (
        str(bot.send_group_msg.await_args_list[1].kwargs["message"])
        == "connect demo.invalid:27015"
    )
    await slots.check()
    assert bot.send_group_msg.await_count == 4


@pytest.mark.usefixtures("bot")
def test_scope_and_renewal():
    assert "未找到" in slots.subscribe(OWNER, "云2", 1)
    assert "已登记" in slots.subscribe(OWNER, "云1", 1)
    assert "已更新" in slots.subscribe(OWNER, "云1", 2)
    assert len(slots.pending()) == 1 and slots.pending()[0].seats == 2
    assert slots.cancel(("123", 100, 22)) == 0
    assert slots.cancel(("123", 101, 11)) == 0
    assert slots.cancel(OWNER, "云1") == 1


async def test_retry_and_privacy(bot, monkeypatch):
    monkeypatch.setattr(slots.config, "l4_show_ip", False)
    slots.subscribe(OWNER, "云1", 1)
    bot.send_group_msg.side_effect = RuntimeError("offline")
    await slots.check()
    assert slots.pending()
    bot.send_group_msg.side_effect = None
    await slots.check()
    assert not slots.pending()
    assert bot.send_group_msg.await_count == 2


async def test_expiry_and_disabled(bot, monkeypatch):
    monkeypatch.setattr(slots, "time", SimpleNamespace(time=lambda: 100))
    slots.subscribe(OWNER, "云1", 1)
    monkeypatch.setattr(slots.time, "time", lambda: 5000)
    await slots.check()
    assert not slots.pending()
    bot.query.assert_not_awaited()
    monkeypatch.setattr(slots.config, "l4_wait_interval", 0)
    assert "关闭" in slots.subscribe(OWNER, "云1", 1)


async def test_replaced_during_poll(bot):
    slots.subscribe(OWNER, "云1", 1)

    async def replace(*_args, **_kwargs):
        slots.subscribe(OWNER, "云1", 4)
        return bot.query.return_value

    bot.query.side_effect = replace
    await slots.check()
    bot.send_group_msg.assert_not_awaited()
    assert slots.pending()[0].seats == 4


async def test_picture_and_connect(bot, monkeypatch):
    monkeypatch.setattr(slots.config, "l4_image", True)
    monkeypatch.setattr(
        slots.L4API,
        "a2s_info_batch",
        AsyncMock(return_value=[(bot.server, [])]),
    )
    card = AsyncMock(return_value=b"jpeg")
    monkeypatch.setattr(slots, "render_server_card", card)
    slots.subscribe(OWNER, "云1", 2)
    await slots.check()
    assert not card.await_args.kwargs["draw_address"]
    msg = bot.send_group_msg.await_args_list[0].kwargs["message"]
    assert [seg.type for seg in msg] == ["at", "text", "image"]
    assert msg[0].data["qq"] == "11"


async def test_player_alert_scope_retry_and_exact_match(bot, monkeypatch):
    from nonebot_plugin_l4d2_server.services import friends

    monkeypatch.setattr(friends, "registry", slots.registry)
    monkeypatch.setattr(friends, "get_bots", slots.get_bots)
    player = SimpleNamespace(name="小明2")

    async def scan(tags, **_kwargs):
        for tag in tags:
            yield tag, [{"id_": "1", "player": [player]}]

    monkeypatch.setattr(friends.server_query, "scan_groups", scan)
    assert "已登记" in friends.manage(OWNER, ["--提醒", "云", "小明"])
    friends.manage(("123", 100, 12), ["--取消"])
    await friends.check()
    bot.send_group_msg.assert_not_awaited()
    player.name = "小明"
    bot.send_group_msg.side_effect = TimeoutError()
    await friends.check()
    assert friends.pending()
    bot.send_group_msg.side_effect = None
    await friends.check()
    assert "云1" in str(bot.send_group_msg.await_args.kwargs["message"])
    assert not friends.pending()

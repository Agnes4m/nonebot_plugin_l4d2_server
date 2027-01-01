"""Receive a map from the session that requested the upload."""

import asyncio
from urllib.parse import unquote, urlsplit

from nonebot.adapters import Bot, Event
from nonebot.adapters.onebot.v11 import GroupUploadNoticeEvent
from nonebot_plugin_alconna import File, UniMessage
from nonebot_plugin_waiter import waiter

from .errors import L4InvalidInputError


def accepts(origin_bot: Bot, origin: Event, bot: Bot, event: Event) -> bool:
    if origin_bot is not bot or not (
        event.get_type() == "message" or isinstance(event, GroupUploadNoticeEvent)
    ):
        return False
    try:
        return (
            origin.get_session_id() == event.get_session_id()
            and origin.get_user_id() == event.get_user_id()
        )
    except (ValueError, NotImplementedError):
        return False


async def receive(origin_bot: Bot, origin: Event):
    @waiter(["message", "notice"])
    async def capture(bot: Bot, event: Event):
        if accepts(origin_bot, origin, bot, event):
            return event
        return None

    event = await capture.wait("请发送地图文件或下载链接", timeout=120)
    if event is None:
        raise L4InvalidInputError("操作已超时，已取消")
    return await source(origin_bot, event)


async def source(bot: Bot, event: Event) -> tuple[str, str]:
    if isinstance(event, GroupUploadNoticeEvent):
        file = event.file
        name, url = file.name, getattr(file, "url", None)
        if not url:
            try:
                result = await asyncio.wait_for(
                    bot.call_api(
                        "get_group_file_url",
                        group_id=event.group_id,
                        file_id=file.id,
                        busid=file.busid,
                    ),
                    timeout=12,
                )
                url = result.get("url") if isinstance(result, dict) else None
            except Exception as exc:
                raise L4InvalidInputError("获取群文件地址失败，请改发直链") from exc
    else:
        msg = event.get_message()
        files = UniMessage.of(msg, bot=bot).get(File)
        if files:
            name, url = files[0].name, files[0].url
        else:
            url = msg.extract_plain_text().strip()
            name = unquote(url.split("?", 1)[0].split("#", 1)[0].rsplit("/", 1)[-1])
    if not name or not isinstance(url, str) or not url:
        raise L4InvalidInputError("无法读取文件名或下载地址，请改发直链")
    try:
        parts = urlsplit(url)
        valid = parts.scheme in {"http", "https"} and bool(parts.hostname)
    except ValueError as exc:
        raise L4InvalidInputError("请输入有效的 HTTP 或 HTTPS 下载链接") from exc
    if not valid:
        raise L4InvalidInputError("请输入有效的 HTTP 或 HTTPS 下载链接")
    return name, url

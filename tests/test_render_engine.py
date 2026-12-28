"""出图后端选择（litehtml / playwright）的用例。

重点验证「可选依赖」这层不能把插件弄挂：htmlrender 缺失、Chromium 起不来、
配置写了不认识的引擎名，都必须退化成能在 litehtml 下出图；另外 ``auto`` 的
探测必须只做 ``find_spec``，不能真的 import htmlrender——那会在模块级注册
启动钩子把 Chromium 拉起来。
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from nonebot_plugin_l4d2_server.config import config
from nonebot_plugin_l4d2_server.render import engine, server_list


@pytest.fixture(autouse=True)
def isolated_render_cache():
    server_list.clear_render_cache()
    yield
    server_list.clear_render_cache()


@pytest.fixture
def no_playwright(monkeypatch):
    """模拟没装 htmlrender 的机器。"""
    monkeypatch.setattr(engine, "playwright_available", lambda: False)


@pytest.fixture
def fake_playwright(monkeypatch):
    """模拟装好了 htmlrender 的机器，渲染结果固定。"""
    monkeypatch.setattr(engine, "playwright_available", lambda: True)
    fake = AsyncMock(return_value=b"chromium")
    monkeypatch.setattr(server_list, "render_with_playwright", fake)
    return fake


@pytest.mark.usefixtures("no_playwright")
def test_auto_falls_back_to_litehtml_without_htmlrender(monkeypatch):
    monkeypatch.setattr(config, "l4_render_engine", "auto")
    assert engine.resolve_engine() == engine.ENGINE_LITEHTML


@pytest.mark.usefixtures("fake_playwright")
def test_auto_prefers_playwright_when_available(monkeypatch):
    monkeypatch.setattr(config, "l4_render_engine", "auto")
    assert engine.resolve_engine() == engine.ENGINE_PLAYWRIGHT


@pytest.mark.usefixtures("no_playwright")
def test_explicit_playwright_degrades_when_missing(monkeypatch):
    """显式选了 playwright 但没装依赖：不能抛，退回 litehtml。"""
    monkeypatch.setattr(config, "l4_render_engine", "playwright")
    assert engine.resolve_engine() == engine.ENGINE_LITEHTML


@pytest.mark.usefixtures("fake_playwright")
def test_explicit_litehtml_ignores_playwright(monkeypatch):
    monkeypatch.setattr(config, "l4_render_engine", "litehtml")
    assert engine.resolve_engine() == engine.ENGINE_LITEHTML


@pytest.mark.usefixtures("fake_playwright")
def test_unknown_engine_name_falls_back(monkeypatch):
    monkeypatch.setattr(config, "l4_render_engine", "chromium")
    assert engine.resolve_engine() == engine.ENGINE_LITEHTML


@pytest.mark.usefixtures("fake_playwright")
def test_empty_engine_value_treated_as_auto(monkeypatch):
    monkeypatch.setattr(config, "l4_render_engine", "")
    assert engine.resolve_engine() == engine.ENGINE_PLAYWRIGHT


@pytest.mark.usefixtures("no_playwright")
def test_describe_engine_mentions_missing_dependency(monkeypatch):
    monkeypatch.setattr(config, "l4_render_engine", "auto")
    text = engine.describe_engine()
    assert "litehtml" in text
    assert "nonebot-plugin-htmlrender" in text


def test_probe_does_not_import_htmlrender(monkeypatch):
    """探测只能用 find_spec：import htmlrender 会注册 on_startup 去拉浏览器。"""
    calls: list[str] = []
    real_find_spec = __import__("importlib.util", fromlist=["util"]).find_spec

    def spy(name, *args, **kwargs):
        calls.append(name)
        return real_find_spec(name, *args, **kwargs)

    import importlib.util

    monkeypatch.setattr(importlib.util, "find_spec", spy)
    engine.playwright_available()
    assert "nonebot_plugin_htmlrender" in calls


@pytest.mark.usefixtures("data_dir")
async def test_screenshot_uses_playwright_when_selected(monkeypatch, fake_playwright):
    monkeypatch.setattr(config, "l4_render_engine", "playwright")
    litehtml = AsyncMock(return_value=b"litehtml")
    monkeypatch.setattr(server_list, "html_to_pic", litehtml)

    assert await server_list._screenshot("<html></html>") == b"chromium"
    litehtml.assert_not_awaited()
    kwargs = fake_playwright.await_args.kwargs
    assert kwargs["image_format"] == "jpeg"
    assert kwargs["base_url"].startswith("file://")
    assert kwargs["jpeg_quality"] == config.l4_jpeg_quality


@pytest.mark.usefixtures("data_dir")
async def test_screenshot_falls_back_when_chromium_raises(monkeypatch, fake_playwright):
    """Chromium 起不来（没装浏览器二进制）时要当场退回 litehtml，不能整页失败。"""
    monkeypatch.setattr(config, "l4_render_engine", "playwright")
    fake_playwright.side_effect = RuntimeError("Executable doesn't exist")
    litehtml = AsyncMock(return_value=b"litehtml")
    monkeypatch.setattr(server_list, "html_to_pic", litehtml)

    assert await server_list._screenshot("<html></html>") == b"litehtml"
    assert litehtml.await_count == 1
    # 失败后本次请求不再反复启动浏览器
    assert fake_playwright.await_count == 1


@pytest.mark.usefixtures("data_dir", "no_playwright")
async def test_screenshot_uses_litehtml_when_playwright_missing(monkeypatch):
    monkeypatch.setattr(config, "l4_render_engine", "playwright")
    litehtml = AsyncMock(return_value=b"litehtml")
    monkeypatch.setattr(server_list, "html_to_pic", litehtml)

    assert await server_list._screenshot("<html></html>") == b"litehtml"
    assert litehtml.await_count == 1


@pytest.mark.usefixtures("data_dir", "fake_playwright")
async def test_screenshot_timeout_covers_both_backends(monkeypatch):
    """playwright 卡住时也要被 l4_render_timeout 兜住，不能挂五分钟。"""
    import asyncio

    async def slow(*_args, **_kwargs) -> bytes:
        await asyncio.sleep(5)
        return b"late"

    monkeypatch.setattr(config, "l4_render_engine", "playwright")
    monkeypatch.setattr(config, "l4_render_timeout", 0.05)
    monkeypatch.setattr(server_list, "render_with_playwright", slow)

    assert await server_list._screenshot("<html></html>") is None


async def test_render_with_playwright_returns_none_without_dependency(monkeypatch):
    """真正 import htmlrender 失败时返回 None，交给上层回落 litehtml。"""
    import builtins

    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "nonebot_plugin_htmlrender":
            raise ImportError("no playwright")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    result = await engine.render_with_playwright(
        "<html></html>",
        base_url="file:///tmp/",
    )
    assert result is None


async def test_render_with_playwright_uses_legacy_html_to_pic(monkeypatch):
    """0.6/0.7 那代只有 html_to_pic，参数名是 type/quality/template_path。"""
    import sys
    import types

    seen: dict = {}

    async def html_to_pic(html: str, **kwargs) -> bytes:
        seen["html"] = html
        seen.update(kwargs)
        return b"legacy-jpeg"

    fake = types.ModuleType("nonebot_plugin_htmlrender")
    fake.html_to_pic = html_to_pic  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "nonebot_plugin_htmlrender", fake)

    pic = await engine.render_with_playwright(
        "<html>x</html>",
        base_url="file:///tpl/",
        image_format="jpeg",
        jpeg_quality=77,
    )
    assert pic == b"legacy-jpeg"
    assert seen["template_path"] == "file:///tpl/"
    assert seen["type"] == "jpeg"
    assert seen["quality"] == 77
    assert seen["viewport"] == {"width": 920, "height": 1}
    assert "full_page" not in seen


async def test_render_with_playwright_uses_new_render_html(monkeypatch):
    """0.8 那代删了 html_to_pic，改 render_html 返回带 .data 的对象。"""
    import sys
    import types

    seen: dict = {}

    class Rendered:
        data = b"new-jpeg"

    async def render_html(html: str, **kwargs):
        seen["html"] = html
        seen.update(kwargs)
        return Rendered()

    fake = types.ModuleType("nonebot_plugin_htmlrender")
    fake.html_to_pic = None  # type: ignore[attr-defined]
    fake.render_html = render_html  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "nonebot_plugin_htmlrender", fake)

    pic = await engine.render_with_playwright(
        "<html>y</html>",
        base_url="file:///tpl/",
        image_format="jpeg",
        jpeg_quality=70,
    )
    assert pic == b"new-jpeg"
    assert seen["base_url"] == "file:///tpl/"
    assert seen["image_format"] == "jpeg"
    assert seen["quality"] == 70


async def test_default_image_cache_reuses_identical_pages(monkeypatch):
    render = AsyncMock(return_value=b"jpeg")
    monkeypatch.setattr(server_list, "_render_once", render)
    assert await server_list._screenshot("same") == b"jpeg"
    assert await server_list._screenshot("same") == b"jpeg"
    render.assert_awaited_once()
    server_list.clear_render_cache()
    await server_list._screenshot("same")
    assert render.await_count == 2


def test_linux_example_matches_plugin_defaults():
    import json
    from pathlib import Path

    from nonebot_plugin_l4d2_server.config import ConfigModel

    example = Path(__file__).resolve().parents[1] / "docs" / "l4.env.example"
    defaults = ConfigModel()
    for line in example.read_text(encoding="utf8").splitlines():
        key, raw = line.split("=", 1)
        value = getattr(defaults, key.lower())
        assert value == (raw if isinstance(value, str) else json.loads(raw)), key

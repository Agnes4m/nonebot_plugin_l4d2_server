"""出图后端选择：litehtml（htmlkit）或 Chromium（htmlrender + playwright）。

litehtml 是内置后端，零外部依赖，但在部分旧发行版上 CSS 支持与开发机不一致
（状态胶囊整块丢失、地图名跑到卡片右边、emoji 变方块）。Chromium 后端排版
与浏览器完全一致，代价是 ~150MB 浏览器和每图 1-3s；而且 ``playwright
install-deps`` 在老发行版上经常因为缺 ``libnss3`` / ``libatk`` / ``libgbm``
装不上，所以**只能当可选项**，不能是默认。

因此 htmlrender / playwright 在这里是 soft dependency：
- 导入失败不影响插件加载，只是 ``playwright`` 模式不可用；
- ``auto`` 模式下探测不到就用 litehtml；
- 显式选了 ``playwright`` 但依赖缺失时，打 warning 并退回 litehtml，
  不让整个查服功能因为渲染后端挂掉。

**注意：不能在本模块顶层 import htmlrender。** 它在模块级就执行
``driver = nonebot.get_driver()`` 并注册 ``on_startup`` 去启动浏览器——
只要 import 了，即便用户选的是 litehtml 也会在启动时拉起 Chromium（缺浏览器
时还会现场下载）。所以这里只用 ``find_spec`` 探测，真正用到时才 import。
"""

from __future__ import annotations

import importlib.util
from typing import Optional

from nonebot.log import logger

from ..config import config

ENGINE_LITEHTML = "litehtml"
ENGINE_PLAYWRIGHT = "playwright"
VALID_ENGINES = (ENGINE_LITEHTML, ENGINE_PLAYWRIGHT)


def playwright_available() -> bool:
    """只探测模块是否装上，不 import（import 会注册启动钩子去拉起浏览器）。"""
    return (
        importlib.util.find_spec("nonebot_plugin_htmlrender") is not None
        and importlib.util.find_spec("playwright") is not None
    )


def resolve_engine() -> str:
    """把配置里的 ``auto`` 解析成实际后端，永远返回一个可用的后端名。"""
    requested = (
        str(getattr(config, "l4_render_engine", "auto") or "auto").strip().lower()
    )
    if requested == ENGINE_PLAYWRIGHT:
        if playwright_available():
            return ENGINE_PLAYWRIGHT
        logger.warning(
            "[l4] L4_RENDER_ENGINE=playwright 但 nonebot-plugin-htmlrender / playwright "
            "不可用，本次改用 litehtml。装法："
            "pip install nonebot-plugin-htmlrender playwright && playwright install chromium",
        )
        return ENGINE_LITEHTML
    if requested == "auto":
        return ENGINE_PLAYWRIGHT if playwright_available() else ENGINE_LITEHTML
    return ENGINE_LITEHTML


def describe_engine() -> str:
    """启动时打印的一行说明，便于远程排障时确认到底走了哪个后端。"""
    engine = resolve_engine()
    requested = config.l4_render_engine
    if engine == ENGINE_PLAYWRIGHT:
        note = "（Chromium，排版与浏览器一致）"
    elif playwright_available():
        note = "（htmlkit，本地渲染）"
    else:
        note = "（htmlkit，本地渲染；未装 nonebot-plugin-htmlrender，playwright 模式不可用）"
    return f"出图后端：{engine}{note}，requested={requested}"


async def render_with_playwright(
    content: str,
    *,
    base_url: str,
    image_format: str = "jpeg",
    jpeg_quality: int = 82,
) -> Optional[bytes]:
    """用 Chromium 渲染一页 HTML。

    ``htmlrender`` 有两代 API，这里都兼容：

    - 0.6.x / 0.7.x：``html_to_pic(html, template_path=..., type=..., quality=...)``
      直接返回 ``bytes``。
    - 0.8.x：``html_to_pic`` 已移除，改叫 ``render_html(html, base_url=...,
      image_format=..., quality=...)``，返回 ``RenderedImage``（取 ``.data``）。

    参数名与 htmlkit 不同（``type``/``image_format`` 而不是 ``image_format`` 对应
    ``base_url``），所以这里显式适配，不要指望同名传参。
    """
    try:
        import nonebot_plugin_htmlrender as _hr
    except Exception as exc:  # noqa: BLE001 - 缺依赖/版本不兼容都当作不可用
        logger.warning(f"[l4] 加载 nonebot-plugin-htmlrender 失败: {exc!r}")
        return None

    quality = jpeg_quality if image_format == "jpeg" else None

    legacy = getattr(_hr, "html_to_pic", None)
    if legacy is not None:
        return await legacy(
            content,
            wait=0,
            template_path=base_url,
            type=image_format,  # type: ignore[arg-type]
            quality=quality,
            # 1.0 与 litehtml 输出尺寸对齐，避免两套后端出的图大小不一致
            device_scale_factor=1,
            # 视口宽度对齐 htmlkit 的 max_width=920，否则 900px 的模板在默认
            # 1280 宽视口里会左右多出背景，两张后端出的图宽度对不上
            # html_to_pic 内部固定全页截图，额外关键字会转给 new_page。
            viewport={"width": 920, "height": 1},
        )

    # 0.8.x：render_html 返回 RenderedImage，真字节在 .data
    result = await _hr.render_html(
        content,
        width=920,
        image_format=image_format,  # type: ignore[arg-type]
        quality=quality,
        base_url=base_url,
        device_pixel_ratio=1.0,
    )
    data = getattr(result, "data", result)
    return bytes(data) if data else None

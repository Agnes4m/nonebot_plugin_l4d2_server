"""
* Copyright (c) 2023, Agnes Digital
*
* This program is free software: you can redistribute it and or modify
* it under the terms of the GNU General Public License as published by
* the Free Software Foundation, either version 3 of the License, or
* (at your option) any later version.
*
* This program is distributed in the hope that it will be useful,
* but WITHOUT ANY WARRANTY; without even the implied warranty of
* MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
* GNU General Public License for more details.
*
* You should have received a copy of the GNU General Public License
* along with this program.  If not, see <https://www.gnu.org/licenses/>.
"""

from nonebot import get_driver, require
from nonebot.log import logger
from nonebot.plugin import PluginMetadata, inherit_supported_adapters

# 依赖插件声明 必须在导入其它插件模块之前执行。
# htmlkit 走 litehtml 本地渲染，不需要 Chromium，也不依赖 localstore。
# fontconfig 必须在 htmlkit 的 driver.on_startup 之前指好：缺 fonts.conf 时
# sans-serif 这类通用字族没有映射，中英数字会拆成几套字形（详见 docs/bug.md）。
from .fontconfig_env import ensure_fontconfig_env  # noqa: E402

ensure_fontconfig_env()

require("nonebot_plugin_alconna")
require("nonebot_plugin_htmlkit")
require("nonebot_plugin_apscheduler")

from . import commands  # noqa: E402, F401  (registers all commands)
from .config import ConfigModel  # noqa: E402
from .jobs import shutdown, start_jobs  # noqa: E402
from .services import migrate, sourceban  # noqa: E402
from .version import __version__  # noqa: E402

driver = get_driver()
driver.on_shutdown(shutdown)

# Initial scan to populate command aliases before any rule refresh.
from .registry import registry as _registry  # noqa: E402

_registry.scan_commands()


@driver.on_startup
async def _on_startup() -> None:
    from .commands.admin import register_picker_handlers
    from .commands.query import refresh_server_command_rule
    from .config import config
    from .render.background import ensure_user_background_dir
    from .services.blocklist import ensure_user_words_dir
    from .services.path_resolver import migrate_legacy

    config.data_dir.mkdir(parents=True, exist_ok=True)  # 确保数据目录存在
    migrate_legacy()  # 首次启动把插件根 data/L4D2/ 复制过去
    migrate.migrate_legacy_layout()
    await sourceban.reload_registry()
    sourceban.register_anne_alias()
    refresh_server_command_rule()
    register_picker_handlers()
    ensure_user_background_dir()
    ensure_user_words_dir()
    _log_render_engine()
    await start_jobs()


def _log_render_engine() -> None:
    """启动时把实际使用的出图后端打到日志。

    ``L4_RENDER_ENGINE`` 写 auto 时到底走了哪个后端、htmlrender 是不是装好了，
    远程排障时只能靠这条日志判断——否则「旧机器排版不一样」会一直怀疑错方向。
    """
    from .render.engine import describe_engine

    logger.info(f"[l4] {describe_engine()}")


__plugin_meta__ = PluginMetadata(
    name="求生之路小助手",
    description="可用于管理求生之路查服和本地管理",
    usage="群内对有关求生之路的查询和操作",
    config=ConfigModel,
    type="application",
    homepage="https://github.com/Agnes4m/nonebot_plugin_l4d2_server",
    supported_adapters=inherit_supported_adapters("nonebot_plugin_alconna"),
    extra={
        "version": __version__,
        "author": "Agnes4m <Z735803792@163.com>",
    },
)

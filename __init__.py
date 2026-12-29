"""目录加载入口（仅在插件以源码目录形式被加载时使用）。

插件通过 pip 安装后由 nonebot 直接导入内层包；此时本文件不应再触发
嵌套 load_plugins，否则同一插件会被初始化两次。
"""

import sys
from importlib import import_module

from nonebot.log import logger

if "nonebot_plugin_l4d2_server" not in sys.modules:
    logger.debug(f"[l4] 源码入口 {__name__} file={__file__}")
    # 内层是一个完整插件，不能把 commands、api 等分别扫描为子插件。
    _plugin = import_module(".nonebot_plugin_l4d2_server", __name__)
    __plugin_meta__ = _plugin.__plugin_meta__

"""Plugin configuration model.

Pure config schema + ConfigManager; data layout / migration lives in
``services/migrate.py``.
"""

from __future__ import annotations

from pathlib import Path
from typing import List  # noqa: F401

from nonebot import get_plugin_config
from nonebot.adapters.onebot.v11 import GROUP_ADMIN, GROUP_MEMBER, GROUP_OWNER
from nonebot.log import logger
from nonebot.permission import SUPERUSER, Permission
from pydantic import BaseModel, Field, field_validator


class ConfigModel(BaseModel):
    """User-tunable configuration."""

    l4_enable: bool = Field(default=True, description="是否全局启用求生功能")
    l4_image: bool = Field(default=True, description="是否启用图片")
    l4_connect: bool = Field(default=True, description="是否在查服命令后加入connect ip")
    l4_players: int = Field(default=4, ge=1, description="查询总图时展示的用户数量")
    l4_style: str = Field(default="default", description="图片风格")
    l4_font: str = Field(default="", description="字体文件路径")
    l4_show_ip: bool = Field(
        default=True,
        description="单服务器查询时是否展示ip直连地址",
    )
    l4_local: List[str] = Field(default=[], description="本地服务器路径列表")
    l4_map_aliases: dict[str, str] = Field(
        default_factory=dict,
        description="地图代码或战役前缀对应中文名",
    )
    l4_map_index: int = Field(default=0, description="地图索引")
    l4_permission: int = Field(
        default=1,
        ge=1,
        le=4,
        description="上传地图权限",
    )
    l4_dns_timeout: float = Field(
        default=1.5,
        gt=0,
        le=10,
        description="整组单次 DNS 解析超时秒数，失败最多再试一次",
    )
    l4_single_dns_timeout: float = Field(
        default=6.0,
        gt=0,
        le=30,
        description="单服和后台预解析每次等待系统解析的秒数，最多两次",
    )
    l4_dns_ttl: int = Field(
        default=600,
        ge=0,
        le=3600,
        description="域名正缓存秒数，0 仅在批内合并",
    )
    l4_group_timeout: float = Field(
        default=10,
        gt=0,
        le=120,
        description="每组状态和玩家查询的总预算秒数，不含渲染和发送",
    )
    l4_list_player_limit: int = Field(
        default=50,
        ge=0,
        description="超过此服数的列表不请求玩家名，0 始终只查人数",
    )
    l4_stale_ttl: int = Field(
        default=90,
        ge=0,
        description="单服或整组无响应时允许带时间标记的上次结果，0 关闭",
    )
    l4_warm_groups: list[str] = Field(
        default_factory=list,
        description="主动预热的服组名，默认关闭",
    )
    l4_warm_interval: int = Field(default=30, ge=15, description="预热检查间隔秒数")
    l4_simple_list: bool = Field(default=False, description="组列表直接使用简易 PIL 图")
    l4_a2s_concurrency: int = Field(
        default=8,
        ge=0,
        le=64,
        description="A2S 并发上限；0=不限（旧版行为：所有服一次性 asyncio.gather），"
        "其他值走 asyncio.Semaphore 节流",
    )
    l4_a2s_timeout: float = Field(default=2.5, gt=0, description="A2S 单次超时秒")
    l4_a2s_probe_timeout: float = Field(
        default=1.0,
        ge=0,
        description="A2S 首轮探测超时秒；0=关闭两轮探测，退回一次性 l4_a2s_timeout。"
        "在线服的 ainfo 实测 p90 < 70ms，1 秒足够；死服不必等满 2.5 秒",
    )
    l4_a2s_probe_passes: int = Field(
        default=2,
        ge=1,
        le=3,
        description="A2S 探测轮数；第 1 轮用 l4_a2s_probe_timeout 扫全部，"
        "只重试失败的服，最多两轮，旧配置 3 按 2 处理"
        "（67 台实测 2 轮 2.2 秒，单轮 1 秒会漏 1-8 台）",
    )
    l4_a2s_probe_concurrency: int = Field(
        default=16,
        ge=1,
        le=64,
        description="A2S 探测阶段的并发上限；与 l4_a2s_concurrency 分开，"
        "因为探测超时只有 1 秒，并发 16 实测最稳（24 以上开始丢包）。"
        "整组 67 台在并发 8 下是 4.2 秒，并发 16 下 2.2 秒",
    )
    l4_a2s_negative_ttl: int = Field(
        default=20,
        ge=0,
        description="离线服务器负缓存秒；探测失败的服在这段时间内直接跳过，"
        "不再白等超时。0=不启用。上线后最长需要这么久才会重新被查到",
    )
    l4_a2s_cache_ttl: int = Field(
        default=25,
        ge=0,
        description="A2S 结果缓存秒；0=不缓存",
    )
    l4_favorite_check_interval: int = Field(
        default=300,
        ge=0,
        description="收藏巡检间隔秒；0=不注册后台巡检，只在收到查服指令时请求"
        "（上下线 / 人数阈值 / 地图变化通知会一并失效）",
    )
    l4_favorite_player_delta: int = Field(
        default=5,
        ge=1,
        description="玩家数变化超过此值才推送",
    )
    l4_workshop_concurrency: int = Field(
        default=3,
        ge=1,
        le=8,
        description="创意工坊并发下载数",
    )
    l4_render_engine: str = Field(
        default="litehtml",
        description="服务器列表出图后端：auto / litehtml / playwright。"
        "litehtml 是内置的本地渲染（nonebot-plugin-htmlkit），无外部依赖，"
        "但在部分旧发行版上 CSS 支持不一致（状态胶囊丢失、地图名右移、emoji 变方块）；"
        "playwright 用 nonebot-plugin-htmlrender + Chromium，排版与浏览器完全一致，"
        "但需要另外装 htmlrender、playwright 和 chromium（约 150MB，"
        "老发行版常因缺 libnss3/libatk/libgbm 装不上），每图多 1-3s。"
        "auto=装了 htmlrender 就用 playwright，否则 litehtml；"
        "显式写 playwright 但依赖缺失时打 warning 并退回 litehtml",
    )
    l4_render_timeout: float = Field(
        default=5.0,
        gt=0,
        description="单页出图硬上限秒（litehtml / playwright 都适用）；超时/失败/"
        "空字节时该页（及同次查询后续各页）改用纯 PIL 简易图",
    )
    l4_jpeg_quality: int = Field(
        default=82,
        ge=40,
        le=95,
        description="服务器列表 JPEG 质量；降低可减小图片体积、加快上传，"
        "82 在文字边缘清晰度与体积之间较均衡",
    )
    l4_render_cache_ttl: int = Field(
        default=15,
        ge=0,
        description="出图结果缓存秒；0=不缓存。开启后服务器状态未变化（HTML 相同）"
        "的重复查询直接复用图片，配合 l4_a2s_cache_ttl 可省掉整轮渲染",
    )
    l4_text_page_size: int = Field(
        default=15,
        ge=1,
        le=100,
        description="全服及玩家查询每页条数",
    )
    l4_compact_page_size: int = Field(
        default=128,
        ge=0,
        le=128,
        description="超过普通页容量后改用双栏总览，每页最多台数。0 关闭",
    )
    l4_image_page_size: int = Field(
        default=30,
        ge=1,
        le=200,
        description="普通详情图每页容量，超出后优先使用双栏总览。"
        "单张长图太高会明显变慢、更占内存（litehtml 是整张位图渲染）",
    )
    l4_name_strip_pattern: str = Field(
        default=r"^Anne云服#\d+",
        description="组列表里显示服务器名时去掉的前缀（正则）。默认只匹配 Anne 云服，"
        "把 Anne云服#57[普通药役] 显示成 [普通药役]（卡片前已有「云57:」），"
        "其他服务器名不受影响；只去 Anne云服 保留编号可设 ^Anne云服；留空不处理",
    )
    l4_block_keywords: List[str] = Field(
        default=[],
        description="屏蔽关键词（正则，不区分大小写）：服务器名命中则整台隐藏，"
        "玩家名命中只隐藏该玩家。.env 里写 JSON 列表，"
        '如 L4_BLOCK_KEYWORDS=\'["广告", "外挂"]\'',
    )
    l4_block_builtin_words: bool = Field(
        default=False,
        description="启用内置中文敏感词库（konsheng/Sensitive-lexicon 精选分类，约 2100 词，"
        "MIT）：服务器名 / 玩家名里命中的词替换成 *，不隐藏；"
        "<data_dir>/block_words/*.txt 里的词表（每行一个词）总会加载",
    )
    l4_history_interval: int = Field(
        default=3600,
        ge=0,
        description="A2S 历史记录周期秒；0=不注册后台巡检，只在收到查服指令时请求"
        "（热力图随之没有数据）。默认 1 小时：服务器状态以小时为粒度变化，"
        "5 分钟一次只是给热力图堆样本，代价却是每轮都要为离线服等满超时",
    )
    l4_history_retention_days: int = Field(
        default=30,
        ge=1,
        description="A2S 历史保留天数；启动时清理过期记录",
    )
    l4_history_dead_retry_max: int = Field(
        default=7200,
        ge=0,
        description="历史巡检里离线服的最长重试间隔秒；从 l4_history_interval 起步"
        "翻倍封顶此值。0=关闭退避，每轮都查（103 台里有 48 台永久离线时，"
        "每轮白等十几秒）",
    )
    l4_history_hot_interval: int = Field(
        default=300,
        ge=0,
        description="「热服」加密采样周期秒；0=关闭（只在 l4_history_interval 那一刻采样）。"
        "热服 = l4_history_hot_window 内出现过玩家的服。整组巡检把周期拉到 1 小时后，"
        "热力图会变得很稀，本项让「最近确实有人」的服保持 5 分钟级采样，"
        "而 48 台永久死服照旧按退避跳过",
    )
    l4_history_hot_window: int = Field(
        default=7200,
        ge=0,
        description="判定「热服」的回看窗口秒；l4_history_hot_window 内出现过玩家的服"
        "参与加密采样。0=关闭加密采样（等价 l4_history_hot_interval=0）",
    )
    l4_friend_interval: int = Field(
        default=120,
        ge=0,
        description="有订阅时找人间隔秒数，0 关闭",
    )
    l4_wait_interval: int = Field(
        default=30,
        ge=0,
        description="等位检查间隔秒数，0 关闭",
    )
    l4_wait_ttl: int = Field(default=3600, ge=60, description="等位有效秒数")
    l4_wait_max: int = Field(default=200, ge=1, description="等位登记上限")
    l4_watch_interval: int = Field(
        default=180,
        ge=0,
        description="服务器恢复提醒的复查周期秒；0=关闭该功能（查离线服不再自动"
        "登记）。用户在群里查一台离线服时才会登记，恢复后 @ 当时查询的人",
    )
    l4_watch_ttl: int = Field(
        default=86400,
        ge=0,
        description="恢复提醒的有效期秒；超过这个时间还没恢复就丢弃，避免一台永久"
        "死服一直占着名单。0=不过期",
    )
    l4_watch_max: int = Field(
        default=200,
        ge=0,
        description="恢复提醒名单上限条数；超过时丢弃最早登记的一条。0=不限",
    )
    l4_image_max_servers: int = Field(
        default=0,
        ge=0,
        description="图片出图硬上限：一次查询要显示的服务器数超过此值直接回提示，"
        "不出图。0=不限（默认，按熔断逻辑失败后走文字）。"
        "轻量服务器（2C2G）建议显式设 15-20。",
    )

    @field_validator("l4_players")
    @classmethod
    def validate_players(cls, v):
        if v < 1:
            v = 1
            logger.warning("玩家数量必须大于0, 默认设置为1")
        return v

    @field_validator("l4_local", mode="before")
    @classmethod
    def validate_local_paths(cls, v):
        if not isinstance(v, list):
            return v
        validated: list[str] = []
        for path in v:
            if not (Path(path) / "steam_appid.txt").exists():
                # 软警告：缺少 steam_appid.txt 的路径会被跳过，不阻塞插件加载。
                logger.warning(
                    f"l4_local 路径 {path} 下缺少 steam_appid.txt，已忽略",
                )
                continue
            validated.append(str(Path(path).resolve()))
        return validated

    @property
    def l4_permission_set(self) -> Permission:
        permissions = {
            1: SUPERUSER,
            2: SUPERUSER | GROUP_OWNER,
            3: SUPERUSER | GROUP_OWNER | GROUP_ADMIN,
            4: SUPERUSER | GROUP_OWNER | GROUP_ADMIN | GROUP_MEMBER,
        }
        return permissions[self.l4_permission]

    @property
    def data_dir(self) -> Path:
        """数据根目录：``<cwd>/data/nonebot_plugin_l4d2_server/``。"""
        from .services.path_resolver import data_dir as resolve

        return resolve()


config = get_plugin_config(ConfigModel)


class ConfigManager:
    """Runtime config toggle helpers."""

    def __init__(self) -> None:
        self._config = config

    def update_image_config(self, enabled: bool) -> None:
        self._config.l4_image = enabled

    def update_style_config(self, style: str) -> None:
        if not isinstance(style, str):
            raise TypeError("style必须是字符串")
        self._config.l4_style = style


config_manager = ConfigManager()

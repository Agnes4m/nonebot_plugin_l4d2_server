"""Translate identifiers only. Keep server-provided labels intact."""

import re

from ..config import config

CAMPAIGNS = (
    "死亡中心",
    "黑色狂欢节",
    "沼泽激战",
    "暴风骤雨",
    "教区",
    "消逝",
    "牺牲",
    "毫不留情",
    "坠机险途",
    "死亡丧钟",
    "寂静时分",
    "血腥收获",
    "刺骨寒溪",
    "最后一刻",
)
CUSTOM = {
    "l4d2_dbd2dc": "黎明前的死亡",
    "bts": "重返校园",
    "l4d2_city17": "城市17",
    "city17": "城市17",
    "l4d2_darkwood": "黑暗森林",
    "l4d2_ihm": "我讨厌山",
    "ihm": "我讨厌山",
    "yama": "山",
    "l4d2_yama": "山",
    "l4d2_diescraper": "死亡摩天楼",
}


def map_label(raw: str) -> str:
    if not raw:
        return raw
    key = raw.lower().rsplit("/", 1)[-1].removesuffix(".bsp")
    if key in config.l4_map_aliases:
        return config.l4_map_aliases[key]
    match = re.fullmatch(r"c(\d{1,2})m(\d{1,2})(?:_.*)?", key)
    if match and 1 <= int(match[1]) <= len(CAMPAIGNS):
        return f"{CAMPAIGNS[int(match[1]) - 1]} · 第{int(match[2])}章"
    for aliases in (config.l4_map_aliases, CUSTOM):
        for prefix, name in aliases.items():
            if not key.startswith(prefix):
                continue
            suffix = key[len(prefix) :]
            if not suffix:
                return name
            chapter = re.fullmatch(r"_?m?(\d{1,2})(?:_.*)?", suffix)
            if chapter:
                return f"{name} · 第{int(chapter[1])}章"
    return raw

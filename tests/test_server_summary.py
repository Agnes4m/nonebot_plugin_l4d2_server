"""Check the server list without requiring either screenshot backend."""

from pathlib import Path

from jinja2 import Environment, FileSystemLoader


def test_page_summary_and_occupancy():
    templates = Path(__file__).resolve().parents[1] / "nonebot_plugin_l4d2_server" / "render" / "templates"
    env = Environment(loader=FileSystemLoader(templates), autoescape=True)
    env.filters["clip"] = lambda value, length: value[:length]
    template = env.get_template("normal.html")
    servers = [
        {"server": {"player_count": count, "max_players": capacity}, "player": []}
        for count, capacity in [(2, 4), (5, 4), (0, 0), (0, 8)]
    ]
    html = template.render(servers=servers, max_count=0, offline_ids=["9"])
    assert "本页在线 4 台　玩家 7/16 人" in html
    assert html.count('class="occupancy"') == 3
    assert 'style="width: 50%"' in html
    assert 'at-capacity" style="width: 100%"' in html
    assert 'style="width: 0%"' in html
    assert "page-summary" not in template.render(servers=[], offline_ids=["9"])

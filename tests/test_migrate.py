"""Tests for the legacy layout migration."""

from __future__ import annotations

import json

from nonebot_plugin_l4d2_server.services import migrate as migrate_mod


def test_split_server_data_into_per_tag(data_dir):
    primary = data_dir
    (primary / "l4d2.json").write_text(
        json.dumps(
            {
                "呆子": [
                    {"id": "1", "ip": "1.2.3.4:27015"},
                    {"id": "2", "ip": "1.2.3.4:27016"},
                ],
                "新呆子": ["5.6.7.8:27015", "5.6.7.8:27016"],
            },
        ),
        encoding="utf-8",
    )

    migrate_mod.migrate_legacy_layout()

    assert (primary / "呆子.json").is_file()
    assert (primary / "新呆子.json").is_file()
    assert not (primary / "l4d2.json").is_file()
    assert (primary / "l4d2.json.bak").is_file()


def test_url_map_merged_into_pages(data_dir):
    primary = data_dir
    (primary / "l4d2.json").write_text(
        json.dumps(
            {"cloud": "https://example.com/sb", "other": "https://x.test/"},
        ),
        encoding="utf-8",
    )

    expected_pages_path = primary / "sb_pages.json"

    migrate_mod.migrate_legacy_layout()

    assert expected_pages_path.is_file()
    assert not (primary / "l4d2.json").is_file()
    pages = json.loads(expected_pages_path.read_text("utf-8"))
    assert pages == {"cloud": "https://example.com/sb", "other": "https://x.test/"}


def test_legacy_subdir_migrated_up(data_dir):
    primary = data_dir
    legacy = primary / "l4d2"
    legacy.mkdir(parents=True)
    (legacy / "group.json").write_text(
        json.dumps({"group": [{"id": "1", "ip": "1.1.1.1:27015"}]}),
        encoding="utf-8",
    )

    migrate_mod.migrate_legacy_layout()

    assert (primary / "group.json").is_file()
    assert not legacy.exists()


def test_idempotent(data_dir):
    primary = data_dir
    (primary / "l4d2.json").write_text(
        json.dumps({"a": [{"ip": "1.1.1.1:27015"}]}),
        encoding="utf-8",
    )
    migrate_mod.migrate_legacy_layout()
    migrate_mod.migrate_legacy_layout()
    assert (primary / "a.json").is_file()
    assert not (primary / "l4d2.json").exists()

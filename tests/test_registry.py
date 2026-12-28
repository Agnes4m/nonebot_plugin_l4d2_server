"""Tests for the ServerRegistry class and entry normalization."""

from __future__ import annotations

import asyncio
import json

from nonebot_plugin_l4d2_server.registry import ServerRegistry, _normalize_server_entry


def test_normalize_string_entry():
    """A plain ``"ip:port"`` string becomes a normalized dict."""
    out = _normalize_server_entry("1.2.3.4:27015", 1)
    assert out == {
        "id": "1",
        "ip": "1.2.3.4:27015",
        "host": "1.2.3.4",
        "port": 27015,
    }


def test_normalize_dict_entry_with_id():
    out = _normalize_server_entry({"id": "5", "ip": "5.6.7.8:27016"}, 2)
    assert out["id"] == "5"
    assert out["host"] == "5.6.7.8"
    assert out["port"] == 27016


def test_normalize_dict_entry_without_id():
    out = _normalize_server_entry({"ip": "9.9.9.9:27017"}, 3)
    assert out["id"] == "3"


def test_normalize_host_only_entry():
    """Host-only dict gets ``ip`` filled in with the default port."""
    out = _normalize_server_entry({"host": "9.9.9.9"}, 1)
    assert out["ip"] == "9.9.9.9:20715"
    assert out["host"] == "9.9.9.9"


def test_normalize_invalid_type_returns_none():
    assert _normalize_server_entry(None, 1) is None
    assert _normalize_server_entry(42, 2) is None


def test_normalize_empty_string_returns_none():
    assert _normalize_server_entry("", 1) is None
    assert _normalize_server_entry("   ", 2) is None


def test_registry_load_all_with_tempdir(data_dir):
    """End-to-end: write JSON files, load, verify state."""
    primary = data_dir
    (primary / "alpha.json").write_text(
        json.dumps(
            {"alpha": [{"id": "1", "ip": "1.1.1.1:27015"}, "2.2.2.2:27016"]},
        ),
        encoding="utf-8",
    )
    (primary / "beta.json").write_text(
        json.dumps({"beta": [{"ip": "3.3.3.3:27017"}]}),
        encoding="utf-8",
    )
    reg = ServerRegistry()
    asyncio.run(reg.load_all())
    assert {"alpha", "beta"}.issubset(reg.commands)
    alpha = reg.get("alpha")
    assert alpha is not None
    assert alpha[0]["host"] == "1.1.1.1"
    assert alpha[1]["host"] == "2.2.2.2"
    assert alpha[1]["port"] == 27016
    beta = reg.get("beta")
    assert beta[0]["ip"] == "3.3.3.3:27017"


def test_registry_set_and_remove():
    reg = ServerRegistry()
    reg.set_group("foo", [{"id": "1", "ip": "1.2.3.4:27015"}])
    assert "foo" in reg.commands
    assert reg.get("foo")[0]["host"] == "1.2.3.4"
    assert reg.remove_group("foo") is True
    assert reg.remove_group("foo") is False
    assert "foo" not in reg.commands
    assert reg.get("foo") is None


def test_registry_add_command_only():
    """``anne`` alias registers without any server entries."""
    reg = ServerRegistry()
    reg.add_command("anne")
    assert "anne" in reg.commands
    assert reg.get("anne") is None


def test_registry_load_all_empty(data_dir):
    assert not list(data_dir.iterdir())
    reg = ServerRegistry()
    asyncio.run(reg.load_all())
    assert reg.commands == set()
    assert reg.group_names == []

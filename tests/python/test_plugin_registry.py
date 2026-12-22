# SPDX-License-Identifier: GPL-3.0-or-later
"""W11.7: plugin registry with hashes, enable flags and uninstall."""
import json

import pytest

from kimbim import app_bridge as b
from kimbim import documents


@pytest.fixture
def plugins_dir(tmp_path, monkeypatch):
    root = tmp_path / "plugins"
    monkeypatch.setattr(documents, "_plugin_root", root)
    return root


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


def test_install_verify_disable_and_uninstall(plugins_dir, tmp_path):
    source = tmp_path / "hello.py"
    source.write_text("def register(api):\n    api.PLUGIN_HELLO = True\n", encoding="utf-8")
    installed = call("install_plugin", str(source), "hello", "1.2", json.dumps(["read_model"]))
    assert installed["ok"], installed
    assert installed["sha256"]
    listed = call("plugin_registry")["plugins"]
    assert listed[0] == {**listed[0], "name": "hello", "version": "1.2",
                         "permissions": ["read_model"], "enabled": True, "verified": True}
    assert call("verify_plugins")["ok"]
    # a changed file fails the hash check
    (plugins_dir / "hello.py").write_text("# changed\n", encoding="utf-8")
    checked = call("verify_plugins")
    assert not checked["ok"] and "hello" in checked["errors"][0]
    assert not call("set_plugin_enabled", "missing", "false")["ok"]
    assert not call("install_plugin", str(tmp_path / "absent.py"))["ok"]


def test_a_disabled_plugin_does_not_load(plugins_dir, tmp_path):
    source = tmp_path / "flag.py"
    source.write_text("def register(api):\n    api.PLUGIN_FLAG = True\n", encoding="utf-8")
    assert call("install_plugin", str(source), "flag") ["ok"]
    assert call("load_plugins")["plugins"]  # loaded while enabled
    assert call("set_plugin_enabled", "flag", "false")["ok"]
    assert call("load_plugins")["plugins"] == []
    assert call("uninstall_plugin", "flag")["ok"]
    assert call("plugin_registry")["plugins"] == []

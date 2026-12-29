# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared pytest fixtures. Model builders live in kimbim.testing (also used by the app self-test)."""
import os
import socket
import subprocess
import time
import urllib.request
from pathlib import Path

import pytest

from kimbim.testing import build_model  # noqa: F401  (re-exported for test modules)

# Cargo writes kimbim-live.exe on Windows; without the suffix every relay test skipped.
LIVE_BINARY = Path(__file__).resolve().parents[2] / "target" / "debug" / (
    "kimbim-live.exe" if os.name == "nt" else "kimbim-live"
)


def free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


@pytest.fixture()
def live_server():
    """The real relay binary on a free port. Skipped until `cargo build -p kimbim-live` runs."""
    if not LIVE_BINARY.exists():
        pytest.skip("build kimbim-live first (`pixi run live-build`)")
    port = free_port()
    env = {**os.environ, "LIVE_DEV_TOKEN": "test", "LIVE_ADDR": f"127.0.0.1:{port}"}
    process = subprocess.Popen(
        [str(LIVE_BINARY)],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                with urllib.request.urlopen(f"{base}/health", timeout=0.5) as response:
                    if response.status == 200:
                        break
            except OSError:
                time.sleep(0.05)
        else:
            raise AssertionError("kimbim-live did not start")
        yield base
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()


@pytest.fixture
def model():
    return build_model()


def pytest_configure(config):
    """`KIMBIM_TEST_SCHEMA=IFC4X3 pytest` runs the suite with every project made by `authoring.new_project` (the
    app's New project, the bridge, make_house's sample house) in that schema (D241, docs/02). Synthetic record
    fixtures (`build_model`) keep the schema they ask for: their hashes are pinned per schema, and
    test_records round-trips IFC4X3 records itself. Unset, projects are IFC4 as the app makes them."""
    import os

    # Messages are asserted in English: the user's app language (the real preferences file) must not leak in;
    # a test that wants Spanish sets KIMBIM_LANG itself.
    os.environ.setdefault("KIMBIM_LANG", "en")
    schema = os.environ.get("KIMBIM_TEST_SCHEMA", "")
    if not schema:
        return
    os.environ.setdefault("KIMBIM_HOUSE_SCHEMA", schema)
    import functools

    from kimbim import authoring

    original = authoring.new_project
    forced = schema

    @functools.wraps(original)
    def new_project(name: str = "", schema: str = "") -> str:
        return original(name, schema or forced)

    authoring.new_project = new_project

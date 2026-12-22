# SPDX-License-Identifier: GPL-3.0-or-later
"""W14.1: the 1M benchmark reuses the 100k fixture and reports the expected object count."""
import importlib.util
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_default_model_path_follows_the_object_count():
    bench = load("bench_100k")
    assert bench.default_ifc(100_000).name == "synth-100000.ifc"
    assert bench.default_ifc(1_000_000).name == "synth-1000000.ifc"


def test_the_clis_accept_the_object_count():
    for script in ("make_bench_100k", "bench_100k"):
        result = subprocess.run([sys.executable, str(ROOT / "tools" / f"{script}.py"), "--help"],
                                capture_output=True, text=True, timeout=60)
        assert result.returncode == 0, result.stderr
        assert "--objects" in result.stdout

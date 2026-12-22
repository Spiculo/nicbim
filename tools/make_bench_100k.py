# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate the synthetic bench model used by the release benchmarks (tools/bench_100k.py).

It reuses the S2 spike's generator (walls on a grid, 10% with openings) without psutil. The default
is the 100k release gate; `--objects 1000000` makes the 1M fixture (W14.1).

    pixi run bench-model          # 100k
    pixi run bench-model-1m       # 1M
"""
from __future__ import annotations

import argparse
import importlib.util
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SPIKE = ROOT / "spikes" / "s2_geometry" / "geom_bench.py"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--objects", type=int, default=100_000,
                        help="number of walls (default 100000; 1000000 for the 1M fixture)")
    args = parser.parse_args()
    if args.objects < 1:
        parser.error("--objects must be positive")
    spec = importlib.util.spec_from_file_location("kimbim_geom_bench", SPIKE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    path = module.synth(args.objects)
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Parse every Verilog design into a DFG once and cache it as JSON, so training
does not re-run the Verilog front end each time.

    python scripts/build_dfgs.py --data-root data/TJ-RTL --out data/dfg_cache.json
"""
from __future__ import annotations
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from gnn4tj.dataset import build_samples, save_cache


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-root", default="data/TJ-RTL")
    ap.add_argument("--out", default="data/dfg_cache.json")
    args = ap.parse_args()

    samples = build_samples(args.data_root)
    save_cache(samples, args.out)

    n_free = sum(s["cls"] == "TjFree" for s in samples)
    n_tj = sum(s["cls"] == "TjIn" for s in samples)
    tot_nodes = sum(len(s["nodes"]) for s in samples)
    print(f"Built {len(samples)} DFGs "
          f"({n_free} Trojan-free, {n_tj} Trojan-inserted), "
          f"{tot_nodes} nodes total -> {args.out}")


if __name__ == "__main__":
    main()

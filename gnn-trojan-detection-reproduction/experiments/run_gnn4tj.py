#!/usr/bin/env python3
"""Reproduce GNN4TJ's core claim: a GNN over the DFG detects Hardware Trojans
*without a golden reference* and generalises to designs it never saw in training.

Headline evaluation: **leave-one-design-out cross-validation** (LOOCV). Each of
the N designs is, in turn, the single held-out (unseen) test case while the GNN
trains on the other N-1; we pool the N predictions into one confusion matrix.
This is the standard, low-variance estimator for a small design set and matches
the paper's "detect unknown HTs" setting exactly. LOOCV is repeated over several
seeds (training is stochastic) and reported as mean ± std.

A coarser k-fold CV is also available (--kfold K) for a faster run.

    python experiments/run_gnn4tj.py --repeats 3 --epochs 100         # LOOCV
    python experiments/run_gnn4tj.py --kfold 5 --repeats 3 --epochs 100
"""
from __future__ import annotations
import argparse
import json
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from gnn4tj import dataset as D
from gnn4tj.train import Config, train_model, predict, metrics

KEYS = ["accuracy", "precision", "recall", "f1"]


def get_samples(args):
    if args.cache and os.path.exists(args.cache):
        return D.load_cache(args.cache)
    samples = D.build_samples(args.data_root)
    if args.cache:
        D.save_cache(samples, args.cache)
    return samples


def _folds(labels, args, seed):
    """Yield (train_idx, test_idx). LOOCV unless --kfold K is given."""
    n = len(labels)
    if args.kfold:
        yield from D.stratified_folds(labels, args.kfold, seed=seed)
    else:
        for i in range(n):
            yield [j for j in range(n) if j != i], [i]


def evaluate(samples, vocab, cfg, args):
    labels = [s["label"] for s in samples]
    per_seed = []
    for r in range(args.repeats):
        c = Config(**{**cfg.__dict__, "seed": cfg.seed + r})
        y_true, y_pred = [], []
        for train_idx, test_idx in _folds(labels, args, seed=c.seed):
            model = train_model([samples[i] for i in train_idx], vocab, c)
            preds = predict(model, [samples[i] for i in test_idx], vocab)
            y_true += [labels[i] for i in test_idx]
            y_pred += preds
        per_seed.append(metrics(y_true, y_pred))
    summary = {k: {"mean": float(np.mean([m[k] for m in per_seed])),
                   "std": float(np.std([m[k] for m in per_seed]))} for k in KEYS}
    # pooled confusion from the first seed (for a concrete example)
    return summary, per_seed


def main():
    ap = argparse.ArgumentParser(description="Reproduce GNN4TJ HT detection.")
    ap.add_argument("--data-root", default="data/TJ-RTL")
    ap.add_argument("--cache", default="data/dfg_cache.json")
    ap.add_argument("--kfold", type=int, default=0,
                    help="use stratified K-fold instead of leave-one-out")
    ap.add_argument("--repeats", type=int, default=3, help="random seeds to average")
    ap.add_argument("--epochs", type=int, default=100)
    ap.add_argument("--hidden", type=int, default=200)
    ap.add_argument("--num-layer", type=int, default=2)
    ap.add_argument("--dropout", type=float, default=0.5)
    ap.add_argument("--lr", type=float, default=0.001)
    ap.add_argument("--readout", default="max", choices=["max", "mean", "meanmax"])
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    cfg = Config(learning_rate=args.lr, epochs=args.epochs, hidden=args.hidden,
                 dropout=args.dropout, num_layer=args.num_layer,
                 readout=args.readout, seed=args.seed)

    samples = get_samples(args)
    vocab = D.build_vocab(samples)
    n_free = sum(s["label"] == D.NON_TROJAN for s in samples)
    n_tj = sum(s["label"] == D.TROJAN for s in samples)
    scheme = f"{args.kfold}-fold CV" if args.kfold else "leave-one-design-out CV"
    print(f"{len(samples)} designs ({n_free} free, {n_tj} trojan), "
          f"vocab={len(vocab)}, {scheme}, {args.repeats} seeds, "
          f"epochs={args.epochs}, hidden={args.hidden}, readout={args.readout}")

    t0 = time.time()
    summary, per_seed = evaluate(samples, vocab, cfg, args)
    dt = time.time() - t0

    report = {
        "config": vars(args),
        "dataset": {"n_designs": len(samples), "n_free": n_free,
                    "n_trojan": n_tj, "vocab_size": len(vocab)},
        "evaluation": scheme,
        "repeats": args.repeats,
        "summary": summary,
        "per_seed": per_seed,
        "runtime_s": round(dt, 1),
    }
    os.makedirs("results", exist_ok=True)
    with open("results/results.json", "w") as f:
        json.dump(report, f, indent=2)
    _write_md(report)

    print(f"\n{scheme} ({args.repeats} seeds), detecting UNSEEN designs:")
    for k in KEYS:
        print(f"  {k:9} {summary[k]['mean']*100:5.1f}% ± {summary[k]['std']*100:.1f}")
    ex = per_seed[0]
    print(f"example confusion (seed {args.seed}): "
          f"TP={ex['tp']} FP={ex['fp']} FN={ex['fn']} TN={ex['tn']} "
          f"-> caught {ex['tp']}/{ex['tp']+ex['fn']} trojans")
    print(f"[{dt:.1f}s]  wrote results/results.json and results/results.md")


def _write_md(report):
    s = report["summary"]
    ex = report["per_seed"][0]
    d = report["dataset"]
    c = report["config"]
    L = ["# GNN4TJ reproduction results", "",
         f"Dataset: {d['n_designs']} RTL designs ({d['n_free']} Trojan-free, "
         f"{d['n_trojan']} Trojan-inserted); node-type vocabulary = {d['vocab_size']}.", "",
         f"Model: {c['num_layer']}-layer GCN, hidden {c['hidden']}, dropout "
         f"{c['dropout']}, {c['readout']} readout, {c['epochs']} epochs, lr {c['lr']}.", "",
         f"Evaluation: **{report['evaluation']}**, averaged over {report['repeats']} "
         f"seeds. Every design is held out as an unseen test case; no golden "
         f"reference is provided at inference.", "",
         "| Metric | Mean | Std |", "|---|---|---|"]
    for k in KEYS:
        L.append(f"| {k} | {s[k]['mean']*100:.1f}% | {s[k]['std']*100:.1f} |")
    L += ["", "Positive class = Trojan; **recall = Trojan true-positive rate** "
          "(the paper's headline metric, ~97% at RTL).", "",
          f"Example pooled confusion (seed {c['seed']}): "
          f"TP={ex['tp']} FP={ex['fp']} FN={ex['fn']} TN={ex['tn']} "
          f"— caught {ex['tp']}/{ex['tp']+ex['fn']} Trojan designs, "
          f"{ex['tn']}/{ex['tn']+ex['fp']} clean designs correct.", ""]
    with open("results/results.md", "w") as f:
        f.write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()

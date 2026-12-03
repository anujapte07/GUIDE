"""Dataset assembly: Verilog designs -> cached DFGs -> tensors for the GNN.

Labels follow the paper: a Trojan-free design is class 0 (NON_TROJAN) and a
Trojan-inserted design is class 1 (TROJAN). Node *type* is the only feature
(one-hot over the type vocabulary learned across the dataset); the GNN is
expected to learn the circuit's behaviour from structure alone.

The dataset is a folder with two subfolders, TjFree/ and TjIn/, each containing
one subfolder per design with that design's .v files. To reproduce on the full
expanded TrustHub dataset (or to plug in a private/commercial design set), point
`root` at a folder with the same TjFree/TjIn layout -- nothing else changes.
"""
from __future__ import annotations
import glob
import json
import os

import numpy as np

from gnn4tj.dfg import design_to_graph

TJFREE, TJIN = "TjFree", "TjIn"
NON_TROJAN, TROJAN = 0, 1


def build_samples(root: str):
    """Parse every design under root into a DFG. Returns a list of dicts."""
    samples = []
    for cls, label in [(TJFREE, NON_TROJAN), (TJIN, TROJAN)]:
        for d in sorted(glob.glob(os.path.join(root, cls, "*/"))):
            name = os.path.basename(d.rstrip("/"))
            g = design_to_graph(d, name)
            samples.append({
                "name": name,
                "cls": cls,
                "label": label,
                "nodes": g.nodes,
                "edges": g.edges,
            })
    return samples


def save_cache(samples, path):
    with open(path, "w") as f:
        json.dump(samples, f)


def load_cache(path):
    with open(path) as f:
        return json.load(f)


def build_vocab(samples):
    """Global node-type vocabulary (sorted for determinism)."""
    vocab = set()
    for s in samples:
        vocab.update(s["nodes"])
    vocab = sorted(vocab)
    return {lbl: i for i, lbl in enumerate(vocab)}


def featurize(sample, vocab):
    """Return (X, edge_index) as numpy arrays.

    X          : float32 [N, F] one-hot node-type features
    edge_index : int64  [2, E]  directed data-flow edges (src, dst)
    Unknown labels (not in vocab) map to an all-zero feature row.
    """
    nodes = sample["nodes"]
    N, F = len(nodes), len(vocab)
    X = np.zeros((N, F), dtype=np.float32)
    for i, lbl in enumerate(nodes):
        j = vocab.get(lbl)
        if j is not None:
            X[i, j] = 1.0
    if sample["edges"]:
        edge_index = np.asarray(sample["edges"], dtype=np.int64).T
    else:
        edge_index = np.zeros((2, 0), dtype=np.int64)
    return X, edge_index


def stratified_folds(labels, k, seed=0):
    """Yield (train_idx, test_idx) for k-fold stratified CV."""
    labels = np.asarray(labels)
    rng = np.random.RandomState(seed)
    folds = [[] for _ in range(k)]
    for c in np.unique(labels):
        idx = np.where(labels == c)[0]
        rng.shuffle(idx)
        for i, t in enumerate(idx):
            folds[i % k].append(int(t))
    for i in range(k):
        test = sorted(folds[i])
        train = sorted(j for f in range(k) if f != i for j in folds[f])
        yield train, test


def stratified_split(labels, ratio=0.8, seed=0):
    """Single stratified train/test split; `ratio` is the train fraction."""
    labels = np.asarray(labels)
    rng = np.random.RandomState(seed)
    train, test = [], []
    for c in np.unique(labels):
        idx = np.where(labels == c)[0]
        rng.shuffle(idx)
        cut = max(1, int(round(ratio * len(idx))))
        train += list(idx[:cut])
        test += list(idx[cut:])
    return sorted(int(i) for i in train), sorted(int(i) for i in test)

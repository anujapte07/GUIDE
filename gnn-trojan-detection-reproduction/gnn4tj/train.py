"""Training / evaluation loop and detection metrics for GNN4TJ."""
from __future__ import annotations
from dataclasses import dataclass

import numpy as np
import torch
import torch.nn as nn

from gnn4tj.model import GNN4TJ
from gnn4tj.dataset import featurize, TROJAN


@dataclass
class Config:
    learning_rate: float = 0.001
    epochs: int = 200
    hidden: int = 200
    dropout: float = 0.5
    batch_size: int = 4
    num_layer: int = 2
    readout: str = "max"
    seed: int = 0


def _tensors(sample, vocab):
    X, ei = featurize(sample, vocab)
    return torch.from_numpy(X), torch.from_numpy(ei)


def _class_weights(labels):
    labels = np.asarray(labels)
    w = np.ones(2, dtype=np.float32)
    for c in (0, 1):
        n = max(1, int((labels == c).sum()))
        w[c] = len(labels) / (2.0 * n)
    return torch.tensor(w)


def train_model(train_samples, vocab, cfg: Config):
    torch.manual_seed(cfg.seed)
    np.random.seed(cfg.seed)
    model = GNN4TJ(in_dim=len(vocab), hidden=cfg.hidden,
                   num_layer=cfg.num_layer, dropout=cfg.dropout,
                   readout=cfg.readout)
    opt = torch.optim.Adam(model.parameters(), lr=cfg.learning_rate)
    crit = nn.CrossEntropyLoss(weight=_class_weights([s["label"] for s in train_samples]))

    cache = [(_tensors(s, vocab), s["label"]) for s in train_samples]
    order = list(range(len(cache)))
    model.train()
    for _ in range(cfg.epochs):
        np.random.shuffle(order)
        for b in range(0, len(order), cfg.batch_size):
            idx = order[b:b + cfg.batch_size]
            batch = [cache[i][0] for i in idx]
            y = torch.tensor([cache[i][1] for i in idx])
            opt.zero_grad()
            logits = model(batch)
            loss = crit(logits, y)
            loss.backward()
            opt.step()
    return model


@torch.no_grad()
def predict(model, samples, vocab):
    model.eval()
    preds = []
    for s in samples:
        logits = model([_tensors(s, vocab)])
        preds.append(int(logits.argmax(dim=1).item()))
    return preds


def metrics(y_true, y_pred):
    y_true, y_pred = np.asarray(y_true), np.asarray(y_pred)
    tp = int(((y_pred == TROJAN) & (y_true == TROJAN)).sum())
    fp = int(((y_pred == TROJAN) & (y_true != TROJAN)).sum())
    fn = int(((y_pred != TROJAN) & (y_true == TROJAN)).sum())
    tn = int(((y_pred != TROJAN) & (y_true != TROJAN)).sum())
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
    acc = (tp + tn) / max(1, len(y_true))
    return {"accuracy": acc, "precision": prec, "recall": rec, "f1": f1,
            "tp": tp, "fp": fp, "fn": fn, "tn": tn}

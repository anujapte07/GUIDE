"""GCN graph classifier (GNN4TJ), reimplemented in plain PyTorch.

Architecture follows the paper / HW2VEC's example_gnn4tj config:
  - `num_layer` graph-convolution layers (Kipf GCN propagation) of width `hidden`
  - graph-level readout (global max, per the config's readout_type) -> MLP -> 2 logits

Message passing is done with scatter-add on the edge list (symmetrised + self
loops, with the standard D^-1/2 (A+I) D^-1/2 normalisation), so even the larger
designs (a few thousand nodes) run in a few milliseconds on CPU without
materialising a dense adjacency matrix.
"""
from __future__ import annotations
import torch
import torch.nn as nn
import torch.nn.functional as F


def gcn_norm(edge_index: torch.Tensor, num_nodes: int):
    """Return (ei, norm) for Â = D^-1/2 (A + I) D^-1/2 on a symmetrised graph."""
    if edge_index.numel() == 0:
        src = dst = torch.empty(0, dtype=torch.long)
    else:
        src, dst = edge_index[0], edge_index[1]
        # symmetrise
        src, dst = torch.cat([src, dst]), torch.cat([dst, src])
    # self loops
    loops = torch.arange(num_nodes, dtype=torch.long)
    src = torch.cat([src, loops])
    dst = torch.cat([dst, loops])
    deg = torch.zeros(num_nodes, dtype=torch.float32)
    deg.index_add_(0, dst, torch.ones(dst.numel()))
    dinv = deg.pow(-0.5)
    dinv[torch.isinf(dinv)] = 0.0
    norm = dinv[src] * dinv[dst]
    return torch.stack([src, dst]), norm


class GCNLayer(nn.Module):
    def __init__(self, in_dim, out_dim):
        super().__init__()
        self.lin = nn.Linear(in_dim, out_dim, bias=True)

    def forward(self, x, ei, norm):
        x = self.lin(x)
        src, dst = ei[0], ei[1]
        out = torch.zeros_like(x)
        msg = x[src] * norm.unsqueeze(1)
        out.index_add_(0, dst, msg)
        return out


class GNN4TJ(nn.Module):
    def __init__(self, in_dim, hidden=200, num_layer=2, dropout=0.5,
                 num_classes=2, readout="max"):
        super().__init__()
        self.readout = readout
        self.dropout = dropout
        dims = [in_dim] + [hidden] * num_layer
        self.convs = nn.ModuleList(
            GCNLayer(dims[i], dims[i + 1]) for i in range(num_layer)
        )
        self.cls = nn.Sequential(
            nn.Linear(hidden, hidden), nn.ReLU(),
            nn.Dropout(dropout), nn.Linear(hidden, num_classes),
        )

    def embed(self, x, edge_index):
        ei, norm = gcn_norm(edge_index, x.size(0))
        for conv in self.convs:
            x = F.relu(conv(x, ei, norm))
            x = F.dropout(x, p=self.dropout, training=self.training)
        if self.readout == "max":
            g = x.max(dim=0).values
        elif self.readout == "mean":
            g = x.mean(dim=0)
        else:  # "meanmax"
            g = torch.cat([x.mean(dim=0), x.max(dim=0).values])
        return g

    def forward(self, batch):
        """batch: list of (X, edge_index) tensors. Returns [B, num_classes]."""
        gs = [self.embed(x, ei) for x, ei in batch]
        return self.cls(torch.stack(gs))

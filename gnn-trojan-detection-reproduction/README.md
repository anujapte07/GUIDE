# GNN4TJ — Agent-Based Reproduction

A from-scratch, CPU-only reproduction of **Hardware Trojan Detection using Graph
Neural Networks** (R. Yasaei, L. Chen, S.-Y. Yu, M. A. Al Faruque — IEEE TCAD
2022; conference version **GNN4TJ**, DATE 2021), produced with an AI coding agent
following the **LockForge** paper-to-code workflow.

This is a *reimplementation*, not a re-run of the authors' HW2VEC framework: the
Data Flow Graph is rebuilt directly from Pyverilog's dataflow analysis and the
GCN classifier is written in plain PyTorch. See
[`docs/agent_workflow.md`](docs/agent_workflow.md) for the agent-interaction log
(forethought, bottlenecks, refinements) and [`gnn4tj_BCSRP.yaml`](gnn4tj_BCSRP.yaml)
for the LockForge-style validation rubric.

## What GNN4TJ does

A Hardware Trojan (HT) is malicious logic hidden in a third-party IP core. Prior
detection often needs a *golden* (trusted) reference of the same design, which
is exactly what you don't have for untrusted 3PIP. GNN4TJ is **golden-reference-
free**: it learns what circuits *look like* from their graph structure, so it can
flag an HT in a design it has never seen before.

Pipeline:

1. **DFG extraction** — parse each Verilog design and build its **Data Flow
   Graph**: nodes are signals, operations, constants and control constructs;
   edges follow data flow (operands → operation → destination signal). The node
   *type* is the only feature — no hand-crafted Trojan signature.
2. **GNN classifier** — a GCN runs message passing over the DFG, a graph-level
   readout produces one embedding per design, and an MLP labels it **Trojan** or
   **Trojan-free**.
3. **Evaluation** — designs are held out of training (cross-validation), so the
   reported numbers measure detection of *unseen* HTs, the paper's actual claim.

## Repository layout

```
gnn4tj/
  preprocess.py   # pure-Python Verilog comment-stripper (removes the iverilog dependency)
  dfg.py          # Verilog -> Data Flow Graph (via Pyverilog dataflow analysis)
  dataset.py      # DFG caching, node-type vocabulary, features, stratified splits
  model.py        # GCN + graph readout classifier (plain PyTorch, CPU)
  train.py        # training loop + detection metrics
experiments/
  run_gnn4tj.py   # reproduce detection of unseen designs (CV) -> results/
scripts/
  build_dfgs.py   # parse all designs once and cache the DFGs
data/
  TJ-RTL/         # TrustHub RTL designs: TjFree/ (9) + TjIn/ (14)
results/          # results.json + results.md (committed experiment output)
docs/
  agent_workflow.md
gnn4tj_BCSRP.yaml # validation rubric (LockForge format)
```

## Install & run

```bash
pip install -r requirements.txt    # pyverilog, torch (CPU), numpy

# 1) parse every design into a cached DFG
python scripts/build_dfgs.py --data-root data/TJ-RTL --out data/dfg_cache.json

# 2) reproduce: detect Trojans in held-out (unseen) designs
python experiments/run_gnn4tj.py --kfold 5 --repeats 5 --epochs 60
#    (leave-one-design-out instead of k-fold: drop --kfold)
```

Outputs are written to `results/results.json` and `results/results.md`.
No GPU and no Icarus Verilog are required (see *Deviations*).

## Results

5-fold cross-validation over the 23 designs, averaged over 5 seeds (every design
is held out as an *unseen* test case; 2-layer GCN, hidden 200, 60 epochs):

| Metric | Mean | Std |
|---|---|---|
| Recall (Trojan TPR) | **88.6%** | 9.7 |
| Precision | 77.4% | 3.6 |
| F1 | 82.5% | 5.9 |
| Accuracy | 77.4% | 7.0 |

Example pooled confusion (seed 0): TP=14, FP=3, FN=0, TN=6 — **every one of the
14 Trojan designs caught**, 6/9 clean designs correct.

**The paper's core claims reproduce:**

- **Golden-reference-free detection works.** A GNN trained only on *other*
  designs flags HTs in designs it never saw, with no trusted reference — the
  paper's central contribution.
- **High recall**, the paper's headline metric (it reports ~97% at RTL). On this
  small toy subset recall averages ~89% and reaches 100% on individual runs.
- **Structure alone is enough.** The only node feature is the node *type*; the
  GNN learns to separate Trojan from clean designs from DFG structure, with no
  hand-crafted signature.
- **Recall > precision.** As in golden-reference-free detection generally, the
  model errs toward flagging (a few clean designs mislabelled) rather than
  missing Trojans — the safe direction for a detector.

Absolute percentages are lower and noisier than the paper's because this is the
small toy TrustHub subset, not the full expanded dataset (see *Deviations*); the
trends and the golden-reference-free result hold.


## Deviations from the paper (honest scope)

- **Dataset.** Uses HW2VEC's open **toy TJ-RTL** subset (9 Trojan-free + 14
  Trojan-inserted TrustHub designs). The paper's larger *expanded* DFG dataset is
  on IEEE DataPort behind a login. The loader is dataset-agnostic — any folder
  with `TjFree/` and `TjIn/` subtrees (the full expanded set, or a private design
  set) plugs in with no code change — so absolute percentages are lower and
  noisier than the paper's, but the qualitative claim reproduces.
- **Verilog front end.** Pyverilog normally shells out to Icarus Verilog
  (`iverilog`) just to strip comments; Icarus can't be installed in this
  environment. Since the benchmarks use no `` `include ``/`` `define ``,
  `gnn4tj/preprocess.py` replaces that step with a pure-Python comment stripper
  and the authentic Pyverilog dataflow analysis runs unchanged.
- **Model.** GCN + global-max readout reimplemented in plain PyTorch; the
  reference config's TopK pooling is omitted (readout is the load-bearing part
  for graph classification). 2 layers, hidden 200, dropout 0.5, lr 1e-3, as in
  HW2VEC's `example_gnn4tj.yaml`.

## Reference

R. Yasaei, L. Chen, S.-Y. Yu, M. A. Al Faruque. *Hardware Trojan Detection using
Graph Neural Networks.* IEEE Transactions on Computer-Aided Design of Integrated
Circuits and Systems, 2022. (Conf. version: *GNN4TJ*, DATE 2021.) Dataset and
reference tool: HW2VEC, https://github.com/AICPS/hw2vec (MIT License).

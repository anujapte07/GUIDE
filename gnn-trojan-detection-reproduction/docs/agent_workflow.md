# Agent-driven reproduction log

This reproduction was produced with an AI coding agent following the **LockForge**
workflow — *forethought → implementation → iterative refinement → validation* —
rather than by running the authors' original framework end-to-end. This log
records the spec that was extracted, the design decisions, the bottlenecks hit,
and how each was resolved, as the assignment requires.

## Stage 1 — Forethought (paper → spec)

Target paper: Yasaei, Chen, Yu, Al Faruque, *Hardware Trojan Detection using
Graph Neural Networks* (IEEE TCAD 2022), the journal extension of **GNN4TJ**
(DATE 2021). Extracted specification:

- **Representation.** Convert each hardware design into a **Data Flow Graph
  (DFG)**: nodes are signals, operations, constants and control constructs;
  edges follow data flow (operands → operation → destination signal). The node
  *type* is the only feature — there is no hand-crafted Trojan signature.
- **Model.** A GCN performs **graph-level classification**: Trojan (1) vs
  Trojan-free (0). Reference config (HW2VEC `example_gnn4tj.yaml`): 2 GCN layers,
  hidden 200, dropout 0.5, lr 1e-3, 200 epochs, max readout, 0.8 split ratio.
- **Key property.** **Golden-reference-free** — detection does not need a trusted
  copy of the design under test, so it must generalise to *unseen* designs.
- **Headline metric.** Recall / true-positive rate on Trojan designs (paper:
  ~97% at RTL).
- **Data.** A dataset built by expanding the TrustHub HT benchmarks.

The spec was encoded as a BCSRP rubric (`gnn4tj_BCSRP.yaml`) in the same format
LockForge uses, adapted from a logic-locking scheme to a detection paper.

## Stage 2 — Implementation

Built bottom-up so each stage could be validated before the next:
`preprocess.py` (Verilog front-end shim) → `dfg.py` (DFG construction) →
`dataset.py` (featurisation + stratified splits) → `model.py` (GCN) →
`train.py` (loop + metrics) → `experiments/run_gnn4tj.py` (driver).

Design decisions:

- **DFG from Pyverilog dataflow.** Rather than re-run the authors' HW2GRAPH, the
  DFG is rebuilt directly from Pyverilog's `VerilogDataflowAnalyzer` bind
  dictionary: each binding's RHS expression tree is walked with the generic
  `DFNode.children()` API, emitting a typed node per operator/constant/branch and
  a shared node per signal, with data-flow edges. This is a clean reimplementation
  of the paper's representation.
- **Plain-PyTorch GCN.** The GCN is implemented with scatter-add message passing
  and standard `D^-1/2 (A+I) D^-1/2` normalisation, so no torch-geometric /
  torch-scatter / GPU is needed and the few-thousand-node designs still run in
  milliseconds on CPU.

## Stage 3 — Bottlenecks and refinements

1. **Icarus Verilog unavailable (the main bottleneck).** Pyverilog shells out to
   `iverilog -E` for preprocessing. Icarus is not installable here — no apt
   package, and building from source needs `flex`/`gperf`, which apt also cannot
   provide. **Resolution:** verified the benchmarks contain **no** `` `include ``
   / `` `define `` directives, so the external preprocessor only strips comments.
   `gnn4tj/preprocess.py` monkeypatches `VerilogPreprocessor.preprocess` with a
   pure-Python, string-literal-aware comment stripper, after which the *authentic*
   Pyverilog parser and dataflow analysis run unchanged. All 23 designs then parse
   (det_1011 → 44 nodes … PIC16F84 → 3474 nodes).

2. **Full expanded dataset gated.** The paper's larger DFG dataset lives on IEEE
   DataPort behind a login. **Resolution:** reproduce on HW2VEC's open toy
   TJ-RTL subset (9 Trojan-free + 14 Trojan-inserted TrustHub designs) and keep
   the loader dataset-agnostic — any folder with `TjFree/` and `TjIn/` subtrees
   (the full expanded set, or a private/commercial design set) drops in with no
   code change. Documented as the primary deviation.

3. **Top-module detection.** `VerilogDataflowAnalyzer` needs the top module;
   multi-module files (e.g. RS232 instantiates `u_rec`, `u_xmit`) broke a naive
   "first module" guess. **Fix:** pick the module that no other module
   instantiates (`dfg.detect_top`).

4. **Tiny, imbalanced dataset.** 23 graphs (9:14) makes a single split noisy and
   risks a reference leak if a design's Trojan-free twin lands in training.
   **Fix:** evaluate with **repeated stratified k-fold CV over designs** (every
   design is an unseen test case once per repeat) and class-weighted
   cross-entropy; report recall with mean ± std, plus one 0.8 split for a point
   comparison.

## Stage 4 — Validation

`experiments/run_gnn4tj.py` reproduces the paper's core claim: a GNN over the
DFG detects Hardware Trojans in designs held out of training, with **high recall
and no golden reference**. See `results/`. Trends match the paper; absolute
percentages differ on this smaller subset, as expected.

## Honest scope

The dataset is the toy TrustHub subset, not the paper's full expanded set;
Icarus preprocessing is replaced by comment stripping (valid here because there
are no directives); and the reference config's TopK pooling is omitted in favour
of the configured max readout (the load-bearing component for graph
classification). The DFG representation, the golden-reference-free protocol, and
the high-recall detection result all reproduce. See `gnn4tj_BCSRP.yaml` for the
full deviation list.

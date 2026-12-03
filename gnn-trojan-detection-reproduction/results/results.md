# GNN4TJ reproduction results

Dataset: 23 RTL designs (9 Trojan-free, 14 Trojan-inserted); node-type vocabulary = 24.

Model: 2-layer GCN, hidden 200, dropout 0.5, max readout, 60 epochs, lr 0.001.

Evaluation: **5-fold CV**, averaged over 5 seeds. Every design is held out as an unseen test case; no golden reference is provided at inference.

| Metric | Mean | Std |
|---|---|---|
| accuracy | 77.4% | 7.0 |
| precision | 77.4% | 3.6 |
| recall | 88.6% | 9.7 |
| f1 | 82.5% | 5.9 |

Positive class = Trojan; **recall = Trojan true-positive rate** (the paper's headline metric, ~97% at RTL).

Example pooled confusion (seed 0): TP=14 FP=3 FN=0 TN=6 — caught 14/14 Trojan designs, 6/9 clean designs correct.


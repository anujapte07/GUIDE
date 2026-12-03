"""Agent-based reproduction of 'Hardware Trojan Detection using Graph Neural
Networks' (Yasaei et al., IEEE TCAD 2022 / GNN4TJ, DATE 2021).

Pipeline: Verilog RTL -> Data Flow Graph (DFG) -> GCN graph classifier
(Trojan vs Trojan-free), golden-reference-free.
"""
__all__ = ["preprocess", "dfg", "dataset", "model", "train"]

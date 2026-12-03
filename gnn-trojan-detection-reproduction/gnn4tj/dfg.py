"""Verilog RTL -> Data Flow Graph (DFG).

Reimplements the paper's graph representation on top of Pyverilog's dataflow
analysis. Each hardware design is turned into a directed graph whose nodes are
*signals*, *operations*, *constants*, and control constructs, and whose edges
follow the direction of data flow (operands -> operation -> destination
signal). Node *type* is the learnable feature, exactly as in GNN4TJ, where the
GNN learns circuit behaviour from the graph structure without any golden
reference.

The graph is returned as a lightweight dataclass (no networkx dependency):
  nodes  : list[str]  node type labels, indexed by node id
  edges  : list[(int, int)]  directed (src -> dst) data-flow edges
"""
from __future__ import annotations
import glob
import os
import re
from dataclasses import dataclass, field

import gnn4tj.preprocess  # noqa: F401  (installs the iverilog-free preprocessor)
from pyverilog.dataflow.dataflow_analyzer import VerilogDataflowAnalyzer
import pyverilog.dataflow.dataflow as DF


@dataclass
class Graph:
    nodes: list = field(default_factory=list)   # node id -> type label (str)
    edges: list = field(default_factory=list)   # (src_id, dst_id)
    name: str = ""

    def num_nodes(self) -> int:
        return len(self.nodes)


def _module_names(text: str):
    return re.findall(r"^\s*module\s+([A-Za-z0-9_]+)", text, re.M)


def detect_top(text: str):
    """Pick the top module: the declared module that is not instantiated by any
    other module in the file set. Falls back to the last declared module."""
    names = _module_names(text)
    instantiated = set()
    for nm in names:
        # `<module> <instance_name> (` indicates an instantiation of <module>.
        for _ in re.finditer(r"\b" + re.escape(nm) + r"\s+[A-Za-z0-9_]+\s*\(", text):
            instantiated.add(nm)
    tops = [n for n in names if n not in instantiated]
    return (tops[-1] if tops else (names[-1] if names else None)), names


# Node type labels for the common Pyverilog dataflow node classes.
def _label(node) -> str:
    cls = type(node).__name__
    if isinstance(node, DF.DFOperator):
        return "Op_" + str(node.operator)
    if isinstance(node, DF.DFTerminal):
        return "Signal"
    if isinstance(node, (DF.DFIntConst, DF.DFFloatConst, DF.DFStringConst,
                         DF.DFConstant, DF.DFEvalValue)):
        return "Constant"
    if isinstance(node, DF.DFBranch):
        return "Branch"
    if isinstance(node, DF.DFConcat):
        return "Concat"
    if isinstance(node, DF.DFPartselect):
        return "Partselect"
    if isinstance(node, DF.DFPointer):
        return "Pointer"
    if isinstance(node, DF.DFDelay):
        return "Delay"
    return cls  # fallback: raw class name (e.g. DFSyscall, DFUndefined)


class _Builder:
    def __init__(self):
        self.nodes = []                 # id -> label
        self.edges = []                 # (src, dst)
        self.signal_id = {}             # signal name -> node id (shared)

    def _new(self, label):
        self.nodes.append(label)
        return len(self.nodes) - 1

    def _signal(self, name):
        key = str(name)
        if key not in self.signal_id:
            self.signal_id[key] = self._new("Signal")
        return self.signal_id[key]

    def walk(self, node):
        """Return the node id representing the root of `node`'s subtree, adding
        children and edges (child -> this node) along the way."""
        if node is None:
            return None
        if isinstance(node, DF.DFTerminal):
            return self._signal(node.name)
        nid = self._new(_label(node))
        for child in node.children():
            cid = self.walk(child)
            if cid is not None:
                self.edges.append((cid, nid))   # data flows child -> node
        return nid


def design_to_graph(design_dir: str, name: str = None) -> Graph:
    """Convert a directory of Verilog files (one design) into a DFG."""
    vfiles = sorted(glob.glob(os.path.join(design_dir, "*.v")))
    if not vfiles:
        raise FileNotFoundError(f"no .v files in {design_dir}")
    text = "\n".join(open(f, errors="replace").read() for f in vfiles)
    top, _ = detect_top(text)

    analyzer = VerilogDataflowAnalyzer(vfiles, topmodule=top)
    analyzer.generate()
    binddict = analyzer.getBinddict()

    b = _Builder()
    for dest, binds in binddict.items():
        dest_id = b._signal(dest)
        for bind in binds:
            if bind.tree is None:
                continue
            root = b.walk(bind.tree)
            if root is not None:
                b.edges.append((root, dest_id))   # RHS -> destination signal

    return Graph(nodes=b.nodes, edges=b.edges, name=name or os.path.basename(design_dir))

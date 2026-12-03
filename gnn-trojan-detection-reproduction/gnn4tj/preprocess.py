"""Pure-Python Verilog preprocessing shim for Pyverilog.

Pyverilog shells out to Icarus Verilog (`iverilog -E`) purely to strip comments
and expand `include/`define directives before its own PLY parser runs. Icarus
cannot be installed in this CPU-only, network-restricted environment (no apt
package, and building from source needs flex/gperf which are also unavailable).

The TrustHub RTL benchmarks used here contain **no** `include/`define
directives (verified across the dataset), so the only job the external
preprocessor actually performs is comment removal. This module monkeypatches
Pyverilog's `VerilogPreprocessor.preprocess` with a small, dependency-free
comment stripper, which makes the authentic Pyverilog dataflow analysis run
without Icarus. Import this module once before using Pyverilog.

If a future dataset *does* use `include/`define, install Icarus Verilog and set
the environment variable PYVERILOG_IVERILOG to its path; then do NOT import this
shim and Pyverilog will use the real preprocessor.
"""
from __future__ import annotations
import os
import pyverilog.vparser.preprocessor as _pp


def strip_comments(src: str) -> str:
    """Remove // line comments and /* */ block comments, preserving string
    literals. (Verilog directives like `timescale are left intact; Pyverilog's
    lexer tokenises and ignores them.)"""
    out = []
    i, n = 0, len(src)
    state = "code"
    while i < n:
        c = src[i]
        d = src[i + 1] if i + 1 < n else ""
        if state == "code":
            if c == '"':
                out.append(c)
                state = "string"
                i += 1
            elif c == "/" and d == "/":
                while i < n and src[i] != "\n":
                    i += 1
            elif c == "/" and d == "*":
                i += 2
                while i < n and not (src[i] == "*" and i + 1 < n and src[i + 1] == "/"):
                    i += 1
                i += 2
            else:
                out.append(c)
                i += 1
        else:  # inside a string literal
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(src[i + 1])
                i += 2
                continue
            if c == '"':
                state = "code"
            i += 1
    return "".join(out)


def _python_preprocess(self):
    """Drop-in replacement for VerilogPreprocessor.preprocess.

    The original builds a command `iverilog ... -E -o <outputfile> <files>`.
    The output path is the last element of self.iv; the resolved input files are
    in self.filelist. We concatenate the inputs, strip comments, and write the
    output file Pyverilog expects.
    """
    outputfile = self.iv[-1]
    text = "\n".join(
        open(fp, errors="replace").read() for fp in self.filelist
    )
    with open(outputfile, "w") as f:
        f.write(strip_comments(text))
    for temp_file_path in self.temp_files_paths:
        os.remove(temp_file_path)


_patched = False


def patch():
    """Install the pure-Python preprocessor. Idempotent."""
    global _patched
    if not _patched:
        _pp.VerilogPreprocessor.preprocess = _python_preprocess
        _patched = True


# Patch on import so `import gnn4tj.preprocess` is enough.
patch()

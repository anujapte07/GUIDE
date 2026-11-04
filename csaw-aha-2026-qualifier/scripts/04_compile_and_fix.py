"""
Step 4 of the pipeline: compile the AI-generated RTL against the testbench
with Icarus Verilog, run the simulation, and -- if it fails to compile OR
the simulation reports a failed check -- send the exact tool output back to
the AI for a fix, in an automated loop (same detect-and-correct pattern as
step 3, now covering compile/simulation correctness rather than just
S-box table completeness).

K is still a PLACEHOLDER value at this stage. The testbench does NOT check
against the real documented ciphertext -- it checks SPI timing/BUSY
behavior and that decrypt(encrypt(x)) == x (a strong structural check that
doesn't require knowing the real key). Real-key substitution and the final
correctness check against the real test vector come in a later step.

Requires `iverilog` and `vvp` on PATH (run environment.ps1 first in this
same terminal) and a Python with working network access for the OpenAI
calls (the system `python`, not oss-cad-suite's bundled one, is
recommended -- running environment.ps1 does not remove the system python
from PATH, so one terminal window covers both).

Run with:
    python scripts\\04_compile_and_fix.py
"""
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ai_client import call_openai

REPO_ROOT = Path(__file__).resolve().parent.parent
RTL_PATH = REPO_ROOT / "rtl" / "reconstructed_baseline.v"
TB_PATH = REPO_ROOT / "tb" / "tb_reconstructed_baseline.v"
SIM_DIR = REPO_ROOT / "tb" / "_sim"
SIM_DIR.mkdir(exist_ok=True)
VVP_OUT = SIM_DIR / "sim.vvp"

MAX_ATTEMPTS = 4


def extract_code_block(text: str) -> str:
    m = re.search(r"```verilog\s*\n(.*?)```", text, re.DOTALL)
    if not m:
        m = re.search(r"```\s*\n(.*?)```", text, re.DOTALL)
    if not m:
        raise ValueError("No fenced code block found in the AI response.")
    return m.group(1)


def run(cmd):
    """Run a command, return (returncode, combined stdout+stderr)."""
    proc = subprocess.run(cmd, cwd=str(SIM_DIR), capture_output=True, text=True)
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def try_compile_and_simulate():
    # NOTE: plain Verilog mode (no -g2012 / SystemVerilog) -- the RTL uses
    # `byte` as an identifier, which SystemVerilog reserves as a keyword.
    rc, out = run(["iverilog", "-o", str(VVP_OUT), str(RTL_PATH), str(TB_PATH)])
    if rc != 0:
        return False, "COMPILE ERROR:\n" + out

    rc, out = run(["vvp", str(VVP_OUT)])
    print(out)
    if rc != 0:
        return False, "SIMULATION RUNTIME ERROR:\n" + out
    if "FAIL" in out or "CHECK(S) FAILED" in out:
        return False, "SIMULATION REPORTED FAILING CHECK(S):\n" + out
    if "ALL STRUCTURAL CHECKS PASSED" not in out:
        return False, "SIMULATION DID NOT REPORT SUCCESS (unexpected output):\n" + out
    return True, out


def main():
    rtl_code = RTL_PATH.read_text(encoding="utf-8")

    for attempt in range(1, MAX_ATTEMPTS + 1):
        RTL_PATH.write_text(rtl_code, encoding="utf-8")
        print(f"\n=== Attempt {attempt}: compiling + simulating ===")
        ok, detail = try_compile_and_simulate()

        if ok:
            print(f"\n[attempt {attempt}] SUCCESS -- RTL compiles and passes "
                  f"the structural/round-trip checks.")
            return

        print(f"[attempt {attempt}] Failed:\n{detail[:2000]}")

        if attempt == MAX_ATTEMPTS:
            print(f"\nMax attempts reached. {RTL_PATH.relative_to(REPO_ROOT)} "
                  f"still has unresolved issues -- needs a manual look.")
            return

        print(f"[attempt {attempt}] Sending corrective prompt to the AI...")

        system_prompt = (
            "You are an expert FPGA/RTL engineer. Your previous Verilog "
            "output failed to compile or simulate correctly against a "
            "testbench. Fix the problem and output the COMPLETE corrected "
            "file. Keep all previously-correct content (full S-box tables, "
            "module structure, port names) unchanged unless it's part of "
            "the bug."
        )
        user_prompt = f"""Your previous Verilog file failed when compiled
with Icarus Verilog (plain Verilog mode, not SystemVerilog) and run against
its testbench. Here is the exact tool output:

```
{detail[:4000]}
```

Here is your previous complete Verilog file:

```verilog
{rtl_code}
```

For reference, here is the testbench it's being compiled against (fixed,
do not modify it):

```verilog
{TB_PATH.read_text(encoding='utf-8')}
```

Please output the COMPLETE, corrected Verilog file in a single fenced
```verilog code block, fixing the reported problem. Keep the full 256-entry
S-box tables and everything else that was already correct unchanged.
"""

        response = call_openai(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            log_name=f"04_compile_fix_attempt{attempt}",
        )
        try:
            rtl_code = extract_code_block(response)
        except ValueError as e:
            print(f"Could not extract code block from response: {e}")
            return


if __name__ == "__main__":
    main()

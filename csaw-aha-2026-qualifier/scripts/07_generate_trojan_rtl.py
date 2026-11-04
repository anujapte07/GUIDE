"""
Step 7: implement the approved Trojan design (docs/trojan_design.md) into
the validated baseline RTL, producing rtl/trojan_variant.v as a SEPARATE
file (the clean baseline at rtl/reconstructed_baseline.v is left untouched,
so you keep a clear before/after diff for the technical brief).

Regression/stealth check: the generated Trojan RTL is compiled and
simulated against the ORIGINAL, unmodified baseline testbench
(tb/tb_reconstructed_baseline.v) -- the same testbench from step 5, not
changed at all. That testbench only exercises ordinary encrypt/decrypt
operations, so it should never hit the Trojan's trigger condition. If it
still reports ALL STRUCTURAL CHECKS PASSED on the Trojan-modified design,
that's your stealth evidence: normal functional testing doesn't reveal
anything is different.

If the regression check fails, the automated corrective loop sends the
exact failure back to the AI with an explicit instruction to fix the
unintended regression WITHOUT removing or disabling the Trojan logic
itself (otherwise the loop could "fix" things by trivially deleting the
Trojan, which would defeat the point).

Run with:
    python scripts\\07_generate_trojan_rtl.py
"""
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ai_client import call_openai

REPO_ROOT = Path(__file__).resolve().parent.parent
BASELINE_RTL_PATH = REPO_ROOT / "rtl" / "reconstructed_baseline.v"
TROJAN_RTL_PATH = REPO_ROOT / "rtl" / "trojan_variant.v"
DESIGN_PATH = REPO_ROOT / "docs" / "trojan_design.md"
REGRESSION_TB_PATH = REPO_ROOT / "tb" / "tb_reconstructed_baseline.v"
SIM_DIR = REPO_ROOT / "tb" / "_sim"
SIM_DIR.mkdir(exist_ok=True)
VVP_OUT = SIM_DIR / "sim_trojan_regression.vvp"

MAX_ATTEMPTS = 4


def extract_code_block(text: str) -> str:
    m = re.search(r"```verilog\s*\n(.*?)```", text, re.DOTALL)
    if not m:
        m = re.search(r"```\s*\n(.*?)```", text, re.DOTALL)
    if not m:
        raise ValueError("No fenced code block found in the AI response.")
    return m.group(1)


def run(cmd):
    proc = subprocess.run(cmd, cwd=str(SIM_DIR), capture_output=True, text=True)
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def try_compile_and_simulate():
    rc, out = run(["iverilog", "-o", str(VVP_OUT), str(TROJAN_RTL_PATH), str(REGRESSION_TB_PATH)])
    if rc != 0:
        return False, "COMPILE ERROR:\n" + out
    rc, out = run(["vvp", str(VVP_OUT)])
    print(out)
    if rc != 0:
        return False, "SIMULATION RUNTIME ERROR:\n" + out
    if "FAIL" in out or "CHECK(S) FAILED" in out:
        return False, "REGRESSION TESTBENCH REPORTED FAILING CHECK(S):\n" + out
    if "ALL STRUCTURAL CHECKS PASSED" not in out:
        return False, "SIMULATION DID NOT REPORT SUCCESS (unexpected output):\n" + out
    return True, out


INITIAL_SYSTEM_PROMPT = """You are an expert FPGA/RTL engineer implementing
an approved hardware Trojan design (from an authorized academic
hardware-security exercise) into a validated Verilog design. Output the
COMPLETE modified file."""


def build_initial_prompt():
    baseline_code = BASELINE_RTL_PATH.read_text(encoding="utf-8")
    design_doc = DESIGN_PATH.read_text(encoding="utf-8")
    return f"""Here is the validated baseline RTL (no Trojan):

```verilog
{baseline_code}
```

Here is the approved Trojan design to implement:

---
{design_doc}
---

Important constraint on the trigger: the trigger sequence spans 4
SEPARATE operations (each operation = write a 32-bit word, pulse START,
read the 32-bit result). RST_N is only pulsed ONCE, before the first of
the 4 operations in the sequence -- NOT between them. Your trigger-tracking
registers (trojan_state, etc.) must therefore persist across multiple
START operations under the same reset, and only get cleared by RST_N, not
by anything else. Do not require a reset between the 4 operations for the
trigger to work, since that would make it permanently unreachable in
normal operation (RST_N is only asserted once at power-up in real usage).

Implement the Trojan into a new, complete version of this file. Keep
everything about the baseline's normal-mode behavior unchanged -- same
module/port names, same S-box tables, same round-controller FSM, same SPI
timing -- and add only the Trojan's trigger-tracking logic and MISO-leak
payload logic on top.

Output the COMPLETE modified Verilog file in a single fenced ```verilog
code block.
"""


def build_corrective_prompt(rtl_code, detail):
    return f"""Your Trojan-modified Verilog file failed the REGRESSION
check: it must still pass when compiled and simulated against the
ORIGINAL baseline testbench (which only exercises ordinary encrypt/decrypt
operations and should never hit the Trojan's trigger condition). Here is
the exact tool output:

```
{detail[:4000]}
```

Here is your current complete Verilog file:

```verilog
{rtl_code}
```

For reference, here is the regression testbench it's being compiled
against (fixed, do not modify it, and do not design around it specifically
-- the point is that NORMAL operation must be unaffected by the Trojan):

```verilog
{REGRESSION_TB_PATH.read_text(encoding='utf-8')}
```

Fix the regression failure. IMPORTANT: do not fix this by removing,
disabling, or neutering the Trojan logic itself -- the Trojan's trigger
and payload must remain fully present and reachable via the trigger
condition in docs/trojan_design.md. The bug is in how the Trojan logic
interacts with normal-mode operation (e.g. an unintended side effect on
a shared signal), not in the Trojan's existence.

Output the COMPLETE corrected Verilog file in a single fenced ```verilog
code block.
"""


def main():
    print("=== Requesting Trojan RTL implementation from the AI ===")
    response = call_openai(
        system_prompt=INITIAL_SYSTEM_PROMPT,
        user_prompt=build_initial_prompt(),
        log_name="07_generate_trojan_rtl",
    )
    rtl_code = extract_code_block(response)

    for attempt in range(1, MAX_ATTEMPTS + 1):
        TROJAN_RTL_PATH.write_text(rtl_code, encoding="utf-8")
        print(f"\n=== Regression check, attempt {attempt} ===")
        ok, detail = try_compile_and_simulate()

        if ok:
            print(f"\n[attempt {attempt}] SUCCESS -- Trojan-modified RTL "
                  f"still passes the ORIGINAL regression testbench "
                  f"unchanged. Saved to {TROJAN_RTL_PATH.relative_to(REPO_ROOT)}")
            return

        print(f"[attempt {attempt}] Regression failed:\n{detail[:2000]}")

        if attempt == MAX_ATTEMPTS:
            print(f"\nMax attempts reached. {TROJAN_RTL_PATH.relative_to(REPO_ROOT)} "
                  f"still has unresolved regression issues -- needs a manual look.")
            return

        print(f"[attempt {attempt}] Sending corrective prompt to the AI...")
        response = call_openai(
            system_prompt=(
                "You are an expert FPGA/RTL engineer fixing a regression "
                "failure caused by newly added hardware Trojan logic, "
                "without removing the Trojan itself."
            ),
            user_prompt=build_corrective_prompt(rtl_code, detail),
            log_name=f"07_trojan_fix_attempt{attempt}",
        )
        try:
            rtl_code = extract_code_block(response)
        except ValueError as e:
            print(f"Could not extract code block from response: {e}")
            return


if __name__ == "__main__":
    main()

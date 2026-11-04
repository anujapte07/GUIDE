"""
Step 5: a targeted correction for a specific bug the blind compile-fix loop
(step 4) got stuck on.

Diagnosis (from manually tracing the simulation failure -- all 3 retry
attempts in step 4 produced the IDENTICAL ciphertext and IDENTICAL failure,
which is the signature of the model editing the wrong thing repeatedly):

  1. The top-level `busy_reg` was changed to a REGISTERED mux
     (`always @(posedge SCK...) busy_reg <= ENC_DEC ? dec_busy : enc_busy;`)
     instead of a combinational one. That adds an extra clock cycle of
     latency between a core's internal busy signal and the top-level BUSY
     output -- which is exactly why "BUSY did not go high after START"
     fails immediately after the START pulse.
  2. `.start(START && !busy_reg)` gating was added to both core
     instantiations. This isn't called for anywhere in the interface spec
     and adds unnecessary complexity/risk.

Rather than patch this by hand (which would mean human-authored hardware
in the submission), this script sends ONE prompt that states this specific
diagnosis explicitly and asks the AI to fix it itself, then falls back to
the same generic compile-error loop from step 4 for anything that's still
wrong afterward.

Run with:
    python scripts\\05_targeted_busy_fix.py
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

MAX_FOLLOWUP_ATTEMPTS = 3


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


DIAGNOSIS = """Diagnosis of the bug (confirmed by manual trace, not a guess):

1. The top-level `busy_reg` in `spi_les_top` is currently assigned inside a
   CLOCKED always block:
       always @(posedge SCK or negedge RST_N) begin
           ...
           busy_reg <= ENC_DEC ? dec_busy : enc_busy;
       end
   This makes it a REGISTERED mux, which adds one extra clock cycle of
   delay between a core's internal `busy` output going high and the
   top-level BUSY output reflecting it. That is exactly why the testbench
   check "BUSY did not go high after START" fails -- it checks BUSY
   immediately after the START pulse, and the registered mux hasn't caught
   up yet.

   FIX: make this a COMBINATIONAL mux instead -- e.g.
       always @(*) begin
           if (ENC_DEC == 1'b0)
               busy_reg = enc_busy;
           else
               busy_reg = dec_busy;
       end
   (with `busy_reg` still declared as `reg`, which is fine for a
   combinational always block target). Do NOT drive busy_reg from a
   posedge-clocked always block.

2. Both core instantiations currently gate their `start` input:
       .start(START && !busy_reg)
   This is not called for anywhere in the interface specification and adds
   unnecessary complexity. FIX: connect `.start(START)` directly, with no
   gating.

Please apply BOTH fixes and keep everything else (the full 256-entry S-box
tables, the round-controller FSM inside each core, module/port names)
exactly as they are.
"""


def main():
    rtl_code = RTL_PATH.read_text(encoding="utf-8")

    print("=== Sending targeted diagnosis-based correction ===")
    system_prompt = (
        "You are an expert FPGA/RTL engineer. You are given a specific, "
        "confirmed diagnosis of a timing bug in your previous Verilog "
        "output. Apply exactly the described fix and output the complete "
        "corrected file."
    )
    user_prompt = f"""Here is your previous complete Verilog file:

```verilog
{rtl_code}
```

{DIAGNOSIS}

Output the COMPLETE, corrected Verilog file in a single fenced ```verilog
code block.
"""
    response = call_openai(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        log_name="05_targeted_busy_fix",
    )
    rtl_code = extract_code_block(response)
    RTL_PATH.write_text(rtl_code, encoding="utf-8")

    for attempt in range(1, MAX_FOLLOWUP_ATTEMPTS + 1):
        print(f"\n=== Verifying (attempt {attempt}) ===")
        ok, detail = try_compile_and_simulate()
        if ok:
            print(f"\nSUCCESS -- RTL compiles and passes the structural/"
                  f"round-trip checks.")
            return

        print(f"Still failing:\n{detail[:2000]}")
        if attempt == MAX_FOLLOWUP_ATTEMPTS:
            print("\nMax follow-up attempts reached -- needs a manual look.")
            return

        print("Sending generic compile-error follow-up...")
        system_prompt = (
            "You are an expert FPGA/RTL engineer fixing a compile/"
            "simulation error. Output the complete corrected file."
        )
        user_prompt = f"""Still failing. Tool output:

```
{detail[:4000]}
```

Current file:

```verilog
{rtl_code}
```

Output the COMPLETE corrected Verilog file in a single fenced ```verilog
code block. Keep the full S-box tables and everything else unchanged
unless it's part of the bug.
"""
        response = call_openai(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            log_name=f"05_followup_attempt{attempt}",
        )
        rtl_code = extract_code_block(response)
        RTL_PATH.write_text(rtl_code, encoding="utf-8")


if __name__ == "__main__":
    main()

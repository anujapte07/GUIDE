"""
Step 8e: final, fully-specified fix for the exploit testbench's 4th
operation block. Confirmed by reading the actual current file:

1. Step 8d's fix correctly removed run_cycles(7)/spi_read_word(result),
   but my own instruction there said "keep everything else," which left
   (and a later retry grew) a `run_cycles(N)` delay between `pulse_start`
   and the capture loop. Since the leak window is exactly 32 cycles
   starting at the SAME clock edge as pulse_start, any delay before
   capture starts means the capture loop starts after the leak has
   already finished. This line must be removed entirely -- zero cycles
   of delay, capture starts immediately after pulse_start.
2. The AI also unprompted changed `ENC_DEC = 1;` to `ENC_DEC = 0;` for
   this operation, mislabeling it a "correction." This is wrong and
   breaks the trigger: trojan_state's final transition requires
   ENC_DEC == 1 at this 4th operation. This must be restored to
   `ENC_DEC = 1;`.

Both fixes are now fully, unambiguously specified (down to the exact
wording), but per the assignment's "no hardware written by a human" rule,
the actual replacement text is still produced by an AI call and logged to
ai/, not written directly -- this script just gives the AI an extremely
narrow, fully-specified request and validates the response strictly
before accepting it, the same pattern as steps 8c/8d.

Run with:
    python scripts\\08e_final_timing_fix.py
"""
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ai_client import call_openai

REPO_ROOT = Path(__file__).resolve().parent.parent
TROJAN_RTL_PATH = REPO_ROOT / "rtl" / "trojan_variant.v"
EXPLOIT_TB_PATH = REPO_ROOT / "tb" / "tb_trojan_exploit.v"
REGRESSION_TB_PATH = REPO_ROOT / "tb" / "tb_reconstructed_baseline.v"
SIM_DIR = REPO_ROOT / "tb" / "_sim"
SIM_DIR.mkdir(exist_ok=True)
VVP_OUT = SIM_DIR / "sim_trojan_exploit_e.vvp"

MAX_ATTEMPTS = 3


def run(cmd):
    proc = subprocess.run(cmd, cwd=str(SIM_DIR), capture_output=True, text=True)
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def try_compile_and_simulate():
    rc, out = run(["iverilog", "-o", str(VVP_OUT), str(TROJAN_RTL_PATH), str(EXPLOIT_TB_PATH)])
    if rc != 0:
        return False, "COMPILE ERROR:\n" + out
    rc, out = run(["vvp", str(VVP_OUT)])
    print(out)
    if rc != 0:
        return False, "SIMULATION RUNTIME ERROR:\n" + out
    if "FAIL" in out or "CHECK(S) FAILED" in out:
        return False, "EXPLOIT TESTBENCH REPORTED FAILING CHECK(S):\n" + out
    if "ALL EXPLOIT CHECKS PASSED" not in out:
        return False, "SIMULATION DID NOT REPORT SUCCESS (unexpected output):\n" + out
    return True, out


def regression_still_passes():
    rc, out = run(["iverilog", "-o", str(SIM_DIR / "sim_regression_check_e.vvp"),
                   str(TROJAN_RTL_PATH), str(REGRESSION_TB_PATH)])
    if rc != 0:
        return False, "COMPILE ERROR (regression):\n" + out
    rc, out = run(["vvp", str(SIM_DIR / "sim_regression_check_e.vvp")])
    if rc != 0 or "FAIL" in out or "ALL STRUCTURAL CHECKS PASSED" not in out:
        return False, "REGRESSION REGRESSED:\n" + out
    return True, out


def extract_block(tb_code):
    m = re.search(
        r"(// 4th operation.*?)(\n\s*// Capture leaked value)",
        tb_code, re.DOTALL,
    )
    if not m:
        return None
    return m.group(1)


def validate(new_block):
    problems = []
    if "run_cycles" in new_block:
        problems.append("still contains a run_cycles(...) call -- there "
                         "must be ZERO delay between pulse_start and the "
                         "capture loop")
    if "spi_read_word" in new_block:
        problems.append("still contains spi_read_word")
    if not re.search(r"ENC_DEC\s*=\s*1\s*;", new_block):
        problems.append("does not set ENC_DEC = 1; (must be 1, not 0, "
                         "for the trigger's final state transition to fire)")
    if "32'hFEEDFACE" not in new_block:
        problems.append("lost the 32'hFEEDFACE write")
    if "pulse_start" not in new_block:
        problems.append("lost the pulse_start call")
    return problems


def main():
    tb_code = EXPLOIT_TB_PATH.read_text(encoding="utf-8")
    old_block = extract_block(tb_code)
    if old_block is None:
        print("Could not locate the 4th-operation block. Needs a manual look.")
        return

    print("Current block to fix:")
    print(old_block)

    system_prompt = (
        "You answer with ONLY the corrected block of Verilog testbench "
        "code, in a single fenced ```verilog code block, and nothing "
        "else -- no explanation."
    )
    user_prompt = f"""Here is the current block (the 4th and final
operation of a Trojan trigger sequence, in an exploit testbench):

```verilog
{old_block}
```

Two exact, confirmed-correct changes are needed, nothing else:

1. ENC_DEC must be exactly `ENC_DEC = 1;` here. If this block currently
   sets it to 0, that is WRONG and must be changed back to 1 -- the
   Trojan's trigger state machine requires ENC_DEC == 1 at this 4th
   operation for its final state transition to fire. Do not change it to
   0 for any reason.

2. There must be ZERO clock cycles of delay between `pulse_start;` and
   whatever comes right after this block (a capture loop that starts
   sampling immediately). The Trojan's leak window is exactly 32 cycles
   long starting at the SAME clock edge as this block's pulse_start call.
   Any run_cycles(...) call or spi_read_word(...) call placed after
   pulse_start in this block causes that entire window to be missed. So
   this block must end with `pulse_start;` as its very last statement --
   remove any run_cycles(...) or spi_read_word(...) that currently
   follows it, and do not add any delay of any kind after pulse_start.

Keep `spi_write_word(32'hFEEDFACE);` unchanged. Respond with ONLY the
corrected block in a single fenced ```verilog code block: a comment line,
then `ENC_DEC = 1;`, then `spi_write_word(32'hFEEDFACE);`, then
`pulse_start;` as the final line. Nothing after pulse_start.
"""

    for attempt in range(1, MAX_ATTEMPTS + 1):
        print(f"\n=== Requesting corrected block (attempt {attempt}) ===")
        response = call_openai(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            log_name=f"08e_final_timing_fix_attempt{attempt}",
        )
        m = re.search(r"```verilog\s*\n(.*?)```", response, re.DOTALL)
        if not m:
            m = re.search(r"```\s*\n(.*?)```", response, re.DOTALL)
        if not m:
            print("No code block found in response.")
            if attempt == MAX_ATTEMPTS:
                return
            continue
        new_block = m.group(1).rstrip("\n")

        problems = validate(new_block)
        if problems:
            print(f"Rejected: {', '.join(problems)}")
            if attempt == MAX_ATTEMPTS:
                print("Max attempts reached -- needs a manual look.")
                return
            user_prompt = f"""Your last response was rejected:
{chr(10).join('- ' + p for p in problems)}

Respond again with ONLY the corrected block: a comment, `ENC_DEC = 1;`,
`spi_write_word(32'hFEEDFACE);`, then `pulse_start;` as the FINAL line of
the block -- nothing after it, no run_cycles, no spi_read_word.
"""
            continue

        new_tb_code = tb_code.replace(old_block, new_block)
        if new_tb_code == tb_code:
            print("WARNING: substitution did not change the file. Aborting.")
            return

        EXPLOIT_TB_PATH.write_text(new_tb_code, encoding="utf-8")
        print("\nTestbench updated:")
        print(new_block)
        print("\nVerifying...")

        ok, detail = try_compile_and_simulate()
        if not ok:
            print(f"Exploit check failed:\n{detail[:3000]}")
            tb_code = new_tb_code
            old_block = new_block
            if attempt == MAX_ATTEMPTS:
                print("Max attempts reached -- needs a manual look.")
                return
            user_prompt = f"""Still failing. Tool output:

```
{detail[:3000]}
```

Current block:

```verilog
{new_block}
```

Diagnose and fix. Respond with ONLY the corrected block in a fenced
```verilog code block.
"""
            continue

        reg_ok, reg_detail = regression_still_passes()
        if not reg_ok:
            print(f"Exploit passed but regression broke:\n{reg_detail[:3000]}")
            return

        print("\nSUCCESS -- exploit testbench demonstrates the Trojan "
              "leaking the real key, with correct capture timing, and "
              "normal-mode regression still passes.")
        return


if __name__ == "__main__":
    main()

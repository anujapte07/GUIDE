"""
Step 8d: fix the exploit testbench's capture timing.

Confirmed by hand-tracing the simulation: the Trojan's leak_enable goes
high at the SAME clock edge as operation 4's pulse_start (that's when the
trigger condition is finally satisfied), and the leak payload only lasts
32 cycles before leak_counter hits 31 and leak_enable turns itself back
off. But the testbench runs operation 4's own run_cycles(7) +
spi_read_word (39 more cycles, mostly with NORM_CS_N high) BEFORE it ever
starts its dedicated "capture leaked value" loop. By the time that loop
starts sampling MISO, the entire leak has already happened and finished,
and leak_enable is already back to 0 -- the capture loop is just reading
stale spi_shift_reg bits.

Fix: start capturing immediately after operation 4's pulse_start, not
after that operation's own result readback (which isn't needed for the
exploit demo anyway).

This is a narrow, located text-block replacement (same validated,
low-surface-area approach as step 8c), not a full-file regeneration.

Run with:
    python scripts\\08d_fix_capture_timing.py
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
VVP_OUT = SIM_DIR / "sim_trojan_exploit_d.vvp"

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
    rc, out = run(["iverilog", "-o", str(SIM_DIR / "sim_regression_check_d.vvp"),
                   str(TROJAN_RTL_PATH), str(REGRESSION_TB_PATH)])
    if rc != 0:
        return False, "COMPILE ERROR (regression):\n" + out
    rc, out = run(["vvp", str(SIM_DIR / "sim_regression_check_d.vvp")])
    if rc != 0 or "FAIL" in out or "ALL STRUCTURAL CHECKS PASSED" not in out:
        return False, "REGRESSION REGRESSED:\n" + out
    return True, out


def extract_block(tb_code):
    """Find the exact text from the '// 4th operation' comment through to
    (but not including) the '// Capture leaked value' comment."""
    m = re.search(
        r"(// 4th operation.*?)(\n\s*// Capture leaked value)",
        tb_code, re.DOTALL,
    )
    if not m:
        return None, None
    return m.group(1), m.group(2)


def main():
    tb_code = EXPLOIT_TB_PATH.read_text(encoding="utf-8")
    old_block, capture_comment = extract_block(tb_code)
    if old_block is None:
        print("Could not locate the 4th-operation block in the testbench "
              "-- file shape may have changed. Needs a manual look.")
        return

    print("Found the block to fix:")
    print(old_block)

    system_prompt = (
        "You answer with ONLY the corrected block of Verilog testbench "
        "code, in a single fenced ```verilog code block, and nothing "
        "else -- no explanation."
    )
    user_prompt = f"""Here is the exact block from an exploit testbench,
covering the 4th (final) operation of a Trojan trigger sequence:

```verilog
{old_block}
```

Confirmed bug: in the full file, the Trojan's leak_enable register goes
high at the SAME clock edge as this block's `pulse_start;` call (that's
the exact moment the trigger condition is satisfied), and the leak only
lasts exactly 32 clock cycles before it automatically turns itself back
off. But this block then runs `run_cycles(7)` and a full 32-bit
`spi_read_word` (39 more cycles, with NORM_CS_N high for most of them) --
by the time the testbench's capture loop (right after this block) starts
sampling MISO, the entire leak has already happened and finished.

Fix: after `pulse_start;` in this block, do NOT run `run_cycles(7)` or
`spi_read_word(result)` for this 4th operation (its own ciphertext result
isn't needed for the exploit demonstration). Capture needs to begin
immediately so it aligns with the 32-cycle leak window that starts right
at this trigger edge.

Keep the `ENC_DEC = 1;` and `spi_write_word(32'hFEEDFACE);` and
`pulse_start;` lines exactly as they are. Just remove the run_cycles(7)
and spi_read_word(result) lines that follow pulse_start in this block.

Respond with ONLY the corrected block in a single fenced ```verilog code
block (matching the same comment/structure, just without the two lines
that need to go).
"""

    for attempt in range(1, MAX_ATTEMPTS + 1):
        print(f"\n=== Requesting corrected block (attempt {attempt}) ===")
        response = call_openai(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            log_name=f"08d_fix_capture_timing_attempt{attempt}",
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

        problems = []
        if "run_cycles(7)" in new_block:
            problems.append("still contains run_cycles(7)")
        if "spi_read_word(result)" in new_block:
            problems.append("still contains spi_read_word(result)")
        if "32'hFEEDFACE" not in new_block:
            problems.append("lost the 32'hFEEDFACE write")
        if "pulse_start" not in new_block:
            problems.append("lost the pulse_start call")

        if problems:
            print(f"Rejected: {', '.join(problems)}")
            if attempt == MAX_ATTEMPTS:
                print("Max attempts reached -- needs a manual look.")
                return
            user_prompt = f"""Your last response was rejected: {', '.join(problems)}.

Respond again with ONLY the corrected block in a fenced ```verilog code
block: keep ENC_DEC = 1;, spi_write_word(32'hFEEDFACE);, and pulse_start;
exactly as they are, and remove ONLY the run_cycles(7) and
spi_read_word(result) lines that currently follow pulse_start.
"""
            continue

        new_tb_code = tb_code.replace(old_block, new_block)
        if new_tb_code == tb_code:
            print("WARNING: substitution did not change the file. Aborting "
                  "without writing anything.")
            return

        EXPLOIT_TB_PATH.write_text(new_tb_code, encoding="utf-8")
        print("\nTestbench updated. Verifying...")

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

Fix it. Respond with ONLY the corrected block in a fenced ```verilog
code block.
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

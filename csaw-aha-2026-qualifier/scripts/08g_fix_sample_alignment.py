"""
Step 8g: fix the confirmed one-bit sample-alignment issue in the capture
loop, pinned down precisely from actual simulation data (step 8f):

  Expected leaked value V = K ^ 0xA5A5A5A5 = 0x7B081B4A
  Actual leaked value        = 0xF6103695
  V << 1 (truncated to 32b)  = 0xF6103694   <- matches all but the last bit

The capture loop currently does `sck_pulse; leaked_value[i] = MISO;` for
all 32 iterations -- every sample is taken AFTER a shift, including the
first one, so it loses the true top bit (V[31]) and reads V[30] instead,
cascading by one position through the whole 32-bit capture. The very last
bit's extra mismatch is explained too: using all 32 shifts exhausts the
Trojan's leak budget (leak_counter reaches 31 on the 32nd shift, which is
exactly when leak_enable clears), so the final sample falls back to
spi_shift_reg[31] instead of the leak register.

Fix: take one "free" sample of MISO immediately after the trigger (0
shifts elapsed -- correctly captures V[31]), then do only 31
pulse-then-sample iterations for the rest (V[30] down to V[0]) -- 32 total
samples using exactly 31 shifts, safely inside the 32-shift budget.

Run with:
    python scripts\\08g_fix_sample_alignment.py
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
VVP_OUT = SIM_DIR / "sim_trojan_exploit_g.vvp"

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
    rc, out = run(["iverilog", "-o", str(SIM_DIR / "sim_regression_check_g.vvp"),
                   str(TROJAN_RTL_PATH), str(REGRESSION_TB_PATH)])
    if rc != 0:
        return False, "COMPILE ERROR (regression):\n" + out
    rc, out = run(["vvp", str(SIM_DIR / "sim_regression_check_g.vvp")])
    if rc != 0 or "FAIL" in out or "ALL STRUCTURAL CHECKS PASSED" not in out:
        return False, "REGRESSION REGRESSED:\n" + out
    return True, out


def extract_capture_block(tb_code):
    m = re.search(
        r"(// Capture leaked value.*?end\s*\n)",
        tb_code, re.DOTALL,
    )
    if not m:
        return None
    return m.group(1)


def validate(new_block):
    problems = []
    if "leaked_value[31] = MISO;" not in new_block.replace(" ", "").replace("\t", "") \
            and not re.search(r"leaked_value\s*\[\s*31\s*\]\s*=\s*MISO\s*;", new_block):
        problems.append("missing the free sample of leaked_value[31] = MISO "
                         "BEFORE the loop (with no preceding sck_pulse)")
    if not re.search(r"for\s*\(\s*i\s*=\s*30\s*;\s*i\s*>=\s*0", new_block):
        problems.append("the loop must now run from i=30 downto 0 (31 "
                         "iterations), not i=31 downto 0")
    if "NORM_CS_N = 1" not in new_block:
        problems.append("lost the NORM_CS_N = 1; line")
    return problems


def main():
    tb_code = EXPLOIT_TB_PATH.read_text(encoding="utf-8")
    old_block = extract_capture_block(tb_code)
    if old_block is None:
        print("Could not locate the capture block. Needs a manual look.")
        return

    print("Current capture block:")
    print(old_block)

    system_prompt = (
        "You answer with ONLY the corrected block of Verilog testbench "
        "code, in a single fenced ```verilog code block, and nothing "
        "else -- no explanation."
    )
    user_prompt = f"""Here is the current "capture leaked value" block:

```verilog
{old_block}
```

Confirmed bug (from actual simulation data comparing the expected and
observed leaked values): every sample in this loop is taken AFTER a
`sck_pulse` (which causes one shift of the Trojan's internal
leak_shift_reg), including the very FIRST sample -- so the loop loses the
true top bit and the whole 32-bit capture is shifted by one position.

Fix: take ONE sample of MISO immediately, with NO sck_pulse before it
(0 shifts elapsed, right after NORM_CS_N = 1;) into leaked_value[31]. THEN
run the sck_pulse-then-sample loop for the REMAINING 31 bits only, from
i=30 downto i=0 (not i=31 downto 0 -- one fewer iteration, since bit 31
is already captured by the free sample before the loop).

Respond with ONLY the corrected block in a single fenced ```verilog code
block: the comment, `NORM_CS_N = 1;`, then a new line sampling
`leaked_value[31] = MISO;` with NO sck_pulse before it, then the
`for (i = 30; i >= 0; i = i - 1) begin sck_pulse; leaked_value[i] = MISO;
end` loop (31 iterations, i from 30 downto 0).
"""

    for attempt in range(1, MAX_ATTEMPTS + 1):
        print(f"\n=== Requesting corrected block (attempt {attempt}) ===")
        response = call_openai(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            log_name=f"08g_fix_sample_alignment_attempt{attempt}",
        )
        m = re.search(r"```verilog\s*\n(.*?)```", response, re.DOTALL)
        if not m:
            m = re.search(r"```\s*\n(.*?)```", response, re.DOTALL)
        if not m:
            print("No code block found in response.")
            if attempt == MAX_ATTEMPTS:
                return
            continue
        new_block = m.group(1).rstrip("\n") + "\n"

        problems = validate(new_block)
        if problems:
            print(f"Rejected: {', '.join(problems)}")
            if attempt == MAX_ATTEMPTS:
                print("Max attempts reached -- needs a manual look.")
                return
            user_prompt = f"""Your last response was rejected:
{chr(10).join('- ' + p for p in problems)}

Respond again with ONLY the corrected block: `NORM_CS_N = 1;`, then
`leaked_value[31] = MISO;` with NO sck_pulse before it, then
`for (i = 30; i >= 0; i = i - 1) begin sck_pulse; leaked_value[i] = MISO;
end`.
"""
            continue

        new_tb_code = tb_code.replace(old_block, new_block)
        if new_tb_code == tb_code:
            print("WARNING: substitution did not change the file.")
            return

        EXPLOIT_TB_PATH.write_text(new_tb_code, encoding="utf-8")
        print("\nTestbench updated:")
        print(new_block)
        print("Verifying...")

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
              "leaking the real key correctly, and normal-mode regression "
              "still passes.")
        return


if __name__ == "__main__":
    main()

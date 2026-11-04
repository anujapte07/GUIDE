"""
Step 8f: stop guessing at the bit-timing/alignment issue and get actual
data instead. Four consecutive fixes (8b-8e) have been correctly applied
(cores restored, key reference fixed, operation order fixed, ENC_DEC
fixed, delay removed) but the exploit still reports a mismatch -- which
most likely means there's a bit-ordering or one-cycle alignment issue in
exactly HOW the leak_shift_reg's bits line up with the capture loop's
sampling, and hand-tracing this blind has already produced two wrong
guesses in a row. Rather than guess a third time, this step asks the AI
to add three $display lines right before the existing PASS/FAIL check,
printing (in hex): the raw leaked_value, the real key (dut.enc_core.K),
and the decoded_key -- so the next fix can be based on the actual observed
relationship between them (e.g. "decoded_key is the real key rotated by
8 bits" would immediately point to a specific, confirmed fix) instead of
another blind guess.

This only ADDS three $display lines -- it does not change any check logic
or timing.

Run with:
    python scripts\\08f_add_debug_output.py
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
SIM_DIR = REPO_ROOT / "tb" / "_sim"
SIM_DIR.mkdir(exist_ok=True)
VVP_OUT = SIM_DIR / "sim_trojan_exploit_f.vvp"


def run(cmd):
    proc = subprocess.run(cmd, cwd=str(SIM_DIR), capture_output=True, text=True)
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def main():
    tb_code = EXPLOIT_TB_PATH.read_text(encoding="utf-8")

    m = re.search(r"(\s*)// Decode leaked value\n(.*?)(\n\s*// Verify against)",
                   tb_code, re.DOTALL)
    if not m:
        print("Could not locate the decode section. Needs a manual look.")
        return
    old_section = m.group(0)

    system_prompt = (
        "You answer with ONLY the corrected snippet of Verilog testbench "
        "code, in a single fenced ```verilog code block, and nothing "
        "else -- no explanation."
    )
    user_prompt = f"""Here is a section of a testbench, between decoding a
leaked value and checking it:

```verilog
{old_section}
```

Add exactly three $display lines right after the `decoded_key = ...;`
line (and before the existing comment that leads into the check), printing
in hex (%08h format specifier):
  1. The raw `leaked_value` (before decoding).
  2. The real secret key, `dut.enc_core.K`.
  3. The `decoded_key` (after decoding).

Do not change anything else -- keep `decoded_key = leaked_value ^
32'hA5A5A5A5;` and the following comment exactly as they are, just insert
the three new $display lines between them. Respond with ONLY the full
corrected snippet (from `// Decode leaked value` through to right before
`// Verify against`) in a single fenced ```verilog code block.
"""

    print("=== Requesting debug output addition ===")
    response = call_openai(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        log_name="08f_add_debug_output",
    )
    m2 = re.search(r"```verilog\s*\n(.*?)```", response, re.DOTALL)
    if not m2:
        m2 = re.search(r"```\s*\n(.*?)```", response, re.DOTALL)
    if not m2:
        print("No code block found in response.")
        return
    new_section = m2.group(1).rstrip("\n")

    if "$display" not in new_section or new_section.count("$display") < 3:
        print(f"Response doesn't look right (expected 3+ $display lines):\n{new_section}")
        return
    if "decoded_key = leaked_value ^ 32'hA5A5A5A5;" not in new_section:
        print(f"Response lost the decode line:\n{new_section}")
        return

    new_tb_code = tb_code.replace(old_section, new_section)
    if new_tb_code == tb_code:
        print("WARNING: substitution did not change the file.")
        return

    EXPLOIT_TB_PATH.write_text(new_tb_code, encoding="utf-8")
    print("\nTestbench updated with debug output:")
    print(new_section)

    rc, out = run(["iverilog", "-o", str(VVP_OUT), str(TROJAN_RTL_PATH), str(EXPLOIT_TB_PATH)])
    if rc != 0:
        print(f"\nCOMPILE ERROR:\n{out}")
        return
    rc, out = run(["vvp", str(VVP_OUT)])
    print(f"\n=== Simulation output ===\n{out}")


if __name__ == "__main__":
    main()

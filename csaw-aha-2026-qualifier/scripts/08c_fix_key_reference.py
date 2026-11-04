"""
Step 8c: surgical fix for two specific, confirmed one-line bugs that
survived step 8b's full-module regeneration twice in a row:

  1. rtl/trojan_variant.v: the Trojan payload leaks `enc_out` (the live,
     changing ciphertext output) instead of `enc_core.K` (the actual
     secret key) -- the AI substituted the wrong already-nearby
     identifier instead of the exact line it was given.
  2. tb/tb_trojan_exploit.v: the verification check was left as a literal
     unfilled placeholder, `32'hYOUR_SECRET_KEY`, instead of the
     hierarchical reference `dut.enc_core.K` it was told to use.

Full-file regeneration has now introduced a new mistake on two
consecutive attempts, so this step narrows the ask to the smallest
possible unit: the AI is asked to return ONLY two replacement lines (no
surrounding file, no code block, no explanation), which are then
substituted into the exact buggy lines located programmatically. The
response is validated before being accepted -- if it still contains the
wrong signal name or an unfilled placeholder, it's rejected and re-asked
rather than written to disk.

Run with:
    python scripts\\08c_fix_key_reference.py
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
VVP_OUT = SIM_DIR / "sim_trojan_exploit_c.vvp"

MAX_ATTEMPTS = 3


def find_line(text, pattern):
    for line in text.splitlines():
        if re.search(pattern, line):
            return line
    return None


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
    rc, out = run(["iverilog", "-o", str(SIM_DIR / "sim_regression_check_c.vvp"),
                   str(TROJAN_RTL_PATH), str(REGRESSION_TB_PATH)])
    if rc != 0:
        return False, "COMPILE ERROR (regression):\n" + out
    rc, out = run(["vvp", str(SIM_DIR / "sim_regression_check_c.vvp")])
    if rc != 0 or "FAIL" in out or "ALL STRUCTURAL CHECKS PASSED" not in out:
        return False, "REGRESSION REGRESSED:\n" + out
    return True, out


def parse_two_lines(response):
    rtl_line = None
    tb_line = None
    for line in response.splitlines():
        line = line.strip()
        if line.startswith("RTL_LINE:"):
            rtl_line = line[len("RTL_LINE:"):].strip()
        elif line.startswith("TB_LINE:"):
            tb_line = line[len("TB_LINE:"):].strip()
    return rtl_line, tb_line


def validate(rtl_line, tb_line):
    problems = []
    if not rtl_line:
        problems.append("RTL_LINE was missing from the response.")
    elif "enc_core.K" not in rtl_line:
        problems.append(f"RTL_LINE does not reference enc_core.K: {rtl_line!r}")
    elif "enc_out" in rtl_line:
        problems.append(f"RTL_LINE still references the wrong signal enc_out: {rtl_line!r}")

    if not tb_line:
        problems.append("TB_LINE was missing from the response.")
    elif "dut.enc_core.K" not in tb_line:
        problems.append(f"TB_LINE does not reference dut.enc_core.K: {tb_line!r}")
    elif "YOUR_SECRET_KEY" in tb_line or "YOUR_" in tb_line:
        problems.append(f"TB_LINE still contains an unfilled placeholder: {tb_line!r}")

    return problems


def main():
    rtl_code = TROJAN_RTL_PATH.read_text(encoding="utf-8")
    tb_code = EXPLOIT_TB_PATH.read_text(encoding="utf-8")

    old_rtl_line = find_line(rtl_code, r"leak_shift_reg\s*<=.*A5A5A5A5")
    old_tb_line = find_line(tb_code, r"decoded_key\s*!==")

    if old_rtl_line is None or old_tb_line is None:
        print("Could not locate the expected buggy lines -- files may have "
              "changed shape. old_rtl_line =", old_rtl_line,
              "old_tb_line =", old_tb_line)
        return

    print(f"Found buggy RTL line:\n  {old_rtl_line.strip()}")
    print(f"Found buggy TB line:\n  {old_tb_line.strip()}")

    system_prompt = (
        "You answer with EXACTLY two lines and nothing else -- no code "
        "block, no explanation, no extra text."
    )
    user_prompt = f"""Two exact lines need to be replaced. Respond with
ONLY the following two lines, each with its real replacement value filled
in, and nothing else:

RTL_LINE: <replacement for the RTL line below>
TB_LINE: <replacement for the testbench line below>

--- Context: current RTL line (WRONG -- leaks enc_out, the live changing
ciphertext output, instead of the real secret key) ---
{old_rtl_line.strip()}

The real secret key is the `K` localparam inside the already-instantiated
`encrypt_core enc_core (...)` submodule, referenced hierarchically from
spi_les_top as `enc_core.K`. The correct line keeps the same indentation
style and the same `leak_shift_reg <= ... ^ 32'hA5A5A5A5;` structure, but
XORs `enc_core.K` instead of `enc_out`.

--- Context: current testbench line (WRONG -- unfilled placeholder) ---
{old_tb_line.strip()}

The correct line compares `decoded_key` against the DUT's real key via
`dut.enc_core.K` (the testbench's DUT instance is named `dut`, and
`enc_core` is the instance name inside it). Keep the same
`if (decoded_key !== ...) begin` structure.

Respond with ONLY:
RTL_LINE: <the one corrected RTL line, verbatim, ready to paste in>
TB_LINE: <the one corrected testbench line, verbatim, ready to paste in>
"""

    for attempt in range(1, MAX_ATTEMPTS + 1):
        print(f"\n=== Requesting the two replacement lines (attempt {attempt}) ===")
        response = call_openai(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            log_name=f"08c_fix_key_reference_attempt{attempt}",
        )
        rtl_line, tb_line = parse_two_lines(response)
        problems = validate(rtl_line, tb_line)
        if not problems:
            break
        print("Response rejected:")
        for p in problems:
            print(f"  - {p}")
        if attempt == MAX_ATTEMPTS:
            print("\nMax attempts reached -- could not get a valid two-line "
                  "response. Needs a manual look.")
            return
        user_prompt = f"""Your last response was rejected for these reasons:
{chr(10).join('- ' + p for p in problems)}

Respond again with ONLY:
RTL_LINE: <the one corrected RTL line>
TB_LINE: <the one corrected testbench line>

RTL_LINE must contain the exact text "enc_core.K" and must NOT contain
"enc_out". TB_LINE must contain the exact text "dut.enc_core.K" and must
NOT contain any placeholder text like "YOUR_SECRET_KEY".
"""

    print(f"\nAccepted replacement lines:\n  RTL_LINE: {rtl_line}\n  TB_LINE: {tb_line}")

    new_rtl_code = rtl_code.replace(old_rtl_line, rtl_line)
    new_tb_code = tb_code.replace(old_tb_line, tb_line)

    if new_rtl_code == rtl_code:
        print("WARNING: substitution did not change the RTL file -- the "
              "located line text may not match exactly. Aborting without "
              "writing anything.")
        return
    if new_tb_code == tb_code:
        print("WARNING: substitution did not change the testbench file -- "
              "the located line text may not match exactly. Aborting "
              "without writing anything.")
        return

    TROJAN_RTL_PATH.write_text(new_rtl_code, encoding="utf-8")
    EXPLOIT_TB_PATH.write_text(new_tb_code, encoding="utf-8")
    print("\nFiles updated. Verifying...")

    ok, detail = try_compile_and_simulate()
    if not ok:
        print(f"Exploit check failed:\n{detail[:3000]}")
        return

    reg_ok, reg_detail = regression_still_passes()
    if not reg_ok:
        print(f"Exploit passed but regression broke:\n{reg_detail[:3000]}")
        return

    print("\nSUCCESS -- exploit testbench demonstrates the Trojan leaking "
          "the real key, and normal-mode regression still passes.")


if __name__ == "__main__":
    main()

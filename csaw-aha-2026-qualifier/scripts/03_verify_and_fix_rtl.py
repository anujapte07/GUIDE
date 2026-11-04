"""
Step 3 of the pipeline: automated check-and-correct loop over the AI's RTL
output from step 2.

LLMs frequently truncate long, repetitive, deterministic data (like a
256-entry lookup table) with a placeholder comment ("// fill in the rest")
to save output length. That's a real correctness problem here -- an
incomplete S-box table means the design produces X (undefined) results for
almost every input in simulation. Rather than a human hand-patching the
table into the file (which we want to avoid -- keep this AI-generated and
documented), this script:

  1. Checks the latest AI response for completeness (counts S-box entries;
     a standard AES S-box/inverse-S-box has exactly 256 entries each).
  2. If incomplete, sends a corrective follow-up prompt back to the model,
     quoting the exact problem, and asks for a complete regeneration.
  3. Repeats up to MAX_ATTEMPTS times.
  4. Once complete (or attempts exhausted), extracts the Verilog code block
     and writes it to rtl/reconstructed_baseline.v.

Every call is logged to ai/ as usual via ai_client.call_openai().

Run with:
    python scripts\\03_verify_and_fix_rtl.py
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ai_client import call_openai

REPO_ROOT = Path(__file__).resolve().parent.parent
RAW_RESPONSE_PATH = REPO_ROOT / "rtl" / "reconstructed_baseline_RAW_RESPONSE.md"
OUT_VERILOG_PATH = REPO_ROOT / "rtl" / "reconstructed_baseline.v"

MAX_ATTEMPTS = 3
EXPECTED_SBOX_ENTRIES = 256


def extract_code_block(text: str) -> str:
    """Pull the content of the first ```verilog ... ``` fenced block."""
    m = re.search(r"```verilog\s*\n(.*?)```", text, re.DOTALL)
    if not m:
        # fall back to any fenced block
        m = re.search(r"```\s*\n(.*?)```", text, re.DOTALL)
    if not m:
        raise ValueError("No fenced code block found in the AI response.")
    return m.group(1)


def count_table_entries(code: str, table_name: str) -> int:
    """Count how many `<table_name>[8'hXX] = 8'hYY;` assignment lines exist."""
    pattern = re.compile(re.escape(table_name) + r"\[8'h[0-9A-Fa-f]{2}\]\s*=")
    return len(pattern.findall(code))


def find_incompleteness(code: str) -> list[str]:
    """Return a list of human-readable problems found, empty if none."""
    problems = []

    if re.search(r"fill in the rest|\.\.\.\s*\(.*rest", code, re.IGNORECASE):
        problems.append(
            "Found a placeholder comment (e.g. '...fill in the rest') "
            "indicating truncated content."
        )

    for table_name in ("sbox_inv_table", "sbox_fwd_table"):
        if table_name in code:
            n = count_table_entries(code, table_name)
            if n != EXPECTED_SBOX_ENTRIES:
                problems.append(
                    f"Table '{table_name}' has {n} entries assigned; "
                    f"a complete AES S-box table needs exactly "
                    f"{EXPECTED_SBOX_ENTRIES}."
                )

    return problems


def main():
    if not RAW_RESPONSE_PATH.exists():
        sys.exit(f"Expected {RAW_RESPONSE_PATH} to exist -- run "
                  f"02_reconstruct_rtl.py first.")

    response_text = RAW_RESPONSE_PATH.read_text(encoding="utf-8")

    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            code = extract_code_block(response_text)
        except ValueError as e:
            print(f"[attempt {attempt}] {e}")
            code = response_text  # best effort; will likely fail the check too

        problems = find_incompleteness(code)

        if not problems:
            print(f"[attempt {attempt}] RTL looks complete. "
                  f"No truncated tables detected.")
            OUT_VERILOG_PATH.write_text(code, encoding="utf-8")
            print(f"Wrote {OUT_VERILOG_PATH.relative_to(REPO_ROOT)}")
            print("\nNext: simulate this against the known test vector.")
            return

        print(f"[attempt {attempt}] Found {len(problems)} problem(s):")
        for p in problems:
            print(f"   - {p}")

        if attempt == MAX_ATTEMPTS:
            print("\nMax attempts reached -- saving the last (still "
                  "incomplete) version so you can inspect it, but this "
                  "needs a manual look before simulating.")
            OUT_VERILOG_PATH.write_text(code, encoding="utf-8")
            print(f"Wrote (incomplete) {OUT_VERILOG_PATH.relative_to(REPO_ROOT)}")
            return

        print(f"[attempt {attempt}] Sending corrective follow-up prompt...")

        system_prompt = (
            "You are an expert FPGA/RTL engineer. You previously produced "
            "Verilog containing a truncated lookup table. Output ONLY a "
            "complete, corrected version -- never truncate repetitive data "
            "with a placeholder comment; always write out every entry "
            "explicitly, even if it is long."
        )
        user_prompt = f"""Your previous Verilog output had the following
problem(s):

{chr(10).join('- ' + p for p in problems)}

Here is the full previous output for reference:

```verilog
{code}
```

Please output the COMPLETE, corrected Verilog file again, in a single
fenced ```verilog code block. Requirements:
- BOTH the forward AES S-box table (`sbox_fwd_table`) and the inverse AES
  S-box table (`sbox_inv_table`) must have ALL 256 entries explicitly
  written out as individual assignment statements (e.g.
  `sbox_fwd_table[8'h00] = 8'h63;`), one per line, using the real standard
  AES S-box / inverse S-box values. Do NOT use a comment like
  "fill in the rest" or "..." anywhere -- write every single entry.
- Keep everything else from the previous version unchanged (module
  structure, port names, FSM logic, round functions) unless it was also
  part of the stated problem.
- Output only the corrected Verilog in one fenced code block, nothing else.
"""

        response_text = call_openai(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            log_name=f"03_fix_incomplete_rtl_attempt{attempt}",
        )


if __name__ == "__main__":
    main()

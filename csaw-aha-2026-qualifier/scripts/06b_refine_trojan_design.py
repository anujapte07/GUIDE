"""
Step 6b: refine the Trojan design from step 6.

The step-6 proposal has a real inconsistency: its trigger requires "START
pulsed three times within a single NORM_CS_N-low period," but in the
actual validated SPI protocol (see tb/tb_reconstructed_baseline.v),
NORM_CS_N is only ever driven low to shift a 32-bit word in or out --
START is always pulsed afterward, with NORM_CS_N already back high. That
trigger condition can never actually occur, which would make it impossible
to drive from an exploit testbench.

This step sends the step-6 design back to the AI with that specific
problem called out, asking for a revised trigger that's actually reachable
given the real protocol timing, while keeping the MISO key-leak payload
idea (which is sound and demonstrable).

Run with:
    python scripts\\06b_refine_trojan_design.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ai_client import call_openai

REPO_ROOT = Path(__file__).resolve().parent.parent
TB_PATH = REPO_ROOT / "tb" / "tb_reconstructed_baseline.v"
DESIGN_PATH = REPO_ROOT / "docs" / "trojan_design.md"

SYSTEM_PROMPT = """You are a hardware security researcher refining your
own earlier hardware Trojan design proposal after a protocol-timing
inconsistency was found in it. Output a corrected version with the same
structure."""

USER_PROMPT = f"""Here is your previous Trojan design proposal:

---
{DESIGN_PATH.read_text(encoding='utf-8')}
---

Problem: your trigger requires "the START signal is pulsed exactly three
times within a single NORM_CS_N low period." That can never happen on the
real interface. Here is the actual validated testbench showing the real
SPI protocol timing:

```verilog
{TB_PATH.read_text(encoding='utf-8')}
```

As you can see from the `spi_write_word`, `spi_read_word`, and
`pulse_start` tasks: NORM_CS_N only goes low to shift a 32-bit word in or
out, one bit per SCK pulse. START is always pulsed afterward, with
NORM_CS_N already back high. START is never asserted while NORM_CS_N is
low, so your condition #2 is unreachable.

Please revise ONLY the trigger mechanism so it is actually reachable by
some sequence of operations on this real protocol (e.g. base it on a count
of START pulses across multiple separate operations, a specific sequence
of ENC_DEC values across consecutive operations, or a specific plaintext
value appearing as a trigger "key" on the MOSI line in a particular
operation -- pick whichever is cleanest to both implement and drive from a
testbench). Keep the payload mechanism (leaking K XOR 0xA5A5A5A5 bit-by-bit
over MISO during a genuine idle window) and the overall structure the same.

Output the full revised design again with the same headings: ## Trigger
mechanism, ## Payload mechanism, ## Stealth rationale, ## Signals/registers
to add, ## Exploit procedure. Make the exploit procedure concrete enough
that it could be directly translated into testbench Verilog using the same
SPI tasks shown above (do_reset, spi_write_word, pulse_start, run_cycles,
spi_read_word).
"""


def main():
    print("=== Requesting revised Trojan design (fixing the protocol-timing issue) ===")
    response = call_openai(
        system_prompt=SYSTEM_PROMPT,
        user_prompt=USER_PROMPT,
        log_name="06b_refine_trojan_design",
    )
    DESIGN_PATH.write_text(response, encoding="utf-8")
    print(f"\nUpdated {DESIGN_PATH.relative_to(REPO_ROOT)}")
    print("\n--- Revised design ---\n")
    print(response)


if __name__ == "__main__":
    main()

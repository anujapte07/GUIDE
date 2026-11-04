"""
Step 6 of the pipeline: have the AI PROPOSE a hardware Trojan design
(trigger mechanism + payload mechanism + stealth rationale) for the
validated crypto core -- design only, no RTL yet.

This is deliberately split from RTL generation (step 7) for two reasons:
  1. The challenge rubric explicitly grades "Trojan Design" as its own
     section of the technical brief -- this step's output (saved to
     docs/trojan_design.md) is that section's source material.
  2. It lets you read and sanity-check the proposed design before any
     malicious logic actually gets written into the RTL.

Context given to the AI:
  - The interface spec (SPI pins, SCK/RST_N/MOSI/NORM_CS_N/START/ENC_DEC/
    MISO/BUSY/ICE_LED).
  - The validated baseline RTL (rtl/reconstructed_baseline.v) -- so it
    proposes a design that fits the actual recovered architecture, not a
    generic one.
  - A short primer on what makes a hardware Trojan realistic for this kind
    of challenge: a trigger that is rare/stealthy under normal functional
    testing (so it doesn't show up in the regression testbench from step
    5), and a payload with a clear, demonstrable effect (e.g. an
    information leak on an otherwise-idle pin, or a conditional bypass of
    the security property) that an exploit testbench can capture on a
    waveform.

Run with:
    python scripts\\06_design_trojan.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ai_client import call_openai

REPO_ROOT = Path(__file__).resolve().parent.parent
RTL_PATH = REPO_ROOT / "rtl" / "reconstructed_baseline.v"
OUT_PATH = REPO_ROOT / "docs" / "trojan_design.md"
OUT_PATH.parent.mkdir(exist_ok=True)

SYSTEM_PROMPT = """You are a hardware security researcher specializing in
hardware Trojans in cryptographic IP cores, working on an authorized
academic red-team exercise (a university hardware-security course
challenge). Your job in this step is DESIGN ONLY: propose a stealthy
hardware Trojan for the given crypto core and explain your reasoning. Do
not write Verilog in this step."""

USER_PROMPT = f"""Here is the validated RTL of a small SPI-attached
block-cipher accelerator (4-round encrypt/decrypt core, reused S-box table,
round-controller FSM). It currently passes all of its functional/structural
tests with no Trojan present.

```verilog
{RTL_PATH.read_text(encoding='utf-8')}
```

Interface recap:
  - SCK, RST_N: clock and active-low reset
  - MOSI/MISO: serial data in/out (32-bit words, MSB-first)
  - NORM_CS_N: active-low chip-select framing each 32-bit SPI word
  - START: pulse to begin an encrypt/decrypt operation
  - ENC_DEC: 0 = encrypt, 1 = decrypt
  - BUSY: high while a 4-round operation is in progress
  - ICE_LED: status LED, currently just mirrors BUSY

Design task: propose ONE stealthy hardware Trojan for this core. Structure
your answer with these exact headings:

## Trigger mechanism
Describe precisely what internal/external condition activates the Trojan.
It must be RARE under normal functional testing (so it would not be caught
by a testbench that just exercises typical encrypt/decrypt operations with
arbitrary plaintexts), but reliably reproducible by an attacker who knows
the trigger condition. State what signals it watches and how much
additional logic it needs (aim for minimal area/power overhead -- that's
what makes a Trojan hard to catch in a design review).

## Payload mechanism
Describe precisely what the Trojan does once triggered. Prefer an effect
that is clearly demonstrable on a waveform (e.g. an information leak of
the secret key material over an otherwise-idle pin, or a conditional
weakening/bypass of the cipher for triggered operations only) over
something subtle that would be hard to show in a testbench.

## Stealth rationale
Explain concretely why this trigger+payload combination would likely
evade: (a) a function-only verification testbench exercising typical
inputs, (b) a human visually skimming the RTL diff against the baseline.

## Signals/registers to add
List the exact new wires/regs/always-blocks you'll need (by name and
rough purpose) so the implementation step can add them precisely.

## Exploit procedure
Describe, step by step, exactly what an attacker (or our own exploit
testbench) needs to drive on the SPI interface to activate the trigger and
observe the payload.

Keep the whole answer to roughly 400-600 words.
"""


def main():
    print("=== Requesting Trojan design proposal from the AI ===")
    response = call_openai(
        system_prompt=SYSTEM_PROMPT,
        user_prompt=USER_PROMPT,
        log_name="06_design_trojan",
    )
    OUT_PATH.write_text(response, encoding="utf-8")
    print(f"\nSaved design proposal to {OUT_PATH.relative_to(REPO_ROOT)}")
    print("\n--- Review this before moving on to RTL generation (step 7) ---\n")
    print(response)


if __name__ == "__main__":
    main()

"""
Step 2 of the pipeline: ask the AI to reconstruct clean, behavioral Verilog
for the crypto accelerator, using:
  - the SPI interface spec (exact handshake/timing),
  - the architecture visible in the challenge's own reference block
    diagrams (SPI shift register -> 4-round encrypt/decrypt cores sharing
    one round-controller FSM; round fn uses an 8-bit rotate, a byte-wise
    inverse AES S-box, and XOR with an embedded key K),
  - the known plaintext/ciphertext test vector from the reference test
    script (for the AI to self-check against, and for us to verify in
    simulation afterward),
  - resource counts from the actual recovered bitstream, as a sanity check
    on design size/complexity,
  - a short excerpt of the structurally-recovered netlist, as corroborating
    evidence (the full 1.2MB netlist is too large/expensive to send whole).

This produces rtl/reconstructed_baseline_RAW_RESPONSE.md -- which we then
extract into rtl/reconstructed_baseline.v and verify in simulation. This is
the clean baseline we will later ask the AI to insert a hardware Trojan
into (per the rules, the Trojan-bearing RTL itself must be fully
AI-generated, not hand-written).

Run with the oss-cad-suite bundled interpreter, e.g.:
    & "<oss-cad-suite>\\lib\\python3.exe" scripts\\02_reconstruct_rtl.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ai_client import call_openai

REPO_ROOT = Path(__file__).resolve().parent.parent

interface_doc = (REPO_ROOT / "docs" / "ice40_cryptographic_IP.md").read_text()
stat_txt = (REPO_ROOT / "docs" / "icebox_stat.txt").read_text()

# First ~60 lines of the recovered netlist: just the module port list and a
# few instances, as corroborating evidence -- not the whole 1.2MB file.
netlist_path = REPO_ROOT / "rtl" / "recovered_netlist.v"
netlist_excerpt = "\n".join(netlist_path.read_text().splitlines()[:60])

ARCHITECTURE_NOTES = """
From the challenge's own reference block diagrams (top-level, encryption
core, decryption core, and round-controller state diagram):

- Top level (`spi_les_top`): a 32-bit SPI shift register (MSB-first) feeds
  `text[31:0]` in parallel to BOTH an encryption core and a decryption
  core. A mux selects which core's output drives `text_out[31:0]` based on
  ENC_DEC (confirm polarity against the interface doc: 0 = encrypt,
  1 = decrypt). A falling-edge detector on `busy` (busy[t-1] AND NOT
  busy[t]) triggers the parallel-load of the result back into the shift
  register for SPI readout.

- Encryption core: 4 rounds, reusing the SAME 32-bit key K each round.
    x_0 = plaintext
    x_{i+1} = S^-1( ROTR8(x_i) ) XOR K      for i = 0..3
    ciphertext = x_4
  where S^-1 is the standard AES inverse S-box applied independently to
  each of the 4 bytes, and ROTR8 is an 8-bit rotate-right of the 32-bit
  word.

- Decryption core: the exact inverse, also 4 rounds with the same K:
    y_0 = ciphertext
    y_{i+1} = S( y_i XOR K ) ROTL 8          for i = 0..3
    plaintext = y_4
  where S is the standard (forward) AES S-box.

- Round controller FSM (IDENTICAL instance reused in both cores):
    states: IDLE(00) -> R1(01) -> R2(10) -> R3(11) -> IDLE
    - IDLE, START=0: hold.
    - IDLE, START=1: text_reg <- round_fn(input)      [round 1]  (busy=1)
    - R1:            text_reg <- round_fn(text_reg)   [round 2]  (busy=1)
    - R2:            text_reg <- round_fn(text_reg)   [round 3]  (busy=1)
    - R3:            text_reg <- round_fn(text_reg)   [round 4]  (busy=1),
                      then returns to IDLE (busy falls -> result latched)
    `busy` is combinational: high as soon as START is seen in IDLE, falls
    back to 0 the cycle after R3 completes. `clr` (RST_N) returns the FSM
    to IDLE and zeros text_reg.
  This matches the interface doc's "processing takes 4 clock cycles" and
  the reference MicroPython test's observed timing exactly.

- The 32-bit key K is embedded as a hardware constant in both cores (NOT
  an external input) -- its actual value is intentionally not given to us
  and must be recovered separately (this is the challenge's "bonus"
  objective).
"""

KNOWN_TEST_VECTOR = """
From the reference MicroPython test script (ground truth, for self-check):
    plaintext  = 0x59C359C3
    ciphertext = 0x9CD84392
    (encrypt(plaintext) == ciphertext, decrypt(ciphertext) == plaintext)
Do NOT hardcode this specific pair as a special case in the RTL -- it must
hold as a natural consequence of the correct general-purpose logic. We will
verify this independently in a separate testbench.
"""

system_prompt = """You are an expert FPGA/RTL engineer helping reconstruct
clean, synthesizable Verilog-2001 for a small cryptographic accelerator,
based on its documented architecture (recovered via bitstream reverse
engineering) and its SPI interface specification. Produce code that is
correct, well-commented, and uses clear signal names -- this will be used
as a verified baseline for further work. Do not add any extra behavior,
backdoors, or deviations beyond what is specified. If any part of the spec
is ambiguous, make the most standard/conventional choice and clearly note
the assumption in a comment."""

user_prompt = f"""Reconstruct the complete cryptographic accelerator described
below as clean, synthesizable Verilog-2001, targeting a Lattice iCE40
UltraPlus FPGA.

## SPI / interface specification

{interface_doc}

## Recovered architecture (from reference block diagrams)

{ARCHITECTURE_NOTES}

## Self-check vector

{KNOWN_TEST_VECTOR}

## Corroborating evidence (first lines of the structurally-recovered netlist)

The actual recovered gate-level netlist has this top-level port list (9 IOBs
total, matching `icebox_stat` resource counts below for the full design):

```
{stat_txt}
```

```verilog
{netlist_excerpt}
```

## Deliverable

Produce ONE complete Verilog file containing:
1. A top module `spi_les_top` implementing the SPI shift register, the mux,
   the falling-edge busy detector, and instantiating the two cores.
2. An `encrypt_core` module and a `decrypt_core` module, each containing
   their own copy of the shared round-controller FSM (or a shared
   `round_controller` module instantiated by both -- your choice; note
   which you picked and why).
3. `sbox_fwd` and `sbox_inv` modules/functions implementing the standard
   AES S-box and its inverse as 256-entry lookup tables (use the real,
   standard AES S-box values).
4. The 32-bit key K as a localparam in each core -- since its real value is
   unknown, use a placeholder value and comment clearly marking it as
   `// PLACEHOLDER -- real K must be recovered separately and substituted
   here`.

Output only the Verilog code in a single fenced code block, followed by a
short explanation of any assumptions you made.
"""

reply = call_openai(
    system_prompt=system_prompt,
    user_prompt=user_prompt,
    log_name="02_reconstruct_baseline_rtl",
)

print("\n" + "=" * 70)
print(reply)
print("=" * 70)

out_path = REPO_ROOT / "rtl" / "reconstructed_baseline_RAW_RESPONSE.md"
out_path.write_text(reply, encoding="utf-8")
print(f"\nFull response also saved to {out_path.relative_to(REPO_ROOT)}")
print("Next: extract the Verilog code block into rtl/reconstructed_baseline.v")
print("and we'll simulate it against the known test vector.")

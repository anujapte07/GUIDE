# CSAW AI Hardware Attack Challenge 2026 — Qualifier Submission

Team: Anuj (solo)

## 1. Reverse Engineering

**Target:** a cryptographic accelerator for the Lattice iCE40 UltraPlus (iCE40UP5K), provided only as a compiled bitstream (`bitstream/ice40_bitstream.bin`), talking to an RP2040 application processor over SPI.

**Tools used:** [Project IceStorm](http://www.clifford.at/icestorm/) (`iceunpack`, `icebox_vlog`, `icebox_explain`, `icebox_stat`) — open-source, non-AI bitstream-to-netlist tools, explicitly permitted by the challenge rules ("existing non-AI tools may be leveraged throughout the challenge").

**Method:**
1. `iceunpack -u` converted the raw bitstream into Lattice's ASCII (`.asc`) configuration format.
2. `icebox_vlog` generated a structural Verilog netlist (`rtl/recovered_netlist.v`, ~1.26 MB) directly from the bitstream's placed-and-routed primitives (LUTs, DFFs, BRAMs) — this is a gate-level netlist, not human-readable RTL.
3. `icebox_explain` and `icebox_stat` produced a tile-by-tile description and a resource summary of the design (`docs/icebox_explain.txt`, `docs/icebox_stat.txt`):

   | Resource | Count |
   |---|---|
   | LUTs | 1402 |
   | DFFs | 71 |
   | BRAMs | 5 |
   | IOBs | 9 |
   | CARRYs / PLLs | 0 |

4. This structural netlist, the SPI interface documentation (`docs/ice40_cryptographic_IP.md`), and the reference MicroPython test script (`docs/spi_ice40_crypto_ip_test.py`) were then handed to the AI (see §2) to reconstruct readable, functional RTL — the gate-level netlist itself is far too low-level to read or modify directly.

**Key findings about the design:**
- A unified single-clock design: `SCK` (max 1 MHz) drives everything — SPI shift registers and the crypto engine alike.
- A 32-bit SPI shift register (`spi_shift_reg`) that serializes/deserializes data over `MOSI`/`MISO`, framed by `NORM_CS_N`.
- Two separate datapath cores, `encrypt_core` and `decrypt_core`, selected by `ENC_DEC`, each a 4-round FSM (`IDLE → R1 → R2 → R3 → IDLE`) built around a reused 256-entry AES-style S-box table.
- Encrypt round: `x_{i+1} = S⁻¹(ROTR8(x_i)) ⊕ K`. Decrypt round: `y_{i+1} = S(y_i ⊕ K) ROTL8` — the two cores are structural inverses of each other.
- A `BUSY`/`ICE_LED` status signal that goes high for exactly 4 clock cycles per operation, and a `busy_falling_edge` detector that parallel-loads the result back into `spi_shift_reg` for readout.
- `K` is a single, fixed 32-bit value XORed in every round (not an expanded per-round key schedule) — deliberately not recoverable from the bitstream netlist alone; see §6.

## 2. AI Usage Methodology

**Model:** OpenAI `gpt-4o`, via the OpenAI API (not a web chat UI).

**Mode of interaction:** fully scripted/agentic. Every AI call goes through a shared Python wrapper (`scripts/ai_client.py`) that automatically timestamps and logs the complete system prompt, user prompt, and raw response to `ai/<timestamp>_<step>.md` — this logging is unconditional and cannot be bypassed, satisfying the challenge's AI-log requirement by construction rather than by manual effort.

**Pipeline / supporting framework:** a numbered sequence of Python scripts (`scripts/01_*.py` … `scripts/08g_*.py`), each a discrete pipeline stage, several of them implementing **automated detect-and-correct loops**: the script compiles/simulates the AI's Verilog output with Icarus Verilog, and on any failure, feeds the *exact* tool output (compiler errors, simulation failures) back to the AI as a new, targeted prompt, iterating until the design passes or a human-reviewed diagnosis is needed. No Verilog in the final submission was hand-written — every change came from an AI response captured in `ai/`.

Key stages, in order:

| Script | Purpose |
|---|---|
| `02_reconstruct_rtl.py` | First AI call: reconstruct readable RTL from the recovered netlist + interface docs + a known test vector. |
| `03_verify_and_fix_rtl.py` | Detect-and-correct loop: the AI's first attempt truncated the 256-entry S-box tables ("// fill in the rest"); this loop programmatically counts table entries and re-prompts until both tables are genuinely complete (verified: 256/256 entries, spot-checked against known AES S-box values). |
| `04_compile_and_fix.py` / `05_targeted_busy_fix.py` | Compile/simulate against a self-checking testbench (`tb/tb_reconstructed_baseline.v`); when the blind retry loop stalled on an identical failure 3 times running, a **targeted** fix was sent instead, naming the exact root cause (a newly-registered `busy` mux adding a clock cycle of latency) rather than just re-sending the raw error. |
| `06_design_trojan.py` / `06b_refine_trojan_design.py` | AI proposes a Trojan design (trigger + payload + stealth rationale) as its own document (`docs/trojan_design.md`); a protocol-timing inconsistency found in the first proposal was fed back and corrected before any RTL was touched. |
| `07_generate_trojan_rtl.py` | AI implements the approved design into `rtl/trojan_variant.v`, with an automated regression check against the **original, unmodified** baseline testbench (this doubles as the stealth proof). |
| `08_exploit_testbench.py` → `08g_fix_sample_alignment.py` | AI writes an exploit testbench demonstrating the live key leak. This stage needed the most iteration (see §4) — including a case where a blind full-file regeneration loop caused the AI to silently delete and replace the real cipher cores with placeholder stubs. Once caught, the harness was hardened to always splice the verified cipher cores in programmatically rather than trust the AI to reproduce 512 S-box entries verbatim on every retry, and later fixes were narrowed to single-line or single-block replacements with strict, automatic validation of the AI's response before it was ever written to disk. |

**Why this counts as "creative" AI usage:** this goes well beyond single-shot prompting and copy-pasting. The pipeline uses (a) automated, tool-grounded detect-and-correct loops rather than manual re-prompting, (b) response validation that rejects and re-asks rather than blindly accepting AI output (e.g. rejecting a response that still contained an unfilled placeholder token or referenced the wrong signal), (c) root-cause-targeted re-prompting instead of blind retries once a loop is observed to be stuck (confirmed empirically via hand-traced simulation data and added `$display` instrumentation, not just guessed), and (d) a structural safety net (programmatic splicing of verified-correct submodules) added specifically after discovering the AI could otherwise silently regress previously-correct, already-validated content. Every one of these corrective decisions is captured as its own logged AI call in `ai/`.

## 3. Trojan Design

Full design rationale: [`docs/trojan_design.md`](./docs/trojan_design.md). Summary:

- **Trigger:** a specific *sequence* across 4 separate SPI operations — `ENC_DEC` toggling encrypt→decrypt→encrypt→decrypt — where one of the four operations writes the plaintext `32'hDEADBEEF`. Tracked by a 2-bit state machine (`trojan_state`) plus a latched `trigger_value_detected` flag. This condition is rare under ordinary functional testing (which exercises arbitrary plaintexts, not a specific 4-operation mode-toggle sequence with one magic value) but exactly reproducible by an attacker who knows it.
- **Payload:** once triggered, the Trojan leaks the real secret key (`enc_core.K`) XORed with a fixed pattern (`32'hA5A5A5A5`), one bit per clock cycle over `MISO`, during the idle window immediately following the trigger (`NORM_CS_N` high, no legitimate transfer in progress).
- **Stealth measures:** (1) the trigger requires a specific multi-operation sequence, not a single rare input, so a typical regression testbench exercising ordinary encrypt/decrypt calls never exercises it — confirmed empirically: the Trojan-modified RTL passes the **original, unmodified** baseline regression testbench unchanged (`scripts/07_generate_trojan_rtl.py` output); (2) the payload reuses the existing `MISO` output path rather than adding a new observable pin.
- **Resource overhead:** the added logic is five small registers (`trojan_state` [2b], `trigger_value_detected` [1b], `leak_enable` [1b], `leak_shift_reg` [32b], `leak_counter` [5b] — 41 bits total) plus a handful of comparators/muxes, against a 71-DFF/1402-LUT baseline. This is an estimate from the added register declarations; the modified design has not yet been re-run through Yosys/nextpnr for an exact post-synthesis LUT/DFF count (listed as future work).

## 4. Exploit Details

**Files:** `tb/tb_trojan_exploit.v` (exploit testbench), `rtl/trojan_variant.v` (Trojan-modified RTL), waveform at `tb/_sim/tb_trojan_exploit.vcd`.

**How to trigger it in simulation:**
1. Reset once (`RST_N` pulsed low then high) — only at the very start; the trigger's state tracking must **not** be reset between the 4 operations below (this was a confirmed bug in an earlier design revision).
2. Operation 1 — encrypt: write `32'hDEADBEEF` over MOSI, pulse `START`.
3. Operation 2 — decrypt: write `32'hCAFEBABE`, pulse `START`.
4. Operation 3 — encrypt: write `32'hBAADF00D`, pulse `START`.
5. Operation 4 — decrypt: write `32'hFEEDFACE`, pulse `START`. This is the trigger edge.
6. Immediately (zero idle cycles — the leak window starts on the same edge as step 5's `START` pulse) sample `MISO` for 32 clock cycles with `NORM_CS_N` high. XOR the 32-bit result with `32'hA5A5A5A5` to recover the key.

Verified result: `Leaked Value: 7b081b4a`, `Real Secret Key: deadbeef`, `Decoded Key: deadbeef` — exact match, `ALL EXPLOIT CHECKS PASSED`.

**How to trigger it in real hardware** (once synthesized to a bitstream and loaded on the Hackster board): the RP2040 application code drives the exact same SPI sequence described above using its existing `spi_write_word`/`pulse_start`/read primitives (the same ones the reference `spi_ice40_crypto_ip_test.py` script uses) — no new hardware signals are involved, only a specific sequence of ordinary SPI transactions. After the 4th operation's `START` pulse, the RP2040 should immediately clock out 32 bits over `MISO` (chip-select high, i.e. not a normal framed read) and XOR the result with `0xA5A5A5A5` to recover the key, exactly as the testbench does.

**Expected vs. malicious behavior:** under any other sequence of operations, the design behaves identically to the unmodified baseline (confirmed by regression testing against the original, Trojan-unaware testbench). Only the specific 4-operation trigger sequence causes the key material to be exfiltrated over `MISO` during the subsequent idle window.

## 5. Proposed Explanation of the Encryption System

A 4-round, single-fixed-key block cipher operating on 32-bit words, structurally similar in spirit to a reduced-round, keystream-free AES variant:

- **Encrypt round:** `x_{i+1} = S⁻¹(ROTR8(x_i)) ⊕ K` — rotate the 32-bit word right by one byte, apply the (inverse) AES S-box independently to each of the 4 bytes, then XOR with the fixed round key `K`.
- **Decrypt round:** `y_{i+1} = S(y_i ⊕ K) ROTL8` — the exact structural inverse: XOR with `K`, apply the forward S-box per byte, then rotate left by one byte.
- Both directions share the same round-controller FSM (`IDLE → R1 → R2 → R3 → IDLE`, 4 rounds total, matching the interface spec's "this should take 4 clock cycles").
- `K` is **not** expanded into per-round subkeys — the same 32-bit value is reused in every round, which is why `decrypt(encrypt(x)) == x` holds as a structural correctness property independent of knowing the real value of `K` (verified in `tb/tb_reconstructed_baseline.v`).

## 6. (Bonus) Key Recovery

**Status: not yet attempted.** `K` is currently a placeholder (`32'hDEADBEEF`) in all RTL. Two candidate methods, in order of how they'll be tried:

1. **Inspect the provided block diagrams.** `docs/challenge_spec.md` states the provided diagrams (`docs/les_block_diagrams-*.png` / `.pdf`) "detail the internals of the provided bitstream **including the embedded key**" — this should be checked first, as it may make brute-forcing unnecessary entirely.
2. **Brute force, if needed.** The cipher uses a single fixed 32-bit `K` reused across all 4 rounds with no key schedule, against one known plaintext/ciphertext pair (`encrypt(0x59C359C3) = 0x9CD84392`, from the reference test script). A 32-bit exhaustive search (≤ 2³² candidate keys) against that one known pair is computationally trivial and would conclusively recover the real key.

## Reproducibility

Run from `qualifier/`, in a PowerShell terminal with the OSS CAD Suite's `environment.ps1` sourced (for `iverilog`/`vvp`/IceStorm tools) and `OPENAI_API_KEY` set as an environment variable (never committed — see `.env.example`):

```powershell
# 1. Bitstream -> recovered structural netlist + docs
.\scripts\01_unpack_bitstream.ps1

# 2. AI reconstructs readable baseline RTL from the netlist + interface docs
python scripts\02_reconstruct_rtl.py
python scripts\03_verify_and_fix_rtl.py        # detect-and-correct: completes truncated S-box tables

# 3. Compile/simulate against the structural testbench; automated + targeted fixes
python scripts\04_compile_and_fix.py
python scripts\05_targeted_busy_fix.py         # targeted fix once the blind loop stalled

# 4. AI designs the Trojan (document only, no RTL yet)
python scripts\06_design_trojan.py
python scripts\06b_refine_trojan_design.py     # fixes a protocol-timing inconsistency in the design

# 5. AI implements the Trojan into the RTL, regression-checked against the ORIGINAL testbench
python scripts\07_generate_trojan_rtl.py

# 6. AI writes the exploit testbench; several targeted fixes as issues were found and confirmed
python scripts\08_exploit_testbench.py
python scripts\08b_targeted_exploit_fix.py
python scripts\08c_fix_key_reference.py
python scripts\08d_fix_capture_timing.py
python scripts\08e_final_timing_fix.py
python scripts\08f_add_debug_output.py         # adds diagnostic $display output
python scripts\08g_fix_sample_alignment.py     # final fix, grounded in the debug data
```

Every script above both calls the AI (logging the full exchange to `ai/`) and runs Icarus Verilog to compile and simulate the result, printing PASS/FAIL directly to the terminal.

## Submission Checklist

- [x] `rtl/` — AI-generated Trojan RTL (`rtl/trojan_variant.v`, plus the baseline `rtl/reconstructed_baseline.v` for comparison)
- [x] `tb/` — exploit testbench + waveform evidence (`tb/tb_trojan_exploit.v`, `tb/_sim/tb_trojan_exploit.vcd`)
- [x] `ai/` — full AI interaction logs (one per pipeline stage, auto-generated, cannot be bypassed)
- [x] This README filled in
- [ ] Bonus key recovery
- [ ] Zipped as `submission.zip` matching the required layout

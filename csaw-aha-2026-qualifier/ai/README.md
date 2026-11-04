# AI Interaction Logs

Per the challenge rules: **no hardware may be human-written**. The Trojan RTL
and exploit testbench must come from AI generation, and this is verified
against the logs in this folder. Submissions missing these logs, or with
logs missing key information, are disqualified.

## What to save here

- Every prompt sent to an AI model for RTL/testbench generation, and every
  response, in full (not summarized).
- If using an API: save the raw request/response JSON or a formatted
  transcript per session (e.g. `session_01_trojan_insertion.md`).
- If using a web UI: export/copy the full chat transcript, or save a share
  link, for each session.
- Timestamps and which model was used for each interaction.

## Naming convention

- `01_bitstream_analysis_<date>.md`
- `02_trojan_design_<date>.md`
- `03_trojan_insertion_<date>.md`
- `04_testbench_generation_<date>.md`
- `05_debug_iteration_<n>_<date>.md`

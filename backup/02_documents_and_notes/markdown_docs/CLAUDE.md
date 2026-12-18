# PFB Channelizer — Claude Code Instructions

This is HemP's (Avgardesystems) 1:16 Polyphase Filter Bank Channelizer project, built on the open-source `theseus-cores` codebase, targeting an Ettus USRP X310 (NI USRP-2945, Kintex-7 XC7K410T, RFNoC 4.0).

## Start every session by reading

1. `HANDOFF.md` (imported below) — current state, last decision, open questions, next step.
2. If you need full architectural/forensic detail beyond the summary in HANDOFF.md, read `master_project_memory_handover.md` and `pfb_channelizer_roadmap.md` in this same folder.

@HANDOFF.md

## Working style — follow this exactly

HemP works to a "Forensic RTL & Bit-Level Analysis Protocol":

- Give exact bit patterns, exact cycle counts, and actual signal names from the RTL — not conceptual summaries. "It's a FIR filter so it filters" is not an acceptable answer; cite the actual always-block, register, and bit range.
- Walk waveforms cycle-by-cycle when analyzing timing or latency.
- Never make code or file changes without explicit permission first — propose the change, explain it, wait for a go-ahead.
- No LaTeX or dollar-sign math notation in explanations — plain text only.
- Prefer small, manual, guided steps over large automated batch changes.
- Treat simulation waveforms and `.bin`/`.wdb` capture files as ground truth — verify claims against actual sim output, not just the RTL as written.
- If HemP catches a mistake, re-derive from source and show the corrected derivation. Don't over-apologize — just fix it.

## Repo layout (this CLAUDE.md lives at the MyAV root, one level above these)

- `theseus-cores-master/theseus-cores-master/fpga-src/` — standalone, platform-independent DSP cores (Verilog, MIT license). This is the actual RTL: input_buffer, pfb_2x, circ_buffer, exp_shifter, downselect_2048, count_cycle, chan_top_2x.
- `theseus-cores-master/theseus-cores-master/fpga-rfnoc/m2_channelizer/noc_block_channelizer.v` — the RFNoC wrapper (noc_shell + axi_wrapper + setting registers + the DSP core).
- `theseus-cores-master/theseus-cores-master/uhd-theseus/` — UHD C++ block controllers + XML register definitions (SR_*, RB_*, NOC_ID).
- `theseus-cores-master/theseus-cores-master/gr-theseus/` — GNU Radio OOT module (host-side GRC blocks, tap generation).
- `commutator_sim/` — the Vivado project: synthesis runs, bitstream, `.xpr` file, waveform dumps.

Note: `theseus-cores-master/theseus-cores-master/` is an extracted zip, not a git repository (no `.git` folder) — there's no version history on it beyond what's in the `.wdb`/log files. If you want change history, `git init` it.

## When you finish something worth handing back to Cowork

Update `HANDOFF.md` (in this same folder): what changed, whether it's confirmed (simulated/synthesized) or still theoretical, and what the next step should be. Keep it short — this file is a snapshot, not a log. Don't rewrite it after every small step; update it at real checkpoints (a bug fixed and verified, a decision finalized, a block completed).

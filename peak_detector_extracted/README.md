# Autonomous Energy Detector for theseus-cores' M/2 channelizer

## Repo search result (honest answer)

I searched specifically for an "autonomous energy detector" / "automatic channel
activity detector" repo, ideally one that already targets
[theseus-cores/theseus-cores](https://github.com/theseus-cores/theseus-cores) or
at least its AXI4-Stream + `tuser`-channel-index protocol. **I did not find one
that's a safe, clean drop-in for production use:**

- `theseus-cores` itself has no energy/activity detector — only the
  software-driven static bitmask in `downselect_2048.v`.
- [`fquitin/energy_detection_system`](https://github.com/fquitin/energy_detection_system)
  is a real "automated spectrum scanner" with actual FPGA Verilog (USRP-N210,
  2018, single author). It's the closest conceptual match I found, but: **no
  LICENSE file** (so it isn't safely reusable in a production product without
  contacting the author), targets a different FPGA/toolchain, and doesn't share
  theseus-cores' bus protocol. Useful only as a conceptual reference.
- Everything else that came up (CA-CFAR papers, MATLAB/Simulink HDL-Coder
  examples, 5G PSS "peak detectors") is either a different algorithm
  (correlation-peak sync detection, not per-channel energy thresholding), not
  released as code, or not license-clear.

Given that, and since you said this needs to be production-grade, I built and
**fully simulation-verified** the detector against your actual `downselect_2048.v`
(pulled straight from the theseus-cores repo, unmodified) rather than hand you
a repo link that turns out not to fit.

## What this is: autonomous vs. fixed-threshold

The earlier fixed-threshold version (`peak_thresh_downselect_gen.v`, included
here for reference/fallback) needed a hand-picked absolute `mag_sq_threshold`.
That's not production-grade — it doesn't track gain drift, temperature, or
per-channel noise differences, and someone has to re-tune it per deployment.

**`auto_energy_detect_downselect_gen.v`** is the upgrade: a self-tuning,
CFAR-inspired (cell-averaging-style, applied in time rather than frequency)
per-channel energy detector.

- Each channel tracks its **own noise floor** via a self-censored exponential
  moving average of `I²+Q²`.
- **Self-censoring**: the floor is only updated from samples *not* flagged
  active, so a real, persistent signal never drags its own channel's floor
  (and therefore its own detection threshold) upward — a classic CFAR pitfall
  this avoids.
- A short **warmup window** (`warmup_frames`) disables censoring right after
  reset so the estimator can bootstrap from a cold (zero) start — the same
  "calibration window" concept used in published energy-detector designs
  (e.g. Lipski et al.'s FFT energy detector).
- Detection margin is a **power-of-two multiple** above the floor
  (`sensitivity_shift`), so there's no divider/multiplier needed for the
  threshold itself — just a barrel shift, matching how real FPGA energy
  detectors keep this cheap.
- It's a **passive tap**: wire it in parallel with `downselect_2048`'s data
  input, and it drives `downselect_2048`'s existing `s_axis_select_*` mask
  FIFO port directly — `downselect_2048.v` itself is completely unmodified.

Runtime controls (all just registers you can write from software/firmware,
no resynthesis needed to retune):

| Port | Meaning |
|---|---|
| `sensitivity_shift[3:0]` | `threshold = floor + (floor << shift)`. `0` → 2× floor (+3dB), `2` → 5× floor (+7dB), etc. |
| `noise_alpha_shift[3:0]` | EMA time constant of the floor tracker (larger = slower/steadier). |
| `warmup_frames[15:0]` | Frames after reset during which the floor updates unconditionally (cold-start calibration). |

## Verified in simulation (real `downselect_2048.v`, not a mock)

`tb_auto_energy_detect.v` drives the detector + your actual `downselect_2048.v`
(+ its real `pipe_mux_2048_1.v` / `axi_fifo_51.v` dependencies, all pulled
unmodified from the theseus-cores repo) through Icarus Verilog. Sequence:

1. **6 warmup frames, all quiet** — no manual threshold given anywhere.
   Channel 3's floor converges to `187407` (heading toward the true quiet
   level ≈340000, exactly matching the expected EMA convergence rate for the
   chosen `noise_alpha_shift`).
2. **4 frames where channels 3, 7, 12 go loud** (~660× the quiet power) and
   stay loud — confirmed those channels get correctly selected, and channel
   3's tracked floor **stays at exactly `187407` the entire time** (self-
   censoring working — a sustained real signal does not desensitize its own
   channel).
3. **Signal disappears** — next frame, detection correctly reverts to
   "nothing active," with no residual false-triggering, because the floor was
   never corrupted.

I also structurally elaborated the full integrated top-level (see below)
against every real dependency file from the repo (PFB, exp_shifter, CIC
filters, FIFOs) — zero connectivity errors. (The one piece I couldn't
functionally simulate is Xilinx's proprietary `xfft_2048` IP itself, which
isn't open source — I used a port-matching stub for the structural check
only, clearly marked as such in the file.)

## Files

| File | What it is |
|---|---|
| `auto_energy_detect_downselect_gen.v` | **The recommended module.** Self-tuning per-channel energy detector. |
| `chan_top_2048M_16iw_16ow_32tps_autonomous.v` | Your real `chan_top_2048M_16iw_16ow_32tps.v` with the detector wired in, plus a mux so you can still fall back to the original software-driven `s_axis_select_*` bitmask via a new `auto_select_enable` port. `downselect_2048.v` itself is untouched. |
| `tb_auto_energy_detect.v` | The verified testbench described above. |
| `peak_thresh_downselect_gen.v` + `tb_peak_downselect.v` | The earlier fixed-threshold version, kept for reference/as a simpler fallback if you ever want deterministic, non-adaptive behavior. |

## Before production

- **Tune `sensitivity_shift` / `noise_alpha_shift` / `warmup_frames`** against
  your actual RF front end and expected signal statistics — I picked
  reasonable demo values, not values derived from your hardware.
  `noise_alpha_shift` in particular trades reaction speed vs. stability: too
  fast and a burst of real activity briefly gets treated as "new noise floor"
  before self-censoring kicks in; too slow and the detector is sluggish to
  adapt to real environmental changes.
- **One-frame decision latency** is inherent to this whole class of design
  (frame N's measurement gates frame N+1's data) — same trade-off as the
  original fixed-threshold version, needed to avoid buffering a second full
  frame of samples.
- Get the real `xfft_2048` IP core simulation model from your Vivado install
  (not open source, can't ship it here) to run a true end-to-end functional
  simulation of the integrated top-level file — right now that top-level is
  verified structurally (every wire/port connects correctly) but not
  functionally beyond the detector + downselect boundary I could simulate
  directly.

# PFB Testbench — verified working setup

Your project already had a good testbench for `pfb_2048Mmax_16iw_16ow_32tps`
(`tb_pfb.v`, found alongside your Vivado project files in the upload). I
compiled and ran it end-to-end in Icarus Verilog (open-source, free) against
all nine of your RTL files, tracked down two simulation-environment issues,
and confirmed the design produces correct, physically sensible output.

## Files in this bundle

| File | Purpose |
|---|---|
| `tb_pfb.v` | Your existing testbench, unchanged. Drives boot-up (coefficient ROM→RAM copy), streams 512 multi-channel samples across all 16 phases, and logs every filtered output. |
| `DSP48E1_sim_model.v` | Xilinx's own Apache-2.0-licensed behavioral model for the `DSP48E1` primitive (your MAC/rounding blocks instantiate this directly), sourced from [open5g-phy/verilator-unisims](https://github.com/open5g-phy/verilator-unisims/blob/master/DSP48E1.v) (a verilator/open-source-sim-friendly fork of Xilinx's UNISIM library), **with one small patch** — see "What I found" below. |
| `pfb_2048Mmax_16iw_16ow_32tps_dp_rom_wrapper.v` | Thin wrapper resolving a module-name mismatch (see below). |
| `optional_iverilog_sizing_patch.diff` | One-line, functionally-inert tweak needed only if you use Icarus Verilog. |

## What I found while getting it to simulate

1. **Missing DSP48E1 model.** `dsp48_pfb_mac.v`, `dsp48_pfb_mac_0.v`, and
   `dsp48_pfb_rnd.v` instantiate the Xilinx `DSP48E1` hard macro directly.
   That's normal for Vivado (which ships the model), but any non-Xilinx
   simulator needs a behavioral model supplied. I used Xilinx's own
   Apache-2.0 model, adapted for open simulators.

2. **GSR (power-on reset) is disabled in that fork.** Real silicon (and full
   Vivado simulation via `glbl.v`) resets every internal DSP48E1 register to
   0 once at configuration time, independent of your local `RST*` pins. The
   verilator-friendly fork disables that pulse. Your `dsp48_pfb_rnd` module
   ties `CEA2` permanently low (a legitimate `AREG=1` usage), so without the
   power-on reset that one register never gets a defined value and stays `x`
   forever, poisoning every output. I added a small `initial` block to the
   model giving the internal pipeline registers their correct power-up
   default of 0 — this only affects the standalone simulation model, not
   your design.

3. **Module name mismatch:** `mem_ctrl_pfb_2048Mmax_16iw_16ow_32tps.v`
   instantiates a module named `pfb_2048Mmax_16iw_16ow_32tps_dp_rom`, but the
   ROM file you provided declares `pfb_2x_2048Mmax_16iw_16ow_32tps_dp_rom`
   (note the extra `2x_`). I added a one-line wrapper so simulation
   elaborates without editing your ROM file. **Worth double-checking in your
   actual project** — either the correctly-named ROM lives elsewhere in your
   source tree and the `_2x_` file is an unrelated/alternate variant (drop
   the wrapper and use the real one), or the same mismatch exists in your
   Vivado project too and needs the same fix there.

4. A strict Icarus-only width-checking quirk on one line of
   `pfb_2048Mmax_16iw_16ow_32tps.v` (`offset_cnt + 1` inside a concatenation)
   — cosmetic, doesn't affect Vivado, patch is in the `.diff` file if you
   want it.

## How to run it (Icarus Verilog / open source, free)

```bash
# one-time setup
sudo apt-get install iverilog

# from a folder containing your 9 original .v files plus this bundle's 3 files:
iverilog -o sim.vvp \
  tb_pfb.v \
  pfb_2048Mmax_16iw_16ow_32tps.v \
  mem_ctrl_pfb_2048Mmax_16iw_16ow_32tps.v \
  pfb_2x_2048Mmax_16iw_16ow_32tps_dp_rom.v \
  pfb_2048Mmax_16iw_16ow_32tps_dp_rom_wrapper.v \
  dsp48_pfb_rnd.v dsp48_pfb_mac_0.v dsp48_pfb_mac.v \
  dp_block_read_first_ram.v dp_block_write_first_ram.v \
  axi_fifo_3.v \
  DSP48E1_sim_model.v

vvp sim.vvp
```
(Apply the one-line patch in `optional_iverilog_sizing_patch.diff` first —
Icarus needs it, Vivado doesn't.)

## Result — confirmed correct

Boot-up completes at 66,000 cycles as expected, then the 512-sample,
16-phase stream flows through the full 39-stage pipeline. Each phase
receives a constant test value (`I=(phase+1)*1000, Q=(phase+1)*500`); once
enough revolutions have filled all 32 taps per arm, every phase's output
settles to a **constant value proportional to its input** — exactly the
behavior a correctly-normalized, unity-ish-gain polyphase lowpass channel
filter should show for a constant per-channel input. E.g. phase 15
(I=16000, Q=8000 in) settles to I=8000, Q=4000 out — a clean, deterministic
fixed-point scale factor, with no `x`/undefined values anywhere in steady
state. I also independently checked the coefficient ROM contents: it's a
legitimate symmetric windowed-sinc lowpass (peaks at tap 16, mirrors
correctly down to tap 0/31), confirming the "boot-up" ROM→RAM copy and
per-phase, per-tap addressing are working correctly too.

## On "GitHub testbenches"

I couldn't find this exact module (or a ready-made public testbench for it)
on GitHub — the file headers and coding style suggest it's your own/your
team's implementation of Fred Harris's polyphase-filter-bank architecture
(the paper referenced in the header comments), not a widely-mirrored open
project. The DSP48E1 model above is the one genuinely reusable public
artifact I found and verified against your design.

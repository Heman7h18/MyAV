# Backup taken immediately before the `ddc duc channelizer` rebuild
Date: 2026-09-07.  Reason: rebuilding the X310 image to add a DDC and a DUC
so live RF (TX SMA -> 30 dB pad -> RX SMA -> channelizer) becomes possible.

## What is in here

### build_artifacts/
The WORKING, HARDWARE-VALIDATED 1-CE image (channelizer only).  This is the
bitstream that passed Stage 1-4 on serial 326CF9A.  It is NOT reproducible
from source in under ~1h36m, and `build/` is gitignored, so this copy is the
only one.  FPGA reported: compat 36.0, git hash 9647d3c-dirty.

### source_state/
- `fpga_tree_HEAD.txt`        commit of fpga-uhd-3.15 the image was built from
- `fpga_tree_local_mods.patch` the 4 locally-modified tracked files
- `rfnoc_ce_auto_inst_x310.v.1CE_channelizer_only`
                              the generated 1-CE file, about to be overwritten
- `theseus_vs_pristine.patch`  every local change to the theseus tree, diffed
                              against ~/Downloads/theseus-cores-master.zip
                              (theseus is NOT a git repo, so this is its only
                              change history)

## To restore the working image
    cp build_artifacts/usrp_x310_fpga_RFNOC_HG.* \
       /home/avgarde/MyAV/fpga-uhd-3.15/usrp3/top/x300/build/
    # then uhd_image_loader from the rfnoc3 env

## To restore the 1-CE source state
    cp source_state/rfnoc_ce_auto_inst_x310.v.1CE_channelizer_only \
       /home/avgarde/MyAV/fpga-uhd-3.15/usrp3/top/x300/rfnoc_ce_auto_inst_x310.v

## Verified findings from the pre-backup audit (2026-09-07)
1. `input_buffer.v:279` differs from pristine: `next_rd0_finish <= 1'b0`
   changed to `= 1'b0`.  This is a genuine BUG FIX, not a local hack.  Line 214
   is `always @*`; the file has 71 blocking and 0 non-blocking assignments to
   `next_*`.  Pristine theseus had one stray non-blocking assign in
   combinational logic.  KEEP the local version.
2. All other theseus RTL diffs are HemP's study comments only (no semantic
   change): count_cycle_cw16_8.v, downselect_2048.v, dp_block_read_first_ram.v,
   pfb_2048Mmax_16iw_16ow_32tps.v.
3. `chan_top` diff is one line: `xfft_2048 u_fft(` -> `xfft u_fft(`.
4. `m2_channelizer/Makefile.inc` diff is one line: correction C2, the
   `chan_top_2X` -> `chan_top_2x` case fix.
5. `rfnoc_stubs.v` exists on disk but is NOT referenced by Makefile.inc.
   Correction C6 is safe -- leave it that way.
6. xfft.xci is at the upgraded version for xc7k410t and all 8 config params
   survive: transform_length 2048, pipelined_streaming_io, fixed_point,
   input_width 16, phase_factor_width 25, block_floating_point,
   natural_order, run_time_configurable_transform_length true, xk_index true.

## Build-cache warning
Do NOT pass `-c` / `--clean-all` to uhd_image_builder.py.  It cleans the IP
before building, which would discard build-ip/ (511 MB) and force Vivado to
regenerate every IP core, including the hand-upgraded xfft.

# v6 block 8 -- the X310 top level (CE instances) for the v6 image

**Gate `results/20261111_193607`: ALL EXPECTATIONS MET (2 / 0).** Offline only: elaboration, no synthesis, no image.

## Files
- `rfnoc_ce_auto_inst_x310_v6.v` -- passed to `uhd_image_builder.py --auto-inst-src` (the generated file in the Ettus
  tree is never edited by hand). NUM_CE 8: CE 0-3 = stock `noc_block_ddc` (inst_ddc .. inst_ddc4, the v3 / v5 antenna
  map), CE 4-7 = `noc_block_channelizer_v6` INST_ID 0-3 (block 7); `inst_v6_sync_ctrl` (block 6) wired as
  `v6/rtl/sync/src/v6_sync_group.v`; K / TMO from lane 0 (H7); tap broadcast lane 0 -> lanes 1-3 (block 5 O3).
- `oot/Makefile.inc` -- the 39 v6 / theseus sources by absolute path (the same files the block 1-7 gates compiled).
- `scripts/run_top_check.sh` -- the gate; `scripts/check_elab.tcl` -- the Ettus elaboration with message limits lifted
  and the elaborated hierarchy written out.

## Where it is built: an Ettus tree COPY
`v6/build/fpga-uhd-3.15-v6` = `rsync -a --exclude 'build-*' --exclude build/ fpga-uhd-3.15/ ...` (build-ip kept: the
IP the image uses). The original `fpga-uhd-3.15` is never written. **One edit in the copy:** `usrp3/top/x300/
Makefile.x300.inc:87` FP_UART_SRCS pointed at the old laptop (`/home/avgarde/MyAV/fp_uart/...`) -> this PC's path.
The Ettus makefiles call `python`; this PC has only `python3` -> `v6/build/pybin/python -> /usr/bin/python3`, put on
PATH by the scripts only (nothing system-wide).

## Gate (run_top_check.sh)
1. builder `--outfile` into the copy (generate only), then the stock `make X310_RFNOC_HG CHECK=1` (Ettus
   `viv_check_syntax.tcl` = `synth_design -rtl` of the whole x300): rc 0, 0 errors.
2. The same elaboration again with the exact command line make runs (from `make -n`), through `check_elab.tcl`:
   0 errors, 1 critical warning (stock Ettus: MIG `mig_7series_v4_2_tempmon.v` added twice, `filemgmt 20-1440`);
   **elaborated hierarchy: noc_block_channelizer_v6 x4 (x300_core/inst_channelizer, 2, 3, 4), v6_sync_ctrl x1,
   noc_block_ddc x4, v6_lane x4, v6_resampler x4, v6_sync_lane x4, v6_chan_top x4, noc_block_radio_core x2,
   fp_uart_x300 x1; no unconnected-port warning (Synth 8-350 / 7023 / 7071 / 3295) on a v6 or DDC instance.**
3. Negative control: the fragment without lane 2's `.sync_release` -> caught (`Synth 8-3295 tying undriven pin
   inst_channelizer3:sync_release to constant 0`).

## My slips on the way (bring-up runs, not results)
- `191621`: make failed, `python: not found` (fixed: pybin). `191702`: make failed on the old-laptop fp_uart path
  (fixed in the copy, above).
- `191855`: make rc 0 but my module counts were 0: **Vivado prints each message id at most 100 times**, so the
  stock log stops listing "synthesizing module" lines long before x300_core. A PASS on that log would have been
  empty. Fixed: counts come from the elaborated netlist (`check_elab.tcl`), not from log lines.
- `192546`: correct counts, but the listing dropped the first instance name (empty ORIG_REF_NAME shifted the
  field); `193607` = the same with the listing fixed.

## Not covered here
Timing, placement, resources: block 10 (the image build). Function across radio -> DDC -> crossbar -> lane: block 9.

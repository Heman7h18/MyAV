# Plan: 4 channelizers + antenna switch in ONE image and ONE host process

**Status: PROPOSED (2026-10-08 evening, Claude Code, HemP on autopilot). Nothing here is executed before HemP
approves it.** Three fresh-context adversarial reviews done (cycle 1: 13 findings, cycle 2: 10, cycle 3: 6;
the 3-cycle bound is reached). Findings are folded in below; the ones left as trade-offs are in section 8. Cross-model review skipped (HemP's standing rule). Local only.

Goal: one X310 image with the four v4.5 activity-gated channelizers AND the front-panel UART on DB-15 pin 3,
and one host process (`rx_channelize_multi --v4`) that streams the channelizers and takes live antenna
selection (any combination of the 8 outputs) from the GNU Radio GUI -- both at the same time.

## 1. Decisions for HemP (before anything starts)

| # | question | recommendation |
|---|---|---|
| D1 | Approve this plan (build 3 = v4.5 + fp_uart, host integration, tests below)? | yes |
| D2 | **E6 rate bar.** CONSTRAINTS row "HW stream rate, v4.5" says 400,000 rec/s +/-0.1 % **in every second**. The certified run `host_v4/hw_20261002/e6_rate.log` does NOT meet that literally: per-second 394,576..406,960 (up to 1.7 % off). PASS was declared on V4 VERDICT + the 20 s mean (~400,208). Cause (cycle 3): in silence the zero frames come from `tick()` on each 20 ms recv timeout (`rx_channelize_multi.cpp:279-282`), about 510 frames per tick, so one second can hold a tick more or less (+/-2 %); and the reporter's "second" is a `sleep_for` loop (`:432-434`), not measured time. A per-second +/-0.1 % bar cannot be met by this reporter. Choose: (a) a looser per-second band (NOT recommended: any band chosen to fit one run is a loosening dressed as a fix), or **(b) fix the reporter first (part of H): rates from measured elapsed time (steady_clock) over the whole run; bar = run mean of rec/s within +/-0.1 % of 400,000 and FRAME_COUNT advance / elapsed within +/-0.1 % of 25,000, plus V4 VERDICT PASS; per-second values reported, not judged.** Under (b) build 2's E6 certificate is re-run if the v4.5-only image is ever used again (B6-3). | (b), written into CONSTRAINTS by HemP |
| D3 | E6 names "the v4.5 image (build 2)". Extend it, unchanged otherwise, to build 3? | yes |
| D4 | New HW row for the combined image (section 6, W2). | approve as written or edit |
| D5 | `--antsw` opt-in (default off = today's v4.5 host, except that unknown options are now refused) or always on? | opt-in |
| D6 | GUI: two windows (validation GRC in sdr_env + antenna GUI in rfnoc3, no change) now; check boxes inside the validation GRC later? | two windows now |

## 2. Facts this plan relies on (checked against source)
- The Ettus tree already contains both designs, **no RTL edit needed**: v4.5 block list
  (`rfnoc_ce_auto_inst_x310.v`, NUM_CE 8, INST_ID 0-3, md5 16f9a72b = build 2) and `fp_uart_x300_i`
  (`x300_core.v:677-682`; radio_clk/radio_rst; radio 0 ch 0 regs 248-251, RB 24; readback mux `:713`),
  `FP_UART_SRCS` in `Makefile.x300.inc`, E5 in `x300_pcie_int.v:366`. Outside build folders, only
  `x300_core.v` and `Makefile.x300.inc` are newer than build 2's post_synth.dcp; build 2's SOURCES_MD5 passes.
- Build 2: `build_v4_gated.sh` synthesis stopped BY HAND after post_synth.dcp, then `impl_incr.tcl`
  (incremental vs build 1's routed checkpoint, REF hard-coded) -> 2h19m, met only after post-route phys_opt
  (routed -0.072 -> +0.016): bus_clk +0.054, ce_clk +0.022. Archived and md5-OK:
  `bitstream_archive/v45b2_build_outputs_20260929/impl/post_route.dcp`.
- Timing risk for fp_uart: worst radio_clk path in build 2 is the radio_rst fan-out (fo 6,623, +0.083 ns, 95 %
  routing); fp_uart adds ~167 synchronously reset FF to it.
- **The only copy of the antenna-switch routed checkpoint** is `top/x300/build-X310_RFNOC_HG/post_route.dcp`
  (md5 a52d312f); `bitstream_archive/antsw_build_outputs_20261008/` has no .dcp, the 17:24 backup tarball
  neither. A new build would overwrite it.
- Only one process can own the USRP -> the antenna port must live inside `rx_channelize_multi`. Its v4 path:
  register access under `g_ctl` (`rx_channelize_multi.cpp:107,140-141`), control thread `tc` (`:407`), ZMQ
  context made after device open (`:633`), sockets bound after open (`:390-391`), `zmq_ctx_destroy` `:504`,
  port-distinctness check `:564-569` (no 5570), option parser `:520-540` with **no final else** (an unknown
  option goes on to open the device), exit 3 = antenna frontend absent (`:626`).
- UHD `user_reg_read64` = write readback address + read: two transactions, no lock across them. UHD's own
  overrun handling runs inside recv() outside `g_ctl` on Radio_0 port 0; whether it reads back is unknown
  (UHD source not on disk). The antenna GUI polls `status` every 1 s.
- Binaries behind certified evidence: `rx_channelize_multi_v4` (md5 7e592eb2, E6 run), `fp_uart/host/antsw_host`
  (bench 2026-10-08). The test scripts rebuild both in place.
- Memory: ~12 GB available now of 15; build 1 peaked 11.3 GB, build 2 ~9.4 GB. Disk 82 GB free.
- Licence ends 2026-10-18.

## 3. Build 3 (FPGA) -- no RTL edit
- **B0 archive first:** copy `build-X310_RFNOC_HG/` (antsw checkpoints + reports) into
  `bitstream_archive/antsw_build_outputs_20261008/build-X310_RFNOC_HG/` + MD5.txt, verify, then rename the folder
  aside; move `build/` contents (antsw .bin, already archived) aside so `build/` is empty.
- **B1 source record:** git status of `fpga-uhd-3.15` + newer-than check = exactly `x300_core.v`,
  `Makefile.x300.inc`; diff both against `ettus_pre_fpuart_backup_20261007/` = exactly the E8 hunks; build 2
  SOURCES_MD5 `md5sum -c` OK; fp_uart RTL md5 = latest PASS records (0c16df71 / 93448850); write
  `build3/SOURCES_MD5.txt` (all of the above + x300.v, xdc files, Makefiles, launch scripts).
- **B2 sims (floor):** no new RTL. fp_uart full sim + `run_antsw_tests.sh` already PASS on these md5s
  (re-run only if an md5 differs); channelizer RTL md5-identical to build 2; the real x300_core wiring is
  checked in the routed netlist (B5), as for the antsw image.
- **B3 synthesis, automated stop:** `build3/launch_synth.sh` refuses unless B0 is done, no other Vivado runs and
  >= 10 GB memory is available (HemP closes browsers/IDE first); logs memory every 30 s; runs
  `build_v4_gated.sh` unchanged; a watcher stops the synthesis once the log shows
  "Command: opt_design" and post_synth.dcp has been stable 30 s (build 2's stop point, no person needed). The
  real Vivado is several wrappers deep (uhd_image_builder -> make -> launch_vivado.py -> vivado -> loader ->
  lnx64 binary, no exec), so the launcher starts the build in **its own process group** (setsid) and the watcher
  stops that whole group, then confirms that no `vivado` process is left before anything else starts.
  Archive post_synth.dcp + MD5. Check: netlist has `fp_uart_x300_i` and 4 x `chan_activity_det`; post-synth
  utilisation delta vs build 2 post-synth is fp_uart-sized.
- **B4 incremental implementation:** `build3/impl_incr_b3.tcl` = impl_incr.tcl with REF/SRC as arguments, REF =
  build 2 routed checkpoint (md5 checked), stop before placement if `fp_uart_x300_i` is missing, same
  directives and closure steps, new run folder, ~2h20m. Same preconditions as B3 (no other Vivado, >= 10 GB
  memory available, mains + cooling, memory log).
- **B5 gate:** all timing met (WNS/WHS >= 0), **radio_clk, bus_clk, ce_clk each >= 0 reported explicitly**,
  fresh reports; `verify_image.py` 11/11 plus ".bin differs from build 2 (fb808fd5) and antsw (280d7a05)";
  `check_netlist.tcl` PASS (Data[1] = UART txd only, other 11 pins stock, UART status on radio 0 only);
  utilisation shows fp_uart_x300_i + 4 x chan_activity_det + 4 x chan_pkt_gate. All in a new
  `build3/post_build_b3.sh` (post_build_antsw.sh is not reused); archive
  `bitstream_archive/usrp_x310_4x16_v45_fpuart_<date>.bin` + md5 + outputs. **Timing fails -> no flash.**
- **B6 if timing fails** (attempt 1 by 2026-10-10; decision by 2026-10-13): (1) impl_incr's own closure steps
  (automatic); (2) a full non-incremental Ettus build (`build_v4_gated.sh` to the end, ~3h10m, peak ~11.3 GB)
  -- **not known-good: the only earlier full flow (build 1, without E5) failed timing**; (3) HemP decides:
  keep two separate images (v4.5 / antsw) and reflash per use.

## 4. Host -- `rx_channelize_multi` serves both (written while B runs, tested after; no Vivado)
- **H0 archive** `rx_channelize_multi_v4` (7e592eb2) and `antsw_host` with md5 next to their evidence before
  any rebuild.
- **H-pre (read only, before H2):** read UHD 3.15's `rx_stream_terminator::handle_overrun` and the radio's
  readback use (UHD-3.15.LTS source, read only). If UHD reads back on Radio_0 port 0 while streaming, the combined
  host makes NO readback while streaming: `ant` = write PAIR, wait the computed 2-frame time + margin, report
  "sent" without a read; one marker-checked read only when streaming is stopped. Otherwise H1 as written.
- **H1 shared code:** move `Switch`, `exec()` and the REP serve step from `antsw_host.cpp` into
  `fp_uart/host/antsw_switch.hpp`. New in the shared `Switch`: every status read checks the "FPUA" marker in bits
  63:32 and retries up to 3 times, then answers `ERR` (a concurrent readback could have moved the readback
  address); option `live_status` (antsw_host: true = today; combined host: false = `status` answered from the
  values of the last `ant`, so the GUI's 1 s poll causes no readback while streaming). Error texts become
  host-neutral ("restart the host program"). `Switch::send` timing unchanged. Unit tests in `test_antsw.cpp` with
  a fake backend: marker wrong 1..3 times -> OK, 4 times -> ERR; cached status; no new command-line options.
  `run_antsw_tests.sh` must PASS with identical register traces and record the md5 of the new header.
- **H2 `rx_channelize_multi --v4 --antsw`** (opt-in, D5): fixed 9600 baud, chip address 0, port 5570 (today's
  literal trace `W f8 80005161`). Also the reporter fix of D2(b): rates from measured elapsed time.
  - final else in the option parser: unknown option -> exit 2 before device open; `--antsw` without `--v4` -> 2;
    5570 added to the port-distinctness check (vs --ctl-port, --meta-port, --zmq-base + k).
  - its own ZMQ context + REP :5570 bound **before** device open (clash -> exit 4); the v4 contexts untouched.
  - after device open: RB 24 on 0/Radio_0 port 0 must read "FPUA", else **exit 5** before streaming; bring-up
    CTRL 0, CTRL on, CLEAR after graph setup.
  - backend: `sr_write(a,d,0)` / `user_reg_read64(a,0)` on 0/Radio_0 under `g_ctl` (lock + 2 calls).
  - the :5570 thread starts only after all setup that can throw, and is closed + joined on every exit path
    (RAII guard) before any `zmq_ctx_destroy`.
  - documented: after a radio reset every `ant` answers ERR until the host is restarted (as antsw_host today).
  - without `--antsw`: no socket, no register access.
- **H3 offline evidence:** `run_host_v4_tests.sh` re-run (same expectations) + new CLI cases that are rejected
  before any device open (unknown option, --antsw without --v4, 5570 equal to another port) -> exit 2;
  `run_antsw_tests.sh` PASS. NOT offline: the OS-level 5570 clash (exit 4) is a valid command line and would open
  the device if the bind order were wrong, so it is checked by code review and on hardware in W0 (device free,
  a dummy listener on 5570). The combined host's bring-up, Radio_0 backend, exit 5 and teardown run first on
  hardware (W2) -- see section 8.
- **H4 numbering:** `--ant` and :5560 = RX antennas 0-3; :5570 `ant` = switch outputs 1-8 (Y0..Y7).

## 5. GUI
- No change now: `chan16_v45_validate.py` (sdr_env) and `antenna_select.py` (rfnoc3), two terminals, never
  stacked envs. Check boxes inside the validation GRC: later (D6).

## 6. Hardware (after HemP's flash decision; the archived .bin by md5; one flash, one power cycle)
- W0 floor: `ethtool enp0s25` 1000 Mb/s, `check_device_free.sh`; then the 5570-clash check (H3).
- W1 E6 rate on build 3 with the bar chosen in D2/D3.
- W2 (proposed row, D4), **no RF keyed** (silence, so the rate is fixed whatever the switch does):
  `rx_channelize_multi_v4 --v4 --ant 0,2 --antsw --secs 60`; seconds 10-40 a CLI loop sends 100 random
  selections; every reply OK; the D2(b) rate bar holds; 0 UHD overflow, no new RB 141, V4 VERDICT PASS; chip
  outputs measured after the last command == its byte. Then the manual antenna steps of 2026-10-08 (CLI table,
  GUI clicks) with streaming on.
- W3 data path on build 3 (E6 is silence only): walkie keyed into both antennas, `verify_2stream.py` PASS (same
  hot channel on both); validation GRC alerts "OK" and the antenna GUI switching at the same time; replies OK.

## 7. Bookkeeping
- Bench evidence of 2026-10-08, stated exactly: multimeter readings ant 1 -> Y0 and ant 2,3 -> Y1+Y2 (Y0 low);
  GUI clicks judged by `OK` replies and HemP's "working well". CONSTRAINTS row "chip on the bench" stays
  pending until every `ant n` and `none` is measured (HemP's manual validation).
- HANDOFF + CONSTRAINTS updated at B5 and after W.

## 8. Accepted trade-offs and open items (for HemP)
- **Readback race, UHD direction:** the marker check protects the switch's own reads only. If UHD itself reads
  back on Radio_0 port 0 while streaming (e.g. a time read in overrun recovery), a switch readback in between
  could make UHD read the wrong register. H-pre settles this before coding; the fallback is "no readback while
  streaming".
- **Combined-host glue is proven on hardware only** (bring-up order, Radio_0 backend under g_ctl, exit 5,
  teardown, the 5570 clash): rx_channelize_multi has no device-free mode, and adding one is a feature HemP has
  not asked for. The shared switch logic itself is proven offline through antsw_host --sim and the unit tests.
- **Timing:** build 2 closed only in post-route phys_opt (-0.072 -> +0.016); fp_uart adds load to the radio_rst
  net (+0.083 in build 2). Attempt 1 may fail; B6 lists what follows. Timing fails -> no flash.

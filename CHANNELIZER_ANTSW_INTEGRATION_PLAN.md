# Plan: 4 channelizers + antenna switch in ONE image, ONE host program, ONE GUI window

**Status: APPROVED by HemP 2026-10-13 (D1 yes; D2/D3 delegated to Claude; D4 new files; D5 always on; D6 one
window). Not started. Build start waits for HemP's "go" (laptop on mains, browsers closed).** Review record:
3 fresh-context adversarial cycles on the plan (2026-10-08) + 1 on the RFNoC placement and these revisions
(2026-10-13); findings folded in, trade-offs in section 9. Cross-model review skipped (HemP's standing rule).
Local only. Licence ends **2026-10-18** -- see the schedule in section 7.

## 1. Decisions (HemP 2026-10-13)
| # | decision |
|---|---|
| D1 | Plan approved. Antenna switch stays **outside RFNoC** (section 2). |
| D2 | Delegated ("your call"): stream-rate bar = section 6, written as exception **E9** (it replaces a per-second wording that cannot be measured). HemP may veto. |
| D3 | Delegated: the stream-rate test ("E6") is re-run on the new image with the D2 bar. |
| D4 | **Every new piece is a NEW file**; existing files stay byte-identical (list in section 4). |
| D5 | **Always on**: the new host always serves the antenna port; it needs the combined image. |
| D6 | **One window**: a new GRC with antenna check boxes + threshold + bandwidth + start/stop + status (section 5). |

## 2. Why the antenna switch stays outside RFNoC (D1)
- Where it is: `fp_uart_x300` in `x300_core.v:677-682`, on radio 0's settings bus (registers 248-251, readback 24),
  wrapping the stock front-panel GPIO (`x300_core.v:796-799`). The host reaches it through UHD's radio block
  ("0/Radio_0"), the same control path Ettus uses for the stock front-panel GPIO (`db_control`). Built, flashed
  and bench-tested 2026-10-08.
- An RFNoC block would still need the same `x300_core.v` edit (the DB-15 pins are top-level nets); it would add
  new RTL (noc_shell + settings + the UART) that must be simulated before any build, plus a crossbar port and a
  new placement next to a bus_clk margin of +0.054 ns -- not possible to do properly before 2026-10-18.
- The switch is a slow control function (9600 baud, a few commands per second). A crossbar port carries
  streams; the switch has no stream, so it gains nothing there.
- Costs of staying outside (accepted): tied to Radio_0 (a radio reset resets the UART -> restart the host);
  shares Radio_0's readback path with UHD (section 9); the `x300_core.v` edit is per device family. The 2945 uses
  the same X310 tree (carries over); a later RFSoC product does not use RFNoC 3 at all, so nothing is lost there.

## 3. Facts (checked against source, 2026-10-08/13)
- The Ettus tree holds both designs, **no RTL edit**: v4.5 block list (`rfnoc_ce_auto_inst_x310.v`, NUM_CE 8,
  INST_ID 0-3, md5 16f9a72b = build 2) + `fp_uart_x300_i` + E5 (`x300_pcie_int.v:366`). Outside build folders only
  `x300_core.v` and `Makefile.x300.inc` are newer than build 2's post_synth.dcp; build 2 SOURCES_MD5 passes.
- Build 2 = synthesis (`build_v4_gated.sh`, stopped by hand after post_synth.dcp) + `impl_incr.tcl` (incremental vs
  build 1's routed checkpoint) -> 2h19m, met only after post-route phys_opt (-0.072 -> +0.016): bus_clk +0.054,
  ce_clk +0.022. Archived, md5 OK: `bitstream_archive/v45b2_build_outputs_20260929/impl/post_route.dcp`.
- Timing risk for fp_uart: worst radio_clk path in build 2 = radio_rst fan-out (fo 6,623, +0.083 ns); fp_uart adds
  ~167 synchronously reset FF to it.
- **The only copy of the antsw routed checkpoint** is `top/x300/build-X310_RFNOC_HG/post_route.dcp` (a52d312f);
  not in `bitstream_archive/antsw_build_outputs_20261008/`, not in the 10-08 backup tarball.
- One process owns the USRP -> the antenna port lives in the streaming program. In `rx_channelize_multi.cpp` (the
  template for the new program): `g_ctl` (`:107,140-141`), control thread (`:407`), ZMQ context after device open
  (`:633`), binds after open (`:390-391`), `zmq_ctx_destroy` (`:504`), port check `:564-569` (no 5570), option parser
  `:520-540` without a final else, exit 3 = frontend absent (`:626`), stop flush `tick(true)` (`:247`), lag 100 ms
  (`:105`), drain before start (`:272`), streams start at thread start (`:278`).
- UHD `user_reg_read64` = write readback address + read, no lock across the two. UHD's overrun handling runs inside
  recv() outside `g_ctl`; whether it reads back on Radio_0 is not known yet (UHD source not on disk).
- GNU Radio 3.10 (sdr_env) has the qtgui check box; sdr_env has pyzmq 26.2. The GUI uses no UHD.
- Certified binaries: `rx_channelize_multi_v4` (md5 7e592eb2), `fp_uart/host/antsw_host` (22e2630c); the OLD test
  scripts rebuild them in place, so they are archived first (H0) and the old scripts are not run in this work.
- The 10-02 stream-rate log: per-second 394,576..406,960 rec/s; whole-run 492,983 frames x 16 / 20 s = 394,386
  rec/s (-1.4 %, because of start-up drain, the 100 ms lag and tick quantisation); PASS was declared on the verdict
  and the mean of the per-second values (~400,208).

## 4. New files (D4) -- nothing existing is edited except the docs (HANDOFF, CONSTRAINTS rows, this plan)
| new file | what |
|---|---|
| `rx_channelize_antsw.cpp` -> binary `rx_channelize_antsw` | copy of `rx_channelize_multi.cpp`'s v4 path + antenna port REP :5570 (always on) + rate reporter of section 6 |
| `fp_uart/host/antsw_switch.hpp` | the antenna logic (copy of antsw_host's Switch/exec) + FPUA marker check with 3 retries + "status" from cache with the cached fields marked as such |
| `fp_uart/host/test_antsw_switch.cpp` | unit tests with a fake backend: literal register trace, retry path, cached status |
| `host_antsw/run_antsw_combined_tests.sh` | builds the new host (warnings = fail), unit tests (+ASan/UBSan), CLI cases rejected before any device open, the new header's trace replayed in the existing xsim testbench `fp_uart/tb/tb_fp_uart_x300.v` + its negative controls, the GUI checks of section 5 |
| `build_chan16_v45_antsw.py` -> `chan16_v45_antsw.grc/.py` | the one-window GUI (section 5) |
| `build3/` (`launch_synth.sh`, `impl_incr_b3.tcl`, `post_build_b3.sh`, `SOURCES_MD5.txt`) | the FPGA build |
Unchanged, byte-identical: `rx_channelize_multi.cpp` + binaries, `antsw_host.cpp` + binary, `antenna_select.*`,
`chan16_v45_validate.*`, `run_host_v4_tests.sh`, `run_antsw_tests.sh`, all RTL.

## 5. The one-window GUI (D6): `chan16_v45_antsw.grc` (GNU Radio 3.10, conda sdr_env)
- = the validation GRC's content (16-channel power bars per antenna, spectrum of a chosen channel, threshold
  slider, bandwidth chooser, Start/Stop/Reset/Resend, status + alert lines; host control :5560, metadata :5561)
  **+ 8 antenna check boxes "ant n (Yn-1)" + one antenna status line** (:5570). Live: antennas, threshold and
  bandwidth can be changed in any order while streaming.
- Antenna status line capped like the validation lines (long toolbar labels vanish in Qt); a MISMATCH warning goes
  first on its line so it is never the part that is cut off.
- Offline gate (new script, before hardware): committed .grc/.py == regenerated; the real flowgraph (Qt offscreen)
  drives a fake host on :5560/:5561/:5570; editor-style evaluation sends nothing until armed; labels visible at 1366
  and 1920 px; check boxes -> the expected `ant` commands incl. a random burst and the MISMATCH case.
- Run: terminal 1 `./rx_channelize_antsw --ant 0,2 --secs 0` (no env needed); terminal 2 `conda activate sdr_env`
  then `python3 chan16_v45_antsw.py`. Never stack the envs.

## 6. Stream-rate bar for the new image (D2/D3, exception E9 -- HemP delegated, may veto)
"E6" = the hardware stream-rate test: both antennas streaming, check that each delivers 16 channels x 25,000
frames/s = 400,000 records/s with no errors. Its row says "+/-0.1 % in every second"; the reporter cannot measure
that (section 3). New bar, measured by the new host over a window from the FIRST to the LAST emitted record
(no stop flush), run length **60 s**, per antenna:
- records / window time within +/-0.1 % of 400,000 rec/s, and FRAME_COUNT advance / window time within +/-0.1 % of
  25,000/s (60 s makes one 20 ms tick = 0.03 %);
- **no stall:** no gap longer than 200 ms between two consecutive emissions to ZMQ (silence ticks every 20 ms);
- V4 VERDICT PASS, 0 UHD overflow, no new RB 141.
Per-second values are printed for information. The build-2 record stays as history with a note that it did not
meet the per-second wording; if build 3 fails and the v4.5-only image goes back on the device, its stream-rate
test is re-run with this bar.

## 7. Schedule (licence ends 2026-10-18)
| day | step |
|---|---|
| 10-13/14 | HemP's "go" -> B0-B5 build 3 (~3.5 h incl. checks). In parallel, no heavy job: H-pre, H code, GUI code |
| 10-14 | if timing met: offline tests of host + GUI; HemP's flash decision |
| 10-15 | if build 3 failed timing: attempt 2 = full build (~3h10m, not known-good) |
| 10-16 | last decision: combined image, or keep two images (v4.5 / antsw) and reflash per use |
| 10-17/18 | spare; no build starts on 10-18 |

## 8. Steps
**FPGA build 3 (no RTL edit)**
- B0 copy `build-X310_RFNOC_HG/` (antsw checkpoints + reports) into
  `bitstream_archive/antsw_build_outputs_20261008/build-X310_RFNOC_HG/` + MD5.txt, verify, move the folder aside;
  move `build/` contents (antsw .bin, archived) aside so `build/` is empty.
- B1 source record: `fpga-uhd-3.15` git status + newer-than = exactly `x300_core.v`, `Makefile.x300.inc`; both
  diffed against `ettus_pre_fpuart_backup_20261007/` = exactly the E8 hunks; build 2 SOURCES_MD5 OK; write
  `build3/SOURCES_MD5.txt` (incl. x300.v, xdc, Makefiles, launch scripts).
- B2 floor: fp_uart RTL md5 == the latest PASS records (0c16df71 / 93448850, full sim 20261007_143205, antsw tests
  20261008_115741); channelizer RTL md5 == build 2; no new RTL.
- B3 synthesis: `build3/launch_synth.sh` refuses unless B0 done, no Vivado running, >= 10 GB memory available;
  memory log every 30 s; `build_v4_gated.sh` unchanged, started in its own process group (setsid); a watcher stops
  the whole group once the log shows "Command: opt_design" and post_synth.dcp is stable 30 s, then confirms no
  `vivado` process is left. Archive post_synth.dcp + MD5. Check `fp_uart_x300_i` + 4 x `chan_activity_det` in the
  netlist; post-synth utilisation delta vs build 2's post-synth = fp_uart-sized.
- B4 `build3/impl_incr_b3.tcl` (REF = build 2 routed checkpoint, md5 checked; stop before placement if
  `fp_uart_x300_i` is missing; same directives + closure steps); same preconditions as B3; ~2h20m.
- B5 `build3/post_build_b3.sh`: all timing met, **radio_clk, bus_clk, ce_clk each >= 0 reported**, fresh reports;
  `verify_image.py` 11/11 + ".bin differs from build 2 (fb808fd5) and antsw (280d7a05)"; `check_netlist.tcl` PASS;
  utilisation shows fp_uart_x300_i + 4 x chan_activity_det + 4 x chan_pkt_gate; archive
  `bitstream_archive/usrp_x310_4x16_v45_fpuart_<date>.bin` + md5 + outputs. **Timing fails -> no flash.**
- Before B3 and B4: a fresh-context review of the three build3 scripts (they run unattended for hours).

**Host + GUI (no Vivado; written while the build runs)**
- H0 archive `rx_channelize_multi_v4` and `antsw_host` (md5) next to their evidence.
- H-pre read UHD 3.15's `rx_stream_terminator` overrun handling and the radio's readback use (read only). Ship rule:
  if UHD never reads back on Radio_0 port 0 while our streams run, `ant` replies are confirmed by readback (as on
  the bench); otherwise -- or if it cannot be settled -- `ant` while streaming = write + wait the 2-frame time,
  reply "sent (not read back)", and the GUI shows that wording.
- H1 `antsw_switch.hpp` + `test_antsw_switch.cpp`; H2 `rx_channelize_antsw.cpp`: fixed 9600 baud / chip address 0 /
  port 5570; final else in the option parser (unknown option -> exit 2 before device open); 5570 in the port check;
  own ZMQ context + REP :5570 bound before device open (clash -> exit 4); readback 24 must be "FPUA" (else exit 5)
  before streaming; bring-up CTRL 0, CTRL on, CLEAR after graph setup; Radio_0 backend under `g_ctl`; the :5570
  thread starts after all setup that can throw and is closed + joined on every exit path; section-6 reporter.
- H3 `run_antsw_combined_tests.sh` (section 4) all PASS; G1 the GUI and its offline gate (section 5).

**Hardware (after HemP's flash decision; archived .bin by md5; one flash, one power cycle)**
- W0 `ethtool enp0s25` 1000 Mb/s; `check_device_free.sh`; the 5570-clash exit 4 checked once (device free, dummy
  listener on 5570).
- W1 stream-rate test, section 6 bar, 60 s, silence.
- W2 (new row): 60 s, silence, seconds 10-40 a CLI loop sends 100 random antenna selections; every reply OK; the
  section-6 bar incl. no stall; chip outputs measured after the last command == its byte.
- W3 walkie keyed into both antennas: `verify_2stream.py` PASS (same hot channel), the one-window GUI showing it
  while HemP changes antennas, threshold and bandwidth.

## 9. Trade-offs and open items
- Two copies of the switch logic (antsw_host.cpp and antsw_switch.hpp) because old files stay untouched (D4); the
  new copy gets its own offline proof. Known open items (SR 249 RAW writable; after ERR timeout the pair may
  still go out) are handled in the new copy only.
- The new host's glue (bring-up order, Radio_0 backend, exit 5, teardown) runs first on hardware (W0-W2).
- Readback race: settled by H-pre or by the "sent (not read back)" mode.
- Timing: build 2 closed only in post-route phys_opt; attempt 1 may fail (section 7).

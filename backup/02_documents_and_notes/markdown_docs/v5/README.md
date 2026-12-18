# v5 -- 4 x 1:16 PFB channelizers + antenna switch, coherent start (HemP / Avgarde Systems)

Local work, never published. Started 2026-10-14 on HemP's "go" (build 3 + WP0 + coherent start).
**Status and numbers: `build/record/RESULT.txt` and `build/SUMMARY.txt`** (written by the build and the
post-build checks). Nothing in this folder flashes anything: flashing is HemP's decision.

**2026-10-14 result: image BUILT + VERIFIED, NOT flashed** --
`bitstream_archive/usrp_x310_4x16_v5_fpuart_20261014.bin` (md5 `908b9c163c303ffa1c5cefc7ee8246e6`): all timing met
(WNS +0.016 ns at the DAC fixture, WHS +0.003; bus_clk +0.054, ce_clk +0.048, radio_clk +0.078), verifier 11/11, routed
netlist: DB-15 pin 3 = the UART. Host + GUI: offline tests all met (`host/results/20261014_204157/`), host reviewed
(`host/REVIEW_20261014.md`). Nothing has run on hardware yet.

**2026-10-15: flashed by HemP and run on hardware.** The 10-14 operator window had three bugs (hidden LO and bandwidth
controls, chains coupled inside GNU Radio, an A vs B view built from two unaligned subscriptions); all fixed. The host now
publishes a frame-aligned **A-B pair stream** (:5559, command `xch`) and writes a run log (`v5/runs/`); tab 3 shows a
**lag scan** that proves (or disproves) the coherent start on hardware. **Full manual: `docs/v5_manual.html`.**

## What v5 is
| layer | what | new in v5? |
|---|---|---|
| FPGA image | X310 (XC7K410T): 2 radios -> 4 dedicated DDCs -> 4 gated 1:16 PFB channelizers (v4.5: detector + packet gate) + `fp_uart_x300` (UART on front-panel Data[1] = **DB-15 pin 3** -> SN74LV8153 antenna switch) | the **combination** in one image (no new RTL: v4.5 build-2 sources + the 10-08 antenna-switch module, each with its passing simulations) |
| host | `host/rx_channelize_v5` (UHD 3.15, rfnoc3): owns the USRP, streams every chain to ZMQ, serves control + the antenna switch | **new**: coherent restart, timed antenna switch, measured restart timeline |
| GUI | `grc/chan16_v5_operator.grc` (GNU Radio 3.10, sdr_env): one operator window | **new** |
| Vivado project | `../manual_sim/x310_v5/project/x310_v5.xpr`: the whole X310 v5 design, runs preset as built, two simulation sets | **new** |

## Coherent start (the main new function)
Every **start, bandwidth change, LO change and antenna change** ends in ONE coherent restart (`host/coherent.hpp`):
1. every chain stops (each radio's end-of-burst clears its DDC: `noc_block_ddc.v:267`, `axi_rate_change.v:100`, `ddc.v:205`);
2. bandwidth / LO applied (LO: the start waits for every tuned LO's `lo_locked` and for tune + 7 ms, `--lo-min-ms`);
3. antenna change: the switch byte is written as a **timed** radio setting at device time T0 (the radio settings bus is timed,
   `noc_block_radio_core.v:61,151`), so the chip output changes at exactly T0 + 2.0833 ms; the host confirms both UART frames
   by readback while every stream is still stopped;
4. every channelizer is soft-reset (SR 139: frame counter 0, epoch + 1);
5. every radio gets a **timed start at the same device tick T** (5 ns grid). After the last start command the host reads
   the device time back through every radio used: if it is still before T, no command was late; otherwise everything is stopped and repeated with twice
   the margin (`--margin-ms`, default 5 ms).

Result: gate frame f of every chain is built from the same DDC sample indices (8f .. 8f+7 after T), i.e. all channelizers
start on the same **sample** (same 5 ns radio tick). They do not start on the same ce_clk edge (samples reach each
channelizer through its own DDC and the crossbar) -- the sample index is what coherence needs. A UHD overflow on any chain
triggers a coherent restart of the whole group (UHD alone would restart only that chain, untimed).

Every restart is measured and published (`R` line on metadata :5561, statistics in the host's SUMMARY): command -> T,
slack at T, halt time, LO lock time, antenna-switch time, and the frame-counter offset between chains read back after T
(expected about 0; an untimed start shows hundreds of frames).

**Not given by v5** (later work, see `../CHANNELIZER_ANTSW_INTEGRATION_PLAN.md` and the EW redesign notes): the detector's
256-frame warm-up after every restart (10.24 ms at 200 kS/s) and its floor learning; a common open-channel decision for
all array elements; the same RF phase (two SBX LOs are independent: AoA needs a calibration per tune); timestamps inside
the channelizer packets (the host derives frame times from T).

## Folder map
| path | what |
|---|---|
| `build/run_v5_build.sh` | unattended build: preconditions -> Ettus synthesis (stopped after post_synth) -> incremental implementation -> checks; never flashes |
| `build/impl_incr_v5.tcl`, `build/post_build_v5.sh`, `build/verify_image_v5.py` | implementation (vs build 2's routed checkpoint), post-build checks, image verifier |
| `build/SOURCES_MD5.txt`, `build/record/` | source record; launch, memory/temperature log, timing, verifier and netlist-check results, RESULT.txt |
| `host/rx_channelize_v5.cpp` (+ `coherent.hpp`, `antsw_switch.hpp`, `v5_cmd.hpp`) | the host |
| `host/test_v5_host.cpp`, `host/run_v5_host_tests.sh`, `host/results/` | offline tests (fake device, parser, switch trace, CLI, port clash, GUI) |
| `grc/build_chan16_v5_operator.py` -> `grc/chan16_v5_operator.grc/.py` | the operator GUI (generated; the .grc opens in GNU Radio Companion) |
| `grc/v5_link_epy.py`, `grc/v5_chain_probe_epy.py`, `grc/v5_xcorr_epy.py`, `grc/test_v5_gui.py` | embedded blocks (host link, per-chain probe, A-B lag scan), GUI test against a fake host |
| `docs/v5_manual.html` | the manual: system, coherent start, FPGA, host, GNU Radio basics, every block, operation, coherence test |
| `runs/rx_v5_*.log` | one log per host run (not tracked by git) |
| `../manual_sim/x310_v5/` | Vivado GUI project + creation / verification scripts + `built_image/` (the archived image and reports) |
| `../bitstream_archive/v5_build_outputs_20261014/` | synthesis + implementation outputs, MD5.txt |

## Run (after HemP flashes the v5 .bin: ethtool 1000 Mb/s, check_device_free.sh, ONE flash, ONE power cycle)
```
./v5/host/rx_channelize_v5 --ant 0,2                    # terminal 1, no conda env needed
conda activate sdr_env; python3 v5/grc/chan16_v5_operator.py   # terminal 2 (never stack the envs)
```
Options: `--freq --rate --gain --thresh-db --margin-ms --lo-min-ms --sw-settle-ms --drain-ms --secs` (`--help`-style
errors list the ranges). Control commands (ZMQ REQ :5560): `start | stop | resync | thr <rx|all> <dB> | gain <rx|all> <dB>
| bw <Hz> | freq [<rx>|all] <Hz> | ant <1..8 list|all|none> | status | ping`. The old antenna GUI
(`fp_uart/grc/antenna_select.py`) still works: the host also serves its protocol on :5570.

## Operator window
Five status lines (host state + open channels per chain + LO/bw/gain/thr; last coherent restart with its measured times;
antenna switch with MISMATCH first; alerts; last command), the controls (LO MHz, bandwidth, gain, threshold, channel to
inspect, START / STOP / RESYNC, antennas 1..8 in any combination) and three tabs: **Activity** (per-channel power bars and a
10 s channel-vs-time raster per chain), **Channel** (spectrum, waterfall, I/Q of the selected channel per chain),
**A vs B** (from the host's frame-aligned pair stream: lag scan -- SAME FRAME (lag 0) = both chains on the same frame; a plain carrier reads UNDETERMINED --, phase
difference and coherence of the selected channel; absolute AoA also needs a phase calibration per LO tune).

## Vivado project (manual testing, showing the design)
```
source /home/avgarde/xilinx_shim/Vivado/2018.3/settings64.sh
vivado manual_sim/x310_v5/project/x310_v5.xpr
```
- Sources: exactly the 488 files the Ettus builder used for v5 (`v5_sources.txt`); top `x300`; runs preset to the v5 flow.
- `built_image/`: the archived image, its routed checkpoint (`File > Checkpoint > Open` for the device view / timing),
  reports and the build record.
- Simulation: `sim_1` = `tb_chan_multi` (four gated channelizers against a lockstep reference; stimulus in the sim folder,
  set a run time and Run All, ~1 h), `sim_fpuart` = `tb_fp_uart_x300` (the antenna-switch UART as wired in x300_core.v
  driving an SN74LV8153 model with antennas 1, 2, 8, none; prints `X300 VERDICT: PASS`).
- A fresh implementation run makes a NEW image; flashable only if timing is met and `v5/build/verify_image_v5.py` passes.
- Checked 2026-10-15 (`VERIFY_RESULT.txt`): 38 IPs current, full-chip elaboration OK (4 DDC, 4 channelizers + detectors +
  gates, E5, fp_uart), `tb_chan_multi` loads, `tb_fp_uart_x300` runs to `X300 VERDICT: PASS`.

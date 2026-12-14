# FPGA UI (v6 lanes, manual debug / verification) — 2026-12-07

`./run.sh` (system python3 + PyQt6, X11 via XWayland; also a tab in the main UI: "FPGA (v6 lanes, debug)").
Built from the 2026-12-07 mockup (`~/.gemini/antigravity/brain/acf0eee0-.../v6_fpga_operator_ui_mockup.html`); nothing of the
mockup left out. **The frequency scheduler (core) stays the primary controller**; this window is for checking and driving the
FPGA by hand. Every control here can also be done by the scheduler / `run_all.sh`.

## What it talks to
| port | what |
|---|---|
| 5590 REQ | `rx_channelize_v6 --mainapp` control: `status start stop thr gain freq bw mode ant pwr info regs` (`info` / `regs <lane>` added 2026-12-07, read-only) |
| 5591 SUB | host status: S lines (1/s per lane), T / G start-proof lines, E / N lines |
| 5600 + 4 lane + ch | IQ of ONE channel, only while "View stream" is ticked (raw lane: its port + 0 = 5612 for lane 3) |
| 5310 TCP | the core: JSON status in, `THR` / `GAIN` / `ANT` / `DISABLE` / `ENABLE` out |
| `config/lanes.conf` | start-time settings (laneL_raw, laneL_enabled, laneL_rate, oversubscribe) |

## Screen
* Top: image badge (FPGA 36.0, 4 x DDC + 4 x pfbquad, NOC ID) + **Probe image** (host `info`; with the host down `uhd_usrp_probe`
  from rfnoc3), run state, **MON / DF (shared LO)**, **Start / Coherent restart / Stop**, threshold (SR_THRESH_T), all-lane gain,
  antennas 1..7 (+ All / None, any combination), `--oversubscribe`, link A / B load bars (cap 9 Gb/s, 10 with oversubscribe).
* DF bar (in DF): shared LO + shared lane BW + Apply DF tune; Bypass disabled.
* Lane table: En, **Hold**, **Channelizer / Bypass (raw)**, LO, Rate / BW, Gain (Set or Return), DDC N / r, wire Gb/s +
  pkt/s, health (ovf / gaps / drops / fault / restarts / STOPPED).
* Tabs: 1 FPGA activity 4 x 4 (gate open % per channel; HackRF test burst 5 s on ch1 of a lane), 2 live FFT + I/Q of one
  channel (auto-scaled I/Q, dBFS), 3 last coherent start proof per lane (T / G lines) + SR / RB register readback (`regs`,
  Read now or every 2 s) + command / status log.
* One status line at the bottom (no popups).

## Rules (refused with the reason in the status line)
* Core running: LO / BW of a lane only after **Hold** on that lane (core `DISABLE L`: the scheduler stops scanning it; the
  radio keeps streaming). Threshold (6..24 dB), antennas, gain go through the core. MON / DF switch and host Stop refused
  (the core runs DF itself).
* DF: every lane through the channelizer: Bypass refused in DF, DF refused while a lane is raw.
* Bypass / En / oversubscribe are start-time settings: they wait in the pending bar; **Apply** (then **Confirm: restart now**)
  writes `config/lanes.conf` (temp file + rename, other keys / comments kept) and runs `run_all.sh restart-core` (log
  `run_logs/fpga_ui_restart.log`; monitoring pauses ~60 s, modules keep running); **Discard** leaves the file unchanged.
* Mouse wheel changes a field / slider only after it was clicked (scrolling never changes a value). Threshold is sent on
  slider release or 0.4 s after a click / arrow key; it shows the core's real value.

## Test without the USRP
`/usr/bin/python3 tests/fake_v6_host.py --raw 3` (same ports and line formats as the host; prints every command), then
`./run.sh`. 2026-12-07 tested against it standalone and embedded in the main UI (private headless GNOME Shell), also with the
real core (`mon_scheduler`) running against the fake host: Hold / LO / THR / gain via the core, refusals, Apply / Discard
(lanes.conf byte-identical), viewer (raw lane 3, lane 0 ch1 at LO + BW/4), registers, Start / Stop / Coherent restart, pop
out -> type -> Embed -> type. **Not yet on hardware.**

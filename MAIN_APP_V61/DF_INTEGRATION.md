# DF + AoA in the main application (MAIN_APP)

Naming (2026-12-03): the old CH1..CH4 are the FPGA lanes 0, 1, 3, 2 (CH3 = lane 3, CH4 = lane 2); dated sections below keep the names used at the time. Before the 2026-11-26 swap the numbers were CH3 = radar = lane 2, CH4 = cellular = lane 3. See docs/NAMING.md.

`~/radar2/MAIN_APP` = the main application (MON_final: core + modules + dashboard) **with DF and the AoA module integrated**
(2026-11-25). `~/radar2/MON_final` is unchanged and stays the hardware-verified monitoring-only version.
`MAIN_APP/DF` and `MAIN_APP/AOA` are where DF and AoA development continues (the standalone `~/radar2/DF` and
`~/radar2/AOA` are as backed up in ONLYDF).

## User decisions (2026-11-25)

| Question | Decision |
|---|---|
| How MON and DF share the one USRP-2945 | **DF runs inside the MON core** (`mon_scheduler`), which stays the only radio owner |
| Radio time for DF | **Monitoring stops completely while DF is active** |
| Who asks for DF | Modules on detection, the operator in the dashboard, the test tool |
| Where results appear | **DF panel in `mon_dashboard`** |

## How it fits together

Full block diagram: `design/main_app_block_diagram.png` (also `.svg` / `.html`; regenerate with `python3 design/make_main_diagram.py`).

```
                       mon_scheduler (the core, one process, owns the X310)
 modules ─5301-5304─►  MonScheduler (monitoring)  ◄─pause/resume─  DfLink  ◄─radio─  DF Freq Scheduler ─5802─► aoa_bridge ─► AoA logic
 dashboard ─5310────►        │                                       │                (5801 requests, 5803 results)
                             └──────────── UhdRadio: monitoring mode ⇄ DF mode ────────┘
 dashboard DF panel ─5801 (operator request) / 5803 (results)
```

* `mon_scheduler --df DF/config/df_scheduler.cfg` starts the DF Freq Scheduler inside the core (ports 5801-5803).
* Dashboard: `mon_dashboard [--df-sub-port 5803] [--df-module-port 5801] [--df-request MHz [--df-velocity M_S]]` — the DF
  panel under the lane cards: results table + log, "Monitoring PAUSED: DF has the radio", CF / velocity / Request DF /
  Stop DF (operator requests are SRC 0, shown as "operator").
* When DF needs the radio (requests active **and** an AoA connected, or a cycle running):
  1. `MonScheduler::pause_mon()` — the 4 scan threads and the 3 stream threads park (the open look is closed, a look in
     its dwell is dropped), then the monitoring streams stop. Parked threads keep their liveness tick fresh, so the
     watchdog does not restart a paused core; the heartbeat says `(monitoring paused: DF active)`.
  2. `UhdRadio::df_enter()` — drain, remember the monitoring gains, LO routing for DF (lanes 0/1 external, lane 2 internal +
     export, lane 3 companion; untimed, nothing streaming), DDCs pinned at 0 Hz (untimed).
  3. DF cycles: `df_tune()` = the verified timed, staggered, two-pass tune + lane 2 lock check + 5.0-5.14 GHz fallback;
     `df_capture()` = timed NUM_SAMPS_AND_DONE bursts **at one radio time on the three monitoring streamers**, same rate on
     all four lanes; each streamer's first packet must carry exactly that time, each burst exactly n samples.
     No new streamer is created on the X310.
* When DF no longer needs the radio: `df_exit()` (own LO per lane, monitoring rates and gains back) →
  `resume_mon()` (streams restarted with a timed start, every lane retunes on its next look) → monitoring continues.
* A DF request on the same CF after a monitoring interval: the link retunes by itself (the LOs moved meanwhile).
* The feed status message carries `"df_active": true/false`; the dashboard shows it.

## Build and run

```
cd MAIN_APP/cpp && cmake -S . -B build && cmake --build build -j8          # core (+ DF inside), dashboard, tests
cd MAIN_APP/AOA/aoa_bridge && make                                           # the AoA bridge
```
```
cd MAIN_APP/cpp && build/mon_supervisor --with-dashboard -- --gain 25 --lane1-gain 10 --bands runtime/air_gain.csv --df ../DF/config/df_scheduler.cfg
cd MAIN_APP/AOA/aoa_bridge && ./build/aoa_bridge --config config/aoa_bridge.cfg
```
1 GbE IMSI test (lane 3 cellular gets the full LTE bandwidth): add `--lane0-rate 1e6 --lane3-rate 22222222.222222 --lane3-module-rate 0`.
Lanes: lane 0 drone (A/RX1, buffer 5301), lane 1 terrestrial + air-maritime (A/RX2, buffer 5302), **lane 2 radar (B/RX1,
buffer 5304, no module; old name CH4)**, **lane 3 cellular / IMSI (B/RX2, buffer 5303; old name CH3, CH4 before 2026-11-26)**.
then the modules as before (MON_final README). A DF request: the dashboard's DF panel (CF, velocity, Request DF), or
`python3 MAIN_APP/DF/python/tools/df_send_request.py --cf 4.1e9 --velocity 15`.
Stop with SIGTERM / Ctrl-C only (never SIGKILL while streaming).

## Tests without hardware

| Test | Shows |
|---|---|
| `cpp/tests/df/test_df_integration.py` (8) | mon_scheduler's own code on the **TEST RADIO** (`build/tests/mon_scheduler_testradio`: monitoring = noise, DF = simulated sources at known angles, AoA team's steering model) + DF inside + AoA bridge + module + dashboard feed: monitoring looks before DF, **none during DF**, back after; the radio order stop → df_enter → df_tune → df_capture … → df_exit → start (the test radio refuses and prints ERROR on any wrong order); AZ/EL at the module within 3° of the simulated angles; heartbeat fresh during a long DF; no pause without an AoA; AoA loss gives the radio back; a failed DF capture; same CF again after monitoring; SIGTERM during DF; **the real `mon_dashboard` (offscreen)**: its DF panel sends an operator request (`--df-request`, the Request DF button's code), shows AZ/EL and "Monitoring PAUSED", closing it ends the request |
| `DF` `make test`, `AOA/aoa_bridge` `make test` | as before (packets, scheduler cycles, bridge known-angle tests) |
| deliberate breaks | 7 bugs put into the switch (streams not stopped / not restarted, df_exit skipped, scan threads not parked, parked tick not refreshed, no retune after re-enter, DF never releases): all 7 fail the tests |
| core `ctest` | the monitoring tests (2 old checks in `pipeline_end_to_end` are known stale since 2026-11-05, left as the user decided) |

## Hardware test plan (USRP-2945 back) — in this order, stop at the first failure

| # | Test | Pass |
|---|---|---|
| I1 | `mon_scheduler` **without** `--df` | monitoring exactly as MON_final (nothing DF runs) |
| I2 | DF standalone checks first: `DF/HARDWARE_TEST.md` H1-H5 with `DF/build/df_radio_check` (core stopped) | as written there |
| I3 | core with `--df`, AoA bridge, one request (`df_send_request.py --cf <CF>`) | log: `MONITORING PAUSED`, `radio in DF mode`, `DF sample rate`, P2 x3, P3, P4, `radio back in monitoring mode`, `MONITORING RESUMED`; **no** `burst started … samples away`, no `stream … error`, 0 overflows after resume |
| I4 | after I3: monitoring | every lane ACTIVE/idle as before DF; lo_locked true; lane 0 BLE / lane 1 DMR decode again (modules) |
| I5 | 20 DF requests in a row (request_cycles 1) | 20/20 enter/exit, no wedge, no restart by the watchdog |
| I6 | tone at a known direction, after phase calibration | AZ/EL vs the true direction — **needs the phase calibration decision first** |

## Hardware results 2026-11-26 (USRP-2945, UHD 3.15) — evidence in `results/hw_20261126/`

Before the run the X310 carried a **UHD 4.10 FPGA image** (compat 38; UHD 3.15 needs 36). Reloaded with the UHD 3.15 HG
image: the first load was cut at 42% by a power-off; recovered over the front USB JTAG (`djtgcfg prog -d Dps1 -i 0 -f
usrp_x310_fpga_HG.bit`, RAM only), then the flash written fully with `~/uhd-3.15/bin/uhd_image_loader`, power-cycled,
`uhd_usrp_probe` OK (FPGA 36.0, FW 6.0, TwinRX A + B).

| # | Result |
|---|---|
| I1 core without DF, 60 s | **pass**: all 4 channels looking (CH1 190 / CH2 28 / CH3 348 / CH4 2718 looks), LO locked on every look, 0 overflows, no errors, clean SIGTERM exit |
| I2 DF radio alone | first run **found a UHD 3.15 limit**: changing the rate of a multi-channel streamer throws *"Multiple sampling rates upstream of RX Terminator"* (device3 `update_rx_streamers`). **Fixed** (release the multi-channel streamer, set rates, create it again: DF/src/df_x310_radio.cpp `set_rate`, core uhd_radio.cpp `set_rates`). Then H1 10/10, H4 5.2 GHz 5/5, H4 5.1 GHz 5/5 with the low-side LO1 fallback each time, H5 6.25 MS/s x 1 M x 20 = 20/20, no overflow |
| I3 core + DF + AoA bridge, 1 request at 2.437 GHz | **pass**: monitoring paused 3.75 s, DF mode + 5 MS/s (CH3+CH4 streamer recreated on the X310), 10 cycles: 3 P2 + P3 + P4 each, live Wi-Fi found (1 source), 10 AZ/EL at the module, 0 burst errors, monitoring resumed (566 looks in the next 10 s) |
| I4 + I5 5 requests in a row (2.437 / 5.2 GHz alternating), 70 s | **pass**: 5/5 pause/resume (3.6-4.2 s each), 0 monitoring looks during DF, 338-567 looks in the 10 s after each, LO locked on every look, 0 overflows, 0 burst errors, 63 AZ/EL results, clean stop |
| I6 angle accuracy | **not done**: needs a known emitter direction and the phase calibration (open). The AZ/EL above are uncalibrated |

## Changes 2026-11-26 (after the first live run, user requests)

* **CH2 schedule = terrestrial + air-maritime only** (user: "don't search for the GNSS band, keep the module"): GNSS L1/L2/L5
  removed from the CH2 frame (`cpp/src/common/plan.cpp`; golden test updated). CH2 = 8 cycles of 8 terrestrial + AIS + ADS-B =
  80 looks / 152.8 s (was 104 / 177 s). The GNSS module stays running and connected; it gets no GNSS IQ, a GNSS hold is refused.
* **CH4 IMSI: `modules/cellular` instead of `modules/ch4_imsi`.** ch4_imsi's `list_monitor` asks GSM 400 kHz below the channel
  (945.8 -> 945.4, an old B210 habit): the core refused every GSM hold and its GSM decoders got no IQ (all `no_signal`, -114..-119 dBm).
  `cellular` (other session, 2026-11-04) removed that offset and uses IQ ports 5598/5599 (5560 is the terrestrial bridge's).
  Rebuilt in MAIN_APP; config dwell set to 8 s (its own file had 60 s; kept as `config/app_config.json.dwell60`). Live: GSM holds
  accepted, IQ arrives (GSM 78 -105.5 dBm).
* **IMSI GSM fixed (2026-11-26)** — evidence `results/hw_20261126/imsi_gsm/`. A 20 s recording of ARFCN 78 from the CH4 buffer showed a
  healthy GSM cell (423 FCCH bursts, exact 46.2/50.7 ms rhythm, carrier +0.65 kHz, no clipping); gr-gsm's grgsm_decode decoded 783
  messages from it. Two bugs in `modules/cellular` (none in the core):
  1. `gsm_decoder.cpp`: no frequency-offset correction (the C++ rebuild of gr-gsm's input dropped the clock_offset_control loop), so
     the receiver never locked: 0 messages. Fixed by putting gr-gsm's own loop back (receiver "measurements" -> clock_offset_control
     -> msg_to_tag -> controlled_rotator_cc after the resampler): 798 messages offline, 594-634 GSMTAP packets per 15 s live.
  2. `ratio_analysis.cpp`: the GSM display filter lacked parentheses; Wireshark evaluates and/or left to right at equal precedence,
     so the Immediate Assignments (the "connections") were filtered out by a DTAP-only clause: 0 counted out of 3. Fixed.
  Live after both fixes: `GSM900/78 result power=-105.5dBm ratio=0% (0/2)` (2 connections, none exposing an IMSI). GSM 54/55/74 still
  report no_signal: the core sees only weak energy there (not broadcast carriers here). Dead code noted: `run_batch_worker_if_requested`
  is never called from main(), so the batch (`--gsm-batch-worker`) path does not run.
* Rebuilt inside MAIN_APP because MON_final paths were compiled in: `terrestrial_ctl`, `air_maritime_ctl`, the drone module
  (`PKG_CONFIG_PATH=third_party/kissfft/pkgconfig`), `cellular`. Nothing in MAIN_APP now runs MON_final's copies.
* **CH4 bandwidth for IMSI, 1 GbE testing (user 2026-11-26: "give IMSI what it needs, the rest to the others"; final system 10 GbE)**.
  The core now runs four single-channel streams (g0 CH3, g1 CH2, g2 CH1, g3 CH4) with a rate per channel:
  `--ch1-rate` (default 20e6), `--ch2-rate` (2e6), `--ch4-rate` (default = `--samp-rate`), `--ch4-module-rate` (0 = CH4 buffer gets
  the full radio rate; default 500e3 as before). The TwinRX rates are 100 MHz / N: asking 22.22 MS/s gives **20 MS/s**.
  Test run: `build/mon_supervisor --with-dashboard -- --gain 25 --ch2-gain 10 --bands runtime/air_gain.csv --df ../DF/config/df_scheduler.cfg
  --ch1-rate 1e6 --ch4-rate 22222222.222222 --ch4-module-rate 0` -> CH1 1 + CH2 2 + CH3 1 + CH4 20 = 24 MS/s, **0 overflows**.
  CH1 at 1 MS/s degrades the drone module (its BLE decoder needs 8 or 20 MS/s) - accepted by the user for this test.
  `modules/cellular/src/buffer_streamer.cpp` + new `rational_resampler.hpp`: when the decoder asks an LTE rate (LTESniffer: 23.04 MS/s)
  the CH4 IQ is resampled exactly (20 -> 23.04 = x144/125; polyphase, 24 taps/phase, -98 dBc mid-band, ~39 MS/s on this PC).
  20 MS/s holds a 10 MHz cell completely (the cells seen here are ~9 MHz wide); a 20 MHz cell loses its outer edge (10 GbE: CH4 25 MS/s).
  IMSI dwell = 40 s for every band (user 2026-11-26; `config/app_config.json`).
  Live: **LTE 5/2463 875.3 MHz `result`** (LTESniffer decoded the MIB from the X310 stream for the first time; 0/0 identity messages in
  that window); band 3 power -109.6 -> -95.6 dBm (whole cell now delivered); LTE 1301 / 3576 no MIB in their first 40 s dwell;
  **GSM 78 `result` ratio 0% (0/14)** at 20 MS/s (14 connections per 40 s dwell, none exposing an IMSI). GSM 54/55/74 no_signal as before.
  Tests: core ctest all pass except the known stale CH1-bandwidth check in pipeline_end_to_end; DF integration 8/8 OK.
* **CH3 / CH4 numbers swapped (user 2026-11-26: "chan3 = IMSI band, CH4 has no modules")** - the entries above are history and use
  the old numbers. Now **CH3 = Cellular DL / IMSI on B/RX2 (UHD channel 3, buffer 5303)** and **CH4 = Radar on B/RX1 (UHD channel 2,
  buffer 5304, no module)**. The antennas stay as cabled; only the numbers moved. Core: `plan.cpp` (NAMES / PORTS / ANTS, new
  `ch_uhd()`: CH -> UHD channel), `plan.hpp` (`CH_CELLULAR = 2`, `CH_RADAR = 3`, `CELL_BW_HZ`), `uhd_radio.cpp` (maps CH -> UHD channel at
  the Radio interface; streams, rates and DF stay by UHD channel, so the DF LO routing verified on the X310 and the DF capture order
  ch[k] = antenna k are unchanged), `scheduler` (`cell_module_hz`), `app.cpp` (`--ch3-rate`, `--ch4-rate`, `--ch3-module-rate`; the old
  `--ch4-module-rate` is refused with a message, so an old command line cannot silently give the radar the IMSI bandwidth). Module:
  `modules/cellular` default buffer 127.0.0.1:5303. Tests: golden plan maps the Python CH3/CH4 to the new numbers; the pipeline test
  follows the new numbers. Results: core ctest - only the known stale CH1-bandwidth check and the timing-dependent first-CH3-entry size
  check fail; DF integration 8/8. On the X310: `[setup] ... CH3 20000000 (B/RX2), CH4 1000000 (B/RX1)`, 0 overflows, CH3 shows the
  same cells at the same levels as before (antenna right), CH4 the radar bands; IMSI on 5303: `[pin] CH3 LOCKED on 'LTE 3576 937.6' by
  a module 'cellular'`, LTE 2463 875.3 MHz MIB decoded again. Last pass before the swap (CH4 = cellular then): LTE 1451 1830.1 0/3,
  LTE 240 2134.0 result, LTE 340 2144.0 0/11 - four LTE cells decode at 20 MS/s. Not updated: the block-diagram script
  `design/make_main_diagram.py` still shows the old numbers.
* **IMSI dwell = 40 s on EVERY band (user 2026-11-26, again: "cellular module all bands dwell time should be 40 sec")**. GSM already
  listened 40 s. LTE did not: `lte_decoder.cpp` `run_lte_sniffer` searched for the MIB for only 20 s (`found_cell_timeout`) and ended
  the band there when no cell came, and a found cell got only `dwell - 20 s` more (MIB at 3 s -> 23 s band). Now every LTE band runs
  the whole dwell from LTESniffer's start: the MIB search may use all 40 s, and a found cell is listened to until 40 s.
  Second cause, measured on the X310: LTESniffer exits by itself when one cell search finds nothing (1843.2 MHz ended after 2 s,
  2310 MHz after 10 s). Now it is started again until the dwell ends (not after a MIB, so the pcap is not overwritten); its stdout
  is read the whole time and saved to `list_monitor_output/earfcn_N/ltesniffer.log` with start / restart / band-end lines.
  Measured after the fix: 875.3 MHz (cell found) 42.2 s, 937.6 MHz (no cell) 42.2 s = 40 s + ~2 s LTESniffer stop.
* **Phase calibration, over the air (user 2026-11-26: "over the air only")** - in the AoA bridge, no core change (the test
  radio got a test-only `--test-phase-offsets`). Operator tool `AOA/aoa_bridge/tools/aoa_calibrate.py` (CAL / VERIFY /
  STATUS / CLEAR on the bridge's control port 5805; it sends the DF request to the core itself). Method, rules and the
  important limit (one transmitter fits ANY stated bearing -> always VERIFY from a 2nd known direction) in
  `AOA/aoa_bridge/README.md`. Shipped config `require_calibration = 1`: no angles at an uncalibrated CF. Tests: bridge
  `make test` 11 + 10 (calibration) + 2, all OK; 5 deliberate bugs caught; integration 9/9 incl. the tool end to end through
  the core (simulated phases 0/47/-128/163 deg recovered within 2 deg, AZ/EL right afterwards). **Not yet on the X310 with a
  real transmitter.**
* **IMSI: 15 MHz LTE cells now decode (fixed 2026-11-26)**: LTESniffer's TCP input needs base rate / cell rate to be whole;
  base 23.04 MS/s fits 1.4/3/5/10/20 MHz cells but not 15 MHz (15.36 MS/s): `Error: couldn't update sample rate. 15.36 is not
  divisible by 23.04` (1843.2 MHz = cell 236, 75 PRB). `modules/cellular/src/lte_decoder.cpp`: on that error the band's
  stream is restarted at the cell's rate for the rest of the 40 s dwell (buffer_streamer: 20 -> 15.36 MS/s exact, x96/125;
  offline: -122 dBc at 5 MHz, gain 0.655 = -3.7 dB at the cell edge +-6.75 MHz, 31-39 MS/s out). On the X310: 1843.2 MHz
  `result ratio=0% (0/28)` (MIB decoded; 28 connections in the dwell, none exposing an IMSI). Measured dwell per band in the
  sweep: 41-43 s (40 s + LTESniffer stop).
* **Ready for the hardware test (2026-11-26, user: "complete the pending AoA and DF work, we'll start testing")**:
  step-by-step runbook `HARDWARE_TEST_DF_AOA.md` (start, place transmitter, calibrate, VERIFY + cabling, I6 accuracy at
  several positions, stability over time, restart behaviour, what to send back). New: the **cabling finder** in VERIFY
  (all 24 channel_to_antenna orders checked against two known directions) and **`tools/df_accuracy.py`** (AZ/EL errors per
  position, CSV + summary). Tests: bridge 11 + 12 + 2, integration 10/10 (incl. the accuracy tool through the core:
  uncalibrated -> no answers, calibrated -> PASS, wrong truth -> FAIL). Block diagram (`design/`) updated to the CH3/CH4
  swap, 4 streams, IMSI 40 s, calibration port 5805. What still needs you: transmitter + positions, the antenna / RF
  switch decision, the module DF-trigger spec.
* **DF flow seen on the X310 (2026-11-26 evening, user: "check the flow first, calibration not needed yet")**: bridge in
  `config/aoa_bridge_flowtest.cfg` (require_calibration = 0, angles marked UNCALIBRATED). **Automatic Wi-Fi trigger**
  `DF/python/tools/df_auto_trigger.py` (user: "monitoring finds the Wi-Fi bands, use that to send the DF request"): reads the
  core feed 5310, an ACTIVE CH1 Wi-Fi 5 GHz look -> module request (src DRONE) to 5801; 3-6 GHz only, cooldown 20 s, gap 10 s,
  never while DF runs; 5 tests with fakes. Live: WiFi5 ch36 5181.5 ACTIVE -> DF -> monitoring paused, all 4 channels on
  5181.500 MHz (shared LO, 5 MS/s), 40 captures, 10 AZ/EL (uncalibrated), monitoring resumed, 0 overflows. Core status now has
  `df_cf` / `df_rate`; the dashboard cards say "DF: on X MHz with all 4 channels" during DF. `tools/df_flow_test.py` keeps DF
  running on one CF. Bridge: live feed port 5806; search events now kept per cycle only (they grew without limit).
  `AOA/aoa_live_view` (their widgets on live data) was STOPPED: heap corruption at exit after DF data, cause not found
  (not in their widgets' setData, not the map/events/table parsing alone); the user prefers the AoA team's own UI, which only
  runs their simulation. Next (user, tomorrow): phase calibration - waiting for the source frequency, its az/el from
  antenna 0, whether the AoA array is on the 4 inputs, a second position for VERIFY.

## Open

1. **Phase calibration**: built (over the air, AoA bridge); to be run and VERIFIED on the X310 with a real transmitter
   after each power-up (I6).
2. **Antennas**: in this design DF uses the same 4 RF inputs as monitoring. Monitoring uses band antennas per lane; the
   AoA array is a 4-element circle (r = 1.85 cm, 3-6 GHz). Is there an RF switch between them (the "MON/DF SWITCH" of
   the original block diagram)? `AOA/aoa_bridge/config/aoa_bridge.cfg` `channel_to_antenna` (the lane -> antenna map) must match the cabling.
3. **Module triggers** ("modules on detection"): which module asks for DF on which detection, how often, and when it stops.
   The mechanism is ready (any module can send a module request to 5801); no module sends one yet.
4. The reuse of the three monitoring streamers for DF bursts after a rate change is the one UHD behaviour not yet seen on
   the X310 (I3 checks it: exact burst start times on all three).

## 2026-11-27 — DMR → terrestrial DF request → DF → AoA → AoA team view, live on the X310 (flow test)
User: "I keep the DMR radio on; monitoring detects it; the terrestrial module sends the request; then DF / AoA; connect the AoA UI to our
real work; DMR has a small bandwidth so 1 GbE is enough".
* `modules/terrestrial/backend/terr_df_request` (module only): DSD decoded voice on the band (bridge `terr/audio/<band>` active, 3 frames
  in 2 s) -> `ModuleRequest(CF = band centre + carrier-lock offset, src 2 = terrestrial)` to 5801; cooldown 20 s per band, 10 s gap,
  never while DF has the radio; prints the P4 answers. Process name 15 chars, unique (not `securecom_terr_`, which is the bridge and decoder).
  The decoder now repeats its carrier-lock line every 10 s while a signal is there.
* `AOA/df_desktop_live`: the AoA team's own view (their df_view / plots / df_core) on the bridge's live feed (README there).
* `run_all.sh`: `AOA_BRIDGE_CFG=flowtest` (uncalibrated angles), `TERR_DF=1` (terrestrial DF requests).
* **Seen on the X310 (14:44-14:45):** 3 requests from terrestrial on 446.118528 MHz; each: monitoring paused, 4 channels on 446.119 MHz,
  AoA frames 1-3 (count 1, S1), track period, 10 P4 answers (AZ 137-203 deg, EL 90, UNCALIBRATED), monitoring resumed; AoA team view showed
  the cycles. The requests used the band centre (the lock line had been printed before the requester started): fixed, to be seen at the
  next keying. A 4100 MHz request at 14:45:21 came from the MON dashboard's Request DF button (src "scheduler").
* **Not a DF accuracy result:** no phase calibration; the AoA array is for 3-6 GHz (at 446 MHz the antennas see at most ~20 deg of phase
  difference: the MUSIC map is nearly flat); which antennas are on the 4 inputs is still open.

## 2026-11-27 — revisit time 2 s (user: "keep 2 sec means 2000 ms")
`DF/config/df_scheduler.cfg`: `t_revisit_s = 2` (was 0 = back-to-back, ~80 ms measured). Frame k of a cycle starts at (k-1) x 2 s; DF keeps
the radio during the waits. Core restarted cleanly (SIGINT, scheduler exit code 0); every module reconnected by itself.
Measured on the X310, operator request 446.121 MHz at 15:04:50: frame 1 51.055, frame 2 53.056 (+2.001 s), frame 3 55.056 (+4.001 s);
one cycle ~4.15 s; 10 cycles = 41.8 s of paused monitoring per request (was 3.4 s). The radio was off: all 10 answers AZ 203 / EL 90
(uncalibrated; no DMR on air, so not the radio's direction).
Seen once: the FIRST DF cycle after the core start ended with "tune commands took 50.4 ms to send; they may have reached the radio late"
(cmd_lead_s 0.05) and the scheduler retried at once (cycle 2 fine, 0.27 s lost). The guard works as designed; a larger cmd_lead_s would avoid it.

## 2026-11-27 — AoA LIVE view: frame 1 -> 2 -> 3 -> track in sequence (AoA side only; MON unchanged)
User: "frame 1, frame 2, frame 3 and then track should work in sequence but I see only frame 2 and track; refer to the AoA simulation
(3 freqs there, one freq here for now)". Recorded the bridge's live feed during a request (2 s revisit, 1 freq):
* frame 1 was never sent on its own: it came 0.14 s after the cycle start and fell under the bridge's 0.2 s publish throttle, so the next
  message (frame 2, 2 s later) was the first with any search -> **bridge: every P2 frame is published** (`aoa_bridge.cpp handle()`).
* frame 3, track and the next (empty) cycle came within 40 ms, so frame 3 / track were on screen for ~40 ms and the view blanked at the
  new cycle; their simulation has a 1 s pause between cycles -> **df_desktop_live**: each step (frame 1, 2, 3, track) stays at least 1 s
  (`--hold`, like their simulation's hold playback; bounded lag, measured <= 1.9 s), a new cycle is shown only from its frame 1 on
  (the finished cycle stays meanwhile), times placed on their phase bar (frame k at T/3 + (k-1)T; the track period from T/6 + 3T with
  its real delay after frame 3), tick labels in MHz. `--trace` prints every step shown.
Verified on the X310 (446.121 MHz, operator requests): cycles 62-70 shown FRAME 1 -> FRAME 2 -> FRAME 3 -> TRACK each cycle; screenshots
show "FRAME 1 · full search", "FRAME 2 · full search", "FRAME 3 · azimuth sectors", "TRACK · track sector S1". Bridge `make test` passed.
AOA/original unchanged (640 files). Main UI: autostart now only when the UI is not running at main UI start (it re-spawned a closed one).
Seen on every request: the FIRST cycle ends with "tune commands took 50.4 ms to send" (cmd_lead_s 0.05) and is retried at once (~0.27 s).

## 2026-11-27 17:37-17:44 — 1 minute of monitoring, then DF / AoA on every frequency the modules requested (X310)
User: "start monitoring, monitor 1 min, which requests come from all modules, apply the same DF / AoA work for all frequencies".
* 17:37:22-17:38:22, core log: drone (CH1) held all 13 Wi-Fi 2.4 GHz channels in turn (its scan: 2413.5 ... 2473.5 MHz); cellular (CH3)
  was holding LTE 3576 937.6 MHz (its 40 s dwell); terrestrial: none (DMR radio off); air-maritime: none; DF requests: none.
* 17:40:21: 14 ModuleRequests on one connection (src DRONE for the 13 Wi-Fi channels, IMSI for 937.6 MHz). The scheduler ran them in
  batches of max_freqs = 4 (4 + 4 + 4 + 2), 10 cycles each, 2 s revisit: 40 cycles, ~5 s per 4-frequency cycle, monitoring paused
  17:40:21-17:43:39 (3 min 18 s); no radio error, no refusal; monitoring resumed, overflows 0.
* **All 14 answered** (10 cycles each). Several Wi-Fi channels gave TWO sources per cycle (S1 + S2, 20 answers: 2418.5, 2423.5, 2428.5,
  2433.5); EL 90 almost everywhere. UNCALIBRATED and from the drone's blind scan (not detections): not directions.
* The AoA team view has 3 columns (their kSimFreqs = 3): the 4th frequency of a 4-frequency cycle is processed and answered but not drawn.
* Seen before the run: 16:59:19 the core stopped with a UHD control-packet error after a burst of overflows on all 4 streams (47 in seconds,
  after a desktop event at 16:58:31: input device disconnected, tray app started); the watchdog restarted it in 2 s. MON not changed.

## 2026-11-27 17:47 — DF: 3 frequencies per cycle (user: "yes, use 3")
`DF/config/df_scheduler.cfg` `max_freqs = 3` (was 4), as the AoA team view (3 columns) and their 3-frequency simulation. Core restarted
cleanly (exit 0); scheduler: "up to 3 frequencies per cycle, t_revisit 2.000 s, each request 10 cycle(s)"; every module reconnected.
Test on the X310, 4 requests (drone 2413.5 / 2438.5 / 2473.5 + IMSI 937.6): 10 cycles of 3 frequencies, then 10 cycles of 1; all 4 answered
10 times; live feed carried exactly 3 frequencies per cycle (= the view's 3 columns); no error, overflows 0; monitoring paused 109 s.

## 2026-11-28 15:54 — CH1 drone back to 20 MS/s, CH3 IMSI to 1 MS/s (user: "Yes, drone 20 MS/s")
* Why: the user saw the Drone UI "not working correctly". The core ran `--ch1-rate 1e6 --ch3-rate 22222222.222222` (the IMSI test
  set): at 1 MS/s the drone module sees 1 MHz of a 20 MHz Wi-Fi channel and its BLE decoder is "unsupported" (rate/4 must be an
  integer >= 2). 1 GbE carries ~24 MS/s, so CH1 and CH3 cannot both have 20 MS/s (10 GbE can).
* Change: `run_all.sh` CORE_ARGS only (no code): `--ch1-rate 20e6 --ch3-rate 1e6 --ch3-module-rate 0`; the old line is in the comment
  and in `run_all.sh.bak_ch3_20M`. Core restarted with Ctrl-C (clean), every module reconnected by itself.
* Measured (X310): `[setup] CH1 20000000, CH2 2000000, CH3 1000000, CH4 1000000 = 24.00 MS/s`, `overflows=0`, no watchdog restart.
  Drone records in `modules/drone/data`: **0 from 11-27 12:00 to the restart (1 MS/s)**, **446 in the first minute at 20 MS/s**
  (21 Wi-Fi devices/fingerprints, beacons with SSIDs decoded). Drone socket backlog drains (Recv-Q 6.2 MB right after start -> ~1 MB).
* Cost: IMSI LTE no longer decodes (log: `usrp_unavailable` / `no_signal` on LTE at 1 MS/s); GSM still gets 1 MS/s (its decoder
  resamples). Back to the IMSI set: restore the old CORE_ARGS line and restart the core.

## 2026-11-28 16:21 — drone module -> DF requests (user: "in drone also ... if useful or decodable send request to DF")
* New, module only: `modules/drone/df_request/` -> `drone_df_req` (own CMake build; drone UI and core unchanged). It follows the
  files the drone UI writes for every decoded Wi-Fi frame (`data/wifi_master/<MAC>.ndjson`, from their end at start). A MAC device
  with >= 3 decoded frames within 10 s on one channel -> `ModuleRequest(CF = Wi-Fi channel centre, src 4 = DRONE)` to 5801.
  Limits: 300 s per device, 20 s per CF, 10 s between requests, none while DF has the radio. Prints the P4 answers.
  `run_all.sh`: `DRONE_DF=1` starts it; stop/status cover it. Not covered: DroneID / BLE / Remote ID (kept only inside the drone UI).
* Dry run 60 s: 2 requests (Airtel_GenZDesign 2462 MHz, 00:2e:2d:51:b0:c3 2427 MHz).
* LIVE (X310, flow-test AoA = uncalibrated angles), 16:21:35-16:24:50: 4 requests (Avgarde_airtel 2427, Airtel_GenZDesign 2437,
  00:2e:2d:51:b0:c3 2427, PB-MF-UNIT_2.4G 2462), each -> DF on all 4 channels -> 10 cycles (~4.1 s each) -> 31 P4 answers back to
  DRONE (core: `P4 S1 -> DRONE (conn 4)`). Monitoring resumed after each; the drone module took CH1 again at once. Stopped by me
  (the 4th request ended when its module disconnected, as designed).
* Found: one request holds the radio ~42 s (10 cycles), not ~2.5 s (run_all.sh note corrected) -> with many Wi-Fi APs, monitoring
  would be paused most of the time; which drone detections are "useful" is the user's decision (pending).
* Overflows 0 -> 12 (3 bursts, all 4 streams): ~16:10 and ~16:16 while I rebuilt/restarted the drone UI and main UI, and once at
  16:23:33 exactly at a DF -> monitoring switch (1 of 4 switches). Core unchanged; reported.
* Also 2026-11-28: drone UI frame loop (vsync wait -> own 30 fps cap; `src/main.cpp`, backup `.bak_vsync`) and main UI re-embed
  of a restarted UI whose window reuses the old X id (`main_ui/src/main_window.cpp`, backup `.bak_reuse`). The drone menu is still
  slow on the user's screen (parked by the user: "we'll check it later"); in the X server a click switches the page within 0.3 s.
* 2026-11-28 16:28 user decision: **"Every decoded Wi-Fi"** -> `drone_df_req` runs in the main application (`DRONE_DF=1 ./run_all.sh start`).
  Live from 16:28:20: Airtel_GenZDesign 2437 MHz (16:28:34-16:29:16, 10 answers), 00:2e:2d:51:b0:c3 2427 MHz (16:29:27 ...);
  overflows stayed 12, no core restart. Monitoring is paused ~42 s per request (accepted with this choice).
* 16:27 the terrestrial console (terr_ui) was found not running (no log, no crash record; it was embedded at ~16:16). Reopened with
  `terrestrial_ctl ui`; embedded again. Cause unknown (it ran fine when started directly).

## 2026-11-30 12:53 — DF request gate: requests wait for the user's permission; only Terrestrial may ask
* User: "in monitoring all modules active ... they should not send the request; only CH2 can send ... it should not shift to DF
  automatically: I see the request, then I give permission for the DF switch, then DF starts". Then: "not for AIRMARIN, only Terrestrial".
* New, no core change: `DF/df_gate/` -> `df_gate` (Qt6 window, main UI page "DF requests (approve)", second in the menu).
  Modules send to 127.0.0.1:5811 (gate), not 5801. Each ModuleRequest -> row WAITING (repeats counted on the same row, beep);
  **Approve** opens one connection to the DF scheduler 5801 and sends the request -> DF starts; P4 answers shown and passed back to
  the module; DONE when the core reports DF finished; **End** closes that connection (DF finishes a request whose module left);
  **Reject**; WAITING expires after 300 s. Sources not allowed (default `--allow 2` = terrestrial only) -> REFUSED. Gate not running
  -> no module request reaches DF (fail-safe). Control port 127.0.0.1:5812 (list / approve / reject / end) for tests.
  `run_all.sh` starts / stops / reports it; terr_df_request and drone_df_req are started with `--df 127.0.0.1:5811`.
* All modules keep monitoring; drone_df_req stopped (and would be refused by the gate).
* Verified on the X310: DRONE request REFUSED; terrestrial request WAITING, repeat counted (2); AIRMARIN WAITING then REJECTED (before
  the terrestrial-only change) and REFUSED (after); df_active stayed false without Approve (6 s); Approve -> DF RUNNING within 1 s,
  10 cycles, 10 P4 answers received by the module side, DONE at 12:54:10 when DF gave the radio back; overflows 0.
* Bug found + fixed in df_gate: QApplication::quit() inside the SIGTERM handler left one gate spinning at 100 % CPU -> the handler
  now only sets a flag, a 100 ms timer quits (tested twice, embedded). The stuck one was removed with SIGKILL (my UI only, no DF link).
* Open: the IMSI dashboard was found exited again (zombie of list_monitor; reopened) like terr_ui on 11-28; a main UI restart
  did NOT reproduce it (all 8 UI processes survived). Cause unknown.

## 2026-11-30 16:10-16:33 — CONDUCTED phase calibration (B210 -> 30 dB -> 4-way splitter -> the 4 X310 inputs)
* User: "connect B210 to the USRP with a power splitter, calibrate ... check every frequency's phase coherence and phase
  difference, take a few cycles' average of the difference and correct the phase"; then "calibrate only DMR, check".
* Built (ours; AoA team code untouched): aoa_bridge `CALC` / `VERIFYC` (reference = all channels in phase = their steering at
  el 180; per capture dominance, phase vs ch0, level/peak; circular mean over cal_captures=10 (~4 DF cycles), circular std <= 5 deg
  -> correction exp(-j phase); VERIFYC = a new DF run, residual <= 3 deg); a calibration is cancelled when its tool disconnects;
  tools/aoa_calibrate.py `--conducted`, `--tail`, socket reader (a makefile() object dies after one timeout - live frames are ~2 s
  apart); tools/conducted_cal_sweep.py (core band list, 61 CFs; B210 CW at CF+100 kHz via UHD 3.15 python; gain retry; CSV report).
  `make test` 25/25 OK.
* B210: was USB 2 (kernel "high-speed", UHD "Operating over USB 2") = hardware link, not UHD; after the user's port change
  "SuperSpeed" 5000 Mb/s (2-3.2, through a USB 3 hub). TX/RX A, 30 dB pad, TX gain 80 -> -31 dBFS at DF gain 30 (446 MHz).
* RESULTS (X310, DF coherent mode = LO exported by ch2/board B, 5 MS/s):
  - DMR 446.118528 MHz: phases vs ch0 0.0, -141.7, -105.7, -155.3 deg; spread <= 0.1 deg over 10 captures; dominance 31.3 dB;
    VERIFY on a new DF run: residual 0.0, 0.1, -0.0, 0.0 deg PASS. Only this CF is in the table now (user: only DMR).
  - Coherence / repeatability: same core session, 446.118528 calibrated at 16:20 and again at 16:26 (other CFs between):
    identical within 0.1 deg. After a core restart: ch1 unchanged (-141.7) but board B ch2 / ch3 moved by exactly 180.4 deg
    (74.7 -> -105.7, 25.1 -> -155.3) -> a 180 deg ambiguity of board B per core start: calibrate every core session (the bridge
    already drops its table on a scheduler reconnect).
  - Partial sweep before the user stopped it: 11 CFs 162-875 MHz all OK, spread <= 0.1 deg; phase changes smoothly with frequency
    (~ -1.1 deg/MHz ch1 around 446-453 MHz) -> interpolation between calibrated CFs is possible later.
  - DF channel 0 (board A RX1) receives 14-17 dB less than ch1-3 at every CF -> a cable / barrel / splitter-port problem on that
    path (user to check); phases still fine (dominance 24-34 dB).
* FOUND (core, not changed): stopping a DF request in the middle of a timed capture (sweep killed) left the DF streams out of
  step: "stream 2 burst started 590701144.5 samples away from the commanded time", "stream 3 ... ERROR_CODE_TIMEOUT", requests
  dropped. Monitoring unaffected. A clean core restart (Ctrl-C, run_all start) fixed it. Needs a core fix (ask the user).

## 2026-11-30 17:23 — DF follows the user's plan: scan ONCE, then the tracking period repeats (stage 1, LIVE on the X310)
* User (with the DF flow diagram): "DF should follow like that" -> "Yes, follow the plan".
* DF scheduler (DF/src/df_scheduler.*, df_config.hpp; backups *.bak_plan_tracking): after the scan period (3 frames, 2 s apart)
  the track round (each P3 source once, steps 7-12) REPEATS every t_track_s (1 s); after track_repeats (10) rounds a rescan
  (the AoA team's sector widens per repeat); a new module request ends the tracking after the capture in flight (never cut a
  capture) and starts a new scanning period with the new CF; a request runs until End / its module leaves, safety
  request_max_s = 300 s (request_cycles = 0). Test bench: 25/25 (4 new plan tests) + packets + cross-check; AoA bridge 25/25.
* User: "apply the same calibration phase correction values" (no splitter after the restart) -> aoa_bridge `LOAD` / tool
  `--load CF:p0,p1,p2,p3`: loaded 446118528: 0.0,-141.7,-105.7,-155.3 (16:33); every answer made with them says
  "CAL LOADED (..., not measured in this session)".
* LIVE 17:25:47 (request #21, approved by the user): cycle 2 scan frames 17:25:47.5 / 49.5 / 51.5 -> P3 S1 -> track rounds
  1..10 every 1.000 s -> "rescan" -> cycle 3 frames 2 s apart -> 10 rounds -> cycle 4 ... (first cycle: the known cmd_lead
  50 ms tune error, retried at once). Answers: cycle 2 scattered (210-282, radio not steady yet?), from cycle 3 on AZ 211 (210)
  on every round, EL 90 (grid edge). Same radio place gave AZ 210 at 16:45 with the MEASURED calibration of the previous core
  session -> the loaded values give the same direction: consistent (not a proof of the true bearing).

## 2026-11-30 18:15-18:30 — stage 2 (channel filter) and "10 track answers" — BUILT + TESTED, live at the next core start
* Stage 2 (user's plan: P1 BW per request): `DF/src/df_channel.hpp` (own radix-2 FFT, no shared state with the core's FFTW):
  per scan frame / track look only +-bw/2 around the CF goes to the AoA (DC +-50 Hz excluded), measured channel SNR (in-channel
  power vs the median noise outside), where the signal is in the channel, the strongest other line in the 5 MHz - all logged.
  `channel_bw_terrestrial = 12500`, `min_snr_db = 10`: a scan without channel signal = no source -> the request ends (whatever
  the AoA says); a track look below = not found. track_samples 262144 (power of two; 52 ms >= 22 ms of a DMR burst).
  Why: at 18:05 the radio was off, the 5 MHz scan held a stronger continuous signal (-11.9 dB) and the AoA tracked it (177 deg).
* User: "after 10 cycles it should go back to monitoring" -> "10 track answers": `request_track_answers = 10` (rounds with an
  AZ/EL answer; misses do not count; a lost source scans again and the count continues).
* Tests: DF 34/34 (3 channel tests with a 2-tone test radio: out-of-channel tone suppressed > 60 dB, in-channel kept with its
  antenna phases; 2 answers tests), AoA bridge 25/25. Core rebuilt; NOT restarted: the user could not calibrate (a restart needs
  the 15 s splitter calibration).
* 18:40 user: "don't do rescan, back to monitor" -> `lost_rescan = 0`: a lost source (3 'not found' / no signal in a row) is
  dropped; a frequency with no source left ends its request ("source lost ... back to monitoring / the next request"); other
  frequencies of the run keep being tracked, no rescan; when none is left DF hands the radio back. Tests DF 36/36, bridge 25/25.
  Live at the next core start (with stage 2 + 10 track answers).

## Operations tab + channel on/off + bandwidth settings (2026-12-01)

User: "MON and DF work I should see in 1 tab ... there only I should get the request ... I need every information";
"change the search bandwidth of all modules in the UI ... disable the modules channel-wise"; approved new core commands
(BW, DISABLE, ENABLE); module needs: "drone at least 20 MHz, terrestrial 200 kHz, cellular at least 20 MHz".

**Core (approved change):**
* `DISABLE n` / `ENABLE n` on the core's control path (same as GAIN / PIN / UNPIN), and `--disable N` at the start.
  A disabled channel is not scanned: the look in progress is cut short (a 10 s DMR dwell too), no radio command is sent for
  it, its liveness tick stays fresh (no watchdog restart), a module's hold request on it is refused. The other channels keep
  scanning. ENABLE forces a retune. The status line has `"disabled":[...]`. The stream and the module servers keep running,
  so a live DISABLE frees **no** link bandwidth.
* Backups: `cpp/src/common/scheduler.{cpp,hpp}.bak_disable`, `cpp/src/sched/app.cpp.bak_disable`.
* **BW is not a live command.** Each channel's stream rate is fixed when the X310 opens (`set_bandwidth()` only returns it).
  The search bandwidth is therefore a start setting: `config/channels.conf` -> `run_all.sh restart-core`.

**Settings:** `config/channels.conf` (chN_enabled, chN_rate, ch3_module_rate, link_limit). `run_all.sh` builds the core options
from it and refuses a bad file before stopping a working core: a rate that is not 200 MHz / integer, or a total over the link
limit (24 MS/s on 1 GbE). A channel off at start streams at 1 MS/s (frees the link). New commands: `run_all.sh restart-core`,
`check-config`, `module NAME start|stop` (terrestrial, air_maritime, cellular, drone, terr_df). Backup `run_all.sh.bak_channels`.
On 1 GbE drone 20 + cellular 20 (+ CH2 2 + CH4 1 = 43 MS/s) does NOT fit: one must be lower or off.

**Operations tab:** `ops_console/` (Qt6, first entry of the main UI; backup `main_ui/config/main_ui.json.bak_ops`). Reads only:
core feed 5310 (plan, status, looks, module clients; sends DISABLE/ENABLE/GAIN/PIN/UNPIN), gate control 5812 (list, approve,
reject, end), DF sub 5803 (P4 AZ/EL), `cpp/mon_scheduler.log` (DF steps, [ctl] answers), /proc (module processes, the running
core's own rates). Shows: core OK / silent / no feed with ages, MONITORING / DF ACTIVE, channels (state, band, level / floor,
detection, last look age, span, gain, lock, modules on the buffer), bandwidth settings with the module needs and the link
total (Save; Save + restart core: refused while DF runs, warns that the DF phase calibration is needed again), module
switches, the DF requests with Approve / Reject / End (beep on a new one), the DF plan step now (SCAN frame n/3, P3 sources,
TRACK round, NO SIGNAL, finished, back to monitoring), a compass + table of the AoA answers, an event log.

**Tests (offline, no X310):**
* `cpp/tests/df/test_df_integration.py::test_channel_disable_enable`: PASS (all 4 scan; DISABLE 2 -> CH2 0 looks in 14 s while
  CH1/3/4 scan; status reports it; ENABLE 2 -> CH2 scans again; no watchdog restart).
* `ops_console/tests/test_ops_console.py`: 16/16 PASS - the real core code on the test radio (`--disable 3`), AoA bridge, df_gate,
  ops_console offscreen driven by its button code: CH3 off from the start, Disable/Enable CH2 reach the core and show, a
  terrestrial request WAITING -> Approve -> DF RUNNING -> monitoring paused -> 10 AoA answers -> DONE -> monitoring resumed;
  drone 20 + cellular 20 refused; drone off + cellular 20 saved; a module switch calls run_all.sh. Found + fixed: a heap
  corruption at quit (socket handlers ran after the members died).
* Regression: the full DF integration suite has 3 failures (`test_angle_accuracy_tool`, `test_df_in_main_application`,
  `test_over_the_air_calibration_tool`), identical on the core built WITHOUT this change: they still expect the DF flow from
  before the 2026-11-30 rules (scan once, 10 answers). `ctest pipeline_end_to_end` fails on its old rate expectations
  (CH1 1 MHz; CH1 is 20 MHz since 2026-11-05). Not from this change; those old tests need updating.
* **Not verified on the X310 yet** (link down since 2026-11-30 19:06).

## New drone module + module-driven CH1 (2026-12-01)

User: "for drone I'll give the github repo ... remove old work, integrate new work"; "if the modules mention any scheduling, follow that
only for monitoring"; "for drone don't apply any scheduling of ours, just remove UHD and connect to CH1 ... keep it in coordinated mode";
"everything should be real".

* **Drone replaced:** `subeep/cpp-wifi-lora-emitter-detector` main `6b2db32` -> `modules/drone` (git history kept). The old one was DELETED on 2026-12-01 (user: "remove the old drone completely"); it had been in
  `archive/drone_old_20261201` (code, build, data, DF requester). Ported the 7 MAIN_APP changes of the old build: `buffer_capture.{cpp,hpp}`
  (CH1 buffer client), `sdr_capture.hpp` UHD guard, `scanner.cpp` BufferCapture, CMake `DRONE_BUFFER_INPUT` (UHD compiled out),
  `main.cpp` (no vsync + 30 fps cap; auto-connect; X310 source labels; starts in **coordinated mode**), `run_drone.sh`
  (+ `LIBGL_ALWAYS_SOFTWARE=1`: the GTX 1650 runs nouveau without PMU firmware, GPU stuck at its lowest clock). Local deps
  `third_party/kissfft` + `json_single` copied from the old tree (not in git); configure with `PKG_CONFIG_PATH=third_party/kissfft/pkgconfig`.
* **A static CH1 plan cannot follow it:** its coordinated schedule computes centres (DroneID channel + 1.5 MHz, gap visits that depend on
  the rate). 7 fixed DroneID bands were added and REVERTED the same hour (never live) - they could not match.
* **Core: module-driven channels** (`--module-driven N`, `--module-idle-s S`; `channels.conf` `chN_schedule=module`, `module_idle_s`).
  A module hold may name any frequency 10 MHz - 6 GHz; the core tunes there with the gain / bandwidth of the nearest plan band (CH1: the
  measured 55 dB), 250 ms looks (one buffer entry each, no retune on the same frequency), cuts the look in progress short on a new
  frequency, and runs NO plan of its own on that channel while the module asks. After `module_idle_s` (10 s) without a request it goes
  back to the core plan (a dead module never leaves a channel unwatched) and follows the module again at its next request. The UI lock
  (PIN) still has priority; DISABLE refuses holds; DF pauses everything as before. Status: `module_driven`, `following_module`.
  Backups `*.bak_moddriven` (scheduler.cpp/.hpp, app.cpp, run_all.sh, channels.conf).
* **Tests:** `cpp/tests/df/test_module_driven.py` 15/15 (test radio + a fake module on the real buffer protocol: 2401.0 MHz accepted and
  delivered, retarget to 5758.0 MHz in 0.28 s, 7 GHz refused, CH3 still refuses non-bands, back to the plan 3.3 s after the last request
  with idle 3 s, follows again); `ctest plan` PASS; `ops_console/tests/test_ops_console.py` 19/19 (now with its own settings file).
* **Live on the X310 (13:2x):** core `--module-driven 1`, CH2-4 disabled by the user. In 60 s the drone's coordinated schedule drove CH1
  over 35 frequencies incl. DroneID 2401.0 / 5758.0 / 5778.0 and gap visits 2482.3, 5167.925, 5249.55, 5731.95, 5838.075, 5846.025 MHz
  (none in the core plan), 0 refused, drone buffer sent 316 / dropped 0 (the old drone dropped ~16 %), overflows 0; Wi-Fi devices,
  enrolments, Wi-Fi security and LoRa events written. Open: the DJI DroneID python backend needs `bitarray` + `crcmod` (user's OK).

## 2026-12-01 later: CH1 plan = the new drone only, CH4 off, timed entries
* **Old drone removed from the application.** The core's CH1 plan (`cpp/src/common/plan.cpp`) is now the new drone's own 38 coordinated-schedule
  centres at 20 MS/s (recorded from the running module: sub-GHz 865.5, DroneID 2401.0 / 5758.0 / 5778.0, 13 + 9 Wi-Fi channel centres, 15 gap
  centres), 256 ms each. The old Replay/DoS, DroneID-listen-2442 and 433 / FPV bands, the name "CH1 Drone/Replay" and the old plan golden lines
  are gone (`tests/test_plan_golden.cpp` expects the new list). `cpp/runtime/air_gain.csv`: the old band lines were removed (the core refuses to
  start on a gain line for a missing band - it was down for a few minutes until this was fixed); the new bands get the measured 55 dB.
  While the drone module asks, CH1 follows IT (module-driven); this plan is only the fallback after 10 s of silence.
* **CH4 completely off:** core `--off N` (no monitoring stream at all; `chN_enabled=0` in `config/channels.conf` now means this; DF still uses the
  input; ENABLE refused). `test_channel_off.py`.
* **Timed entries** (hello `MODT` -> `MONT` header with the X310 time of sample 0 + flags) for the drone's DJI decoder; `test_timed_entries.py`.
  The first-stamp + sample-count rule is used because the X310's later RX packet stamps step at 2x.

## 2026-12-01 evening: drone DF requests on the decoded DJI DroneID
* User: "the Mini 2 is detected and decoded; after the decoding the drone module should send the request, I approve it for DF, like terrestrial".
  `modules/drone/df_request/drone_df_req` (default trigger now): follows `modules/drone/data/drone_detections.jsonl`; a checksum-valid DroneID
  (outer_crc24) -> ONE `ModuleRequest(CF = evidence.droneid.carrier_offset.latest_channel_hz, src 4 DRONE)` to the gate (5811); 300 s per serial, 20 s per CF,
  10 s between requests; nothing while DF has the radio. `--wifi` brings back the old Wi-Fi-device trigger (off by default); `--no-droneid` turns this one off.
* The gate now allows terrestrial + drone: `df_gate --allow 2,4` (run_all.sh and main_ui.json); the request waits for the user's Approve like any other.
  `DRONE_DF` is on by default in run_all.sh (`DRONE_DF=0` turns it off). Tested offline: a real recorded Mini 2 record replayed -> WAITING at
  2444.5 MHz with `--allow 2,4`, REFUSED without it.
* DF bandwidth: all four channels on one LO frequency at `bw_hz = 5e6` EACH = 20 MS/s in total (the 1 GbE budget; DF refuses > `max_samp_rate_hz` 6.25e6 per
  channel); monitoring is paused meanwhile, the two never add up. A DJI signal is 10-20 MHz wide: DF sees the 5 MHz around the channel centre (enough for AoA).
* Limit: a DroneID is a short burst; DF's scan frames are ~40 ms, so a parked drone is often not found (the request then ends, back to monitoring).
  Not yet run on the real X310 (it was unreachable at 16:58: link enp3s0 down).

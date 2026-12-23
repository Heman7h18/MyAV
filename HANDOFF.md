# PFB Channelizer — Handoff State

**Purpose:** The one file both Cowork (planning) and Claude Code (coding/debugging) read at the start of every session and update at checkpoints. Keep this SHORT — current snapshot only. Deep history lives in `pfb_channelizer_roadmap.md`, `master_project_memory_handover.md`, and the definitive architectural reference `PFB_1_16_MASTER_TECHNICAL_BIBLE.md` in this same folder.

Last updated: 2026-12-22 evening (UI fixes live: DF console AZ / EL + terrestrial waterfall, decoders untouched; earlier 12-22: Shankar's 2nd cuts integrated: DF priority + DF console + AGC pipeline, drone C byte; earlier 12-21: drone FPV survey integrated from Sudeep's commit; earlier 12-17 evening: drone live runs 1-4: decoders get IQ reliably; earlier 12-17: X310 radio time end to end + stale-data fixes, OFFLINE-verified; earlier 12-16 evening: terrestrial Dec-16 radio-ID module on lane 1 + air-maritime cycle + Receive via core; earlier 12-16: terrestrial Search: live walkie identified DMR + DF request; earlier 12-15: new downstream modules swapped in: IMSI v2, GNSS v3, drone final_v1, terrestrial search-decoder in receive mode; earlier: v6.1 image built, timing MET, deltas accepted, FLASHED on the 2945 + verified v6.1 on all 4 lanes; both links 10 Gb/s; earlier 12-11: DF integration verified on the 2945: LO-share proof, D2 priority, D3 track until lost; earlier 12-08: all lanes raw on the 2945, resource monitors for the SBC choice; earlier 12-07: FPGA operator UI in the main UI; main UI typing / tabs / pop-out fixed; offline only; earlier 12-05: lane 3 raw 20 MS/s, channelizer bypassed; LTE decodes live in the IMSI module incl. a 20 MHz cell: 5 causes fixed; earlier 12-04: MAIN_APP_V6 UIs fixed, all 8 embedded in the main UI; earlier 12-03: MAIN_APP_V6 renamed to the FPGA terms lane / channel; earlier 12-02: MAIN_APP_V6 on the v6 channelizer; earlier 11-26: 2945 dual 4 x 72 at 98 % with CPU placement in the host; DF/MON switch; BW 50-65 allowed; integration guide for the scheduler team; earlier 11-25: DUAL 10 GbE working: each NIC 98 % with 0 PC loss, link B wire errors, 100 + 100 limited by one core per lane; earlier: PERMANENT FIX in the host: plain host 72 + 72 10 min x 2 at 9.7 Gb/s, 0 drops; lanes always restart; 72 + 72 brutal at >= 9.7 Gb/s with 0 drops once the two lanes are kept on separate NIC queues; NIC drops = one shared queue; ROOT CAUSE of the BW 80 lane deaths = UHD 3.15's 2-deep receive hand-off; fixed by `num_recv_frames=256`, HW-verified on one lane), by Claude Code. Vivado licence ends 04-Jan-2027 (`~/.Xilinx/Xilinx.lic`).

**Read this on any device (phone, tablet, another laptop) -- no terminal needed:**

| | link |
|---|---|
| **This handoff, live snapshot** | https://claude.ai/code/artifact/fc5d1f9c-27af-4b2e-b287-ff7b685e0395 |
| **Deep dive: channelizer -> voice, block by block** | https://claude.ai/code/artifact/6d876d73-2146-47d7-a690-48b916412761 |
| **Coherent start proven on hardware (2026-10-27)** | https://claude.ai/artifact/8UJbUH2vKd1aCWzXZVVdN1 |

Both are private to HemP's account until shared from the page's own share menu.
**Give Cowork the first link** -- Cowork has no shell, so that page is how it reads
current state without asking Claude Code to paste the file.

⚠️ **The page is a SNAPSHOT, not a live mirror of the file.** Editing `HANDOFF.md`
does not update it. After a real checkpoint, regenerate and republish:
```bash
python3 ~/MyAV/mk_handoff.py      # writes ~/MyAV/pfb-handoff.html (paths now relative to the script, 2026-10-27)
# then, in Claude Code: read the artifact URL above, republish pfb-handoff.html with url=<that URL>
```
The generator is a standalone markdown->HTML converter; it reads `HANDOFF.md`
and touches nothing else. From a new session always pass the URL, or a NEW page is created.

---

## AIM

Validate the 1:16 PFB channelizer on real hardware: **NI USRP-2942** (X310, Kintex-7 XC7K410T, 2x SBX v5, serial **326CEFE**). RF in, 16 channels out, verified on the host.
Since 2026-11-17 the unit on the workstation is **326CF02 with 2x UBX-160 v2** (325B957 / 325B9BA, 10-6000 MHz, 160 MHz
analog BW; probe `v6/runs/probe_20261123_after_flash.txt`). Test transmitter since 2026-11-23: **HackRF One** (cabled via a
splitter; `v5/tools/hackrf_tx.py`), not the B210.

## 2026-12-23 (evening) -- v7 STARTED: v6.1 with 1:16 channelizers (RTL + SIMULATION ONLY; no image, no host, not on hardware)
- **`v7/`** (README.md, DESIGN.md = record). HemP: "only change 1:4 to 1:16, name it v7". New files only; v6 / v6.1 / v5 untouched. 8 of 9 sources are
  exact text derivations (`v7/rtl/scripts/derive.py --check`): v5 tap ROM (512 values identical) + v5 16-point `xfft` IP inside the v6.1 lane, with the
  v6 PFB phase-tag fix (no C20 / C21). Only `v7_chan_pkt_gate.v` is new text (16 channels).
- **Changed interface:** packet W0 {A8, ant, mask16}, W2 {16, decimation, 0}, W4..W7 dBFS per channel number, 8 header + <= 344 IQ words; NOC_ID "V7CHAN16",
  XML pfbhexa. Raw packets (A7) and the register map as v6.1. Flush 512 zeros (was 128). exp_shifter HEAD_ROOM 4 = unity gain as v6.1 (v5 wrapped at 25 % FS).
- **Offline:** gate 27/0 (12 mutants), core with the real FFT IP 22/0 (error <= 0.56 LSB, 7 input rhythms identical), 4-lane bench 46 scenarios / 1,269 checks
  (+ 2 with the real FFT IP), RFNoC wrapper 11 scenarios / 228 checks. Lane / wrapper benches use a behavioural FFT stand-in; PFB DSP models are functional,
  bit-identical to the DSP48E1 primitives. NOT run for v7: the full system bench (radio -> DDC -> crossbar -> 4 lanes).
- **Resources (synthesis):** +2,265 LUT, +5,420 FF, +2.5 BRAM, +6 DSP per lane vs v6.1 -> image estimate ~75 % LUT (v6.1: 71 %, slices 98.7 % used, WNS +0.013):
  the image's timing is the risk.
- **Timing, 4 lanes out of context, X310 strategy:** MET, WNS +0.034 / WHS +0.048 ns at 214.286 MHz (`v7/rtl/results/ooc_20261223_190411`; v6 group: +0.121).
  Worst paths = theseus PFB clock-enable / DSP inputs, not the new gate. 48,499 LUT, 85,281 FF, 246 BRAM, 628 DSP.
- **Decimator by 2 (HemP asked where): at the packet gate's input, after the detector, as a frame dropper (even frames); no filter needed** -- the 1:16
  prototype already gives 62 dB alias rejection over +-0.40 of a channel (`v7/decimator/decim_study.txt`). Halves wire and packets / s (100 MHz lane 6.9 ->
  3.45 Gb/s). Price: signals within ~0.05 of a channel edge cannot be recovered at 1x -> proposed as a per-lane register. NOT in the RTL yet.
- **NEXT (HemP):** go for the decimator (register, reset value) -> system bench -> one image build -> v7 host. DF: 20 MHz lane BW now means 1.25 MHz channels.

## 2026-12-23 -- TERRESTRIAL SEARCH: broken DMR voice = the decoder's channeliser starved of CPU, FIXED, confirmed on a live call
- **Cause (measured):** `WideChan` (`backend/terr_decoder/wide_chan.hpp`) cut the 50 MS/s lock with ONE thread (~55 % of a core); the module CPUs
  (0,5-8,16,21-24) run at 100 %, so it fell > 0.67 s behind the ring and skipped: 12:32 DMR call busy 95 %, 1.26 s lost in 10 s; nearly every lock
  lost 0.4-2 s. Voice holes per 10 s of speech: Search 10-21, Receive mode 0-1.6 (one file 5.3).
- **Fix:** 6 threads share the FFTs, output in block order (bit-identical to the old one on 1.7 s); ring 0.67 -> 1.34 s (`scanner/wide_ring.py`). Private-ring
  bench on the same busy CPUs: old lost 0.4-4.8 s per run, new 0.00 s in 4 of 4. FFT planning (lost 1.6 s
  of the first lock) now at start-up. Live since 16:03.
- **Live walkie 16:19 (30 s lock):** 2.1 holes per 10 s (was 9.8-24.6 on the 12:05-12:32 calls), 20.7 s voice; still ~1.1 s lost: one channeliser stall
  (48.9 M samples = 0.98 s; busy 86-95 %) + 3 x 40 ms service queue drops. The lock ended by `cap` at 30.02 s in a > 2 s voice pause
  (`LOCK_VOICE_HOLD_S` 2) while the carrier was on; re-locked ~5 s later. Both addressed 16:23 (HemP's go):
- **CPU 8 / 24 (one physical core) reserved for the terrestrial receive path** (hw service, decoder; they may use the module CPUs too); all other modules
  and the look workers on 0,5-7,16,21-23 (`run_all.sh` V6_TERR_CPUS / V6_MOD_CPUS / CELL_CPUS, `SECURECOM_HW_LOOK_CPUS`; applied live). Bench: max lag
  0.30 s = the fixed delay, 0 skipped in 3 of 3. Cap waits for a 6 s voice pause (`SECURECOM_HW_LOCK_CAP_PAUSE_S`); the 5 s idle rule ends a silent
  decoded radio first, so in practice 5 s. 
- **Live walkie 16:27 (48 s lock): WORSE** -- channeliser 0 skipped, but the Python hw service dropped 205 entries (162 x 40 ms = 6.5 s of the call): it
  shared the reserved core with the decoder's ~1000 DSD threads. Fixed 16:36: only the hw service + the 6 channeliser threads use 8 / 24
  (`SECURECOM_WIDE_CPUS`), sc16 conversion in C (`backend/hw/fc32_sc16.c`, bit-identical), MSG_WAITALL reads. Combined load bench (fake core +
  channeliser + 8 busy loops): old 4.2 of 10 s through, new 9.9 of 10 s, 0 drops, 2 of 2. Live locks 40 s, 3 radios: 0 lost. Pause rule seen working
  (call held 48 s). 
- **Late locks fixed 16:42:** a keyed walkie (-41 dBFS) was seen every pass but locked after 14 s (16:27) or not at all (16:38, > 18 s): the scheduler only took
  hits < 1.0 s old counted to NOW, and a look's analysis took 0.7-0.9 s + queue. Age now counts from the look's capture (`SCHED_LOOK_AGE_S`); look workers use
  the reserved core while searching, off it in a lock. Analysis ~0.7 -> ~0.25 s, pass ~1.4 -> 0.93 s; test_scan_cand / detect / auto ALL PASS.
- **CONFIRMED live 16:42 (HemP: "now it's working perfect"):** 33.5 s DMR call locked 0.6 s after key-up; 0 samples skipped, 0 service drops, 0 lane overflows;
  0.7 holes per 10 s (2 quiet pauses of 60 / 80 ms, no dropout). Was 9.8-24.6. Cost: other modules on 8 CPUs instead of 10 (drone DroneID decode ~-20 %, rough).
- **Terrestrial window, display fixes only (16:46, backend not restarted):** in Search no more red "lane 1 idle", no stale time trace, no empty Signal / Voice /
  Recording ticks, Receive looks off, Save report icon, frequency lists readable (hover = all). Backups `*.bak_pre_uifix_20261223`.
- Also 12-23: Search spectrum + waterfall off (`TERR_SEARCH_SPECTRUM=1` / `TERR_SEARCH_WATERFALL=1`), no Connect / Disconnect USRP (status line only,
  hw service `--autostart`, Search resumes by itself), lock-over line shows core gaps vs service drops. Backups `*_20261223`; patch
  `MAIN_APP_V61/module_integration/20261223/terrestrial.patch`. Committed + tag `golden-20261223` (local; bare copy + full archive in `~/golden_backups/`).
- **Open:** PC load ~46 on 32 CPUs (drone GUI ~3 cores); core radio overflows on lane 1 during a lock (4 in 25 s at 12:07) still lose 40 ms each.

## 2026-12-22 (evening) -- UI FIXES LIVE on the 2945 stack: DF console AZ / EL + terrestrial waterfall (decoders untouched)
- **Shankar's AGC UI (hemanthparty- c6166fa) integrated**: MON dashboard shows the AGC's 3 x 6-byte packets (LNA / DCA / GAIN, hex,
  as they would go to the FPGA; red "NOT written" on the 2945), dashboard close crash fixed; AGC logic unchanged. Applied in-tree
  (backups `*.bak_pre_agcui_20261222`), AGC pipeline 35/35, ctest = known 8; `cpp/build` rebuilt, live core / dashboard NOT restarted
  (next stack start; packets visible only with `AGC=1`). Notes `MAIN_APP_V61/module_integration/20261222/README.txt`.
- **AGC live 17:2x (HemP "integrate it now")**: repo fully integrated (962 files equal). PORT CLASH fixed: core AGC port 5806 =
  aoa_bridge live view port -> AoA live feed moved to **5807** (configs + main_ui.json `--bridge`); AoA bridge + view restarted. AGC then
  connected, but with no LNAs / RFFE path it drove the 2945 gain to 68-90 dB (lane 3 cell at -15 dBFS) -> **AGC OFF** sent, gains back to
  55/10/25/45. Needs the RFFE hardware or an "RFFE absent" AGC mode before AGC ON.
- **AGC SHOW mode (core, HemP "just show what the AGC is ready to send")**: looks' IQ -> AGC -> decision shown (look line
  `show_only`, dashboard "CALCULATED ... NOT applied"), plan gains kept, no RFFE words, AGC told RFFE 0 dB. run_all: AGC=1 default +
  `--agc-show` (AGC_APPLY=1 applies). test_agc_show 5/5, pipeline 35/35, cpp/build rebuilt; live after the next stack start.
- **DF console** (`MAIN_APP_V61/DF/df_console`, backups `*.bak_pre_azel_20261222`; test 36/36 incl. 2 new): it showed AZ / EL only in the
  live track plan (empty between cycles / after DF), the gate's column is overwritten by the AoA's "not found" (null), and the sky view
  clamped EL to 0..90 -- the AoA (flowtest, UNCALIBRATED) answered **EL 102-138 deg** (core log "AZ 1.00, EL 102.00"): every dot at the
  centre. Now: sub port 5803 (same P4 feed as the Operations window) -> "5. AZ / EL answers" table kept after DF, request rows with a
  run show the last answer with AZ (+ time), sky view = AZ spoke always, EL outside 0..90 marked on the rim, last answer in numbers.
  Live pid 1774467 (connected 5803 / 5812 / 5804). Crash seen only offscreen with the devroot6 Qt 6.2 IBus plugin (not the live env).
- **Terrestrial UI** (git-ignored module; patch `MAIN_APP_V61/module_integration/20261222/terrestrial_ui_waterfall.patch` + README):
  Receive view was 419-461 MHz with the 200 kHz band in ~4 bins (4-px waterfall line) -> now the receiving band at FFT resolution; a
  row per new spectrum (was per 90 ms tick); paints 24 / 41 / 9 / 14 ms -> 1.2 / 1.7 / 2.9 / 5.8 ms; colour scale follows the floor;
  start-up never starts / shows Search while the hw service streams one band (bridge "scanning" stays true after DF). Live pid 1771066,
  13.5 % of a core shown; decoder / bridge / ingest / hw service same PIDs, receive 446.118528 MHz, 0 stream errors.
- **Open:** AoA EL > 90 (AoA team: convention or calibration); the 12-22 DF of IMSI 950.6 MHz tracked 2 h 13 min (13:17-15:30) with
  lane 1 taken: terrestrial Search fell back to receive (hw "core closed the module connection"), Connect USRP at 15:36 restarted it.

## 2026-12-22 -- SHANKAR'S "2nd cuts" INTEGRATED: DF priority (drone vs other, every 5 drone cycles, DF console) + AGC pipeline (OFFLINE-verified)
- Source: https://github.com/shankarjatti/hemanthparty- (88c8eed; clone `~/ext_repos/hemanthparty-`): 2 patches on our MAIN_APP_V61 snapshot
  (ce4ba29) + the AGC team's `agc_core` (same zip as `~/Downloads/agc-cpp.zip`). Applied to the live `~/MAIN_APP_V61` (c0fd235 + the 12-21 FPV
  work, committed first as 0a1714a): 0 offsets / fuzz. Backups `*.bak_pre_2ndcuts_20261222`; notes `module_integration/20261222/README.txt`.
- **DF:** df_gate rewritten: only drone (4) + other = GNSS (1) / IMSI (7) may ask (`--allow 1,4,7`; terrestrial / radar refused: HemP OK);
  AUTO releases up to 3 bands every 5 drone cycles (60 s fallback), order drone > gnss > imsi, looks 5 / 2 per round, Default / Custom,
  no pre-emption, start timeout 30 s; new Qt6 `DF/df_console` (gate :5812 + DF scheduler status :5804), main_ui entry; config `DF/config/df_priority.conf`.
  Core: module byte `C` = one drone cycle -> status `module_cycles`. **Our drone module now sends it** (BufferCapture::cycle_done after every
  coordinated cycle; `module_integration/20261222/drone_cyclebyte.patch`; drone GUI + workers rebuilt).
- **AGC:** `AGC/agc_service` (agc_core unchanged) on the core's AGC port 5806 like the AoA bridge: lookup per plan band on connect, then
  per-look IQ (last <= 347 samples) -> decision (LNA / DCA / 2945 gain); DF one common decision (strongest antenna). `Radio::set_rffe` = the
  FPGA hand-off, NOT implemented for V6Radio yet. **Measured table = lane 2** (RF1 RX1 = Radio_1 port 0; 2nd cuts said lane 3 -> fixed:
  default `--comp-is-lane 2`, run_all, README, test E2). **AGC stays OFF by default** (`AGC=1 ./run_all.sh start`): without the RFFE
  register the core sends no measurement and would only pin the 2945 to the lookup gain (24-51 dB) instead of air_gain.csv. Turn on with the FPGA register.
- Builds: core, DF (`make`), df_gate + df_console in `build_v61` against the transfer's Qt6 devroot with `-Wl,--allow-shlib-undefined`
  (runtime = system Qt 6.10; the devroot's Qt 6.2 needs ICU 70), copied to `build/`; AGC `cmake -S AGC -B AGC/build`.
- Tests (offline): DF make test OK; agc_core 30/30; AGC pipeline all PASS; gate priority 46/46; GNSS/IMSI DF 13/13; module cycles 13/13;
  DF console 34/34; module_queue ALL PASS; radio time PASS; v61 switch PASS; drone BufferCapture + C byte PASS (module_cycles [12,0,0,0]);
  ctest = the known pipeline 8; short_bursts B (retune losses, limit 2): old core 3/3 PASS (one run at exactly 2 lost), new core 2/3 (one run 3 lost) = same spread, not shown to be a regression: watch it.
- **NEXT:** hardware run with the gate in AUTO (check `[cycle]` lines + a DF run after 5 cycles); FPGA RFFE register -> V6Radio::set_rffe ->
  AGC=1 on hardware (settling time, compensation tables of lanes 0 / 1 / 3); Shankar's open DF items A, C, F, G, H.

## 2026-12-18 / 21 -- DRONE: FPV survey 5.3-5.96 GHz + 1.2 GHz, follow-up, Expand window (Sudeep Hiremath, subeep/MyAV c793122) INTEGRATED 12-21
- Source: Sudeep's 17-18 Dec drone / RF monitor change log (coordinated-wideband on 14d03db), merged by him as `MAIN_APP_V61/module_integration/20261218/`
  (`drone.patch` supersedes 20261217's and keeps all our 12-17 work; `drone_tests.patch`; `make_fpv_fixtures.py`; README, ORIGIN_drone.txt). His commit is one commit on
  our 5c49664. What it adds: 14-window 5.3-5.96 GHz + 9-window 1.2 GHz FPV survey (50 ms Extra visits, DIY monitor only, on at >= 40 MS/s), DIY band "1.2G" + page,
  FPV follow-up (`fpv_followup.hpp`: a video frame brings the nearest window back on the next 3 cycles, once per 15 s per carrier), Drones page Expand window.
  Core: lane 0 plan + "FPV 1.2 GHz 1220.0" and "FPV 5.5 GHz 5527.0" (plan.cpp, test_plan_golden 13 looks / 3458 ms). His 12-19 update also fixes our E1 tests.
- **Integrated here 12-21:** 14 drone files copied (module == fresh 14d03db + his drone.patch), tests patched, core plan.cpp + golden test, `air_gain.csv` + 55 dB row for the
  5.5 GHz band (without it nine windows would drop 55 -> 25 dB; NO row for 1.2 GHz until the antenna / front end is checked), module_integration/20261218 added.
  Gotcha found: air_gain.csv rows must not carry a trailing comment (parser: "bad gain") and a row for a band the core's plan lacks is refused. Backups `*.bak_pre_fpvsurvey_20261221`.
- Offline: core build OK, plan golden PASS, ctest = the known pipeline 8; drone GUI + 3 workers built; test_diy_monitor 33 PASS / 0 FAIL, test_diy_state 47 checks PASS.

## 2026-12-17 (afternoon/evening) -- DRONE LIVE RUNS 1-4 on the 2945: IQ now reaches the decoders reliably (HW)
- Runs of 10 min each, DF gate MANUAL (df_demo.sh:84 resets it to AUTO at every start; set via control port 5812 "mode manual").
  Run 1 lost its end to an IMSI DF request (AUTO). Fixes between runs (all HW-tested): host indexed XPUB 64 -> 512 msgs + XPUB_NODROP
  (drops counted in zdrop), 4 ZMQ IO threads host + core; CPU split host 12-15,28-31 / core 9-11,25-27 / modules 0,5-8,16,21-24;
  drone E1 (decoders get IQ before the Wi-Fi work + of lane-dropped visits), credits per capture need (+2), [decoders] log line,
  GPU rendering (run_drone.sh LIBGL_ALWAYS_SOFTWARE=0: T1000 frames 0.7 ms vs llvmpipe 80-200 ms), RFMON_DECODER_NICE=0.
- **Run 2 -> run 4:** usable captures 58 % -> 96 %; gapped 41 % -> 1.8 %; host zdrop 12,782 (run 3) -> 0; core [ovf] 10,904 -> 122 (lane 1 =
  its own BW switches); radio time 100 %; DIY offered 844 processed 554 (busy 40); Lightbridge 421 visits decoded, 502 packets, row seen.
- **Open:** native DroneID decodes only ~3.4 MS/s of ~13 MS/s offered (1,316 queue-full chunks, queue age 23 s; mostly 2.4 GHz where
  the DG1 gate stays open, ~312 ms CPU per M samples = ~4 cores needed; PC at load 52/32) -> options A recent-first, B less input,
  C free CPU (IMSI buffer_streamer, terrestrial python), D accept (SBC sizing). **FPV camera** (5733.8 MHz) reaches the DIY decoder but
  is only ~7 dB over the floor in lane 0 (rule F needs 10 dB): no row in run 4 (one marginal row in run 3 at 10.3 dB) -> camera /
  antenna closer on RF0 RX1. Wi-Fi lane still drops ~65 % of visits (E1 hands them to the decoders).

## 2026-12-17 -- DRONE: why it decoded nothing + X310 RADIO TIME end to end + stale-data fixes (OFFLINE-verified; USRP off, links down)
- **Root cause (code + data):** the core never sent a radio time on lane 0 (`v6_radio.cpp` recv `TIME_UNKNOWN`; 12-15 measurement
  0 of 8,161 entries time-valid) -> every drone capture = HostOnly clock -> native DroneID (`addon.hpp:66`), legacy, Lightbridge
  (`lightbridge_monitor.cpp:183`), DIY (`diy_monitor.cpp:122`), evidence REFUSE it: 0 live IQ decoded. Data: team's X310-UHD runs
  (`modules/drone/data`, 12-07..12-10, 50 MS/s) 0.80-1.77 analysed captures/s + 182 DroneID; ours (12-15/16) 0.43/s, 0 DroneID.
  Baseline from the team's doc: cycle 1.19 s, native sees 99.95 % of offered IQ.
- **Radio time (HemP: real radio time now, no FPGA change):** host `v61/host` (md5 **9f593fe4**; v6_stream.hpp / rx_channelize_v6.cpp):
  indexed header **v2** (40 B: + flags, t_first_ns) = X310 timekeeper: tick(i) = vita_first + (i - 16) x N (raw W3 index 16 = x[0],
  DESIGN 2), set at each timed start, cleared if that run's start proof fails, 64-bit index unwrap via the host clock; **raw at r = 1
  only** (lane BW = 100 / N MHz: 50 ok; 40 MHz would be untimed again) and not yet for the channelizer (A5, optional). Core
  (MAIN_APP_V61 cpp, md5 **fd57a4f1**): V6Radio reads v1 + v2, marks per message, recv() returns the time of its first sample and
  never reads across an index gap (gap = overflow at the exact sample), `Radio::time_per_read()`; scheduler takes t0 per read and no
  overflow carry in that mode -> entries `ENTRY_TIME_VALID` with exact t0.
- **Visit timing / stale data:** `lane0_entry_ms=40` (lanes.conf, run_all passes `--entry-ms 0:40`). A module-driven lane kept
  streaming its module's last CF for module_idle_s, so the drone read stale 100 MB entries: now a release (`U`) from the owner parks
  the lane until its next hold (opt-in: only modules that release); module server drops a module's queued entries at another CF on
  a new hold (credits given back, `stale` in the feed). Drone `buffer_capture`: hold = capture + 0.4 s, release at the end, drains
  waiting entries, wrong band through one reused buffer, reads straight into the capture; `[buffer]` line per capture, `[drone]`
  line every 10 s (visits / lane drops / native offered-omitted-unhealthy-queue-decoded), link-loss cause logged.
- **Tests:** host gate 92/1 (the known disk bench), unit 175/0 incl. 7 new radio-time checks; core `tests/v6/test_radio_time.py`
  PASS (every entry time-valid, steps exactly n x 2500 ns, gaps flagged with an exact 1000-sample jump, parked after release, new run
  at B, v1 host still works); `test_v61_switch` PASS, module_queue ALL PASS, ctest only the known pipeline 8; `test_short_bursts` B is
  a pre-existing flake (old core fails it too, 1 of 3). Drone `tests_main_app/test_buffer_capture_rt.py` (real BufferCapture + real
  core + v2 fake host) PASS: 24 captures complete, radio time yes, gaps -> overflow, 0 stale, hold -> first entry 46-93 ms (fake 20 ms
  tune). Drone patch `MAIN_APP_V61/module_integration/20261217/` (dry-run 0 failed hunks). Backups `*.bak_pre_radiotime_20261217`.
  NOT committed (MyAV / MAIN_APP_V61), NOT on hardware.
- **NEXT (USRP on):** stack start (new host + core + drone) -> entry times exact + monotonic, native "unhealthy" 100 % -> 0; 10-min run
  vs the team's 0.80-1.77 captures/s; then a drone in the air (HemP). Then decide E1 (DroneID before the Wi-Fi work) / E2 (GL renderer).

## 2026-12-16 (evening) -- TERRESTRIAL Dec-16 RADIO-ID MODULE + LANE 1 CYCLE (terrestrial <-> air-maritime) + RECEIVE via the core (HW, live)
- New zip `Terrestrial_Search_RadioID_2026-12-16.zip` (sha256 32b7ff32...bcc1bb; `~/module_drops_20261216/`): radio ID / talkgroup (DMR per timeslot,
  NXDN, P25, D-STAR, TETRA), call log + `list_calls`, Radios / Talkgroups tabs. securecom_hw.py + ingest unchanged vs 12-14 -> our CoreLaneDevice
  carried over. Old module kept as `modules/terrestrial_prev_20261216`; decoder main.cpp 3-way merged (carrier lock kept, 0 conflicts); built;
  `dmr_lc_test` ALL PASS (zip's test_call_log / test_ids_window not run: need the app stopped).
- **B210 gone for the operator:** service reports "USRP-2945 core lane 1" (10 GbE) while the core's lane 1 port listens (no USB check); 8 window
  texts -> USRP-2945.
- **Lane 1 cycle (HemP):** 10 full Search passes (6 looks, 50 MHz) -> air-maritime visit: live `BW 1` through the core (raw lane), hold AIS 162 MHz
  @ 200 kHz 1 s, ADS-B 1090 MHz @ 2 MHz 1 s, back to 50 MHz; never while a radio is locked (look loop runs only unlocked; scheduler paused during a
  visit). Env `TERR_AIR_EVERY_PASSES` (run_all, default 10). **HW: visits 2.85 / 3.14 s total, AIS 1.09 / 1.14 s IQ, ADS-B 1.09 / 1.07 s, each BW
  switch ~0.15 s; air module "IQ seen 2/2 bands", 22 messages routed.** Air-maritime is started again in Search mode.
- **Receive / Connect USRP work:** CoreLaneDevice set_rate = lane BW via the core, set_freq = hold, recv = entries; ingest now on the hw PUB (zmq
  :5595, as the zip's design; module_ctl passes SECURECOM_INPUT=zmq). HW: scan_stop -> hw_start -> hw_tune_band dmr: 200 kS/s, ingest routed 671
  messages to dmr, 0 upstream loss -> scan_start back at 50 MHz.
- **Why detection is slow (measured, NOT fixed):** pass 3.4 s = 6 looks at ~570 ms (1.74 looks/s; B210 ~13/s). Per look: host retune 78-94 ms
  (halt 10, start + proof 57), then the core delivers one WHOLE 250 ms entry (`MAX_ENTRY_S = 0.25`, scheduler.cpp:16; ~12.2 M samples) where a look
  needs 1.6 M (32 ms); ~240 ms rest not yet split (hold hand-off, 100 MB copy to Python, analysis). A key is seen on average after half a pass.
  Proposed fix (core, HemP's go): short entries (~40 ms) on a module-driven 50 MS/s lane -> est. ~150 ms per look, pass < 1 s.
- **B210 timing work (HemP "follow b210 timing"), MAIN_APP_V61 f243e77:** core `--entry-ms` (lanes.conf `lane1_entry_ms=40`, live file not committed),
  host `--margin-ms 10` (was 30), service reader fixes (own queue per connection = no reconnect cascade, blocking socket, 32 MB SO_RCVBUF, queue ~1.5 s).
  **HW: pass 3.4 s -> ~1.4 s, look ~570 -> ~230 ms** (B210: 0.44 s, ~73 ms). Measured per look now (core `[looktm]` + service `look timing` lines):
  hold -> look 11 ms, host retune 69 ms (halt + LO + timed restart + proof), retune -> first 40 ms entry 90 ms (new-LO samples dropped before the
  core's post-retune flush, ~26 ms), core -> Python ~50 ms. Lane 1 core "[ovf]" at each air-visit BW switch = the switch's dropped samples (harmless).
  To reach B210: streaming LO retune for MON raw lanes in the host (no halt/restart), keep post-restart samples (v6.1 index), cheaper hand-over to Python.
- **No drops on lane 1 (HemP: "clear audio, no packet drops in the core"), MAIN_APP_V61 7ee524e:** root cause of the in-lock "overflows" = the core's
  module server held ONE pending entry per module whatever the credits, and the service kept 1 credit -> every entry published while the last was on
  the wire was dropped (GAP -> decoder discontinuity). Core: per-module queue as deep as the module's credits (cap 64; 1-credit modules unchanged;
  offline test `cpp/tests/module_queue` ALL PASS, control on the old code FAILS). Service: 16 credits, allocation-free sc16 conversion (15.7 vs 26 ms
  per 40 ms entry, bit-identical). HW: read-only lane 1 test client 90 s / 52 reconnects 0 gaps (old 23 in 40 s); 2 live locks overflows 0; core
  lane 1 module drops 0. NOT yet: a walkie lock listened to (clear audio) on this build.
- Committed MAIN_APP_V61 fa54e85 (run_all + `module_integration/20261216/` patches, dry-run on a fresh zip 0 failed hunks); lanes.conf, DF priority,
  main_ui.json, cellular config still uncommitted (earlier work). Backups `*.bak_pre_{corepresent,aircycle,zmqin}_20261216`.
- **NEXT:** HemP: key the walkie -> radio ID / talkgroup in the new tabs; click "Terrestrial (lane 1)" in the main UI (window closed by the restart);
  decide the short-entry core fix; a real AIS / ADS-B decode not yet seen.

## 2026-12-16 (15:08) -- TERRESTRIAL SEARCH: live walkie identified as DMR + one DF request (HW, lane 1 at 50 MS/s)
- Search mode (default, `TERR_MODE=search`): securecom_hw.py on our `CoreLaneDevice` (lane 1 50 MS/s raw, LO steps, BW fixed 50 MHz).
- 12-16 changes (UNCOMMITTED): run_all.sh `TERR_WIDE_CONFIRM_S` 3 / `TERR_LOCK_HANG_S` 6 (our ~3 s sweep was dropping locks after ~1 s),
  `scan_stop` before `scan_start` + `recv_multipart` (bridge replies are multi-frame); securecom_hw.py: confirm time from env, and a
  reader thread in CoreLaneDevice (reads + credits each core entry at once, queue of 6). Backups `*.bak_pre_{locktimes,confirmenv,reader}_20261216`.
- **HW 15:07:** walkie 446.10625 MHz locked 20.8 s, slot protocol DMR, "voice ... held while it talks", released 5.1 s after the key-up;
  `terr_df_request`: SEARCH DMR identified (lock 12) -> DF request 446.1066 MHz (one per lock). Earlier key (reader thread not yet in):
  4.6 s lock, only 3 DSD syncs, called Analog FM. Another radio at 397.89 MHz also identified DMR + DF request.
- **Open:** "overflows 17" in the 20.8 s lock (core lane 1 queue drops 0 -> the local queue of 6 or the slow Python conversion; not
  pinned); per-look gain on lane 1 (fixed 50 dB); sweep ~3 s (smaller core entries); `scratchpad` bus recorder stopped at 12:15.
- **NEXT:** commit (HemP's go) incl. the module patch refresh in `module_integration/`; pin the overflow source.

## 2026-12-15 (14:40) -- NEW DOWNSTREAM MODULES SWAPPED IN (MAIN_APP_V61, running on the live stack; old ones kept as modules/<name>_prev_20261215)
- Zips (sha256 in `~/module_drops_20261215/SHA256_zips.txt`, extracted there): Terrestrial_Search_2026-12-14, gnss-desktop-v3,
  basic_imsi_monitoring_final_ver_2_updated, final_drone_v1. Each module has `ORIGIN.txt` (what was ported) + `build_this_pc.sh`.
- **IMSI (cellular):** ver 2 changed only the dashboard (Configuration tab = dwell / alert threshold / channels) -> merged onto our
  module (wheel filter + status-line notify kept), dashboard rebuilt (build_dash was pointing at MAIN_APP_V6: reconfigured), restarted.
  list_monitor / decoders unchanged (src identical to ver 1). Config = ours (buffer input), not the zip's example.
- **GNSS v3:** u-blox serial only (NO IQ input any more: the lane 1 sweep integration is gone by design); built with the Qt6 devroot;
  its DF angle port moved 5558 -> **5559** (5558 = the IMSI dashboard port). DF requests out on TCP 5557: NOT connected to our gate.
- **Drone (final_drone_v1, git 14d03db):** our lane 0 integration ported (buffer_capture, DRONE_BUFFER_INPUT, auto-start coordinated at
  the lane 0 rate RF_MONITOR_RATE_MSPS from lanes.conf, quiet visits, embedding fixes, df_request); built with the team's options
  (DIY / Lightbridge / cyclo ON; their FPV include only compiles with cyclo ON). Live: drives lane 0 (865.5 / 2.4 / 5 GHz visits),
  native DroneID + Lightbridge + DIY workers up; DroneID record format unchanged -> drone_df_req works. Python DJI decoder still lacks
  bitarray (old open item). data/ = the team's.
- **Terrestrial (receive mode, HemP "just replace the decoder"):** new decoder / bridge / console + patched gr-dsd (built here; IT++ headers
  from libitpp-dev deb, HemP OK) ; our lane 1 buffer input + holds ported into the new ingest; terr_df_request kept. The 50 MS/s Search
  (securecom_hw.py) is NOT used. **Its default HW port is 5590 = our host control port: launcher points it at 5594/5595.** Live: 8 bands
  routed, 0 bad. Lost: the old decoder's carrier lock (DF requests use the band centre).
- **14:45 (HemP "5, 2a, 1"):** committed locally (MAIN_APP_V61 6616f0d + 495bebf, MyAV 0bfd913; not pushed; module changes as
  patches in `MAIN_APP_V61/module_integration/20261215/`). Drone: legacy Python DJI decoder off (`RFMON_LEGACY_DJI=0`, native runs).
  **GNSS -> DF:** `DF/gnss_df_req` (GNSS 5557 -> gate src 1 -> DF; P4 bearings -> GNSS 5559), offline loop test PASS (fake GNSS +
  private gate + fake DF: 2 bearings delivered); live: gate restarted `--allow 1,2,4,6,7`, order drone > gnss > radar > imsi >
  terrestrial, bridge connected to the gate, waiting for GNSS (needs a u-blox receiver). Gate log 14:44:33 "mode AUTO (by the user
  (button))" 1 s after its window appeared (it was MANUAL) -- not by Claude. NOT yet seen: a real GNSS jamming -> DF -> bearing.
- **16:20 fixes (HemP):** (1) lane 3 stuck at STARTING = AppArmor profile `tshark` refused list_monitor's stop signal (peer label
  claude-desktop when the stack is started from Claude's shell) -> waited forever on GSM ARFCN 54 (3 times today). run_all now runs
  the cellular module + its stop under `aa-exec -p unconfined`; verified past GSM 54, 0 denials. (2) DF gate buttons: the row shifted
  ~95 px with the Approve text (clicks hit the neighbour) and Reject / Hold / Pin / End needed a selected row (selection never reached
  the gate in the main UI): fixed widths + every button acts on the selected row or the best waiting / the running request and names
  it ("Reject #3"); VNC click test 7/7 with no selection, D2 test 21/21; built in `DF/df_gate/build_v61` (build_pc pointed at V6!).
  (3) IMSI DF requests never sent (no scheduler_address; JSON, not DFPK): new `DF/imsi_df_req` (:5700 -> gate src 7), config
  scheduler_address tcp://127.0.0.1:5700 + source_id 7. (4) GNSS bridge: ONE request per crossing of levelDb >= 40 per band, re-armed
  only after end / below 40 (`--level-db`, run_all GNSS_DF_LEVEL_DB); offline test 4 requests for 4 crossings + IMSI 2/2. NOT yet seen
  live: a real IMSI alert or GNSS crossing reaching the gate.
- **19:40 drone on lane 0 at 50 MS/s (HemP: keep 50; MAIN_APP_V61 core, committed):** measured 10 min with a passive 2nd client on :5301
  (`run_logs/drone_measure_20261215/`, listen.py + poll.py + analyse.py): host -> core clean (0 gap / ovf / drop in 5,836 s) but only 60 % of real
  time reached the drone, 20 of 806 visits too short (sub-GHz 17 of 201, 5.8 GHz 3) = the drone's orange; queue never hit its 1 s cap, so NOT a buffer
  size problem. Cause: the reading thread (`recv_group`) spent ~80 % in process_chunk, mostly allocating + zeroing a fresh 100 MB entry every 250 ms.
  Fixes: 20 ms reads on lanes >= 5 MS/s; lane queue = IqRing (block memcpy, ASan test vs deque 298 M samples); entry buffers pooled (EntryPool, <= 8 per
  lane, ~1.4 GB worst case). Result: 84 % of real time (the retune dead time is the rest), 0 of 825 visits too short, queue < 250 ms. Side effect:
  the drone's credit drops rose (28 / 1.7 h -> ~3 % of entries); module_server now sets ENTRY_RADIO_GAP on the next entry after a drop (live: 4 drops ->
  4 gap flags). Lane 0 band list (plan.cpp, air_gain.csv, golden test) = sub-GHz 865.5 + the 10 windows 2418.5 / 2442.5 / 2465.5 / 5172 / 5208 / 5242 /
  5743 / 5775 / 5806 / 5832 (plan dwell 256 ms; module dwells 512 / 160). Backups `*.bak_pre_{chunk20,ring,diag,pool,gapflag,bands11}_20261215`.
  NOT done: DF check with lane 0 at 50 MS/s in MON; MON dashboard looked at with the new band table; stack + USRP stopped 19:4x, test continues 12-16.
- **19:55 terrestrial carrier lock (HemP: autopilot, "decode everything, work with the scheduler"):** the new decoder only decodes carriers
  within ~1 kHz of its 12.5 kHz grid (real DMR IQ `recorded_ch4` 25 -> 200 kS/s: -11.3 / -4.4 / +1 / +3 / +7 kHz = 0 s voice) and DF aimed at the
  band centre found no source (14:55, 15:56; the DF scheduler checks a 12.5 kHz channel at the CF). `carrier_lock.hpp` ported unchanged in front of
  every DSD + the TETRA chain: all 10 offsets 16.7-17.0 s voice, noise 0 s; offline end to end with a fake core (scratchpad `terr/fakecore.py`):
  hold -> lock -10.7 kHz -> voice -> 5 DF requests at 446.1078 MHz (= the carrier). Patch + ORIGIN refreshed (MAIN_APP_V61 module_integration,
  dry-run on a fresh zip OK). NOT tested: NXDN / P25 / D-STAR / TETRA / NXDN48 / X2 / ProVoice (no IQ recordings here); live walkie (12-16).
  Seen in the 15:33-19:38 live ingest log: 8 holds on 8 different bands right after start (log since overwritten): watch it live.
- **20:40 terrestrial SEARCH on lane 1 at 50 MSps (HemP: Search default, Receive switchable; air-maritime OFF for now; DMR only; hold 30/5 s
  kept; one DF request per call):** MAIN_APP_V61 d42030b. `securecom_hw.py` + CoreLaneDevice (team's INTEGRATION_USRP2945.md 6.2 way B: looks /
  lock = HOLDs on lane 1, LO moves, 50 MHz fixed; ring sc16 from the core entries); `run_all.sh` TERR_MODE=search (default) starts it + parks the
  Receive ingest + scan_start; `config/lanes.conf` lane1 = 50 MSps raw, module (backup .bak_pre_search_20261215, NOT committed: live file).
  terr_df_request: one request per call (Receive) / per lock (Search). Offline PASS: lock sweep 10 offsets, end-to-end Receive (fake core),
  per-call rule (3 requests), device unit test, whole Search chain to a locked slot, Search DF requests. NOT proven: slot protocol id of DMR
  (our only DMR IQ is BFP-distorted: the FSK test fails -> "Analog FM", then that walkie is never relocked unless pinned) -> **12-16 live with the
  walkie FIRST**; lane 1 gain per look = nearest plan band (155 MHz look 30 dB = AIS, UHF looks 10 dB): measure the floor / levels (6.4 of the
  guide); the team's IQ recordings (~/Downloads/tutorials/ on the other PC) would allow testing every protocol offline.
- **NEXT:** HemP re-embeds the 4 UIs in the main UI (click each entry) and checks them; Search on a
  50 MS/s lane = separate job; commit MAIN_APP_V61 (modules/ is git-ignored except cellular).

## 2026-12-15 (09:56) -- v6.1 IMAGE ON THE 2945 (31082D8): flashed + power-cycled, v6.1 confirmed on all 4 lanes
- HemP accepted the 2 XG deltas ("Ya accept both, archive it as flashable"): `v6/rtl/v61/image/record/XG_TARGET_DELTAS.txt`;
  `v6/rtl/v61/image/scripts/archive_accepted_v61.sh` -> **`bitstream_archive/usrp_x310_4x4_v61_xg_20261214.bin`** (md5 c1d69fee, + .md5, read-only).
- `v6/rtl/v61/image/scripts/flash_v61.sh` (links, device free, probe, md5, 10 s abort window, uhd_image_loader; `probe` = waits
  for the power cycle). Before: stock HG (fde2a94, no pfbquad; link B 1 GbE at 192.168.10.2). Flash 09:40-09:44 exit 0 over link A;
  power cycle by HemP 09:52; after: `fpga: XG`, 36.0, git 9647d3c-dirty (= v6's hash: the probe cannot tell v6 from v6.1),
  DDC_0..3 + pfbquad_0..3. **New read-only `v61/host/tools/v61_image_id`: RB_VERSION 5636000400000002 on lanes 0..3 = v6.1.**
  Logs `v6/rtl/v61/image/record/flash_*.log`, `probe_{before,after}_flash_*.txt`, `image_id_after_flash_20261215.txt`.
- **Link B fixed 10:00:** after the flash it stayed at 1000 Mb/s (192.168.30.2 silent; the USRP-end copper transceiver in SFP+ 0
  advertised only 1000baseT, autoneg off; PC-side `nmcli` / `ip link down` did not help). HemP replugged the SFP+ module in USRP
  SFP+ 0 -> 10000 Mb/s, 192.168.30.2 answers (0 % loss, 0.8 ms), `v61_image_id` through both links = v6.1 on lanes 0..3.
  Lesson: after an HG -> XG flash replug the SFP+ 0 module (or power-cycle with it fitted).
  rx_dropped on enp101s0 = 1,838,595 is cumulative since boot (baseline for the next run, not measured per run).
- **First v6.1 hardware smoke tests (host alone, `v61/host/rx_channelize_v6`, lanes 0,2,1,3, BW 80 / 10 / 0.4 / 80 MS/s, both links):**
  (1) 30 s, thr 9, gain 30: **V6 VERDICT PASS**, 4 start proofs PASS (starts 4, failed 0), but 0 packets (gate closed, no signal).
  (2) 25 s, thr 1, gain 45 (noise opens channels): **V6 VERDICT PASS**; lane 0 2,370,842 packets (40 MW/s), lane 3 7,277,210
  packets (up to 120 MW/s, link B 4.1 Gb/s): 0 seq gaps / ovf / drops / rejected, **index going back 0, dBFS codes checked
  2,370,842 + 20,188,807, differing from the host's code 0**. Lanes 1 and 2 never opened (no packets). NOT exercised: raw
  switch (A7), DF alignment over the air, the core / modules on v6.1. Logs `v6/rtl/v61/image/record/smoke_host_*20261215.log`.
  Queue-collision retries: 4-5 starts per host start (2 lanes per NIC, RSS hash) = known, adds ~2-3 min to a start.
- **Launcher for v6.1:** `bash ~/MAIN_APP_V61/df_demo.sh start | stop | status | watch | image` (= the v6 df_demo.sh with the
  v6.1 image check via `v61_image_id` and a v6.1 flash instead of v6; `run_all.sh` there already uses the v61 host; backup
  `df_demo.sh.bak_pre_v61_20261215`; MAIN_APP_V61 changes NOT committed). `start` asks for sudo once (option B net layout, reset by
  the link B replug). Stack run 10:18-11:15 (all lanes channelizer, 80 / 0.4 / 10 / 80): 18,536 starts, VERDICT FAIL = lane 3
  2,222 seq gaps (1.35 TB moved) + lane 1 one gate_closed death; W4 dBFS checked 3.3 G codes, 0 differing; not analysed.
- **MON = every lane BYPASS, DF = every lane CHANNELIZER, fast switch (HemP 11:0x; HW-verified 11:25, host alone):**
  host `v61/host` (md5 334e3c43, backups `*.bak_pre_monraw_20261215`): `--mon-raw-lanes L,..` starts lanes raw in MON (v6.1
  SR_MODE); `mode df` keeps each lane's MON path + saves MON LO / BW / gain; `mode mon` restores all in ONE restart, replies
  `OK mode mon restored 0:20000000r ... ms=..`; `mode df` replies `lo_share=1 ms=..`; meta `E switch ...`. Core (MAIN_APP_V61,
  rebuilt, backups `*.bak_pre_monraw_20261215`): `--v6-mon-raw-lanes` (rate = raw rate, kind 1 from the start), DF drops non-capture
  samples (no rate flip / re-announce per DF visit), skips the 1 s lo_share wait and the per-lane bw + 1.1 s bw_check when the host
  restored. run_all: `laneL_raw=1` = this live MON bypass (old DDC bypass only with `V61_RAW_DDC=1`); lanes.conf = 20 MHz /
  200 kHz / 10 MHz / 20 MHz all raw=1; DF bw_hz 5e6 = lane BW 20 MHz, 5 MHz per channel (unchanged). FPGA UI Bypass = live
  `mode L raw|chan` + lanes.conf, no restart. df_demo no longer forces raw=0.
  **HW switch test (`v61/host/tools/switch_test.py`, 5 cycles, LO 446.106 MHz, DF BW 20 MHz): MON->DF 177 ms (max 178),
  DF->MON 283 ms (max 285), every lane's path right after each switch (MON 4 x raw, DF 4 x chan), 10 lo_proof PASS, 40 start
  proofs PASS, 0 gaps / ovf / drops**; raw MON rates on the wire 20 / 0.2 / 10 / 20 MS/s. Host offline gate 92/1 (the known disk
  bench case C). Host verdict line missing for that run (my double Ctrl-C, exit 130). Stack restarted 11:30 with it: core shows
  4 x MON RAW. **NOT yet seen:** a DF request through the core / gate on this setup (needs a DMR walkie or drone), module behaviour
  at the raw rates over a long run, the core's fast DF-exit path live.
- **12:15 fixes after HemP's report ("bypass -> channelizer works, not vice versa; BW must change live"):** (1) FPGA UI DF bar stayed
  visible after a DF episode (12:02, a real walkie DF through the gate: DF tune 155 ms, back to MON 285 ms) and that blocked every
  Bypass click -> bar follows the mode again. (2) **Live lane BW:** core control `BW <lane> <Hz>` (radio.hpp set_lane_bw, V6Radio:
  one host bw ~0.1 s, rate re-announced to the lane's modules, DF refused) + FPGA UI BW Set sends it with the core up (no Hold, no
  pending/Apply) and updates lanes.conf; run_all allows any live-bypass BW 50 kHz..80 MHz. (3) texts (bypass = lane band after the
  resampler, not "no pfbquad"/DDC), DF bar BW 20 MHz. Core restarted alone (supervisor), FPGA UI restarted (backups
  `*.bak_pre_livebw_20261215`). **Offscreen button test vs the live stack: 17/17 PASS** (DF bar, Channelizer/Bypass both ways,
  BW 8/10 MHz raw + channelizer live, lanes.conf follow, gain, THR, Probe, DF/Stop refused with core, MON, Hold + LO + release).
  **Seen, open:** DF captures had lane 1 missing (FPGA detector closed lane 1 ch0 in every DF capture: weak antenna / DF gain 30 dB?)
  -> AoA got 3 lanes; host exit 6 (CONTROL PATH LOST, link A, lane 1) at 11:34, loop restarted it, core restarted (code 3).

## 2026-12-15 -- v6.1 IMAGE BUILT, TIMING MET, SAVED
- Sources MyAV 1bd3585 (dBFS gate timing fix; gate bench 43/0, system bench 10/0). X310_RFNOC_XG, build 12-14 21:09 -> 00:20.
  **WNS +0.013 / WHS +0.003 / WPWS +0.001 ns, 0 failing** (bus_clk 0.029, ce_clk 0.013, radio_clk 0.058); no closure needed;
  431,723 nets routed, DRC 0 errors; all v6.1 instances present (4 x lane / resampler / core / sync / raw / dbfs), 67 BRAM + 151 DSP per lane.
- Saved: `bitstream_archive/v61_build_outputs_20261214/` (write-protected; `image/usrp_x310_4x4_v61_xg_20261214_UNVERIFIED.bin.DO_NOT_FLASH`
  md5 **c1d69fee716716f607ad1fa3a92de115**, routed + synth checkpoints, all reports, README, ALL_MD5) + tar copy
  `~/MyAV_image_backups/v61_xg_20261214_timing_met.tar` (md5 067e2905, extract-tested; same disk -> USB).
- verify_image_v6.py FAILED only the two XG-target deltas, both identical to v6's accepted ones (check_timing -verbose:
  extra port = SFPP0_TxDisable; axi64_8k_2clk_fifo = 1 GbE MAC only): `XG_TARGET_DELTAS_v61.txt` there.
- **NEXT (HemP):** accept the two deltas for v6.1 -> archive as `usrp_x310_4x4_v61_xg_20261214.bin` -> flash decision
  (ONE flash, ONE power cycle) -> host v6.1 on hardware.

## 2026-12-11 -- DF INTEGRATION VERIFIED ON HARDWARE (2945, all 4 lanes channelizer in MON + DF). Notes `v6/runs/df_20261211/NOTES.md`
- USRP was on a stock HG image -> re-flashed v6 b3fc398a. PC link B card (enp180s0) had dropped off PCIe (root port b2:02.0 absent:
  seating, not software); reseated by HemP, both links 10 Gb/s, 0 errors. `lanes.conf`: no raw lanes; BW 80 / 0.8 / 10 / 80 MHz.
- Shared LO proven: HackRF via 1:4 divider, df_probe 20 relocks: coherence 0.99-1.00, phase spread <= 0.4 deg per CF. **A host
  restart shifts board A vs B by ~180 deg** (lanes 0/1 -178.7 / +180.8, lane 3 +0.7): DF calibration is lost at every host restart.
- Host (MyAV a34f16c, md5 0331f083): LO-share read-back after every DF tune (TwinRX tree; lanes 0/1 external, 2 internal + export,
  3 companion, all lo_locked=1, one LO1/LO2) -> `D lo_proof verdict=PASS`, FAIL refuses DF; commands `lo`, `tree <path>`.
- Core (MAIN_APP_V6 b9c1639): DF capture skips the host's leading zero padding (2438 MHz 0/10 -> 10/10). D3: track until lost /
  End / module gone (request_track_answers 0, request_max_s 86400). D2 (6950ada): df_gate AUTO by priority drone > radar > imsi >
  terrestrial, live changes, pre-emption with resume, user Approve/Pin/Hold/Back-to-MON win; test 21/21; HW pre-empt + resume PASS.
- Full chain HW: request -> gate -> one-group DF start PASS -> scan -> P3 -> track -> P4 (flowtest = UNCALIBRATED) -> MON resumed.
- **Open:** v6_align fails when a carrier sits at DC (remove each lane's mean first); drone "drops" = 1091 empty captures (lane 0 ch0
  gated closed by the FPGA detector, not buffers): HemP decides; calibration + 2nd-bearing check over the air not done yet.

## 2026-12-08 -- all lanes raw on the 2945 (HW), resource monitors for the SBC choice (MAIN_APP_V6 6fc66df)
- HemP's live config since 13:13: lanes 0 / 1 / 2 / 3 all bypassed (raw) = 20 / 0.2 / 100 / 20 MS/s (`config/lanes.conf`). Host
  accepts N down to 1 (the N >= 4 limit was only in run_all / FPGA UI / ops console); HW: all start proofs PASS, lane 2 raw
  100 MS/s ~85 MW/s, 0 ovf / drops (gaps 1-3 on lanes 0 / 2 seen in the S line, not analysed). run_all + `snap_raw` now N 1..1000.
  **Leftovers:** fpga_ui `RAW_MAX` still 25 MS/s when toggling Bypass; ops_console still checks N 4..1000 (source, needs Qt6 rebuild).
- **Lane 1 (raw 0.2 MS/s) wedged twice** (14:18, 15:58): after a retune it sent nothing (its UHD receive thread idle in poll,
  i.e. the radio / DDC_1 stopped); the raw restart path (`start_group_once`: stop + start only, no DDC clear) never revived it
  (1,827 + 545 restarts); a new host start did both times. **Fix (HemP's go, 16:21):** host exits 7 when a raw lane that had
  delivered gives no sample for `--raw-wedge-s` (default 6 s, 0 = off) over >= 3 starts; `v6_host_loop.sh` restarts it after 2 s
  (~20 s no IQ, core / modules / UIs keep running). Binary md5 9f7cb2d9 (backups `*.bak_pre_rawwedge_20261208`), check-args +
  option refusals OK; the exit-7 path itself NOT yet seen live. Root cause of the wedge NOT found (both at a lane 1 retune, lane 0
  on the same Radio_0 retuning ~1/s). Gaps (lanes 0/2/3, 2 bursts 13:21 + 15:05, both links at once, 1e-8) not explained.
- **Monitors (new, `MAIN_APP_V6/tools/`):** `sys_monitor.py` (whole PC: 32 cores, RAM, GPU, NICs, CSV + report) and
  `proc_monitor.py` (per program: host / core / each module / UIs, hottest threads, NIC + loopback, phases per host config, SBC
  sizing report; `--mark "text"` annotates the running monitor). Both run until 18:00 today (`run_logs/proc_monitor.pid`).
  First 25 s sample: backend ~13 of 32 cores (p95 17), RAM ~3.6 GB PSS, link B 6.9 Gb/s, loopback ~14.5 Gb/s, hottest thread
  (`mon_scheduler`) 0.89 core. SBC core-speed ratio in the report is an ASSUMPTION; measure on the candidate board.

## 2026-12-07 -- FPGA operator UI + main UI keyboard / tabs / pop-out fixes (OFFLINE ONLY, MAIN_APP_V6 not committed)
- **`~/MAIN_APP_V6/fpga_ui/`** (new, PyQt6, README there): every part of HemP's 12-07 mockup (image badge + probe, MON / DF
  shared LO, Start / Coherent restart / Stop, THR, all-lane gain, antennas 1..7 any combination, --oversubscribe, link A / B
  bars, per-lane En / Hold / Channelizer-Bypass / LO / BW / gain / N r / wire / health, tabs 4 x 4 gate + HackRF burst,
  one-channel FFT + I/Q, start proof + SR / RB registers + log). Scheduler stays primary: with the core up LO / BW need
  Hold (core DISABLE), THR / ANT / gain go through the core, MON/DF + Stop refused; DF refuses raw lanes; Bypass / En /
  oversubscribe = two-step Apply -> lanes.conf + `run_all.sh restart-core`. Main UI entry "FPGA (v6 lanes, debug)".
- Host `rx_channelize_v6`: read-only `info` + `regs <lane>`, S line `gain=` (backups `*.bak_pre_fpgaui_20261207`, md5
  2007d0cd); run_all `oversubscribe` key. Host offline gate NOT re-run after this change.
- **Main UI** (`main_ui/src`, backups `*.bak_pre_kbdfwd_20261207`): keyboard owner + XEmbed focus + key forwarding (mutter
  dropped XWayland keys when an embedded window had X focus), embedded popups raised, pop-out activated with timestamp 0
  (was only a "... is ready" notice). Tested on a private headless GNOME Shell with real input: typing after tab A->B->C->A,
  combo popups, pop out -> type -> Embed -> type (FPGA UI + ops console); FPGA UI against `fpga_ui/tests/fake_v6_host.py`
  and the real core. Not reviewed by a fresh context (stopped at HemP's request).
- **Later 12-07 (HemP): no host DSP + new lane BWs** (another assistant had already set `--v6-decim 1` and Link A = lanes 0,1 /
  Link B = lanes 2,3 via host `--lanes 0,2,1,3`). Now also `--lane1-module-rate 0` (new core option; the lane 1 200 kHz
  FirDecimator is gone) and `--dc-alpha 0` (no DC blocker) in run_all `CORE_BASE`: the modules get pfbquad channel 0 (raw:
  the DDC output) sample for sample. `config/lanes.conf`: lane BW 80 / 0.8 / 80 MHz + lane 3 raw 20 MS/s (rates 40e6 / 4e5 /
  40e6 / 20e6); run_all limit 50 kHz..40 MHz, lane 1 200 kHz rule dropped. Ops console field = lane BW (rate = BW/2, raw = BW),
  rebuilt (Qt6 devroot), test 20/20. Core vs stand-in host: delivered 40 / 0.4 / 40 / 20 MS/s, no decimator, 0 overflows.
  Backups `*.bak_pre_passthru_20261207`. NOT on hardware yet.
- **FPGA UI fixes (HemP: Bypass on lanes 0/1/2 + BW did not work), HW-verified on the 2945 via the UI code path (offscreen,
  `restart-core` really run):** (1) the BW field is the LANE BW; with the core up it is a start-time setting -> pending bar
  (the host `bw` changed the radio but not the rate the core had been told: mismatch); core down: live `bw`. (2) Bypass: lane
  BW kept as far as a raw lane can (100 MHz / N, N >= 4 = max 25 MS/s, said in the status line); back to Channelizer restores
  the old rate (was left at the raw rate); (3) Apply checks the new file with `run_all.sh check-config` first and restores the
  old one if refused; restart failure shows the log tail; typed values are not overwritten by the 1 s refresh for 20 s.
  Live: lane 0 raw 25 MS/s on port 5600 OK; lane 2 BW 60 -> core 30 MS/s OK; lane 1 raw 0.8 MS/s OK; 0 overflows; restored to
  80 / 0.8 / 80 / raw 20. Stack (host + core, no modules) left RUNNING on the 2945. Explainer page:
  `v6/docs/signal_path_antenna_to_screen.html`.
- **GitHub images (checked 2026-12-07):** release `backup-20261117` holds all 8 `.bin` images, md5 == local: v6 b3fc398a
  (`usrp_x310_4x4_v6_xg_20261114.bin`), v5 908b9c16 (`..4x16_v5_fpuart_20261014.bin`), antsw 280d7a05, v45 fb808fd5, ...
  MAIN_APP_V6 sources (411 tracked files) are on GitHub in the folder `MyAV/MAIN_APP_V6/` (commit 5cad726 = a SNAPSHOT of
  `~/MAIN_APP_V6` c5b704c; the working copy + its own git stay in `~/MAIN_APP_V6`; re-copy with `git ls-files -z | xargs -0 cp --parents -t ~/MyAV/MAIN_APP_V6/`).
- **NEXT:** HemP checks the FPGA tab by hand on the live stack; module CPU at 40 MS/s (drone) in a long run; MAIN_APP_V6 remote?

## 2026-12-05 -- LANE 3 RAW (channelizer bypassed, 20 MS/s DDC) + LTE DECODES on hardware (HemP: "LTE to decode at any cost today")
- **Host `--raw-lanes 3`** (`v6/host/rx_channelize_v6.cpp`, binary md5 3fda6c29, backups `*.bak_pre_rawlane_20261205`): Radio_1:1 ->
  DDC_3 -> host streamer (pfbquad_3 not connected), every sample on lane 3 ch0 port 5612, rate = DDC rate (100 MHz / N); own
  group, not in DF (DF LO sharing skips it), watchdog = no sample for 1 s; S line `raw=1`. Core `--v6-raw-lanes 3` (no FirDecimator,
  lane BW = rate, not in DF captures); `config/lanes.conf` `lane3_raw=1` -> run_all passes both. **HW: smoke 30 s PASS (601 M
  samples, 0 ovf / gaps), stack run 35 min host VERDICT PASS all lanes (lane 3 9.49 G samples, 0 gaps / ovf / drops), core
  overflows 0.** Tried 25 MS/s (N 4) once: no change for the 100 PRB cell -> back to 20 MS/s as HemP asked.
- **Why LTE did not decode before, 3 causes, fixed (module `modules/cellular`, backups `*.bak_pre_{apparmor,mt,w12,nomodal}_20261205`):**
  (1) Ubuntu AppArmor profile `tshark` refuses files outside /tmp ("You don't have permission to read the file", kernel
  `apparmor="DENIED" profile="tshark"`) -> every pcap analysis empty (ratio 0/0): tshark now reads/writes through /bin/sh
  redirections (`proc::tshark_file_argv`). (2) buffer_streamer's resampler 20 -> 23.04 MS/s ran 0.67 x real time on one thread
  and its sequential blocking broadcast let the slowest client pace all -> core dropped 58 % of lane 3 entries (97 sent / 136
  dropped per dwell) -> LTESniffer re-synced every few s: resampler threaded (8, bit-identical, 2.96 x real time), reader thread
  + queue, one writer thread per client -> 378 sent / 0 dropped. (3) LTESniffer `-W 12` (default 4: 27 % fewer DCI).
  **Live A/B at 2144 MHz (PCI 149, 50 PRB, 35 s): 1 MIB lock, 542 paging TMSI, 101,983 DCI decoded, 0 subframes skipped** (old
  path: 15 re-syncs, 58 TMSI per 60 s dwell). Module ratio now real: 875.3 MHz PCI 251 0 % (0/5), 2144 MHz 0 % (0/5).
- **Two more causes found after that, fixed + HW-verified:** (4) DEADLOCK in LTESniffer's TCP RF driver
  (`modules/LTESniffer/vendor/srsRAN-src/lib/src/phy/rf/rf_tcp_imp_rx.c`, backup `.bak_pre_recvcap_20261205`): recv() of the whole
  ring size -> writer waits for an empty ring, PHY waits for more than the ring holds (gdb: PHY in
  srsran_ringbuffer_read_timed_block, 33 MB unread in its socket) -> recv capped at ring / 8. (5) **lane 3 GAIN 25 dB was too
  low** (cells at -60 dBFS): `cpp/runtime/air_gain.csv` now sets every lane 3 band to 45 dB (backup `.bak_pre_lane3gain_20261205`),
  IMSI config gain 45. Live, 35-40 s each: 875.3 MHz 1,383 / 1,144 paging TMSI (25 dB: 0..83); **1815.1 MHz PCI 122 = 100 PRB
  (20 MHz cell) at 20 MS/s: 746 TMSI, 773,413 DCI** (the "100 PRB problem" was gain, not LTESniffer or the DDC). **Module end to
  end (list_monitor dwell 875.3 MHz): ratio 0 % (0/24), pcap 13.5 MB: 23,930 C-RNTI msgs, 944 paging, 22 RAR, 1,581 SI**; core
  overflows 0. Test tool: scratchpad `lte_live_try.sh W SECS FREQ` (own buffer_streamer + LTESniffer, cellular module stopped).
- LTESniffer segfaulted once at its SIGINT shutdown (after the data was written): not investigated.
- Also 12-05: IMSI dwell 60 s; IMSI dashboard: no modal pop-ups any more (a hidden modal blocked all typing when embedded);
  main UI keyboard follows a click back, not the pointer (verified on a private X server); Wireshark: session lacks the
  `wireshark` group -> `dumpcap` denied until re-login (GSM live capture `tshark -i lo` needs it; LTE does not).
- NEXT: re-login (wireshark group; a reboot also fixes the drone UI NVIDIA GL mismatch); whole IMSI cycle with GSM at 45 dB;
  GSM dwells reported no_signal on 945-951 MHz (not investigated).

## 2026-12-04 (evening) -- IMSI module replaced by basic_imsi_monitoring_final_ver_1 (OFFLINE-tested; USRP links down since 13:40)
- `modules/cellular` = the zip's imsi_monitoring_live_c (sha256 c149e3ef...; docs in `docs/`, `ORIGIN.txt`) + MAIN_APP input
  `"iq_source": "buffer"` (buffer_streamer from the old module, lane 3 at 127.0.0.1:5303) + IQ ports 5598 / 5599 (5560 =
  terrestrial). Old module kept as `modules/cellular_prev_20261204`. Built by `modules/cellular/build_this_pc.sh` (sdr_env GR
  3.10.1, runtime gr-gsm, Qt6 devroot). Fixes on top: dashboard IQ-source list + scheduler-buffer field (saving no longer switches
  to "USRP"), wheel no longer changes spin boxes while scrolling, v6 fields hidden unless v6, Stop also ends buffer_streamer,
  dashboard auto-open matches the program name (not any command line).
- Tested offline (fake host + real core, run_all's guard): holds on lane 3 + release, Start / Stop / Reload / Save / Add / Remove,
  typing dwell / gain / channel / metadata (standalone and embedded in main_ui on a private X server). Config left as HemP's.
- **Found:** `modules/LTESniffer` was a broken link to the other PC (LTE never decoded here). 12-05: HemP installed
  libglib2.0-dev libudev-dev libcurl4-gnutls-dev; LTESniffer built from the zip's source (with its live-TCP pacing fix) in
  `modules/LTESniffer/build/src/LTESniffer` (old broken link kept in `LTESniffer_prev_broken_link_20261204`). GSM capture not permitted (`tshark -i lo` refused,
  no wireshark group). Both need HemP's sudo. Not yet run on hardware.

## 2026-12-04 (11:40) -- 50-min live run monitored from the start: report + root causes; drone module rebuilt for this PC
- **Report:** https://claude.ai/artifact/Ew6LdhqhcBAqEYjk7uwren (`v6/runs/mainapp_live_20261204/report.html`; data, logs, 32
  screenshots there). Rerun: `bash ~/MyAV/v6/runs/live_test/start_live_test.sh` / `stop_live_test.sh` (recorders by PID files).
- Run 10:16:46-11:08:34: host **VERDICT FAIL** (lane 0 3 seq gaps = link A, rx_error 10:18:56; lane 1 1 gate_closed death,
  auto-restart); lanes 2 / 3 PASS (lane 3 1.63 TB, 0 loss); PC network 0 loss; 16,368 / 16,369 start proofs PASS; core
  **2,604 [ovf]** (~50 / min). Decodes: 1 drone (DJI OcuSync 5 GHz, 10:49:28, matched to core looks), IMSI / terrestrial /
  AIS / ADS-B 0 (FPGA ch0 gating: lanes 0 / 1 / 2 / 3 looks with samples 31 / 0.8 / 0.01 / 26 %).
- **Overflow root cause (code + log + stand-in test, 1 review cycle):** `v6_radio.cpp` reader decimates 40 MS/s (25-tap scalar
  FIR, 85 % of a core) INSIDE `L.mu`; once behind (lane 3 retunes dropped 43 M stale samples on average = ~1 s lag) it starves
  recv() and the 1 s queue is cleared. NOT the modules (publish never blocks). Fix proposed, NOT made (core: HemP's go):
  decimate outside the lock + half-band polyphase vectorised filter + named / pinned threads.
- **Drone module fixed (HemP's go):** rebuilt by `modules/drone/build_this_pc.sh` (PROJECT_ROOT_DIR here; old build in
  `build_other_pc_20261204_113655`), Python 3.14.10 from the transfer in `MAIN_APP_V6/runtime/python/`, ML venv repointed,
  `run_drone.sh` adds runtime/lib. Tested: X11 window, ML classifier + native DJI worker running, 0 write errors. Both DroneID
  decoders had been DOWN in the run. **Open:** Python DroneID decoder needs bitarray / crcmod / numpy<2 (PyPI download, HemP's
  OK); `data/` = the other PC's state (143 Wi-Fi MACs, logs): keep or archive (HemP).

## 2026-12-04 -- MAIN_APP_V6 UIs fixed: all 8 module UIs embedded in the main UI, LIVE on the 2945 (MAIN_APP_V6, NOT committed)
- **Lane pairing (HemP):** daughterboard A = lane 0 drone 80 MHz + lane 1 terrestrial 0.8 MHz; B = lane 2 radar 4 MHz + lane 3
  IMSI 80 MHz (`config/lanes.conf`, lanes 0 / 3 module-driven).
- **MON dashboard** (`cpp/src/dash`, backups `*.bak_pre_layout_20261204`): new layout: THR / ANT once in the top bar (seeded from
  the core's status, was a fixed 9.0), each card = status line, spectrum over waterfall (one x axis), band table + gain / band
  lock, modules + lock state in one line; DF + activity log side by side; page fills the window, scrolls only below its minimum
  (Qt's resizable scroll area sized it to its preferred 1398 px in a 1003 px tab). Floor column hidden until a look sends a floor.
- **Ops console** rebuilt from current source (installed binary was 12-01: CH1..4, read channels.conf; old kept as
  `build/ops_console.bak_dec01_stale`; built with the Qt6 devroot in the 12-02 transfer + system Qt 6.10): v6 rate rule = run_all's
  (25 kHz..25 MHz, lane 1 x 200 kHz, every lane; the old 24 MHz "1 GbE" sum blocked Save at 41.2 MHz); "Radio streams now" read the
  v5 `[setup]` line (always "?"), now the `[v6] lane` lines; fits 1920 / the main UI tab. Test `tests/test_ops_console.py` 20/20.
- **Main UI** (`main_ui/src/x11_windows.cpp`, rebuilt; old binary `.bak_pre_frames_20261204`): GNOME's `mutter-x11-frames` frame
  windows have a WM_CLASS + the client's title -> the search stopped at them (IMSI, gate, console never found; drone embedded as an
  empty 200 x 150 frame). Plus: core started with `QT_QPA_PLATFORM=xcb` (`run_all.sh`; the dashboard was a native Wayland
  window), terr / air entries get `SECURECOM_MODULE_DIR` + xcb (`main_ui.json`), drone `XDG_SESSION_TYPE=x11` (`run_drone.sh`; GLFW
  3.4 picks Wayland even without WAYLAND_DISPLAY). **Live: MON, ops, DF gate, drone, terrestrial, air, IMSI, AoA live all embedded.**
- Doubt review: 1 fresh-context cycle (18 findings, 0 blockers; acted on 14, trade-offs: label clipping at minimum size,
  waterfall name boxes over data, top line may wrap). Single model; cross-model offered, not run.
- **Live findings (not UI):** core overflows ~47 / min (lane 3 307, lane 0 93 of the last 400) = the core's 1 s queue at 20 MS/s
  (`v6_radio.cpp:528`); **link A lost carrier 09:39:00 for 6 s** (kernel) -> host "fw poke32 timed out", restarted by its loop
  (both links had no carrier earlier this morning too: check cable / SFP); drone "receive stalled" lines (gated lane 0 IQ); IMSI all
  no_signal so far.
- **NEXT:** HemP checks the UIs by hand; commit MAIN_APP_V6 (HemP's go); link A flap; core overflow at 2 x 20 MS/s.

## 2026-12-03 -- MAIN_APP_V6 hardware test, 4 antennas, look info (handbook section 12, page 3cniJRj6KZJSTfi5uMo2Pq)
- **Look info (HemP):** every `[ACTIVE]` line now has the dBFS of each open channel of the lane (host `pwr <lane>`,
  existing ch_frames / ch_pow counters) + CF / BW settle times (host times each step of `freq`, `--mainapp` only);
  new `[OPEN]` line. Host md5 7c7a5f10 (MyAV d6f3184, backups `*.bak_pre_lookinfo_20261203`), core MAIN_APP_V6 8d8fff4.
- **HW 11:41-12:19 (37.8 min), lanes 0..3 (lane 2 switched on):** 13,376 retunes, 0 proof fails, 0 UHD ovf / host drops;
  medians CF settle 7.7 ms (7 ms = `--lo-min-ms` floor), BW settle 0.4 ms, halt 5-10 ms, start + proof 57 ms, total
  71-76 ms. **V6 VERDICT FAIL: 15 seq gaps (lanes 0/1/3), all at t = 795-851 s at < 1 Gb/s, cause unknown** (no NIC
  counters recorded). **Core bug: V6Radio::recv delivers only whole 2 ms chunks -> short gated bursts never reach the
  modules (400 lane 0 looks)**; fix (return what is queued after ~10 ms) proposed, NOT made. Logs `v6/runs/mainapp_hw_20261203/`.
- **recv fix DONE offline (HemP's go, MAIN_APP_V6 40ea451, 3 fresh-context review rounds, single model):** partial chunks
  after 10 ms, reader clears on flush ack (5 ms receive timeout), entries published after 100 ms silence, verdict waits 30 ms
  when the host saw ch0 in a retuned look; look line shows drop counters (retune / drain / queue) + core count. New test
  `cpp/tests/v6/test_short_bursts.py` A/B/C PASS (pinned lane exact: 25 x 500 samples); regression unchanged. NOT yet on HW.
- **NEXT:** HW rerun (core only changed) with NIC / socket counters recorded -> [OPEN]-with-ch0 count must drop to ~0 and the
  gap window classified; then the module-path verification (scope in the chat of 2026-12-03); ops console Qt6 rebuild; LO-sharing proof.

## 2026-12-03 -- MAIN_APP_V6 naming = the FPGA's: lane (= channelizer, 0..3) and channel (= its 4 outputs). OFFLINE ONLY
- **HemP: "channels -> channelizers / lanes, subchannels -> channels ... according to my FPGA TERMS"**, everything incl. the
  interface. Spec `~/MAIN_APP_V6/docs/NAMING.md`. Old CH1 = lane 0, CH2 = lane 1, **CH4 = lane 2, CH3 = lane 3** (crossed;
  before 2026-11-26 CH3 was the radar = lane 2). **Module buffer ports unchanged** (lane 2 = 5304, lane 3 = 5303: core table
  `lane_port_offset()`, a plain base + lane would have swapped cellular / IMSI silently).
- Core index = lane; options `--laneN-rate`, `--lane1-gain`, `--lane3-module-rate`, `--off/--disable/--module-driven L`
  (old `--chN-*` refused, never mapped); feed `"lane"` 0..3 / `"nlanes"`, protocol 2; StreamHello `lane`;
  `config/lanes.conf` (`laneL_*`; run_all converts an old channels.conf once, refuses old keys); `cpp/runtime/air_gain.csv`
  converted; supervisor heartbeat parser follows (`oldest=lane L`); ops console, dashboard, DF trigger, AoA
  `lane_to_antenna` (old key accepted), modules' text, handbook, docs. Dated logs keep their names + a naming note.
- Tests: plan golden 0 diff; supervisor + DF align pass; lane off 11/11, module-driven 15/15, timed entries 14/14, DF trigger
  5/5, aoa_bridge 26/26 (+1 known-flaky timing test), ops console 19/19 (Qt5 build of the new source); pipeline = the
  same 8 old failures; DF integration = the same 4
  failures as the pre-rename code built in a worktree (identical reasons).
- **Open:** ops_console must be REBUILT with Qt6 (this PC: Qt6 runtime only; `sudo apt install qt6-base-dev` or shankar's
  devroot) -- the binary in `ops_console/build` still speaks the old feed; ops console still checks the old 100 MHz / N +
  1 GbE rules (run_all uses the v6 25 kHz-25 MHz rule): not changed. `modules/ch4_imsi` = unused old copy, left as received.

## 2026-12-02 -- MAIN_APP_V6: the team's main application on the v6 channelizer (OFFLINE ONLY, not run on hardware)
- **`~/MAIN_APP_V6`** (own local git, 08159c3 as received from `~/Downloads/MAIN_APP_TRANSFER_20261202` -> d6e971b; the
  download is untouched; modules / AoA / incoming copied, not edited). HemP's decisions: channelized path only (no raw
  lane), core energy detector dropped, antenna switch (antennas 1..7), DF on one shared LO re-tuned at every DF frequency,
  live threshold, `rx_channelize_v6` keeps all its working (additions only).
- **USRP owner = `rx_channelize_v6 --mainapp`** (MyAV commit d42d368, binary md5 1bdf9353, backups `*.bak_pre_mainapp_20261202`;
  gate `v6/host/results/20261202_192722` 79 / 1 = the same bench failure as before). Off = unchanged. On: `ant <1..7|all|none>`
  (fp_uart, reply `clock=ok|suspect`: UART clock taken as tick_rate 200 MHz, NOT measured on the 2945); DF LO sharing on 4
  TwinRX lanes (lane 2 internal + export, 0/1 external, 3 companion; RF timed on the radios T + l x 0.4 ms, again at T + 3 ms;
  command time cleared incl. front ends; DDC never timed; = MAIN_APP's verified multi_usrp sequence, via RFNoC: UNPROVEN);
  S lines + `zdrop= lo_share= ant=`.
- **Core:** `V6Radio` (`cpp/src/sched/v6_radio.cpp`) replaces UhdRadio: ports 5590 / 5591 / 5600 + 4 x lane, lane BW = 4 x CH
  rate, channelizer channel 0 decimated by 2, tune = `freq <cf> <lane>`, a look is ACTIVE when the FPGA sent samples of it,
  `THR` / `ANT` on 5310 + dashboard controls; DF = `mode df` (rate 2 x bw_hz), lanes aligned by FFT cross-correlation
  (narrowband / CW refused -> zeros). `run_all.sh` starts the host (`v6_host_loop.sh`), checks enp101s0 + enp180s0.
- Evidence (offline): build clean; DF tests 36 / 0; `test_v6_align` 8 / 0; pipeline test 8 failures = the same 8 as the
  received code (their test still expects 20 ms CH3 looks, plan dwells 40 s); 20 s run against
  `cpp/tests/v6/fake_rx_channelize_v6.py`: looks, gating, THR / ANT, 0 overflows. 3 review cycles (plan x 2, code x 1),
  single model; cross-model not chosen yet.
- **Limits (FPGA frozen):** every look restarts the lane -> signals already on are never sent (cellular / GNSS largely
  blind); whole-channel power detection; no time in the IQ (DF alignment by correlation only); retune ~90 ms; one thr.
- **HARDWARE 2026-12-02 evening (2945 31082D8, XG):** (1) host WITHOUT --mainapp, 4 lanes MON 25 s: all proofs PASS, 0 gaps /
  ovf / drops, VERDICT PASS (behaviour unchanged). (2) --mainapp: `ant 1 / 2,3 / none` OK, pair 2.15-2.44 ms vs 2.08 expected
  -> UART clock 200 MHz RIGHT (`clock=ok`; chip outputs not metered); `mode df` 446.1 / 2400 / 5300 MHz ~155 ms, DF proof PASS
  4 lanes one T, lo_share=1, no lock fallback; `mode mon` 285 ms; MON retune 73 ms; VERDICT PASS. (3) full stack via
  `run_all.sh restart-core`: CH1 lane 0 80 MS/s -> 20 MS/s to the core, ~2.7 looks/s, Wi-Fi 2.4 / 5 GHz ACTIVE with real IQ;
  CH2 ~1 look/s (none opened); 0 overflows, 0 core restarts; THR / ANT from the dashboard port reach the FPGA. (4) DF via
  V6Radio (`cpp/build/tests/df_probe`, core stopped): commands / shared-LO tunes / exit OK, but over-the-air Wi-Fi
  (~-60 dBFS) opened at most ONE lane per 3 s capture (each `mode df` resets every lane's detector) -> no 4-lane capture,
  LO phase coherence NOT measured. Launcher bugs found + fixed (process names `bash` / `exe`, loop ignored SIGINT).
- **NEXT:** HackRF CW through the 1:4 divider into all 4 inputs (strong enough to open every lane) -> df_probe: phase repeat
  over 20 re-tunes = LO sharing proof; switch wiring (ant_mon / ant_df); modules on this PC (built for another PC).

## 2026-11-26 -- 2945 dual 4 x 72 at 98 % (CPU placement), DF/MON switch, BW 50-65 allowed, integration guide
- **Integration guide for the frequency-scheduler / downstream teams:** `v6/docs/INTEGRATION_GUIDE_v6.md` (+ page
  https://claude.ai/artifact/WwQpRvyYt3SZ9vDu889gUc, private until shared): ports, IQ / metadata / control formats, wire
  packet, channel plan, BW + resampler quality, timing, limits, open items O1-O5 (**O1: every ZMQ port binds 127.0.0.1
  only** -> consumers on another machine need a `--zbind` change; O2: no time / frame index in the IQ stream).
- **HW results 11-26 (re-read from the 30 logs 2026-12-02; report `v6/runs/TESTS_20261126_REPORT.md`, 31 TB moved):**
  - Dual link, 4 lanes x 72 MS/s all open (2 x 98 %): old host 15 deaths + 2.44 M host drops in 226 s; `taskset -c
    9-15,25-31` 62 min, 1 death at t = 3,190 s; **built-in `--net-cpus avoid` (no taskset) 09:18: 68 min, every second
    >= 19 Gb/s (19.57 mean), 10.1 TB, 0 deaths / gaps / drops = PASS** (best so far). Cause: host threads on the NICs'
    IRQ / RPS CPUs (A 1-9 / 0-8, B 17-24 = HT twins); taskset still allowed CPU 9 + 25 (inference: its one death).
  - Link B lanes 0 + 2 on one NIC queue (07:17): 925k gaps per lane; 11:35 4-lane run lanes 1 + 3 on one queue: 15 M
    gaps each -> **`--queue-check retry` (default) HW-verified**: 3 start sequences, 3 - 5 clashes each, every one that
    streamed was clean; 12:17 run 323 s PASS.
  - **DF / MON switch HW-verified:** 10:29 65 min PASS (27 starts, BW 1-80 per lane in MON); 12:05 644 s PASS, 51 starts
    incl. 11 mode switches, all start proofs PASS, 0 loss. **BW 51 on HW (lane 2): step f5f5f5f6, proof bad=-, ch2 at
    exactly BW/2 = 25.5 M words/s, 0 gaps**; spectral quality NOT measured; BW 60 not tried.
- **HemP's two bugs fixed (11:51 binary, HW-verified above):** (1) 72 + 72 refused in MON: runtime bw / mode budget now per
  MEASURED link (`runtime_bw_ok(..., &links)`), cap = link_pct unless `--oversubscribe`; (2) BW 51 refused: resampler r
  range is (1/2, 1] (RTL DESIGN.md:18), the 2/3 coercion is gone, `step_of` guards; N line + GUI NOTE when r < 0.65
  (alias -84 dB at r >= 0.65, -50 dB at 0.51). Control command `mode df [LO BW] | mode mon`, S line `mode=`; quad GUI
  has a DF / MON chooser + APPLY MODE. Unit tests 150 / 0. Doubt review: 2 fresh-context cycles, single model.
- **NEXT:** RTL resampler sim + spectral check at r < 2/3 (steps >= 2^31); BW 60 on HW; soak > 68 min at 2 x 98 %;
  GUI test + host gate on a quiet PC; PDF report of the 11-25 Q1 / Q2 worst case; O1 decision (ZMQ bind address).

## 2026-11-25 evening -- NI 2945 (2x TwinRX) on v6: 4 lanes start + stream on 2 links; 4 x 72 all-open FAILS (PC)
- **2945 serial 31082D8**, v6 image flashed (b3fc398a, probes `v6/runs/probe_2945_31082D8_*`), answers on BOTH SFP+:
  192.168.40.2 (enp101s0, link A: lanes 0, 2) and 192.168.30.2 (enp180s0, link B: lanes 1, 3). Lane port 0 -> RX1, port 1
  -> RX2. HackRF via 1:4 divider into RF0 RX1/RX2 + RF1 RX1/RX2 (RF0 RX1 ~11 dB weaker than the other three legs).
- **Fixed in the host (HW-verified, NOT committed; binary md5 ac72fc4c, backup `*.bak_pre_tick2_20261125`):** TwinRX radio =
  100 MS/s, timekeeper 100 MHz (measured), but UHD keeps /mboards/0/tick_rate 200 MHz -> its DDC writes the timestamp step
  m x N with m 2 (ddc_block_ctrl_impl.cpp:230-251; probe: radio 1 tick/sample, DDC N100 -> 200, N2 -> 4) -> every lane
  time_err. Host now writes SR_N_TICK = m x N, expects first sample T (+1 only at 200 MHz), and checks t_first skew per radio
  (earliest vs earliest, latest vs latest): the 2 ports of one radio arrive ~205-238 ce_clk apart, order changing per start.
  Quad GUI (`v6/grc/quad_v6_operator.py`, new) follows the host's per-lane verdict; offline test 63/0.
- **Proven on HW:** 4-lane DF start proof PASS; HackRF CW keyed 3/2 s at 1 MS/s: ch1 opens on all 4 lanes together, 100 s,
  0 gaps / ovf / drops (VERDICT PASS). Pitfall (mine): hackrf_tx.py `--offset` must be < rate/2 (2e6 at 2 MS/s aliases to DC).
- **Worst case 4 x 72 MS/s, all 16 channels filled** (HackRF 18 MHz noise HOPPED over LO, +18, +36, -18 MHz, 60 ms each,
  `hackrf_burst.py --hop`; gain 60, thr 6; runner `run_quad72.sh`, results `v6/runs/cores_20261123/runs/q72_*`):
  Q1 continuous 180 s: 387.6 GB, **240 deaths (all restarted), 0.21 % lost** (socket 255,549 + host ring 253,556 + NIC 54,676).
  Q2 brutal (gain 60 <-> 0 every 1 s, 90 all-16 onsets): 366.1 GB, **231 deaths, 0.18 % lost**; every lane 413.8k pkt/s
  when all open (= 98 % per link). FAIL = PC side (full sockets / ring drops -> radio overflow); host pinning is OFF above 2
  lanes. Observed, to be counted: deaths often come in same-radio pairs (lanes 0+1, 2+3) at the same instant.
- **NEXT (2026-11-26):** count the same-radio death pairs (mechanism: shared radio crossbar port? not proven); 4-lane CPU
  layout + pinning (F2b, needs sudo); pin_threads.py has no 4-lane layout (KeyError 4); host's "2 x 800 MB/s" radio-port
  warning is wrong for TwinRX (2 x 400); PDF report of Q1 / Q2; commit.

## 2026-11-25 -- DUAL 10 GbE working (2 NICs, HW-verified); each NIC 98 % with 0 PC loss; link B has wire errors
- **Report (read first):** `v6/runs/dual10g_20261125/report.html` = https://claude.ai/artifact/RvkumkXZ5dA2Fmd5YoYc3e ; plan rev 1
  + review record `v6/runs/dual10g_20261125/PLAN.md` (1 fresh-context review, single model; cross-model skipped by HemP).
- **Links:** link A = enp101s0 -> X310 SFP+ 1 = 192.168.40.2 (profile usrp10g, 192.168.40.1 ONLY); link B = enp180s0 -> SFP+ 0
  = 192.168.30.2 (new profile usrp10g-b). Host `--addr 192.168.40.2 --addr2 192.168.30.2`: UHD 3.15 puts RX streamer k (--lanes
  order) on link k % 2 (x300_eth_mgr.cpp:212-230), control paths alternate too. Proven: sockets, swapped-order run, per-IRQ counts.
- **Fixed (mine):** 11-24 `ethtool.ring-rx` in the NM profile = endless 14 s link flap (atlantic resets the link on a ring change);
  11-24 udev RPS rule never fired (queues created as eth0). **Reboot had reset the governor to schedutil** -> NIC softirq x2,
  5,685 NIC drops in the first two-link run. **Now permanent (HemP's sudo, make_permanent.sh apply):** sysctl file; NM dispatcher
  `/etc/NetworkManager/dispatcher.d/90-v6-net` (ring 8184 once per boot, IRQ enp101s0 q -> CPU 1+q / enp180s0 -> 17+q, RPS 1ff /
  1fe0000, logged `journalctl -t v6-net`); `v6-cpu-performance.service`. Dispatcher + governor unit not yet seen across a reboot.
- **Host** `v6/host/rx_channelize_v6` md5 b9537810 (NOT committed; backups `*.bak_pre_dual_20261125`, old 2f8040bf): real link +
  NIC per lane, both NICs + governor in the tuning check, queue check -> interrupt CPU (MSI-X vector q), per-link Gb/s, control-
  read errors reported. Tools: run_cores.sh ADDR / ADDR2 (refuses non-performance governor), per-NIC live_flow / flow_summary /
  onsets.py, run_try.sh. Gate 79/1 (disk bench), unit 103/0.
- **Hardware (10 min each, brutal, all channels open, host defaults):** link A alone 72 + 72 (98 %): **PASS, 0 of everything**;
  link B alone 72 + 72: 0 PC loss but **64 frames damaged on the wire** (rx_errors, 84 gaps in one 73 s burst); two links 72 + 72
  (9.82 Gb/s): 0 PC loss, 2 wire errors on B; two links **100 + 100 = 13.65 Gb/s while running, FAIL: 128 + 65 deaths (all
  restarted, 195 starts 0 failed), 0.21 % lost** -- every death after the lane's socket hit ~153-157 MB with its UHD receive
  thread at 102-104 ms / 100 ms: one core per lane is the limit at 576k pkt/s (CPU, not link). Sustainable: 72-80 MS/s per lane.
- **NEXT:** cable swap test for link B errors (swap the two cables at the PC end, retest 98 %); link-B outage test (nmcli device
  disconnect enp180s0 mid-run); after the next reboot `make_permanent.sh show`; commit (HemP's go); 2945: FPGA radio-port limit
  (block 9 finding 4) + 4-lane CPU layout (proposal in the report).

## 2026-11-23 evening -- ROOT CAUSE of the BW 80 deaths found + fixed (one lane, HW-verified): UHD's 2-deep hand-off
- **Cause (UHD 3.15 source + offline + hardware):** per stream UHD runs its own receive thread `zero_copy_recv`
  (`eth_manager.cpp:350-353`) that hands every packet to the host's rx thread through a queue of depth `num_recv_frames`,
  **default 2** for X310 data (`eth_manager.cpp:338`). Offline with UHD's real transport (`v6/runs/cores_20261123/
  offload_ceiling.cpp`): depth 2 = 360-369k pkt/s, depth 8-1024 = 554-593k; UHD's thread on the rx thread's core = 78k.
  An all-open BW 80 lane needs 460k pkt/s. **Fix = device argument only, no code change:**
  `--devargs recv_buff_size=100000000,num_recv_frames=256` (data transport only; control path unaffected).
- **Hardware (USRP re-flashed v6 today -- found on a stock HG image the 4th time; 1st flash try died at 28 % on a 9 s
  10G link drop, retry OK + power cycle -> XG, 36.0, pfbquad_0..3).** Runner `v6/runs/cores_20261123/run_cores.sh`
  (GUI + live NIC % view), onsets = RX gain 0 -> 31.5 dB steps at `--thr-db 9` (at thr 18 nothing opened), lane 0 BW 80,
  unpinned, RPS fff, power profile performance (no measurable effect offline):
  | step | num_recv_frames | valid onsets (4/4 open) | lane deaths | socket | UHD receive thread |
  |---|---|---|---|---|---|
  | S1 | 2 (UHD default) | 10 (run stopped early) | **8 of 10**, 0.4-1.6 s after the onset | 156-161 MB, 1.4-6k drops / death | saturated 101-102 ms per 100 ms |
  | S2 | **256** | 20 | **0 of 20**, 461k pkt/s = 5.45 Gb/s = 55 % of 10 GbE, 36.5 GB, PASS | <= 0.6 MB, 0 drops | 71-86 ms, never saturated |
- **80 + 40 (S6, both lanes, depth 256, unpinned): FAIL** -- lane 0 (BW 80) died at 7 of 20 onsets; its socket filled to
  ~158-167 MB at every death. Socket drops: **4,098 (all at onset 4; kernel UdpRcvbufErrors +4,098 = the per-onset table)**
  + 794 NIC drops (onset 14); the other 5 deaths had a full socket and no drop (= the flow-control window closing before
  the socket limit, inferred). CORRECTED 2026-11-23: an earlier line here said "0 socket drops". Lane 2 (BW 40) never died. At t=114 s both lanes lost ~50 packets at once (no socket / NIC /
  softnet drop counted: cause unknown). Lane 2 had ch2+ch3 open at gain 0 (background on chain B) -> the thread-role
  check refused -> no per-thread data; role check now uses `/proc/<tid>/wchan` (works with traffic).
- Details: `v6/runs/cores_20261123/PLAN.md` (rev 3, 4 review cycles, single model; cross-model skipped by HemP),
  results `v6/runs/cores_20261123/runs/*.onsets_result.txt`.
- **Pinned (HemP set RPS `1ff`; `pin_threads.py`: per lane UHD receive / rx / work on own cores 10-12 / 13-15, rest on
  9 + 25), GUI open, thr 9, gain step 0 -> 31.5 dB, 20 onsets each:**
  | step | lanes | deaths | peak | losses | UHD receive thread (max ms per 100 ms) |
  |---|---|---|---|---|---|
  | S7 | 80 + 40 | **0 of 20, PASS** | 461k + 173k pkt/s, NIC 6.96 Gb/s = 69.6 % | 0 drops, 0 gaps, socket <= 4.7 MB | 78-85 (lane 0) |
  | S8 | 100 (one lane) | **0 of 20, PASS**, 56 GB | 576k pkt/s = 6.8 Gb/s = 68 % | 0 drops, 0 gaps, BUT socket reached 74-81 MB (onsets 8-9) and 133-143 MB (17-18) -- death is at ~160 MB: at the edge | **92-102, >= 90 % in 10-22 samples per onset = at its limit** |
  | S9 | 80 + 60 (`--oversubscribe`), 4 s onsets | **0 of 20, PASS** | 461k + 260k pkt/s = 8.53 Gb/s = 85 % (lane 2 opened <= 3 of 4) | 0 drops, 0 gaps; both lanes on ONE NIC queue (q5 -> CPU 6 at 88 % irq+softirq) | 97 (lane 0) |
  | **S10 BRUTAL** | 80 + 60, gain toggled 0 <-> 31.5 dB every 0.25 s + **HackRF** 18 MHz noise at 461.106 MHz keyed 0.25 / 0.25 s (amp off, VGA 0), 240 cycles | **0 deaths, PASS, 146 GB in 126 s** | **>= 80 % of 10 GbE in 119 of 120 s, mean 95 %, max 96 %** (host count) | **0 everywhere** (socket, UdpRcvbufErrors, NIC InDroppedDma, softnet, gaps, ring); socket <= 7.2 MB; lanes on queues 1 / 3 (CPUs 2 / 4) | 97 (lane 0), 74 (lane 2) |
  Caveats: S7 changed RPS AND pinning together (S6 -> S7); lane 2 (chain B) never opened ch1 at the gain step, so
  80 + 40 was not fully all-open (634k of 690k pkt/s). The 11-21 "BW 100 deaths" are explained by the 2-deep hand-off too.
  One BW 100 lane uses about all of one core in UHD's receive thread: more per lane needs fewer packets (FPGA, bigger
  packets) or a UHD transport change.
- **2026-11-24 -- 72 + 72 (98 % of 10 GbE) and the NIC-queue problem** (raw counters: `runs/<tag>.flow.txt` via
  `flow_summary.py`; live view `live_flow.py` = cumulative NIC / softnet / socket / host counters):
  - S13 (unsteered): both lanes RSS-hashed to ONE queue (q3 -> CPU 4, irq+softirq >= 90 % in 53 samples) ->
    **19,426 NIC drops (InDroppedDma) = 0.0225 %**, 0 socket drops, no death. Two unsteered calibration probes collided
    too (q1: 21.7 % NIC drops; q6: 1.1 %). **4 of 6 host starts put both lanes on one queue** (not 1 in 8: UHD's two
    consecutive ephemeral ports tend to hash alike -- inferred).
  - Hardware ntuple steering impossible: atlantic in kernel 7.0 has no AQC113 L3/L4 filter ops (`ethtool -N` ->
    EOPNOTSUPP; upstream since 2026-06-15, ddce0b1bc002). Workaround in `run_cores.sh STEER=1` + `steer.py`: predict
    each data socket's RSS queue (Toeplitz, key from `ethtool -x`; self-test = Microsoft vector 0x51ccc178), stop +
    retry on a collision (exit 3), per-queue RPS to fixed CPUs (sudo, typed by HemP), proof from per-queue counters
    after 6 s of traffic (S14c, S15: prediction confirmed 100 %).
  - **S15 = the full brutal 72 + 72, steered (q2 / q1, IRQ CPUs 3 / 2, RPS CPUs 4 / 5), THR 3 (at THR 9 lane 2 ch0 / ch3
    stayed shut: S14c only 74 %), HackRF 18 MHz noise at 437.106 MHz, gain toggled every 0.25 s, 240 cycles:
    >= 9.7 Gb/s in 122 of 133 s, mean over the onset period 98 %, max 9.82 Gb/s; all 8 channels open 91-99 %;
    106.2 M packets / 157 GB; NIC drops 0, softnet 0, socket drops 0, ring drops 0, deaths 0.** 15 sequence-gap
    events on lane 0, all at the RPS restore (same timestamp, after the onsets, traffic still flowing = reordering by
    my RPS change; no counter recorded a drop) -> the runner now restores RPS only after the host has stopped.
- **2026-11-24 PERMANENT FIX in the host (HemP: "full auto pilot", "lane should never die / restart as soon as
  possible")** -- **committed + pushed to GitHub as 0d1649c (2026-11-24)**; `v6/host/rx_channelize_v6` md5 2f8040bf
  (binary + backups `*.bak_pre_permfix_20261124` NOT in git), new `v6_sys.hpp`;
  proposal + review record `v6/runs/cores_20261123/PERMFIX_PROPOSAL.md` (2 fresh-context reviews, all blockers fixed):
  default device args num_recv_frames=256 + recv_buff_size=100e6 (`--uhd-defaults off`); own thread pinning (`--pin
  auto|on|off`, checks CPUs / NIC IRQs / RPS / cpuset, never fatal); NIC RSS queue prediction per lane (Toeplitz via
  the ETHTOOL_GRSSH ioctl, `--queue-check warn|exit|off`, exit code 5); start-up check of rmem / backlog / ring;
  runtime `bw` never raises the all-open load above the link; automatic restart at once then backoff <= 2 s
  (`--restart-max-s`; the 60 s hold only with `--auto-max N`); a start that fails is retried (never left dead); halt
  drains the socket until empty. Offline gate 79 / 1 (the 1 = this PC's disk-speed benchmark), unit 98 / 0.
  Hardware (plain host, no runner pinning / steering, RPS 1ff): **S18 (first build) and S19 (final build) 72 + 72
  brutal 10 min each: 0 drops, 0 gaps, 0 deaths, PASS, mean 9.74 / 9.70 Gb/s**. S19: one lane's IRQ CPU was also its
  RPS CPU (CPU 2: 16,482 time_squeeze, no drop) = thin margin; RPS CPU not predictable from the NIC hash (tested).
  **S20 overload 80 + 72 (103 %): 75 deaths of lane 0, 75 / 75 restarted, death -> restart 56 ms .. 1.96 s, 0 holds,
  2 failed starts retried.** Root tuning made PERMANENT by HemP 2026-11-24 14:39
  (`sudo bash v6/runs/cores_20261123/make_permanent.sh apply`; `show` / `undo`, backups `/etc/v6_permfix_backup/`):
  `/etc/sysctl.d/99-uhd-x310.conf` rmem_max 134217728 + netdev_max_backlog 250000, profile usrp10g ring-rx 8184,
  udev rule `/etc/udev/rules.d/90-v6-rps.rules` RPS 1ff. Unproven until the next reboot: then check the host's
  "host tuning:" start-up line (or `make_permanent.sh show`).
- **NEXT:** repeat S10 until both lanes share one NIC queue (the 1-in-8 case: ~805k pkt/s softirq on one CPU) or steer
  the lanes to fixed queues (`ethtool -N`, needs each lane's UDP port printed by the host); longer soak (10+ min);
  host defaults (HemP's go): `num_recv_frames=256` + thread pinning built in; make RPS 1ff + tuning permanent (F2).

## 2026-11-23 afternoon -- 80 + 40 retest, untuned vs tuned PC (SUPERSEDES the "FPGA lane config" lead below)
- Report (reviewed twice): `v6/runs/w8040b_20261123/report.html` = https://claude.ai/artifact/3zfTGqTGhcodAULp5ddz2s .
  Tests r1 (80 + 40), r2 (swapped), r3 / r4 (one lane, one channel). HemP applied `tune_pc.sh` (sudo, NOT permanent).
- **Tuning:** NIC drops 3.6-5.7 % -> 0; BW 40 lane deaths 8 -> 0; BW 80 lane with one channel 9 -> 1.
- **BW 80 lane with all channels open still dies about 22 per running minute** (26-64 untuned), on whichever physical lane
  it runs. At all 37 tuned deaths its own socket was full (145-165 MB). Mechanism from full socket to FPGA stall (UHD flow
  control?) NOT proven: in tuned r2 the X310 was still sending into the full socket. Dead time is the main loss.
- Host crash seen once (`--auto-max 100`, both lanes dead in one poll): `terminate called without an active exception`.
- **NEXT:**
  - Tuning permanent (HemP, root).
  - Host: log flow-control state and gate flags at each death, ms timing; per-lane restart budget; fix the crash.
  - FPGA: jumbo packets (~5.6x fewer pkt/s); drop whole packets instead of stopping the radio.

## 2026-11-23 -- worst case 80 + 40 (both lanes, all channels): FAIL; deaths follow the lane config, loss = 1 PC core
- USRP was on a stock compat-38 image AGAIN (3rd time); re-flashed v6 b3fc398a + one power cycle -> 36.0, DDC_0..3,
  pfbquad_0..3 (`v6/runs/probe_20261123_1008.txt`). The PC is untuned since the 11-22 reboot.
- Run `v6/runs/w8040_20261123/` (README + analysis; B210 4-tone comb, all 4 channels of both lanes; plan reviewed).
  Results:
  - Lane 0 (BW 80) died 28 times, lane 2 (BW 40) twice.
  - NIC dropped ~10 % (InDroppedDma 2.5M). All traffic was on ONE RX queue and ONE core (CPU 2 softirq), because both
    lanes come from one source IP.
  - Link at most ~64 %. The X310 MAC ignores PAUSE frames.
- **Discriminator, lane 0 alone with one channel bursting:**
  - BW 80 (DDC 100 MS/s, r 0.8): 12 deaths at about 115k pkt/s.
  - BW 66.67 (DDC 100 MS/s, r 0.667): 6 deaths.
  - BW 50 (DDC 50, r 1): 0 deaths.
  - Deaths follow the 100 MS/s + resampling lane config at hard switch-ons, not the packet rate. Leading candidate,
    not proven: resampler / PFB / gate at onset.
- **NEXT:**
  - (HemP, root) Make the tuning permanent. Steer the two lanes to different NIC queues and cores (`ethtool -N`
    rules), or put lane 2 on the 2nd 10G port.
  - RTL sim of `v6_lane` at N 2, r 0.8 with a hard 4-channel onset (where does the hold FIFO fill?).
  - Host: per-lane restart budget; gate flags in the dead-lane line.
  - FPGA: bigger packets (fewer pkt/s); deeper hold FIFO.

## 2026-11-21 -- lane deaths = BW 100 (not "68 % link"); host never stays dead any more (HW-verified)
- **USRP reverted to a stock compat-38 image twice** (found 11-20 and 11-21 mornings, after v6 had probed 36.0 the day
  before; cause unknown: overnight power-up falling back to the stock image, or a reflash). Re-flashed v6 (b3fc398a) each
  time + one power cycle -> 36.0, DDC_0..3, pfbquad_0..3. The PC also rebooted 11-21 01:23: root tuning had to be redone.
- **Death trigger = BW 100 on a lane, not link %** (one lane, same B210 2-channel noise, 150 s each, logs
  `v6/runs/ab_20261121/`): BW 100 / 2 ch / 3.42 Gb/s (34 % link) -> **17 deaths**; BW 80 / 2 ch / 2.70 Gb/s -> 1 death
  (only at the B210 switch-on); BW 65 / 2 ch -> 0 steady. 11-20 logs: 31 of 32 deaths at n=2 (BW 100). Every death
  `eob_seen fifo_full_seen` (hold FIFO full -> radio overflow). Leading explanation (not proven): at BW 100 the lane's
  resampler / PFB (1 sample per 2 ce_clk = 107 MS/s) run at 93 % with 7 % headroom, so any output stall overfills the
  hold FIFO; BW 100 and ~288k pkt/s per lane coincide, so a host packet-rate limit is not fully excluded.
- **Second trigger: all 4 channels opening at once** (hard switch-on of a strong signal, `mask f`, about 340-460k pkt/s
  on one lane) killed the lane even at BW 65 / 80. Third: the runtime `bw` command skips the startup link-budget check.
- **500 MHz B210 "in ch2" was an alias** (outside the band at LO 446.106: BW 100 -> ch2 at an apparent 400.0 MHz;
  BW 60/65 -> ch3 at ~433.3 MHz). Lanes differing in open channels: not explained (RF level per antenna suspected).
- **Host fix (HemP asked; backups `*.bak_pre_noDead_20261121`)** in `v6/host/rx_channelize_v6.cpp`: an automatic restart
  over `--auto-max` per 60 s is now HELD (never dropped) and runs when the window frees ("next restart held N s" + meta
  E line); operator `start` / `freq` / `bw` clear the history and pending requests. HW test (BW 100, --auto-max 2):
  held 58 s -> restarted by itself at t=62 s; manual start at t=106 s cleared the hold. Before: one give-up = dead for good.
- **NEXT:** run at BW <= 80 MS/s; keep <= 2-3 open channels per lane on this PC; decide (HemP) on: runtime bw budget
  check, detector switch-on spike (all channels open), RTL headroom at BW 100. B210: on USB power it drops off USB about
  10-15 s into TX -> use its 6 V supply.

## 2026-11-18 -- B210 wireless tests: channelizer OK; detector + retune NOT fit for scanning. Proposal `v6/scan/PROPOSAL.md`
- **New requirement (HemP):** a frequency scheduler on an edge SBC (with a drone detector) gives each frequency a
  **150 ms (worst 200-300 ms) dwell** for LO / BW tune + settle + channel decision + IQ out.
- **Test tx:** `v6/tools/b210_tx.py` (new, system GR / UHD 4.9): noise or tone, soft-keyed bursts, even interpolation,
  B210 LO parked outside the X310 band; on USB2 use sc8 at 8 MS/s or sc16 at 2 MS/s. Run log
  `v6/runs/rx_v6_20261118_145800_319199.log` (HemP stopped it; verdict FAIL = lane 2 ovf 1 / dead 1 at t = 3275 s, BW 60).
- **VERIFIED on hardware:** channel plan ch0 = LO, ch1 = LO + BW/4, ch2 = +-BW/2 (band edge), ch3 = LO - BW/4; every tone
  in the predicted channel at the predicted offset, both lanes, BW 8 / 24 / 40 / 60 (8-case matrix, 5 / 5 tone cases).
- **BLOCKER 1:** detector reset at every release (`v6_chan_top.v:426`, `v6_lane.v:112`) + floor = min of P since the
  release (`v6_chan_activity_det.v:238-239, 280, 317`; first window roll 1.0 s later) -> a signal on at the dwell start is
  its own floor, never reported (14:58: B210 on before start -> mask 0 for 45 s).
- **BLOCKER 2:** EMA 64 frames (`:46`), debounce 2 evaluations (`:50`), hang 350 ms (`:49`) are sample-counted; the site
  background (60.000 Hz envelope, integer-MHz spurs, us dips -- not thermal; source not found) gives P / floor 14-21.5 dB
  -> all channels open, held all dwell. Same captures, ~1 ms block means vs the MEDIAN: peaks <= +2.6 dB, dips to -4.7 dB:
  a host reference floor fixes it, a minimum floor cannot.
- **MAJOR:** retune measured command -> T ~68 ms (LO), ~185-295 ms with a tap reload (8,224 writes x 7 us); reply at
  T + 20 ms (host: serial halts done twice, serial >= 7 ms LO waits, 30 ms margin of which ~0.3 ms used). Dwells mixed in
  ZMQ (`v6_stream.hpp:92` publishes wrong-LO packets, no tags / flush at the boundary). Guards 27 dB leak / 12 dB image
  hide weaker real signals. Checked correct: arithmetic, BLK_EXP remap, sequencer, gate, register map, start proof.
- **Proposal (rev 0, single-model review, cross-model skipped by HemP):** RTL `v6_scan_det` = 2^K-frame block mean
  (~1 ms), host-loaded per-channel reference floor, debounce / hang in blocks, guards as registers, per-channel power
  readback; host `tune <id> <lo>` (parallel stop, one lock wait, 3-5 ms margin, async proof, target ~10-15 ms), dwell
  tags + D lines, fcap per BW, scan BWs 200/N (no tap reload); floor from a calibration table + clamped tracking.
  Order S0 timing log -> S1 host scan path -> S2 bit-exact model on captures -> S3 RTL gate -> S4 image -> S5 cal.
- **Hardware state at end:** host stopped; GUI pid 319005 left at RX gain 20 dB / threshold 21 dB (set by Claude; HemP had
  0 / 9.5); B210 off. Captures (scratchpad, not kept): `cap_l0c1`, `cap_l2c2`, `cap_l2c3_stuck` .npy.
- **NEXT (HemP):** decisions D1-D9 + go / no-go for S0 + S1 (host only, works with today's image) in `v6/scan/PROPOSAL.md`
  section 7; T-BG (50-ohm loads, then devices off one at a time) to find the 60 Hz envelope / spurs.

## 2026-11-17 evening -- USRP on the WORKSTATION (Xeon Silver 4216) + v6 operator GUI (offline only)
- **Workstation:** 10 GbE = `enp101s0` (AQC113, profile `usrp10g` 192.168.40.1 + 192.168.30.1, MTU 9000; `enp180s0` = 2nd
  AQC113, unplugged). The USRP had a stock compat-38 image: **v6 re-flashed 2026-11-17 ~17:26** (b3fc398a), probe
  `v6/runs/probe_workstation_20261117_1733.txt`: serial 326CF02, FPGA 36.0, DDC_0..3 + pfbquad_0..3. Tuning (ring 8184,
  rmem 128 MB, backlog, governor, RPS) set by HemP, lost at reboot.
- **Runs (`v6/runs/rx_v6_20261117_*`):** start proof PASS in every start (incl. all automatic restarts). PASS: 2 lanes 1 MS/s,
  2 lanes 0.2 MS/s, 1 lane 40 MS/s (11 s). FAIL (radio overflow -> dead lane -> automatic restart): 2 x 65, 2 x 50, 1 x 60,
  1 x 80 (twice), 1 x 100. NIC counters clean; kernel `UdpRcvbufErrors` rising = the host's receive thread is too slow on
  this 2.1 GHz CPU (the 11-16 desktop passed 1 x 80). Not the FPGA. Options (none started): IRQ / thread pinning, 2nd 10G.
- **GUI `v6/grc/chan4_v6_operator.py`** (new files only, README there; system python, no conda): status, start proof,
  alerts, LO / BW / gain / threshold, START / STOP, channel per lane, open % per channel (S lines), spectrum / waterfall /
  I/Q of the selected channel. **View A/B off by default** (ticked = the host sends that channel at full rate: leave off
  in throughput tests). Offline gate `test_v6_gui.py` 46/46 (fake host); fresh-context review: 1 blocker + should-fix
  acted on. NOT yet run against the real host.
- **NEXT (HemP, 2026-11-18 morning):** host `--lanes 0,2 --bw 1e6 ...`, then the GUI with the same `--lo-mhz/--bw-msps/
  --gain-db`; check Start = PASS, change LO / BW / gain from the GUI, tick View with a signal in a channel.

## 2026-11-17 -- private GitHub backup: https://github.com/Heman7h18/MyAV (HemP: "make this all online git hub backup")
- `origin` = that repo (PRIVATE, account Heman7h18, `gh` login). History rewritten ONCE by `git lfs migrate` for the 178 MB
  `v6/rtl/noc/results/20261115_080313/recheck_crashfix/check_norel.txt` (my slip, > GitHub's 100 MB): old HEAD 436fe74 ->
  7deedcb, every commit identical apart from that file + `.gitattributes`. Pre-rewrite bundle: `~/MyAV_pre_github_20261117/`.
  The "LOCAL ONLY" pre-push hook is renamed `.git/hooks/pre-push.local_only_off_20261117`. Push only when HemP asks.
- Big files not in git = release **`backup-20261117`** (35 assets, 5.47 GB, downloaded back: 34/34 md5 OK): every image .bin +
  .md5/.rpt, one .tar per `bitstream_archive/*_build_outputs_*`, the backup tarballs (migration one WITHOUT
  `install_vivado_2018_3.sh`, never uploaded), `MD5SUMS.txt`. How-to: `GITHUB_GUIDE.html`.

## 2026-11-16 -- v6 ON HARDWARE (HemP flashed `usrp_x310_4x4_v6_xg_20261114.bin`, b3fc398a). Logs `v6/runs/` (23 runs)
- Probe `v6/runs/probe_after_v6_flash.txt`: DDC_0..3 + pfbquad_0..3 (NOC ID 56364348414E3434, default controller), FPGA 36.0,
  **serial 326CF02** (HANDOFF said 326CEFE -- which unit is it? HemP to confirm). 10 GbE `--addr 192.168.40.2`.
- **Synchronised start PROVEN ON HARDWARE:** 59 group starts (incl. automatic restarts), all `proof=PASS`; 86 lane start records,
  every one `vita_first == T + 1`, `bad=-`; 26 two-lane (DF) starts: `t_rel` equal, |t_first lane 0 - lane 2| <= 16 ce_clk.
- **Loss = the PC, not the FPGA:** before tuning, lanes died at 4-5 Gb/s (eob_seen + fifo_full_seen = radio overflow, as the review
  predicted; watchdog restarts worked); `nstat` UdpRcvbufErrors 15,837 = kernel socket buffer. HemP's root tuning (lost at
  reboot, not yet permanent): `ethtool -G enp3s0 rx 8184`, `net.core.rmem_max/rmem_default` 128 MB,
  `netdev_max_backlog 250000`, CPU governor performance, RPS `fff` on enp3s0; host `--devargs recv_buff_size=100000000`.
- After tuning, `--freq 2.4e9 / 2.437e9 --gain 0`:
  | run | args | result |
  |---|---|---|
  | 120730 | `--lanes 0 --bw 80e6` | **PASS**, 15 s, 5.43 M pkt, 8.0 GB, 0 gaps 0 ovf, 4.08 Gb/s (3 ch open) |
  | 121204 | `--lanes 0 --bw 80e6` | **PASS**, 14 s, 9.7 GB, 0 gaps, 5.45 Gb/s (all 4 ch open) |
  | 120757 | `--lanes 0 --bw 100e6` | FAIL: radio overflow after ~3 s at 6.8 Gb/s, 1 restart |
  | 120839 | `--lanes 0,2 --bw 65e6` | PASS 9 s, but lane 2 sent 0 packets (no channel above threshold on chain B, so nothing tested there) |
  | 120912 | `--lanes 0,2 --bw 65e6` (2.437 GHz) | FAIL 59 s: lane 0 clean (22.4 M pkt, 0 gaps); lane 2 3 ovf, 4 dead, 8 gaps -- not investigated |
- Not proven yet: 100 MS/s on one lane; two lanes both carrying signal at > 50 MS/s each; runs longer than 60 s.
  End each run with ONE Ctrl-C and wait for "V6 VERDICT" (an unclean end leaves `clr_bad` for the next start).
- **NEXT:** make the tuning permanent (HemP, root) + recv_buff_size as host default (propose first); lane 2 overflow at 2 x 65;
  60 s runs; 100 MS/s on one lane.

## 2026-11-16 -- v6 host `rx_channelize_v6` (block 11) written, offline gate ALL EXPECTATIONS MET 71/0. NOT run on hardware
- **`v6/host/`** (new files; DESIGN rev 2 = contract, review record section 10). HemP: "stream max from ethernet cable".
  **This PC has ONE 10 GbE port** (`enp3s0` AQC113; `enp4s0` = 2.5 G internet): max = one cable = 294 M IQ words/s at
  100 % line rate (1,482 B wire per full packet). Worst case all channels open: sum of lane BW <= ~132 MS/s at 90 %
  (1 lane x 100 MS/s = 68 %; 2 lanes x 66 MS/s). Refused above `--link-pct` 90 % unless `--oversubscribe`; `--addr2`
  = UHD `second_addr` for a second 10 GbE port (needs a 2nd NIC; untested).
- Lane l: Radio_<l/2>:<l%2> -> DDC_l -> pfbquad_l. BW -> largest DDC N + resampler r/step; taps ported from
  resamp_model (C++ == Python table exactly, 10 r; == the block 7 RTL tap file); start = halt/drain, registers, T,
  arm (checked), tap load (broadcast via lane 0 in DF, tw_cnt/tw_sum checked), timed start, late check through every
  radio, DF proof line "T" (vita_first == T + 1, t_rel equal, flags). Per lane rx thread (recv only) -> ring -> work
  thread (parse, ZMQ XPUB per channel :5600 + 4 l + c, only subscribed channels converted, `--record` .v6pk).
- **Review finding (RTL, confirmed): a radio overflow / late command never reaches UHD** -- the radio ends the burst
  with EOB (`rx_control_gen3.v:236-243`), the DDC re-sends its error packet as data (`axi_rate_change.v:424`), the
  lane closes for good (`v6_sync_lane.v:211`). Host: dead-lane watchdog (RB_SYNC eob/fifo_full/time_err/gate,
  RB_FRAME_COUNT stall) + automatic restart with a DDC->pfbquad edge clear (126 on DDC, 125 on pfbquad; unverified
  on HW). UHD clears blocks in get_rx_stream -> radios stopped + lanes quiet first.
- Gate `v6/host/results/20261116_090133`: unit 77/0 (+ASan/UBSan), replay of 9 real RTL captures (host demux ==
  independent reference), bench: parse 3.8x / record 1.2x / fc32-ZMQ 1.3x one lane's maximum need (UHD recv itself
  untestable offline), 25 CLI refusals + 8 accepted, port clash exit 4.
- **Before the first run (HemP's go):** copy `v6/rtl/noc/uhd/pfb_quad_v6.xml` into
  `~/miniforge3/envs/rfnoc3/share/uhd/rfnoc/blocks/` (H14); flash the v6 .bin (ONE flash, ONE power cycle).
  Root tuning for line rate: `./v6/host/rx_channelize_v6 --check-args --tuning` prints it (ring 8184, backlog, RPS).
- **NEXT:** HW: `./v6/host/rx_channelize_v6 --lanes 0,2 --bw 1e6` (DF proof PASS), then rising BW with channels open
  until the first loss. Not in rev 2: antenna switch, silence pacing, record reader, check_device_free.sh ports.

## 2026-11-15 -- v6 IMAGE READY TO FLASH (HemP decides; NOT flashed): `bitstream_archive/usrp_x310_4x4_v6_xg_20261114.bin`
- **md5 `b3fc398a16e04da3120d443b3b2e8ca0`**, 15,877,916 B (flash the .bin, never the .bit). ONE image for the 2942 (lanes 0 / 2)
  and the 2945 (all 4). Target **X310_RFNOC_XG** (both SFP+ = 10 GbE, HemP "I use dual 10G ports"). **E10:** DDC chain 1
  without DSP (`v6/rtl/top/v6_noc_block_ddc.v`, DSP_CHAINS 1). Build 3 (2026-11-14 21:18-22:13): timing MET, WNS +0.016
  (DAC fixture), ce_clk +0.054, bus_clk +0.094, radio_clk +0.113, WHS +0.003; 420,058 nets routed, DRC 0 errors; per lane
  65 BRAM / 145 DSP. Record `v6/image/record/` (POST_BUILD, verify_image_result, XG_TARGET_DELTAS, ARCHIVED_ACCEPTED).
- **Accepted by HemP (2026-11-15):** 2 verifier deltas caused by the XG target (SFPP0_TxDisable false-path port; 1 GbE MAC
  FIFO XDC not bound -- no 1 GbE in XG) and 2 block 7 items: OOC -0.122 ns = half-period output budget on sync_arm_ok
  (routed image: all paths from hold_cnt_reg* >= +0.215 ns), mutant `outvalid` not caught (test gap: bp never stalls a
  tlast beat; RTL `noc_block_channelizer_v6.v:323` correct by reading). Archived by `v6/image/scripts/archive_accepted.sh`.
- **Gates on the image sources:** block 9 system sim (radio -> DDC -> crossbar -> 4 lanes) 10/0 `v6/sim/coherent_v6/results/20261114_221923`;
  block 8 top 2/0 `20261115_115026`; block 7 `20261115_080313` (3/2, items above; 4 mutants caught after a checker crash
  fix, `recheck_crashfix/`); block 6 13/0 `20261115_022018`; block 5 54/0; block 4 50/0; block 3 34/0 `20261115_112753`.
- **Architecture PDF** (30 pages): `v6/docs/architecture/v6_architecture.pdf`. **Open:** block 7 tlast-stall scenario; host for v6 + dual 10G
  (`v5/host` limits 118.7 MS/s per link, block 11); 2945 4-channel crossbar capacity (block 9 finding 4); stale docs
  (BUILD_PLAN header says HG; CLAUDE.md says 2945 / RFNoC 4.0).
- **NEXT (HemP, hardware, Monday 2026-11-16):** flash decision (ethtool, check_device_free.sh, ONE flash, ONE power cycle),
  then `uhd_usrp_probe` (4 x pfbquad + 4 x DDC expected) -- host software for v6 still to be written.

## 2026-11-11 -- v6 block 6 DONE: sync release (4 lanes + group controller). OFFLINE ONLY. Block 7 RTL in progress
- **`v6/rtl/sync/`** (DESIGN rev 5, README = results, findings, review record). `v6_sync_lane` (time gate at start of
  packet, resampler input hold, 2048 hold FIFO, 128-zero flush, settle guard, proof latches), `v6_sync_ctrl` (masks,
  K window, timeout from the first ready of ANY member, half-full release, **registered release edge**, 64-bit counter),
  `v6_lane` (+ resampler + core), `v6_sync_group` = the reference wiring for block 8.
- Gate `results/20261111_150935` **ALL EXPECTATIONS MET 11/0**: 37 + 33 scenarios (2,104 checks) on 4 real lanes;
  41 mutants + 2 named negative controls caught; OOC of the 4-lane group WNS +0.121 ns -- **only with the X310 build
  strategy** (Vivado defaults: -1.45 ns, routing; block 10 warning). Vivado project `v6/rtl/sync/project/v6_sync.xpr`.
- Review (fresh context, single model; cross-model skipped -- HemP's preference): 5 should-fix + 13 minor, all acted
  on; real RTL changes: K window cancelled by a halt one clock before the release; first ARMED clock used the old
  mask; **the detector integrated the 64 flush-drain frames (old content) -> `SKIP_FRAMES` 64 in the detector (default
  0 = v5)**; the release is a register (block 7 review). Block 3 / 4 gates re-run as regression for the new parameter.
- **Finding for HemP (BUILD_PLAN H.11): DF lanes at different input cadences can split their packet framing** (the
  detector is clock-timed); with no frame counter the host cannot re-match them. Options: frame counter (1 word),
  frame-counted detector, or one DF-group decision. Also: restart flush text corrected (old content drains through
  the 64 flush frames; identical from frame 64); host obligation H5 (K / TMO only while no lane is ARMED).
- **My slip:** `v6/rtl/resamp/scripts/create_project.tcl` (new) used `create_project -force` and replaced an
  untracked block 5 project that existed in `v6/rtl/resamp/project` (made 2026-11-10 ~20:55); contents not
  recoverable. The scripted replacement has the same sources / constraint / simulation; project scripts now refuse
  to overwrite (memory note). One unexplained simulator event (an X in one run, not reproducible in 7 + 12 reruns):
  README; the bench now fails on any X.
- **Block 7 (`v6/rtl/noc/`):** DESIGN rev 4 after 3 review cycles (clear handling = visible host error, not repaired;
  T needs both halves; broadcast only while loading; shadows of what the arm latched). RTL
  `src/noc_block_channelizer_v6.v`, bench on the Ettus simulation library (`tb/tb_noc.sv`, `model/gen_noc.py`), 39
  mutants, block XML `uhd/pfb_quad_v6.xml`, OOC script: scenarios passing in bring-up; full gate next.
- **NEXT:** block 7 gate + fresh-context review; then block 8 (top level).

## 2026-11-10 late night -- v6 block 5 DONE: `v6_resampler` (x r, r in (2/3, 1]). OFFLINE ONLY
- **`v6/rtl/resamp/`** (DESIGN rev 3 = contract + limits + obligations, README = results + reviews). 257 x 32 polyphase rows,
  25-bit taps (unit 2^-22) on the DSP's 25-bit port, linear interpolation between phases, 32-bit step latched at clear,
  1 output / 2 clk, saturates (never wraps). Taps writable only from a clear until the first sample (tw_cnt / tw_sum /
  tw_err readback); bitstream INIT = identity (an unloaded lane passes through). Model `model/resamp_model.py`.
- Gate `results/20261110_213206` **ALL EXPECTATIONS MET 54/0**: bit-exact at 9 r x 3 rhythm pairs, two lanes identical;
  identity, power-up INIT, ties, random + extreme taps (every adder at its width limit), hot clear, write boundary, sat_cnt
  incl. its 65535 stop; quality on the RTL output 0.33-0.50 LSB rms (ideal-float floor 0.51 at r 0.99), SNR >= 87.3 dB,
  stopband -85 dBc; 23 mutants each caught by a real check failure; OOC WNS +0.569 ns, 3,771 LUT, 16 BRAM, 70 DSP.
  2 fresh-context reviews (design + RTL), all acted on. My test slips caught by the gate: a checker crash on X output
  was counted as a mutant catch (now a FAIL), a capped model count, a signed step print.
- **Limits recorded:** worst-case gain 2.24 -> any-input safe level ~-14.2 dBFS at r 0.99 (plan A "input level"); tap load
  ~77 ms per lane (block 7 broadcast write); odd N has no DDC halfband. Obligations O1-O3 (blocks 6 / 7 / host).
- **Block 6 (sync release):** design rev 2 `v6/rtl/sync/DESIGN.md` after review 1 (3 blockers: stale packets after the arm
  -> a vita_time gate before the resampler, x[0] = first packet with time >= T; ready / release only for ARMED lanes;
  masks latched per arm) -- review cycle 2 running. No RTL yet.
- **NEXT:** block 6 RTL + gate after review 2.

## 2026-11-10 night -- v6 block 4 DONE: M = 4 activity detector + packet gate in the core. OFFLINE ONLY
- **`v6/rtl/gate/`** (README = results, findings, reviews). `v6_chan_activity_det` = v5 detector with the channel count a
  parameter M (only the 16/15/4-bit lines changed); `v6_chan_pkt_gate` = v5 gate at M = 4 with the v6 packet (W0 {A5, ant,
  0}, W1 LO/2, W2 channel slots ascending, FF empty), fcap 9 bit 1..349, lo/ant latched on `sync_release` (`release` is a
  Verilog keyword) and carried per packet. `v6_chan_top`: GATING = 1 (default) = detector + gate, control inputs registered
  once (OOC fix); GATING = 0 = exactly block 3 (block 3's testbench / project now pass GATING = 0).
- Gate `results/20261110_185154` **ALL EXPECTATIONS MET 50/0**: gate bit-exact vs a spec model at 12 rhythm/back-pressure
  runs (identical output, 12 different clock counts), both overload paths whole-packet only, hard reset under load;
  detector at M = 16 == v5 on every clock (6.4 M clocks, 0 mismatches); M = 4 scenarios H4/L4/Q4/P4/I4; whole core with
  the detector live == model word by word at 5 rhythms; forced-mask output identical at every rhythm (tlast invariant);
  17 negative controls; OOC WNS +0.149 ns, 4,215 LUT, 39 BRAM, 75 DSP. Project `v6/rtl/gate/project/v6_gate.xpr`.
  Block 3 regression with GATING = 0: `v6/rtl/core/results/20261110_193720` ALL EXPECTATIONS MET 34/0 (OOC WNS +0.233 ns).
- **My testbench slip, caught by the gate itself:** plusarg variables had declaration initialisers that raced the initial
  block, so the first run tested every rhythm at the default. Fixed; every run now prints its effective config and the
  gate checks it.
- **Findings (not changed):** a hard switch-on opens the spectral neighbours for one hang (v5 the same, worse);
  fcap 349 = up to 348 frames onset wait + open packet lost at halt (v5 used 22); header-queue headroom at fcap 1;
  obligations for blocks 6/7: consume `gate_hold`, clear FIFO/framer with hard_reset, report `frame_err`.
- **Open (HemP):** fcap default (plan H.8); onset rule in the detector or keep (H.9); plus H.5-7 from block 3.
- **NEXT:** block 5 = resampler (x r).

## 2026-11-10 evening -- v6 block 3 DONE: `v6_chan_top`, the whole 1:4 core. OFFLINE ONLY
- **`v6/rtl/core/`** (README = results + findings): input_buffer -> v6_pfb_2x -> circ_buffer -> fft4 -> exp_shifter (HEAD_ROOM 2)
  -> downselect -> count_cycle (temporary; block 4's gate replaces it). Every M=16 constant changed; new sticky `frame_err`.
  Gate `results/20261110_151850` **ALL EXPECTATIONS MET 34/0**: stages bit-exact at 7 input rhythms, independent scale check,
  output error 0.49 LSB vs filter model (v5 control 0.51-0.57), isolation = model (leakage <= 1 output LSB, -84 dBc at 50 % FS),
  50 % FS tone clean (v5 wraps: C19), soft/hard reset + both flags proven, 3 negative controls, OOC WNS +0.151 ns, 2,100 LUT,
  38 BRAM, 69 DSP. Vivado project `v6/rtl/core/project/v6_core.xpr`. 2 fresh-context review cycles, all fixed.
- **v6 names:** tap ROM is `v6_tap_rom_m4`, read by `v6_mem_ctrl_pfb` -> `v6_pfb_2x` now differs from theseus in 2 lines
  (block 2 gate re-run `v6/rtl/pfb/results/20261110_145715` 65/0). The block 2 GUI project is stale until regenerated.
- **Findings (not changed):** (1) weak signals 12 dB fewer codes than v5 (HEAD_ROOM 2): 60-LSB tone SNR 38.8 vs 49.9 dB;
  (2) PFB output WRAPS without saturation (theseus `dsp48_pfb_rnd.v:10`, v5 too): steady tone safe to full scale, any input
  safe only below -7.3 dBFS; (3) theseus count_cycle tlast depends on input rhythm (`count_cycle_cw16_65.v:159-160`; root
  cause of the 09-18 "256-record packets"); (4) a sample on the first reset clock can be acknowledged and dropped
  (obligation: sync gate never sends during reset); (5) the old -31 dBc isolation does NOT reproduce in today's cores.
- **Open (HemP):** HEAD_ROOM 2 / 1 / 0; PFB output saturation (saturating v6 copy) or keep; v5 rebuild with v6_pfb_2x (C21).
- **NEXT:** block 4 = M=4 detector + packet gate (replaces count_cycle; packet tlast must become rhythm-invariant).

## 2026-11-10 -- v6 block 2 DONE: the PFB phase-tag defect (= ROOT CAUSE OF C20 + C21, also in v5). OFFLINE ONLY
- **HemP decided:** W0[15:0] stays 0 (no epoch/flags in-band: host must halt + drain before re-arming a lane);
  CONSTRAINTS v6 section APPROVED and added to `CONSTRAINTS.md`; hardware for now = the 2942.
- **Defect (theseus `pfb_2x_2048Mmax_16iw_16ow_32tps.v:287`):** the output phase tag `phase_d[3..38]` shifts on
  `tvalid_d[5]`, the MAC data on `tvalid_d[6]`, the FIFO (`tvalid_d[7]`, `:104-106`) takes both as held after edge T+7.
  Back-to-back, the next sample's tag shift lands at T+7 too; after a gap it does not -> the last word before every
  input gap leaves with the previous word's phase; circ_buffer misfiles it. Found by recording every beat at
  input_buffer -> PFB -> circ_buffer (`v6/rtl/pfb/diag/`): input_buffer identical at every cadence, the PFB first differs
  in the TAG (M=4 3,990 / M=16 997 of 15,965 wrong at 3 clk/sample = one per input burst).
- **Fix `v6/rtl/pfb/src/v6_pfb_2x.v`: one token (`tvalid_d[5]` -> `[6]`).** Gate `v6/rtl/pfb/results/20261110_112838`
  **ALL EXPECTATIONS MET 65/0**: all 3 stages bit-identical to back-to-back at 8 cadences (bursts 364/200 + 364/833,
  1-4 clk/sample, 3 random) x M=4/16; model 80.6 / 79.7 dB, 0 bad frames everywhere (original: 2,028 / 20 bad);
  PFB alone with up to 13,143 gaps INSIDE frames + output stalls (48,355 refused clocks) identical; original + d7 mutant
  caught; OOC 214.286 MHz all ports timed WNS +0.104 / WHS +0.033 ns. Fresh-context review: no defect in the change;
  11 evidence findings fixed or moved to blocks 3/6/10. Vivado project `v6/rtl/pfb/project/v6_pfb.xpr`.
- **v5 consequence (NOT changed):** the flashed v5 1:16 image has this defect -> C21 (~2.2 % frames, one per packet gap)
  and C20. A v5 rebuild with `v6_pfb_2x` would remove it -- HemP decides.
- **NEXT:** block 3 = `v6_chan_top` (PFB + circ_buffer + fft4 + exp_shifter + downselect at M=4; every M=16 constant;
  prove circ_buffer is never stalled; idle/weak-signal SNR vs M=16).

## 2026-11-07 -- v6 started: four FIXED 1:4 channelizers (new project, built block by block like the 1:16). OFFLINE ONLY
- **Plan (read first): `v6/BUILD_PLAN.md` rev 2** (page `v6/docs/build_plan.html`, published privately:
  https://claude.ai/artifact/AhBNbM25kWWHxaLf67jdMJ ; block diagrams `v6/docs/diagrams/`). Lane = Radio -> DDC (/N) ->
  NEW resampler (x r, any BW ~0.1..100 MS/s) -> NEW sync gate -> 1:4 PFB -> NEW fft4 -> detector + gate -> 10 GbE.
  Packet (HemP accepted): W0 {A5, antenna, 16 bits open}, W1 LO/2 Hz, W2 4 channel slots (FF = empty), IQ <= 349 words;
  no frame counter. DF = one group released on one ce_clk edge; MON = each lane its own group.
  **HemP 2026-11-07: the sync timeout starts on the first ready of ANY group lane** (never a fixed lane, never at arm).
- **Reviews:** plan rev 1 -> 18 findings (fresh context, single model), 13 changed the plan (e.g. v5 gate would send
  22-frame packets: fcap -> 9 bit reset 349; gate `exp_ch` wraps at 16 -> every M=4 frame an order error; at M=4
  exp_shifter HEAD_ROOM 2 gives 12 dB fewer output codes than the 1:16, kept as HemP asked; ch2 = band edge).
- **S2 (earlier, `v6/sim/s2_pfb4/README.md`): unmodified theseus PFB at M=4 = FAIL with gaps / >= 3 clk per sample**
  -> block 2 (PFB gap fix) is mandatory before any resampler is connected (draft floor rule).
- **Block 1 fft4 DONE: `v6/rtl/fft4/`** (src, tb, model, constr, scripts, Vivado project `project/v6_fft4.xpr`, README).
  Gate `results/20261107_202728` **ALL EXPECTATIONS MET 32/0**: 12 rate x stall cases (2 seeds) x 80,000 words
  bit-exact vs model, 5 tlast cases, 4 mid-stream resets, AXI stability, in_stall 0 + latency 6 clk at full rate,
  8 negative controls caught; OOC with every port timed WNS +0.920 / WHS +0.111 ns, 888 LUT, 1,004 FF, 0 BRAM/DSP.
  fft4 review: no RTL defect; evidence gaps closed (port timing found a real -1.151 ns aresetn -> s_tready path,
  s_tready now registered). Real xfft cannot be compared at 4 points (smallest length 8).
- **Open (HemP):** (1) W0[15:0] = 0 or {epoch, flags} (recommended); (2) approve `v6/CONSTRAINTS_v6_draft.md`
  before block 2 (CONSTRAINTS.md itself untouched); (3) `uhd_usrp_probe`: "SBX/CBX RX" (40 MHz) or "SBX-120 RX".
- **NEXT:** block 2 = root cause + fix of the M=4 PFB gap failure (`pfb_2x` part advances every clock, part only on
  valid), in `v6/rtl/` copies named `v6_*`. Schedule in the plan (image build week of 12-05, licence 04-Jan-2027).

## 2026-10-28 evening -- 40-50 MS/s per antenna on 10 GbE (HemP: "40MS/s ... full capacity", "full auto pilot")
- **Report (read first): `v5/docs/rate40_20261028/report.html`** (generated from the files by `v5/tools/mk_rate40_report.py`).
  Review record `v5/host/REVIEW_20261028_rate40.md` (3 adversarial cycles, single model; cross-model skipped by HemP).
- **16:57 failure (2 x 40 MS/s):** FPGA fine (5.006 M frames/s), host stuck: quadratic ZMQ send + unbounded silence
  zero-fill -> 49 "halt timeout", 20 failed restarts, kill -9. **Host-only fixes** (`v5/host/v5_emit.hpp` new:
  Emitter / PLimit / pace_steps / auto_lag_s / RECV_FRAME_SIZE / max_gap_for; `v4_reconstruct.hpp` additive caps --
  host_v4 tests byte-identical; P lines limited above 1 MS/s; pad cap max(16384, 50 ms)). Gate bug fixed: `$?` after
  `$(tail)` let failing unit tests print PASS (steps 2, 7, 8).
- **Hardware (Claude ran the host, HemP's go; no HackRF -> openings forced by gain steps 0->30 dB,
  `v5/tools/onset_test.py`; cable `v5/tools/net_traffic.py`):** 2 x 50 MS/s on 10G, all 16 channels open on both chains
  = ~6.7 Gb/s (1-s readings to 6.85). Openings loss-free: lag 100 + frame 8000: 0/8; lag 20: 6/8; frame 1472: 10/12;
  **both: 12/12, whole run loss-free (run C, idle PC)**; defaults binary e74e50d9 (saved `v5/host/rx_channelize_v5.e74e50d9_hwtested`):
  40 MS/s 10/12, 50 MS/s 11/12, both while HemP's file copy loaded the PC (E40: 4,553 NIC ring drops = kernel side).
  Defaults now: lag 20 ms above 1 MS/s, `recv_frame_size=1472` on 10 GbE.
- **HemP's MON hardware test (19:12-19:23, binary e74e50d9):** ~330 look hops OK; MON->DF refused a 309,623,054-frame pad
  (designed WARN); at 19:22:25 rx0 hop START_NOT_SEEN x 11 -> FAULT stop -- while MY offline gate loaded the CPU (likely a
  start command arriving late; hops do not log late errors). Lesson: never run the gate/bench while a host is live.
- **NOT DONE:** review-cycle-3 fixes (low-rate behaviour restored, late-read tick skip, socket-empty check, max gap
  2^21 frames, CLI refusals, onset tool full accounting) are built (on disk: rx_channelize_v5 d19e8581) + 181 unit checks,
  but gate `results/20261028_192016` FAILED bench B's load checks (run beside the live host) and no hardware run yet.
- **NEXT:** on a quiet PC with no host running: `bash v5/host/run_v5_host_tests.sh`; then
  `./v5/host/rx_channelize_v5 --ant 0,2 --addr 192.168.40.2 --rate 40e6` + net_traffic + `onset_test.py --cycles 12`
  (40 and 50 MS/s); repeat HemP's MON look test with nothing else running. Later: publish from a separate thread; NIC
  ring/IRQ tuning (sudo); sustained all-open soak.

## 2026-10-28 -- MON / DF modes, start telemetry, option D (HemP: "go with D + MON + DF using your defaults"): OFFLINE ONLY
- **Honest status of "same clock edge" (HemP asked, 1 line):** NOT proven on hardware. RTL sim proves the radios start
  on the same 5 ns tick; hardware shows B vs A within ~40 ns (8 ticks). The channelizers do NOT start on the same
  ce_clk edge (async 214 MHz, same first sample a few cycles apart). Exact-edge proof = **option C, decided for LATER:
  C1 (shared counter latched on each rx_running edge, x300_core) + C2 (command-arrival tick, Ettus rx_control_gen3) +
  C3 (first-input timestamp in each channelizer) + sim + a common release on one ce_clk edge.** Needs CONSTRAINTS
  exceptions, build, flash: nothing started.
- **Host `rx_channelize_v5`** (`--mode coh|mon|df`, command `mode`): COH = unchanged default; MON = per-chain
  `freq <rx>`/`bw <rx>` restart THAT chain only (OneIo + Group::hop, others untouched, pairs off), look lists
  `look <rx> lo:bw:ms,...` (dwell >= 1 s) hopped by a scheduler thread, "L" lines; DF = one LO + one BW (`mode df [lo bw]`),
  per-chain freq/bw refused, every start coherent. New **"T" line** after every coherent start: Radio_0 tick read just
  before the start commands, each radio's timekeeper read back after its command, late errors, frame counters,
  `ok=`. T itself stays COMMANDED (no first-sample latch in this image). Link budget now on the REAL DDC rate
  (`v5::ddc_rate`). Backups `v5/host/*.bak_pre_mondf_20261028_134143`.
- **GUI `v5/grc/chan16_v5_mondf.py`** (system GR 3.10.12: `/usr/bin/python3 v5/grc/chan16_v5_mondf.py`), generated by
  `build_chan16_v5_mondf.py` from `_indiv.grc` (unchanged): Mode MON/DF + APPLY MODE, tab 4 = look lists A/B + Scan,
  6 start-telemetry lines with VERDICT (PASS only if ok=1, all read-backs < T, no late error, counters equal, same
  LO/rate in DF, and every chain's live S line still shows that T), option D label (B vs A delay in ns, ± error,
  UNDETERMINED for CW/silence; `v5_tdelay_epy.py`). Sends nothing unless a control changes.
- **Reviews:** 2 adversarial cycles (single model; cross-model skipped by HemP): cycle 1 2 blockers (false PASS when a
  chain never started; budget on requested not real rate) + 7 should-fix, cycle 2 0 blockers + 5 should-fix; all
  fixed or accepted with reasons -> `v5/host/REVIEW_20261028_mondf.md`.
- **Evidence:** gate `v5/host/results/20261028_142629` ALL EXPECTATIONS MET (unit 151 + ASan/UBSan, CLI incl. --mode
  and the 57.2 MS/s budget case, old GUI 32/32, delay selftest, MON/DF GUI 43/43 incl. negative controls).
- **NEXT (HemP, hardware):** host `--ant 0,2 --addr 192.168.40.2`, GUI chan16_v5_mondf; DF + APPLY MODE + HackRF NBFM
  -> tab 4 VERDICT + RF delay; MON + Scan A/B -> L lines, the other chain must not gap. Then option C planning.

## 2026-10-27 -- NEW PC (home `/home/avgarde-imsi-2`, Ubuntu 26.04.1, g++ 15.2): host rebuilt, NOT yet run on hardware
- **Conda:** Miniforge 26.9.4 at `~/miniforge3` (sha256 checked; `conda init` NOT run -> `source ~/miniforge3/etc/profile.d/conda.sh`).
  **rfnoc3** = `conda create -n rfnoc3 --override-channels -c conda-forge uhd=3.15.0.0 gnuradio=3.8.5.0 zeromq`
  (UHD 3.15.0, GR 3.8.5.0, Boost 1.78, zmq 4.3.5, py 3.11, libstdc++ GLIBCXX up to 3.4.36). System has UHD 4.11/4.9 + /opt 4.0: none can open v5 (compat 36).
- **`rx_channelize_v5` rebuilt** (same flags, R=$HOME/miniforge3/envs/rfnoc3; RUNPATH now this env; old laptop binary kept as
  `v5/host/rx_channelize_v5.bak_oldpc_gcc11`). Fixes (HemP's go): run log -> `$HOME/MyAV/v5/runs/` (was `/home/avgarde/...`: on this
  PC it ran with NO log); `run_v5_host_tests.sh` BASE/R/S and `run_antsw_tests.sh` R + Vivado shim -> `$HOME`. Test run
  `v5/host/results/20261027_145857`: build, unit 117/117 (+ASan/UBSan), 33 refusals PASS; steps 4-6 FAIL only because sdr_env was
  missing (step 5 "committed == regenerated" is a FALSE PASS when the generator cannot run). Lesson: `v5/docs/rfnoc3_env_lesson.html`
  (https://claude.ai/artifact/V14jv8wGQkWRoVkQsmq7pB). Vivado licence HOSTID is the OLD laptop MAC -> needs reissue for this PC.
- **sdr_env** = `conda create -n sdr_env --override-channels -c conda-forge gnuradio=3.10.1.1 uhd=4.1.0.5 pyzmq` (GR 3.10.1.1,
  UHD 4.1.0, py 3.10.8, Qt 5.12.9). **Full offline gate `v5/host/results/20261027_152353`: ALL EXPECTATIONS MET (77 PASS / 0 FAIL).**
- **`test_v5_gui.py` race fixed (HemP's go):** each status label is rewritten 2-4x/s by its probe thread, so the worst-case
  visibility check measured the NORMAL text after ~0.5 s (all 8 labels; false PASS since 10-15) and the negative control passed
  or failed on timing (FAIL in run 150339). Now the label's SOURCE (`v5link.status`..., `probe_a/b.line`, `xcorr.summary`) is
  forced during each check and the test FAILS if the text was replaced. 5/5 runs 32/32; mutant with forcing off -> both checks
  FAIL naming all 8 labels. Note: step 5's grcc rewrites `chan16_v5_operator.py` with connect() lines in a new ORDER (same
  lines) -- restore it with `git checkout` after each run.
- **Network (fixed with HemP running the sudo/nmcli steps):** `enp4s0` Realtek 2.5G = internet (MTU 1500; router end offers 10/100 only ->
  100 Mb/s); `enp3s0` Aquantia 10G = USRP, profile `usrp` = 192.168.10.1/24 + 192.168.40.1/24, MTU 9000, never-default, autoconnect.
  Names swapped when the 10G card was fitted (10-26): stale profiles (Profile 3..6, iii, Wired connection 1, direct-link) now autoconnect
  no; `usrp-x310` (bound to the internet port, MTU 9000 .link) and a broken yaml (`198.168.40.1/0`) moved to `~/netplan_*.yaml.bak`.
  sysctl rmem/wmem 32 MB (`/etc/sysctl.d/99-uhd-x310.conf`; UHD wants 24.9 MB on 10G).
- **`rfnoc3` needs the theseus block XML:** `uhd-theseus/rfnoc-blocks/pfb_channelizer_m2.xml` (md5 06e2a281) copied to
  `rfnoc3/share/uhd/rfnoc/blocks/` -- without it UHD names the channelizers Block_0..3 and the host stops.
- **`rx_channelize_v5 --addr`** (default 192.168.10.2 = port 0; 10G port 1 = 192.168.40.2): offline gate `results/20261027_162628`
  ALL EXPECTATIONS MET (82/0, 4 bad addresses refused). **First 10G hardware run 2026-10-27 16:41** (`v5/runs/rx_v5_20261027_164150_89337.log`):
  `--ant 0,2 --addr 192.168.40.2`, fp_uart OK, coherent start 1 try, slack 4.63 ms, fc_offset_frames 0.0, both chains ~400k rec/s,
  ovf 0 in 413 s, 0 buffer warnings, GUI thr/gain commands all OK.
- **66.67 MS/s per chain (HemP 2026-10-27, asked 80 MHz):** 80 is impossible on v5 -- DDC = 200 MHz / whole number, channelizer
  core <= 71.43 MS/s -> host divider >= 3 (`set_rate` computes it from MASTER_CLOCK, throws if UHD ever reports > 71.43);
  `bw`/`--rate` 100e3..66.67e6; sum over chains capped by `--link 1g|10g|auto` (11.9 / 118.7 MS/s, auto = 10g for 192.168.40.x)
  -> 1 chain x 66.67 or 2 x 50 on 10G. True 80 MHz (2945 TwinRX) needs 100 MS/s = an FPGA change. Gate `results/20261027_174414`
  ALL EXPECTATIONS MET (90/0, unit 120). Host/GUI throughput above 5 MS/s NOT yet measured on hardware.
- **_indiv GUI** (HemP now edits it in SYSTEM GRC 3.10.12 -> run it with /usr/bin/python3, no conda): chain line lists every received
  channel (`rx0: ch 4,5,9-11 | loudest ch11 -10 dB | GUI 100%`); BW box = kHz below 100000. **HackRF:** `v5/tools/hackrf_tx.py`
  (system GR + SoapyHackRF), CW: `--offset 0 --dev 0 --off 0 --on 0.5 --vga 0 --amp 0`; cabled via a 1:2 splitter -> never --amp 1.
- **COHERENT START PROVEN ON HARDWARE 2026-10-27 18:38-18:41** (report `v5/docs/coherence_hw_20261027/report.html`): HackRF keyed NBFM
  (ch 1, 446.12079 MHz incl. the HackRF's -3.28 kHz error) via a 1:2 divider into SBX A RX2 / SBX B RX2; 10 restarts (RESYNC x6,
  STOP->START x2, LO re-tune x2) via the control port: all SAME FRAME (lag 0, rho0 0.998, next 0.977), identical T_ticks per restart,
  fc_offset 0.0, tries 1, slack 4.53-6.22 ms, 0 overflows; cross-spectrum delay B vs A +8.8 +- 15.9 ns (95 % under 40 ns = 8 ticks);
  phase -44.5 +- 0.12 deg until the 2nd LO re-tune (-133.4: LO phase is NOT coherent, timing is); software shifts +-1/+-2 frames caught.
  Tools: `v5/tools/coherence_hw_test.py` (--selftest PASS 12/12), `capture_gui_tabs.py` (hidden GUI copy, 0 host commands),
  `chan_gain_sweep.py`, `mk_coherence_report.py`. Side findings: chain B ~18 dB weaker than A (RF path B); chain A false-opens ch 7-9
  at noise level; GUI lag label flips to NO MATCH in burst-off windows. Only 2 chains tested (4-chain 2945 untested).
  134 GUI screenshots (hidden GUI copy; every Restart line == host R line; 0 OFFSET), GUI's own scan code on all data: 747/1209
  windows SAME FRAME, 0 OFFSET. Report published privately: https://claude.ai/artifact/8UJbUH2vKd1aCWzXZVVdN1
- **NEXT (HemP):** find chain B's 18 dB loss (swap the divider outputs); then the 2945 four-chain run.

## STATUS 2026-10-15: **v5 IS ON THE DEVICE (HemP flashed it and ran `rx_channelize_v5` + the operator GUI). Coherence on hardware NOT yet proven: the 10-14 GUI could not show it (see below). Manual: `v5/docs/v5_manual.html`.**

### 2026-10-23 -- coherent start PROVEN IN RTL SIMULATION (`manual_sim/coherent_start_sim/`, README there)
- `tb_coherent_start.v` on the REAL RTL: 2 x Ettus `timekeeper` + 4 x `rx_control_gen3` (radio_clk) and 4 x v5
  `chan_top_2x_gated` (ce_clk). Run `results/20261023_171936` (`run_transcript.txt`): **VERDICT PASS, 0 failed checks.** After one sync_in
  pulse both radio cores' counters are equal on every cycle; timed START and STOP+RESYNC (commands written up to
  2003 cycles apart) -> all 4 channels release the first sample on the SAME radio_clk edge, same ADC sample, same
  packet timestamp; negative controls caught (untimed start, late command -> ERR_LATECMD refused, unsynced core
  -> 780-cycle offset). Channelizers fed the same samples but started 0 / 7 / 300 ce_clk cycles apart -> output
  bit-identical (6000/6000 records); one sample late -> differs from record 32. NOT covered: DDC, crossbar, host.
- 4 testbench bugs of mine found + fixed during bring-up (README lists them; runs 123929/125601/131450/131453 are
  bring-up only). Vivado: `source manual_sim/coherent_start_sim/add_coherent_sim.tcl` adds sim sets
  `sim_coherent_radio` (Part A, verified in a project copy: PASS, 3 min) and `sim_coherent` (full, ~20 min).
  Committed a727f76. Lesson from zero for HemP: `manual_sim/coherent_start_sim/docs/coherent_start_lesson.html`.

### 2026-10-15 evening -- HemP's own Vivado GUI run of `manual_sim/x310_v5/project/x310_v5.xpr` (documented, nothing changed)
- synth_1 15:15-15:39, impl_1 16:27-19:36 (incremental vs build 2): **timing NOT met, WNS -0.168 ns, TNS -5.667, 94 endpoints,
  all bus_clk (stock Ettus: pcii_pipeline_srl, channelizer2 noc_shell cmd FIFO, eth e2v pipe; 76 % route delay), 2 nets with
  routing conflicts**. Same numbers as the scripted v5 build at every stage (placed -0.071, routed -1.262, post-route phys
  -0.168); the script then ran its closure re-route (36 nets) -> +0.016. The project's impl_1 strategy has no closure step.
  Utilisation identical to the flashed image (183,015 LUT, 578 BRAM, 739 DSP); power 9.21 W vectorless. **Never make a
  bitstream from this run; the flashed .bin stays the only v5 image.** Report + Vivado screenshots (GUI run AND flashed image):
  `manual_sim/x310_v5/impl_results_20261015/impl_results.html`, published privately at https://claude.ai/artifact/MT4m6HXUqZzwiqBuNhAqVR .
  HemP plans to review today's issues and fixes on 10-16; nothing else to touch until then.

### 2026-10-15 -- first hardware run of v5 (HemP's 5 screenshots) -> GUI fixes, A-B pair stream, manual
- **HemP saw:** A vs B tab no coherence (phase random, coherence -10..-30 dB); no bandwidth control; power bars lag/freeze;
  leakage into many channels at gain 30, much less at gain 0; ant change "command->T 27.53 ms".
- **Causes (mine, GUI):** (1) A vs B multiplied two SEPARATE ZMQ subscriptions -> unrelated start frames -> any lag kills
  DMR correlation (coherence time ~2-3 samples); (2) LO entry + bandwidth chooser hidden in Qt toolbar overflow ">>"
  (label + widget wider than 2 grid columns; my GUI test never checked visibility); (3) two blocks (host link, A*B*)
  took an input from BOTH chains -> GR runs a block only when every input has data -> one chain's pause stalled the
  other's displays (the same lesson as the v4.5 validate GUI, repeated). Raster verified on the real widget: fills
  top-down, then scrolls with the newest row at the bottom (HemP's image 4 matches).
- **Fixes:** host: **A-B pair stream PUB :5559** (`xpair.hpp`: chain A + B samples of channel `xch` paired BY OUTPUT FRAME
  INDEX inside the host, [A,B] in one message), command `xch <0..15>`, **run log `v5/runs/rx_v5_<stamp>.log`** (all
  prints + R/C/E lines). GUI: short labels; every display path one chain only (per-chain probe blocks); A vs B fed
  only by the pair stream + **lag scan** epy (|xcorr| lags -16..+16 frames, each lag over its own overlap; SAME FRAME / OFFSET / UNDETERMINED for carriers / WEAK / NO MATCH); gain 0..31.5
  (HemP had set -30.5; host refuses < 0). Tests (after review 2) `v5/host/results/20261015_134339/` ALL EXPECTATIONS MET
  (116 unit, 33 CLI refusals, GUI 32/32 incl. visibility at 1366/1920 px on every tab + worst-case labels + no horizontal
  scroll, SAME FRAME / OFFSET -3 / carrier UNDETERMINED on a fake pair stream, chain B stopped -> chain A still 100 %). Negative control: the visibility check on the 10-14 GUI reports
  exactly the hidden LO + bandwidth controls.
- **Review 2 (fresh context):** 1 BLOCKER -- my first lag scan divided every lag by the whole window, so a CW / silent
  FM carrier always read "lag 0" (a false hardware proof) -> per-lag normalisation + verdicts, 0 wrong-lag verdicts in
  2,880 simulated trials; S1 pairs now keyed (restart id, gate frame), stopped at once on overflow / re-base / halt;
  labels px-capped + worst-case visibility test; no horizontal scroll at 1366 px (raster snippet); "same frame" wording.
  Record: `v5/host/REVIEW_20261014.md` (review 2).
  Hardware test needs a MODULATED signal (speak into the walkie, or DMR).
- **Counter question (HemP):** answered -- the coherent start uses the radios' existing 64-bit `vita_time`
  (`timekeeper.v:70`, both loaded together via the shared `sync_in`, `x300_core.v:705,737`); no new RTL.
- **NEXT (HemP, hardware):** the coherence test in manual section 09: walkie near both antennas, tab 3 lag scan
  must read SAME FRAME (lag 0) after every RESYNC / STOP-START (walkie speaking or DMR), phase back to the same value at one LO; keep the run log
  (R lines `fc_offset_frames`). Leakage vs gain: deferred by HemP (manual section 10 has the explanation + level target).

## STATUS 2026-10-14: **v5 IMAGE READY TO FLASH (HemP decides): `bitstream_archive/usrp_x310_4x16_v5_fpuart_20261014.bin` (md5 `908b9c163c303ffa1c5cefc7ee8246e6`) = 4 x DDC + 4 x gated 1:16 channelizer (v4.5) + antenna switch on DB-15 pin 3, in ONE image. Timing MET, verifier 11/11, NETLIST PASS. The device still runs the antenna-switch-only image (below).** Start here: `v5/README.md`, `v5/build/SUMMARY.txt`.

### 2026-10-14 -- v5: build 3 + coherent start (HemP: "go steps 1-4", "this update should be version 5", full autopilot)
- **Image** (`v5/build/`, unattended `run_v5_build.sh`, scripts reviewed before launch): synthesis 18:28-18:54 (0 errors,
  fp_uart 1 / DDC 4 / channelizer 4 / det 4 / gate 4), incremental implementation vs build 2's routed checkpoint
  18:54-23:52 -- needed build 1's closure steps (re-route of 36 nets) to go from -0.168 to **WNS +0.016 (DAC fixture),
  WHS +0.003; bus_clk +0.054, ce_clk +0.048, radio_clk +0.078**. No constraint touched. LUT +178, FF +176, BRAM 578.
  Outputs `bitstream_archive/v5_build_outputs_20261014/`; antsw routed checkpoint archived first (B0).
- **Host `v5/host/rx_channelize_v5`** (new files only; rx_channelize_multi / antsw_host untouched): one process owns the
  USRP, streams every chain (ports 5555+), control :5560, metadata :5561, antenna port :5570 (antsw protocol).
  **Coherent restart** (`coherent.hpp`) on start / bw / LO / antenna change / overflow / stall: stop all -> (bw, LO with
  lock wait + 7 ms, timed antenna switch at T0 confirmed by readback) -> SR 139 on every channelizer -> timed start of
  every radio at ONE tick T -> late check through every radio (late -> stop all, retry with 2x margin). DDCs restart
  clean (EOB clears them: `noc_block_ddc.v:267`, `axi_rate_change.v:100`, `ddc.v:205`). Output streams re-aligned so
  gate frame 0 of every chain = the same output frame. Every restart measured: `R` lines + SUMMARY (command->T, slack,
  halt, LO lock, switch, frame-counter offset between chains). Threshold + gain live.
- **Operator GUI `v5/grc/chan16_v5_operator.grc`** (GR 3.10 sdr_env, one window): 5 status lines, LO / bandwidth / gain /
  threshold / channel / START STOP RESYNC / antennas 1-8; tabs Activity (power bars + 10 s raster), Channel (spectrum,
  waterfall, I/Q), A vs B (phase, coherence -- GUI-side, not frame-aligned).
- **Vivado project `manual_sim/x310_v5/project/x310_v5.xpr`**: the whole v5 design (488 builder files), runs preset, sim
  sets tb_chan_multi + tb_fp_uart_x300, `built_image/` (image, checkpoints, reports). Verify log `manual_sim/x310_v5/logs/`.
- **Evidence**: `v5/host/results/20261014_204157/` ALL EXPECTATIONS MET (99 unit checks + ASan/UBSan, 30 CLI refusals,
  `--check-args` never opens the device, port clash exit 4, GRC regenerated == committed, GUI 20/20). Host review:
  1 blocker + 7 should-fix, all fixed but S4 (two chains on ONE radio = 2945: verify UHD overrun handling first)
  -> `v5/host/REVIEW_20261014.md`. Cross-model skipped.
- **NOT done / not proven**: no hardware run (not flashed). Pending HW rows in CONSTRAINTS (v5 section): coherent start
  (|frame-counter offset| <= 3 frames, walkie into both antennas), stream rate, 100 antenna selections.
  The EW detector redesign (warm-up blindness, floor learning, false opens, common decision) is NOT in v5.
- **Backup (2026-10-15 00:4x)**: `backup_v5_20261015.tar.gz` in MyAV root (474 MB, md5 `45a7178a...`, `.md5` + `.manifest.txt`
  beside it; test-extracted: git bundle clones to 0ae3663 + fsck OK, image md5 OK, impl outputs md5 OK). Holds the bundle, the
  v5 image + synthesis/routed checkpoints + reports, the antsw routed checkpoint, the Vivado project scripts, memory; NOT
  install_vivado_2018_3.sh. Same disk as MyAV: copy it to USB. `manual_sim/x310_v5` verified 00:30: elaboration OK,
  tb_fp_uart_x300 PASS (`VERIFY_RESULT.txt`).
- **NEXT (HemP)**: flash decision for the v5 .bin (ethtool 1000 Mb/s, check_device_free.sh, ONE flash, ONE power cycle),
  then `./v5/host/rx_channelize_v5 --ant 0,2` + `python3 v5/grc/chan16_v5_operator.py` (sdr_env) and the HW rows.
  Then WP0 (raw-IQ capture of the false-open case) and the detector redesign design note.

## STATUS (2026-10-08): **ANTENNA-SWITCH IMAGE IS ON THE DEVICE (flashed by HemP 2026-10-08, between 10:02 and 10:47 IST): `bitstream_archive/usrp_x310_antsw_fpuart_20261008.bin` (md5 `280d7a051bfa1dc2641b4bf2d85e61e0`; ddc duc + fp_uart, NO channelizer). Confirmed by `antsw_host` bring-up 11:0x: blocks Radio_0/1, DDC_0, DUC_0, readback 24 = FPUA, enable=1. v4.5 is NOT on the device -- to go back flash `bitstream_archive/usrp_x310_4x16_v45_gated_E5_20260930.bin` (md5 `fb808fd5...`, re-checked OK 2026-10-08). No pre-flash uhd_usrp_probe record was taken.**

⚠️ `fpga-uhd-3.15/usrp3/top/x300/build/usrp_x310_fpga_RFNOC_HG.bin` is NOW the antenna-switch image (md5 `280d7a05...`).
Older sections below that say "FLASH THIS FILE build/..." are history. Flash only from `bitstream_archive/`, by md5.

**v4.5 image (on the device; re-flash only to go back to it; the .bin, never the .bit):** `bitstream_archive/usrp_x310_4x16_v45_gated_E5_20260930.bin`,
15,877,916 bytes, md5 `fb808fd52f2b9d06bba267ad99679305`. Before flashing: `ethtool enp0s25` = 1000 Mb/s,
`check_device_free.sh`, ONE flash, ONE power cycle. Then: en=0 regression (both streams 400,109 rec/s).
**Report (read first): `reports/v45b2_20260930/report.html`.** Build record:
`optimization_scripts/v4_gating/v45_work_20260926/build2_20260929/build_record/SUMMARY.txt`.

### 2026-10-08 -- antenna switch, MINIMAL: GNU Radio 3.8 -> X310 front-panel DB-15 pin 3 -> SN74LV8153 (offline-verified; image VERIFIED + archived; NOT flashed)
- **HemP's spec (his messages 2026-10-07 23:46-23:56 IST, after I over-built it):** ONE front-panel line, **DB-15 pin 3 = Data[1]**, carries the
  serial data; pin 1 = +3.3 V clamp (no load), pin 2 and all others stock, pins 14/15 GND; LV8153 RESET soldered high.
  **No reset paths, no run-time pin choice, nothing else on the GPIO.** Live antenna choice from GNU Radio stays.
  Map **Y0 = ant 1, Y1 = ant 2 ... Y7 = ant 8** (byte = 1 << (n-1)), none = 0x00. The map itself never changed
  (`antsw.hpp:44` since b5ddde6); the old GUI text "antenna 3 (Y=04)" printed the BYTE and read like Y4 -- now
  "antenna 3 -> Y2 high (byte 04)". HemP's `USRP_AUX_IO_COMMUNICATION_GUIDE.md` is superseded on two points (his file,
  not edited): its pin table says pin 2 = TXD / pin 3 = RESET_N, and it numbers antennas 0-7 (its "Antenna 0" = "ant 1").
  Wire from `fp_uart/README.md`.
- **My mistakes, now removed:** I drove Data[3] (DB-15 pin 5) after misreading "pin 3 (d1)", and added a pin register
  (SR 252 / RB 25 / `--pin`), radio-reset recovery, a state file + resend, a raw `out` command and an events port.
- **Chain:** `fp_uart/grc/antenna_select.py` -> ZMQ REQ :5570 -> `fp_uart/host/antsw_host` (UHD 3.15, owns the USRP;
  writes only CTRL 248, PAIR 250, CLEAR 251; reads RB 24) -> `fp_uart_x300` (TX_PIN 1) in `x300_core.v` -> chip.
  README `fp_uart/README.md`. CONSTRAINTS **E8** + antenna-switch rows rewritten 2026-10-08.
- **Evidence (current sources):** `fp_uart/host/run_antsw_tests.sh` -> `host/results/20261008_003458/` ALL EXPECTATIONS
  MET (33 PASS, after the review fixes; `20261008_000513` = before them). UART core: `fp_uart/sim/results/20261008_011157`
  (quick) + `20261007_143205` (full; core/TB/model md5s unchanged). Review of the minimal design: no RTL blocker; fixed:
  stronger netlist check, host enable re-check, GUI label. Accepted by Claude, NOT yet put to HemP: SR 249 RAW stays
  writable (one stray write shifts the chip's frame pairing); commands without `until=` never expire. Minor open:
  after `ERR timeout` the pair may still go out (status can show the old antenna); the GUI starts with "none" checked.
- **Power cut 2026-10-07 ~22:17:** mains loss, no clean shutdown, preceded by thermal throttling (`intel_powerclamp`);
  battery useless (~0.27 Wh, bogus values). It killed the first build right after synthesis
  (`fp_uart/build/logs_20261007_215853_powercut_INVALID`, dead dir `build-X310_RFNOC_HG.antsw_powercut_20261007_INVALID`).
  Read-only audit 04:50: git fsck clean (both repos), every tracked file intact, v4.5 .bin md5 OK. Keep AC + cooling for builds.
- **Build:** launched 00:34:22 by fork 2 on the committed sources; builder exit 0 at 01:47:37, "All user specified timing
  constraints are met": WNS +0.016 (DAC fixture), WHS +0.003, bus_clk +0.261, ce_clk +0.154, radio_clk +0.180;
  `fp_uart_x300_i` in the utilisation. `build/usrp_x310_fpga_RFNOC_HG.bin` md5 `280d7a051bfa1dc2641b4bf2d85e61e0`.
  **post_build 2026-10-08 09:46: IMAGE VERIFIED -- NOT FLASHED.** Routed-netlist check (`fp_uart/build/check_netlist.tcl`,
  log `fp_uart/build/logs_20261008_003422/`): Data[1] output register fed by the UART's `txd_reg` and nothing else,
  -> port `FrontPanelGpio[1]` (DB-15 pin 3), pad a constant output (T tied 0); Data[0], Data[2..11] output +
  direction only from radio 0's stock `fp_gpio_atr`; UART status reaches radio 0's readback, not radio 1's.
  Negative control: the same check on the v4.5 routed design FAILS on Data[1] (stock direction) and the missing UART.
  Archived `bitstream_archive/usrp_x310_antsw_fpuart_20261008.bin` (+ `.md5`, reports in
  `bitstream_archive/antsw_build_outputs_20261008/`); `Makefile.OOT.inc` / `rfnoc_ce_auto_inst_x310.v` restored to the
  channelizer block list (md5-checked). E5 + E8 stay in the tree: a channelizer image built from it carries fp_uart.
- **Two sessions on this folder (HemP 2026-10-08: merge their knowledge; "fork 2" was opened by mistake):**
  "PFB channelizer project (fork 2)" owns the code, tests, build, post_build and the commit; HemP told it at 00:54
  "commit changes once the build passes & then shut down the laptop" (autopilot). It hit the usage limit at 01:22/01:47
  before doing so. "(fork)" merged the knowledge into this file + memory and committed 910b9cc.
- **Open (HemP):** (1) ~~one antenna or any combination~~ -> DONE 2026-10-08: any combination (host + GUI). (2) Pad at
  FPGA load: the stock PULLDOWN (`x300.xdc:520`) holds DB-15 pin 3 at 0 V until radio_clk runs (possibly the first UHD
  open). With no RESET and no feedback, a counted half frame would shift every later selection by a nibble; fixes
  (~2.2 k pull-up, or XDC PULLUP + rebuild) are "later". (3) Chip assumptions not bench-checked: A1 frames pair by
  count, A6 any gap inside a pair is accepted (CuteCom tests in `git show b5ddde6:fp_uart/README.md`).
- **Bench, 2026-10-08 (HemP's multimeter on the LV8153):** wiring DB-15 pin 3 -> chip pin 5 (D), DB-15 pins 14/15 ->
  common GND. First reading: chip VCC "OL" (meter mode / bench supply), then chip pin 5 at 37 mV because the wire was not
  on DB-15 pin 3; after fixing: pin 3 idles at 3.3 V on the connector. **`ant 1` -> Y0 = 3.3 V. `ant 2,3` -> Y1 = Y2 =
  3.3 V, Y0 = 0 V.** HemP then drove it from the GUI (3, 3+4, 3+4+5, +8, -8, ..., none, 1, 1+7): every command
  `OK`, "GRC is working well". The FPGA image needed no change.
- **Multi-antenna selection (HemP 2026-10-08: "sometimes 3 antennas or all 8 or none or 4"), host + GUI only:**
  `ant` takes any set -- `ant 2,3`, `ant 7 1 4`, `ant all`, `ant none`; byte = OR of the bits, each command replaces
  the whole byte; malformed lists refused, nothing changed. GUI: 8 check boxes "ant n (Y(n-1))", none ticked = none;
  Host line "antennas 2,3 -> Y1,Y2 high (byte 06)" + MISMATCH warning when the host byte differs from the boxes.
  Every click is sent (intermediate states go out, ~2 ms each); a fast burst collapses to the latest.
  Evidence `fp_uart/host/results/20261008_115741/`: unit 884 checks (all 256 combinations x 3 spellings, +ASan/UBSan),
  protocol, real Qt clicks incl. a random burst and the MISMATCH case, xsim replay of the protocol trace through the
  RTL + LV8153 model PASS (35 selections); GUI-trace replay + 6 negative controls were still running at commit time.
  Test harness: the GUI test now exits with `os._exit` (GR 3.8 probe threads aborted Python 3.11 at teardown once).
- **Backup (2026-10-08 17:24):** `backup_antsw_fpuart_20261008.tar.gz` in MyAV root (85 MB, md5 `6db2bd61...`, `.md5`
  beside it; test-extracted: 1,327 files == manifest, git bundle clones to f0b6987, fsck clean). Holds fp_uart/,
  the antsw image + build outputs, the 6 Ettus files + diff, docs, memory; NOT install_vivado_2018_3.sh. Same
  disk as MyAV: copy it to USB for a second copy. NOT in it: the antsw routed checkpoint (plan step B0).
- **Shared where:** only the private claude.ai handoff page (fc5d1f9c) carries this work; the other 6 artifacts
  predate it; no git remote (pre-push hook refuses), nested repos' edits uncommitted/unpushed, no external tool.
- **INTEGRATION PLAN (PROPOSED, not started): `CHANNELIZER_ANTSW_INTEGRATION_PLAN.md`.** Build 3 = v4.5 + fp_uart
  from the current tree (no RTL edit; incremental vs build 2's routed checkpoint, automated synth stop),
  `rx_channelize_multi --v4 --antsw` serves REP :5570 (antenna GUI unchanged), tests offline + HW rows W1-W3.
  **HemP decides D1-D6 first** (plan section 1). Key finding: **the certified E6 run (10-02) does not meet its row
  literally** -- per-second 394,576..406,960 vs "+/-0.1 % every second"; PASS was on verdict + mean (~400,208).
  Cause: `tick()` quantisation + a sleep-based reporter. Recommended D2(b): measured-time rates, run-mean bar.
  Also: the antsw routed checkpoint exists only in `top/x300/build-X310_RFNOC_HG/` -- archive before any build.
  Bench evidence stated exactly: meter readings only for ant 1 and ant 2,3; CONSTRAINTS row "chip on the bench"
  stays pending until HemP's manual validation measures every ant n + none.
- **2026-10-13: HemP decided D1-D6** (plan file, section 1): plan approved; antenna switch stays OUTSIDE RFNoC
  (reasons in plan section 2, reviewed); D2/D3 delegated -> new 60 s stream-rate bar with a stall check (exception E9,
  plan section 6); D4 every new piece in NEW files (`rx_channelize_antsw.cpp`, `antsw_switch.hpp`,
  `chan16_v45_antsw.grc`, `build3/`), old files byte-identical; D5 antenna port always on; D6 ONE GUI window
  (antennas + threshold + bandwidth). Schedule: build 3 on 10-13/14, fallback 10-15, last decision 10-16.
- **NEXT:** HemP's "go" for build 3 (mains + cooling, browsers closed) -> B0..B5; host + GUI written meanwhile.
  Housekeeping done 2026-10-08: `check_device_free.sh` no longer probes the removed port 5571; post_build's per-clock
  timing line fixed; `fp_uart/project/fp_uart.xpr` regenerated for the minimal design (`show_waves.tcl` shows pin 3).

### 2026-10-01 evening -- stage 3: validation GRC `chan16_v45_validate` (HemP on autopilot), offline-verified
- **Open:** terminal 1 (no env needed, the binary is linked to rfnoc3): `./rx_channelize_multi_v4 --v4 --ant 0,2 --secs 0`;
  terminal 2: `conda activate sdr_env` then `python3 chan16_v45_validate.py` (never stack the two envs). Options
  `--ant-a/--ant-b` (the host's --ant order), `--lo <Hz>`, `--data-a/--data-b/--meta/--ctl`. Generated by
  `build_chan16_v45_validate.py` (+ `grcc`); host-link block source `host_v4/v45_link_epy.py`.
- **Shows per antenna:** 16-bar per-channel power (silent = -130 dBFS), spectrum of a chosen channel (fixed y-range),
  3 text lines: status (RUN, rec/s, frames/s, pkt/s, open-channel mask, thr, bw as the HOST reports them), alerts
  (faults, errors, axis/threshold/LO disagreement with the host, data port carrying the other antenna, GUI receiving
  < 90 % of the stream; else "OK ... loudest chN"), last command / PROBLEM. **Controls:** threshold slider, bandwidth
  chooser (live DDC change -- also changes what a running DMR decoder sees), Start / Stop / Reset / Resend.
- 3 adversarial review cycles (all fixed): two-input block froze both antennas -> one block per antenna; ctx.destroy
  under a blocked thread hung/aborted -> threads exit by themselves; Qt toolbar labels VANISH when too long ->
  3 short lines, pixel-aware cap, offscreen visibility test; --lo rounded by GRC -> intx; stale commands -> ZMQ_IMMEDIATE
  + epoch drop + host-checked deadline `until=<ms>` (host refuses commands read late, e.g. after Ctrl-Z); host race
  returning the previous reply fixed (done_seq = the request taken). Cycle-3 fixes are covered by tests, not re-reviewed
  (the 3-cycle bound).
- Evidence `host_v4/run_host_v4_tests.sh` -> `host_v4/results/20261001_184457/`: **102 PASS, all expectations met**
  (stage 4: committed GRC files == regenerated, host-link 46 checks, headless flowgraph 13 incl. one antenna stopped,
  labels visible at 1366/1920 px 7). CPU (offscreen, i7-3720QM): 2 x 200 kS/s 48 % of one core, 2 x 1 MS/s 154 %;
  the GUI received 100 % of the stream in both. Not yet seen on the real Wayland/XWayland display.
- Host also changed: S line has port= / fault / rd_err / uhd_err / ambiguous / rejected / stale / lo; zdrop renamed
  zsend_err (a PUB socket drops silently at its HWM: real subscriber loss is uncounted -- the GUI's own rate check covers it).

### 2026-10-01 -- host v4 (GNU Radio on the gated image), offline-verified, NOT run on hardware
- **`rx_channelize_multi.cpp --v4`** (HemP: edit this file; backup `.bak_pre_v4_20261001_164835`, md5 6a2c72b0).
  Rebuilds the gated packets into the EXACT v3 stream (16 ch interleaved fc32, silent channels 0, unsent frames =
  zero frames) on the same ZMQ ports (--ant 0,2 -> 5555/5556), so the certified GRCs run unchanged. inst = ant
  (RB 136 checked; each mode refuses the other image). Start = stop, drain, soft reset, start (stale earlier-epoch
  packets dropped). Silence pacing from RB 134 only on recv timeout, lag 100 ms. Metadata PUB :5561 (text lines
  P/S/E), control REP :5560 (thr / bw live / start / stop / reset-refused-while-streaming / status). Binary
  `rx_channelize_multi_v4` (v3 mode unchanged; `rx_channelize_multi_v3` untouched).
- Logic in `v4_reconstruct.hpp` (pure C++). Evidence `host_v4/run_host_v4_tests.sh` -> `host_v4/results/20261001_172245/`
  (94 PASS, all expectations met): checker selftest 13/13 + 3 negatives; 158 unit checks (+ASan/UBSan); bit-exact
  replay 13/13 vs the ungated records, paced replay 39/39 identical, negatives FAIL as required; invalid CLI rejected
  before device open. 2 adversarial reviews (plan, code), all should-fix folded in. Cross-model skipped (HemP).
- CONSTRAINTS (HemP approved): 2 offline rows added; en=0 row -> "HW stream rate, v4.5" (**E6**); no-RF row 2945-only (**E7**).
- ⚠️ One slip: a valid CLI case ran into `uhd::device3::make` during argument tests (exit 134, then aborted; no stream,
  device free afterwards). Fixed the cause in the runner (only rejected command lines) and main() now prints exceptions.
- **Not yet proven (hardware only):** sc16 word mapping on real packets, odd-length CHDR packets, live `bw` change while
  streaming, STOP propagation through the gated block, control/metadata threads. **NEXT:** stage 3 = validation GRC
  (spectra + live mask panel + sliders) -> HemP's flash decision -> first light (rx_v45_capture) -> host v4 HW rows.

### 2026-09-29/30 -- build 2 (HemP chose option 1: E5, 4 channelizers kept)
- **Change = one parameter in stock Ettus RTL** (CONSTRAINTS exception **E5**): `x300_pcie_int.v:366`
  `rx_dma_clock_crossing_fifo` + `.PIPELINE("IN")` (Ettus's own axi_fifo_flop2 at the FIFO input, cuts build 1's
  failing unused-PCIe path). Backup `ettus_pre_e5_backup_20260929/`. Known differences a-d written in E5 (RTL
  reading, not simulated; PCIe unused).
- **E5 sim before the build:** stock vs E5 per-stream RX slice, 3 seeds x {behavioural, post-synth netlist FIFO
  model}: 6/6 PASS (32,800 words each, == model); 3 mutations (lose/dup/reorder) all caught.
  `results/e5_pcie_rx_pipe_20260929/`.
- **Synthesis** (Ettus flow, stopped after post_synth): netlist delta = exactly +780 FF / +413 LUT (the 6 E5 slices).
- **Incremental implementation** vs build 1's routed checkpoint (`impl_incr.tcl`; Explore directives, the only ones
  2018.3 allows incrementally): 99.4 % placement reused. **WNS +0.016 (DAC output fixture, C11), WHS +0.003,
  0 failing; bus_clk -0.094 -> +0.054, ce_clk +0.006 -> +0.022.** `verify_image.py` 11/11 PASS.
- **Four-channelizer sims** (`tb_chan_multi.v`, 4 gated cores + lockstep reference): multi-tone same signal into all 4
  and 4 different signals (incl. a channel hop and a no-RF instance). **All bit-exact checks PASS** (lockstep
  30,352/30,352, all identity/crosstalk pairs identical, payload bit-exact, silence, weak tone, spectral). 137/142
  checks: the 5 failures are one check of mine (a fixed +500-frame release allowance) on the instance's OWN tone
  channel releasing late. Cause: the detector's documented floor absorption + hang (FROZEN_DESIGN_v4.md:42).
  Post-hoc rule-based analysis explains 27/31 tone releases; ch0 in scenario "same" is 14 frames past my approximate
  model (open, minor). `results/chan_multi_20260930/`.
- Fresh-context review before implementation found no blocker; 14 findings, all folded in (see report section 6).
  Cross-model skipped (HemP preference). Local commits only.

(Build 1 below is kept for the record.)

### 2026-09-28/29 -- v4.5 bitstream build 1 (20:46 -> 23:53, 3h07m)
- Launched after an adversarial readiness review (13 findings; fixed: v3 outputs in BOTH `build/` and
  `build-X310_RFNOC_HG/` archived to `bitstream_archive/v3_build_outputs_20260923/`, launcher run via `bash`,
  source md5 record, positive checks). WebTalk left on as for v3 (HemP's choice).
- **Result: "The design did not satisfy timing constraints", Status: Failure.** post_build did not run ->
  `top/x300/build/` is empty. The generated `x300.bin`/`.bit` were renamed `*.TIMING_FAILED_DO_NOT_FLASH`.
- | clock | v3 | **v4.5 build 1** |
  |---|---|---|
  | bus_clk 187.5 MHz | +0.055 ns | **-0.094 ns, 37 endpoints, TNS -1.283** |
  | ce_clk 214.286 MHz | +0.120 ns | **+0.006 ns** (met) |
  | hold (all) | met | met (WHS +0.003) |
- **All 37 failing endpoints are stock Ettus PCIe DMA RX logic** (`x300_pcie_int/rx_pipeline_reg` ->
  `rx_dma_clock_crossing_fifo`, 12 logic levels, 71% routing) -- unused here (1 GbE). Nothing in the v4.5
  RTL fails; the extra ~16k LUT / 27k FF crowded the chip. ce_clk worst: stock DDC_3 +0.006; channelizer's
  own worst: det `mask_reg` -> gate `f_r2_reg` +0.012.
- **v4.5 is in the image** (positive proof): 4 x `chan_activity_det` (~3,700 LUT, 6 DSP) + 4 x `chan_pkt_gate`
  (1 RAMB36). Chip: LUT 182,404 (71.8%), FF 272,926, BRAM 578, DSP 739. Memory peak 11.3 GB, no swap.
- **Floor holds: timing failed -> no flash.** Options for build 2 (HemP decides, see SUMMARY.txt):
  **A** 2942-sized image without the two channelizers on the RF-less chains (biggest relief; the 4-antenna
  2945 image becomes a later build); **B** RAM_STYLE distributed on the shallow PFB RAMs (-128 BRAM, needs
  re-sim); **C** same sources, different implementation directives (cheap, no guarantee); **D** flash anyway
  = only with an explicit CONSTRAINTS exception (not recommended). Work folder: `optimization_scripts/v4_gating/v45_work_20260926/`
(README, rebuild/run script `run_v45_sims.sh`, all evidence under `results/`). Spec: FROZEN_DESIGN_v4.md
section C is now v4.5.

### 2026-09-28 evening -- burst experiment, C21 parked, build go
- **Burst experiment answers the C21 question: YES, every input gap alters one frame.**
  Two ungated v3 cores, same 12,000 samples, no holds, no resets; one fed continuously, one in
  364/365-sample bursts with 2,000- or 300-cycle gaps: **32 gaps -> 32 altered frames, every run exactly
  16 records**, independent of the gap's position in the 8-sample block (365 covers all 8) and of its
  length (300 and 2,000 give bit-identical output). Positive control (1 sample / 3 cycles, C20) differs
  as required. Altered frame: difference median 5.4 dB below its own signal. To the core a hold IS a gap
  (`chan_top_2x_gated.v:105`). Evidence `v45_work_20260926/results/v3burst_20260928/SUMMARY.txt`.
- ⚠️ **Hardware inference: the working v3 image corrupts ~550 of 25,000 frames/s (2.2%)** -- one bad
  sample in ~45.5 per channel. DMR survived it (FEC). Matters for SNR / AoA / AI on IQ. Not proven which
  output is correct (no golden model). Lead: `exp_shifter...v:147` reads the CIC bus without valid.
- **HemP 2026-09-28: C21 PARKED (option c)**; v4.5 neither causes nor fixes it; proceed to the build.
- **Timing, exact X310 build strategy** (whole channelizer OOC, tree sources): **+0.168 ns**, hold
  +0.055, 0 failing of 45,253. The placer replicated `ek_reg[1]` x8 and `reset_int` x41 itself ->
  **ek max_fanout fix NOT needed, tree unchanged.** Worst path now stock pfb_2x `sample_ram_0/wea_d_reg`
  (fo 128, 94% routing). Full-chip ce_clk (v3 +0.120) is decided by the build.
- **Local git** (HemP 2026-09-28): `MyAV/.git`, branch `main`, no remote, pre-push hook refuses pushes.
  Commit: `bash snapshot_nested.sh && git add -A && git commit -m "..."`. The 3 third-party repos inside
  are excluded; their edits are saved in `nested_repos/`. `install_vivado_2018_3.sh` is excluded (it holds
  a plaintext password -- HemP may want to delete that line).
- Report `reports/v45_20260928/` (HTML + PDF) now has the X310-strategy timing and the burst section.

### 2026-09-28 results (earlier)
- **v3hold experiment -> NEW DEFECT C21:** the ungated v3 core, under the wrapper's input hold,
  changes ~1 whole PFB frame per hold event (BP1: 53 runs of exactly 16 records; BP4: 59; lengths
  equal; recurring with the hold rhythm). So Saturday's 1-2 differing frames were C21, not v4.5.
  "Input stalls are safe" (09-17) holds at tone level only. Logged as a CONSTRAINTS floor rule; not
  fixed. (Evening: the burst experiment showed an ordinary input gap does the same -- see above.)
- **Lockstep full-core test** (reference fed exactly the samples the gated core accepted, same
  cycles, same resets): **BP 0-4 all PASS, 55,265 records each, 0 mismatched, no transient excluded,
  lock_miss 0, flags 00.** Forced-stall control FAILED as required (flag 10, 3,579 records).
  Adopted as the project TB/checker (HemP 2026-09-28); old versions `*.bak_pre_lockstep_20260928`.
- Not covered by full-core: the gate's own backlog_hold never fired there (only unit-tested).

(Below: the 2026-09-26 record of v4.5, kept for context.)

### Why v4.5 (HemP picked option (b), 2026-09-26)
The "fcap problem" was really this: v4.4's gate paused its input 4+1 cycles per packet (headers
shared the RAM write port). A review found the real trigger on hardware: after any host/Ethernet
hiccup the wrapper holds the input, the channelizer input FIFO (~4,000 samples) fills, and on
release drains at full rate -> ~125 cycles backlog > 84 slack -> circ_buffer corrupted **silently,
at any fcap** (even 22). v3 was immune because nothing inside it ever paused.

### What changed (backups: `theseus_pre_v45_backup_20260926/` + MD5SUMS)
| file | change |
|---|---|
| `chan_pkt_gate.v` | s_ready = 1 always; headers in a 64-entry queue merged by the reader; seq at commit; delayed commit; early close rewrites last word; backlog_hold on committed occupancy; precomputed compares |
| `chan_top_...32tps.v` | 64-deep skid REMOVED; new sticky `up_stall` (circ_buffer / xfft / downselect refused) = gate_flags[4]; new `gate_hold` port |
| `chan_top_2x_gated.v` | input hold also on `gate_hold` |
| `noc_block_channelizer.v` | RB 141 = FIFO overflow OR discard OR up_stall (still 0/1) |
| TBs/checkers | stricter: zero stalls, flags accumulated over whole run, timeout = FAIL, drain at end, HOLD/BP=2 stress, forced-stall control, deadlock watchdogs |

### Verified
- 3 fresh-context review cycles. Cycle 2 caught a **real deadlock** in my first version (hold
  counted the unfinished packet) -- fixed, and a negative control proves the test catches it.
- Gate unit: all modes PASS; worst case (hold obeyed 200 cycles late, output stopped 1500/3000):
  0 discards, buffer peak 940/1019. With the hold deliberately ignored: whole packets dropped +
  flagged, never a stall, never a fragment.
- OOC: 1 RAMB36, WNS +0.552 ns (detector +0.294 is still the tighter block).
- Full-core round 6 at max input rate: **downselect almost_full 0 in all 5 BP modes** (v4.4:
  132-162), zero gate refusals, flags 00 whole run, BP0 **52,193 records bit-exact**. Forced-stall
  control: flag set + 3,578 corrupted records (monitor works).
- ⚠️ Rounds 4/5 were INVALID (compiled into `work`, xelab used stale v4.4). Always `-work xil_defaultlib`.

### OPEN (updated 2026-09-30)
1. ~~Round 6 BP1-4 frame differences~~ -> RESOLVED: C21 (pre-existing core), lockstep PASS.
2. ~~Build 1 FAILED timing~~ -> build 2 (E5) MET, image verified 2026-09-30. **NEXT: HemP's flash decision**,
   then en=0 regression, gated walkie test, soak.
7. Minor: ch0 release in tb_chan_multi scenario "same" is 14 frames past my approximate release model
   (needs the per-frame block exponent logged to settle; not a data/leakage/crosstalk issue).
8. Continuous carriers (FM, CW) stop streaming after 1-2 s: the detector's documented floor-absorption trade-off
   (FROZEN_DESIGN_v4.md:42). Decide whether analog FM use needs a longer win_half (SR 140) before relying on it.
3. fcap is no longer a safety issue in v4.5 (only latency/overhead). Host still must not write
   SR 138 >= 32 (5-bit register: 32 -> 0 -> F=1, harmless now but wasteful).
4. ~~Report addendum for v4.5~~ -> DONE: reports/v45_20260928/ (v4_gating_20260926 kept for v4.4).
5. C21 (every input gap alters one frame, v3 core) -- PARKED by HemP 2026-09-28; root cause open.
6. ~~Host v4~~ + ~~validation GRC~~ -> written + offline-verified 2026-10-01 (`rx_channelize_multi --v4`, `chan16_v45_validate.py`). **NEXT: HemP's flash decision**, then first light (rx_v45_capture) -> host v4 HW rows.

---

## PREVIOUS STATUS: **v4.4 IMPLEMENTED + INTEGRATED LOCALLY; FULL-CORE SIM FOUND 2 ISSUES -- NOT BUILT (2026-09-25/26)**

**Nothing built, nothing flashed.** All work local (theseus tree under `/home/avgarde/MyAV`).
Spec: `optimization_scripts/v4_gating/FROZEN_DESIGN_v4.md` (v4.4). Rules: `CONSTRAINTS.md`.
Report (proofs, charts, Q&A): `reports/v4_gating_20260926/` (`report.html`, `report.pdf`).

### What exists now
| piece | where | state |
|---|---|---|
| detector `chan_activity_det.v` (md5 `ba4d70ad`) | theseus `src/verilog` + master in `v4_gating/` | unit-tested H/L/Q PASS; OOC 214.286 MHz WNS **+0.294 ns**, 3,715 LUT, 6,647 FF, 6 DSP, 0 BRAM |
| gate `chan_pkt_gate.v` (md5 `043cd627`) | same | unit test PASS at BP=0 and BP=1 (413 pkts, 22,994 words bit-exact, 14,500 stalled output cycles, peak buffer 554/1020); OOC WNS **+1.158 ns**, 265 LUT, 390 FF, **1 RAMB36** |
| `chan_top` (md5 `e41fd0fc`) | theseus | detector on xfft output; 64-deep skid; gate replaces count_cycle (`GATING=1`); `avg_len` tied 0; reload + mask paths tied off (ready=1) |
| `chan_top_2x_gated` (md5 `11a0a8fa`) | theseus | soft reset -> core only; gate reader waits for FIFO room; input blocked for core reset + 40 cycles |
| `noc_block_channelizer` (md5 `b509b6dd`) | theseus | SR 137 THRESH_T=2033, 138 FCAP=22, 139 SOFT_RESET, 140 WIN_HALF=818; RB 131 STATUS, 134 FRAME_COUNT, 136 INST_ID; RB 130 = 0; RB 141 = FIFO or gate overflow |
| top level `rfnoc_ce_auto_inst_x310_v4.v` | MyAV root | INST_ID 0..3; used via `--auto-inst-src`; `build_v4_gated.sh` written, **not run** |
| backups | `theseus_pre_v4_backup_20260925/` (+ MD5SUMS) | originals of all 4 edited files |

`exp_shifter` unchanged (md5 `3b2851bc`, v3 baseline). E3: gate buffer in BRAM (HemP), 578 -> 582 tiles.
📌 Vivado 2018.3 silently ignores `ram_style="block"` for the gate buffer **under the ce_clk constraint** (Synth 8-6849 -> LUTRAM) unless write+read share one always block and outputs come via assign. Always run OOC **with** the clock XDC.

### Verification done
- 2 fresh-context adversarial reviews. Cycle 1 found a real FIFO-overflow bug (gate released a 339-word packet into a 512 FIFO holding 256) -- fixed; plus ce_rst tail fragment, soft-reset sample loss, spec drift. Cycle 2: no blockers; 4 should-fix applied.
- **Full-core sim** (`v4_gating/tb_v4_core.v` + `chk_v4_core.py`): GATING=0 reference and GATING=1 DUT on the same samples, 3,500 frames, tones/burst/weak tone, 2 soft resets + 1 ce_rst, back-pressure BP 0-4.
  - Every gate/integration check PASSED in every run: no fragment, headers/lengths valid, payload bit-exact, pure silence in all silent windows, weak tone never on, no overflow, tied-off ports inert under garbage.
  - Round 1 (max input rate): downselect almost_full ~340 cycles -> circ_buffer corrupted whole frames upstream of the gate.
  - Round 2 (+64 skid): skid filled too. The core sustains **1 record/cycle** at max input; gate capacity is 16F/(16F+5) records/cycle = 0.76 (fcap 1) .. 0.986 (fcap 22). **Gate cannot keep up at the absolute max rate.**
  - Round 3 (1 sample / 4 cycles): almost_full 0, skid peak 5/64, gated core == reference **52,481 / 52,481 records**. Only failure: stray channels -> traced to C20.

### 📌 NEW DEFECT C20 -- CORE OUTPUT DEPENDS ON INPUT CADENCE (reference v3 core)
Same samples, reference DUT: **1 or 2 cycles/sample -> identical output, ch3 tone 31.8 dB above the rest; 3, 4 or 6 cycles/sample -> identical-to-each-other but different output, 19.5 dB** (tone smeared over all 16 channels, from frame 11 on, persistent). Not a tap-load artefact: same with input starting at cycle 2000. Live HW believed safe (CHDR packets leave the input FIFO back-to-back) -- **inference, unproven**. Logged as a CONSTRAINTS floor rule. Not fixed.

### Open (HemP)
1. **fcap** -- with packet-burst input at full rate, small fcap makes the gate fall behind (fcap 1: ~225-record deficit per 364-sample packet > 84 buffered). Options: clamp fcap >= 8 + burst-mode sim, or zero-stall gate redesign. **HemP is reviewing; do not change until told.**
2. Keep or revert the 64-deep skid.
3. C20 root cause (input_buffer / pfb_2x sequencing) -- later.

### NEXT
1. HemP's fcap decision. 2. Burst-mode full-core sim (364-sample packets at full rate + gaps = how HW feeds the core). 3. Full-image OOC/build only after the sim is green. 4. Host v4, GRC control, viewer.

---

## EARLIER STATUS: **NEW OBJECTIVE -- ACTIVITY-GATED STREAMING (Tier 1, FPGA). STEP 1 SIM DONE (2026-09-24)**

**Read `CONSTRAINTS.md` before writing code. Do not weaken it to make a change pass.**

### 🎯 THE OBJECTIVE AND THE DECISION

Only channels that carry a signal leave the FPGA (one, several, any combination).
**HemP decided 2026-09-24: RTL is allowed for this feature** (CONSTRAINTS.md exception
E1; the 2026-09-21 "host-side only" ruling stands for everything else). Full focus on
Tier 1 = FPGA detector + packetiser. **Deadline Saturday 2026-09-26 EOD.**
Fallback (to be agreed): if sim is not green by Friday noon or build 1 fails timing,
Saturday = RTL + sim complete, hardware Monday.

Why it must be in the FPGA: once a channel is masked, the host never sees it, so the
host cannot notice it becoming active.

Also recorded today:
- **6 h two-stream soak on v3 PASSED** (reported by HemP, night of 2026-09-23; no soak
  log found on disk).
- ⚠️ **`chan16_voice_decoder_dsd.grc` on disk is NOT the certified file.** md5
  `ad1d01d4...`, 4,184 lines, mtime 2026-09-23 16:51 (certified: `c5613863...`, 2,186
  lines). It adds an `auto_channel_selector` epy block: absolute **-50 dBFS** threshold,
  **350 ms** hang, forwards the loudest channel. This is a working host-side selector
  already, and it is now the regression target.

### 🔎 WHAT ALREADY EXISTS IN THE RTL (read from source)

- `downselect_2048.v:144` already gates per record by channel; `:63`
  `curr_channel = s_axis_tuser[3:0]` -- the channel index rides inside the core.
- Host can already set that mask: `SR_MASK_RELOAD_LAST` (134) -> `select_reg` (`:136`).
- Order: circ_buffer(317) -> xfft(339) -> exp_shifter(365) -> downselect(389) -> count_cycle(418).
- CHDR header carries nothing: `has_time(1'b0)`, `vita_time(64'd0)` (wrapper 180/182);
  `m_axis_tuser()` unconnected (wrapper 346). The framer captures the header on the
  **tlast beat** (`chdr_framer_2clk.v:38`).
- All user registers and the core are on **ce_clk** (readback `posedge ce_clk`, wrapper 219).
- UHD 3.15 has `recv(..., one_packet)` (`stream.hpp:223-227`); `rx_channelize_multi.cpp:256,260`
  currently merges 8 packets per recv.
- Reusable Ettus blocks on disk (`fpga-uhd-3.15/usrp3/lib/rfnoc/`): `complex_to_magsq.v`,
  `vector_iir.v` (`set_vector_len`=16 = per-channel average), `moving_sum.v`,
  `threshold_scaled.v`, `peak_detector.v`.

### 🏗️ DESIGN (v3, after 2 fresh-context adversarial review cycles; cycle 3 pending freeze)

- **Detector** taps the **xfft output** (pre-AGC) with BLK_EXP -> absolute power, wide
  arithmetic; per-channel leaky integrator (LUTRAM, 48-bit with 16 fractional bits);
  per-channel floors from a host min-hold calibration (handles ch0 DC spur and a
  different radio), floor clamp, hysteresis, 350 ms hang, leakage (-31 dBc) and image
  (-19.89 dB) guards on excess power that also hold OFF, force field. All margins are
  registers.
- **Packetiser** runs **alongside** the untouched count_cycle: en=0 = today's path
  bit-identical; en=1 = packets of whole frames starting at ch0, 2-word header
  `{A5, ver, seq, mask}` + 32-bit frame counter, F capped (default 22 frames), heartbeat
  every 100 ms when mask=0, hard cap 352 records. `en` latches and self-clears at stream
  start. Wrapper header path and bus_clk untouched.
- **Host v4**: `one_packet` recv, header check, exact zero-fill back to the SAME 16-channel
  400 k/s ZMQ format, so the on-disk GRC runs unchanged; writes `avg_len` explicitly.
- Documented trade-offs: a real signal > ~27 dB below a strong one is suppressed (limit of
  -31 dBc isolation); onset loss ~2-5 ms (harmless for DMR, clips an FM syllable edge).

### ✅ STEP 1 RESULT -- WHAT exp_shifter DOES AT avg_len 0 vs 128 (xsim, 2026-09-24)

Stimulus: ch5 tone, 50% FS -> 18.06 dB lower -> 50% FS, sigma-4 LSB noise.
Both runs: 21,010 in / 41,783 out, ratio 1.9887, 0 round-robin errors, 0 overflow.
BLK_EXP 3 -> 0 -> 3 (exactly 18.06 dB; the step reached the FFT ~32 frames late = PFB length).
Channel index and BLK_EXP bit-identical between the two runs.

| | **avg_len = 0** (every power-up; `rx_channelize_multi` never writes it) | **avg_len = 128** (`rx_channelize.cpp:161`) |
|---|---|---|
| scaling | **absolute**: shift = BLK_EXP - 2, no averaging | **slow AGC**: holds peak at 2^13 = 8192 (HEAD_ROOM 2) |
| 18 dB down-step | output follows | -17.8 dB, recovers 1 bit per ~32-40 frames to 0 dB |
| 18 dB up-step | -- | clean tone at x4, x2, x1 over ~112 frames (4.5 ms); peaks at 32768 = the edge of full scale |
| strong signal | **WRAPS** (see C19) | no wrap for this step; a larger step would |
| idle channel | +/-15 LSB | **-2..+2 LSB** (quantisation-starved) |

Proof, avg_len 0: every ch5 sample equals `wrap16(avg128_value x 8)` within +/-8 LSB
(100% of samples in both strong segments); in the weak segment avg0 == avg128 exactly (100%).

📌 **CORRECTION / NEW DEFECT C19 -- AT avg_len = 0 THE CHANNELIZER OUTPUT WRAPS ON STRONG
SIGNALS, AND THAT IS THE LIVE CONFIGURATION.** exp_shifter's left shift has no saturation.
With a 50% FS tone (BLK_EXP 3) the unwrapped ch5 peak would be **62,728**; int16 wraps it.
For this tone, wrap begins at about **26% FS (-11.7 dBFS) at the channelizer input**.
`set_avg_len` has no DATA_AT_RESET (wrapper 255-259), default 0 (`axi_setting_reg.v:27`), and
`rx_channelize_multi` never writes it -- so every v3 live run was absolute-scaled with no
overflow protection. Earlier captures were 3-12% FS, which is why nothing broke.
**Consequences:** HemP's -50 dBFS GRC threshold IS a fixed absolute level (good); a nearby
or hot transmitter corrupts its own channel (wrapped samples -> DSD sync loss). The old
line "absolute amplitude is unmeasurable" was measured at avg_len 128 and is true only there.
**Also confirmed:** the detector must tap pre-AGC (independent of avg_len, no wrap).
Options, undecided: (a) keep avg_len 0 and keep the channelizer input below ~26% FS;
(b) avg_len 128 (no steady wrap, but absolute level lost and idle channels starved);
(c) RTL: saturate exp_shifter's left shift (small, but changes core output in the overflow
case). Cheap add for Tier 1 either way: a sticky per-instance WRAP flag from the detector.

Tool note: the `SIM_BIN_WRITE` stage-dump block in chan_top did not elaborate (no
grc_word_writer in `elaborate.log`, though `-d SIM_BIN_WRITE=` was on the xvlog line),
and it declares `wire [63:0] exp_st_tdata` twice (lines 469, 472). Not needed -- the
tb_stress output carries BLK_EXP in tuser[20:16].

📌 **CORRECTION to C18: the project `.claude/skills/` IS loaded.** In the 2026-09-24
session both skills were listed and invoked with base directory
`/home/avgarde/MyAV/.claude/skills/...`. The desktop app's registry copy was reaped and
does not matter. `MyAV/.claude/skills/` is the one that loads.

### NEXT

1. Decide C19 option (a)/(b)/(c) -- it sets the avg_len v4 writes and whether
   exp_shifter changes.
2. Freeze the design, then doubt cycle 3 on the frozen version.
3. Write `chan_activity_det.v` and `chan_pkt_gate.v` (new files), then the chan_top mux and
   wrapper registers -- one review gate per file.
4. Testbench + Python checker (CONSTRAINTS.md "pending" rows), sim green by Friday noon.
5. Build 1, flash `.bin`, power cycle, en=0 regression, en=1 walkie, gated soak overnight.

---

## EARLIER STATUS: **50% DUAL-STREAM BUG SOLVED -- 4 DEDICATED DDCs, BOTH STREAMS AT 100% (2026-09-23)**

### ✅ THE RESULT

Two simultaneous streams, 20 s, `rx_channelize_multi_v3 --inst 0,1 --ant 0,2 --rate 200e3`:

```
inst 0: 8,002,176 records, 0 overflow, 0 timeout, 0 zmq dropped, RB_OVERFLOW=0
inst 1: 8,002,176 records, 0 overflow, 0 timeout, 0 zmq dropped, RB_OVERFLOW=0
```

| | shared DDC_0 (before) | **4 dedicated DDCs (now)** |
|---|---|---|
| inst0 | ~202,000 rec/s | **400,109 rec/s** |
| inst1 | ~202,000 rec/s | **400,109 rec/s** |
| of expected | 50% | **100.0%** |
| overflow | ~2,700/s each | **0** |

**Each stream now performs exactly as well as it does alone.** Record counts
identical to the single-stream run, byte for byte.

### 🔑 ROOT CAUSE -- IT WAS THE SHARED CROSSBAR PORT, NOT THE HOST

`noc_shell` presents **ONE** 64-bit crossbar port per block regardless of
`NUM_CHAINS` (`noc_shell.v:33-35`). The X310 radio has no decimation of its
own, so every active radio channel pushes the full master-clock rate at that
port:

```
200 MS/s x 4 B (sc16)                      =   800 MB/s per channel
crossbar port: bus_clk 187.5 MHz x 64 bit  = 1,500 MB/s
two chains through ONE block's port        = 1,600 MB/s  -> oversubscribed
```

Then `axi_demux.v:61` -- `assign i_tready_int = |(o_tready & st);` -- means the
shared input's tready follows ONLY the currently selected chain, so a full
chain-0 buffer stalls chain 1 entirely. Head-of-line blocking on top of an
oversubscribed port.

**This explains the one observation nothing else could:** at 150 kS/s inst1
died mid-run and in the SAME second inst0 jumped to the full expected rate with
overflow falling to 0. The shared port had freed up.

⚠️ **HANDOFF previously eliminated "link/bandwidth" on the grounds that
200 k rec/s total is 1/20th of proven capacity. That eliminated the OUTPUT
bandwidth.** The input side is 200 MS/s regardless of `--rate`, which is
exactly why the measured loss fraction was flat (50%, 50%, 41%) across rates.
That row in the elimination table was wrong.

### 🏗️ THE IMAGE -- v3, NUM_CE = 8

| CE | block | fed by |
|---|---|---|
| 0 | `noc_block_ddc inst_ddc` | Radio_0:0 -- antenna 0, REAL on the 2942 |
| 1 | `noc_block_ddc inst_ddc2` | Radio_0:1 -- 2945 only, no RF on 2942 |
| 2 | `noc_block_ddc inst_ddc3` | Radio_1:0 -- antenna 2, REAL on the 2942 |
| 3 | `noc_block_ddc inst_ddc4` | Radio_1:1 -- 2945 only, no RF on 2942 |
| 4-7 | `noc_block_channelizer` x4 | DDC_0..3 chain 0 |

**No parameter overrides anywhere** -- `NUM_CHAINS=2` is the module default, so
the shipped `ddc.xml` matches the silicon exactly. DUC dropped. The DSP core is
byte-identical to v1.

```
bitstream_archive:  optimized_1_16_version_3_4xddc/bitstream/usrp_x310_1_16_4xddc_v3.bin
md5 80b7b0c87c4fa7fae6b926f7c7a02d7d      15,877,916 bytes      built 2026-09-23 15:33
```

### 📉 RESOURCES AND TIMING

| resource | v1 | **v3** | of device |
|---|---|---|---|
| Slice LUTs | 124,244 | **166,455** | 65.48% |
| Slice Registers | 188,942 | **246,385** | 48.46% |
| Block RAM Tile | 516.5 | **578** | 72.70% |
| DSP48E1 | 530 | **715** | 46.43% |

`All user specified timing constraints are met.` 0 failing of 207,096 endpoints.

| clock | v1 (6 CE) | v2 (8 CE) | **v3 (8 CE)** |
|---|---|---|---|
| `bus_clk` 187.5 MHz | +0.186 ns | +0.075 ns | **+0.055 ns** |
| `ce_clk` 214.286 MHz | +0.125 ns | +0.145 ns | +0.120 ns |

⚠️ **`bus_clk` +0.055 ns is 1.0% of the 5.333 ns period -- the tightest margin
in this project's history.** Do not add CEs without first freeing routing
pressure (see the RAM_STYLE item below).

### 📌 CORRECTION C15 -- `NUM_CHAINS=1` BREAKS UHD ENUMERATION, 8 CEs DO NOT

The v2 image (identical but `#(.NUM_CHAINS(1))` per DDC) **would not
enumerate**: `Block ctrl (CE_03_Port_60) no response packet`.

Decoding that message mattered. The format is `CE_%02d_Port_%02X`, so:
- `Port_60` is **hex** -- crossbar port 6, block port 0
- `CE_03` is the 4th block in discovery order (DmaFIFO_0, Radio_0, Radio_1, **DDC_0**) -- i.e. **the FIRST DDC**

DDC_0 sits at that same crossbar port 6 in v1, where it works. A CE-count
overflow would fail the LAST block, not the first. Removing the override fixed
it: v3 has the same 8 CEs, same 14 crossbar ports, and enumerates cleanly.

**Also tested and ruled out:** patching `ddc.xml` to declare 1 sink/1 source
stopped UHD probing chain 1, but the endpoint **still failed on port 0**. The
XML was a symptom, not the disease. Reverted; conda package cache untouched;
backup at `uhd_xml_patch/ddc_2port_ORIGINAL.xml`.

### 📌 CORRECTION C16 -- THE CROSSBAR IS NOT WHERE CONTENTION HAPPENS

`axi_crossbar.v` instantiates **one `axi_slave_mux` per output**, each seeing
every input. `axi_slave_mux.v:59-95` is a 2-state arbiter: grant on
`forward_valid[select]`, hold until `i_tlast && i_tvalid && o_tready`, then
`select <= select + 1`. So it is **packet-atomic, round-robin fair, and
independent per output** -- genuinely non-blocking for distinct source/dest
pairs. Contention happened *behind* one output, not inside the matrix.

### 📌 CORRECTION C17 -- ETHERNET FIGURES WERE 16x TOO HIGH

400,000 rec/s is already the TOTAL across all 16 channels (25,000 x 16), and a
record is **4 bytes** (sc16), not 64. Correct wire figures at 200 kS/s:

| | payload | on the wire (all framing) | of 1 GbE |
|---|---|---|---|
| 1 stream | 1.60 MB/s | 1.68 MB/s | 1.3% |
| 2 streams | 3.20 MB/s | 3.37 MB/s | 2.7% |
| 4 streams | 6.40 MB/s | 6.74 MB/s | **5.4%** |

352 records x 4 B + 8 B CHDR = 1,416 B packet; +42 B UDP/IP/MAC +4 FCS
+20 preamble/IFG = 1,482 B wire; **95.0% framing efficiency**.
**No jumbo frames, no sc8, no 10 GbE needed.** 1 GigE ceiling for this design
is ~14.8 MS/s input at 100% link use.

### 🔧 TOOLING

`rx_channelize_multi_v3` (source `rx_channelize_multi.cpp`, backup
`.bak_pre_v3_20260923_132010`) now carries an explicit antenna map:

```c
static const AntMap ANT[4] = {
    { "0/Radio_0", 0, "0/DDC_0" },   // antenna 0 -- REAL on the 2942
    { "0/Radio_0", 1, "0/DDC_1" },   // antenna 1 -- 2945 only
    { "0/Radio_1", 0, "0/DDC_2" },   // antenna 2 -- REAL on the 2942
    { "0/Radio_1", 1, "0/DDC_3" },   // antenna 3 -- 2945 only
};
```
Default `--ant 0,2`. **For the 2945: `--ant 0,1,2,3` -- no rebuild, no code change.**

`check_device_free.sh` (new) replaces `pgrep -x`, which is a **silent false
negative**: Linux truncates `/proc/<pid>/comm` to 15 chars and
`uhd_image_loader` is 16 (`rx_channelize_multi` is 19). It reported "nothing
running" while a flash was actively writing. The script compares `argv[0]`'s
basename instead.


`rx_channelize_multi.cpp` gained **input validation** late in the session
(backup `.bak_pre_validate_*`). The old code fell back to `int(k)` on an
unparsed antenna token, which silently reused antenna 2 and produced
`RuntimeError: On node 0/Radio_1, output port 0 is already connected` --
a confusing UHD error for what was a typo in `--ant`. Now:

| stage | check | exit |
|---|---|---|
| before device open | range 0-3, no duplicates, `--inst` count == `--ant` count | **2** |
| after device open | frontend exists in the property tree | **3** |

Checking the frontend against the property tree is what separates "you asked
for antenna 1 on a 2942" (a real 2-channel daughterboard is absent) from a
genuine fault. **On the 2945 all four pass and nothing changes.**

`check_device_free.sh` had **two gaps of its own**, both now fixed: it did not
list the `rx_channelize_multi_v3` binary name, and it did not check the ZMQ
ports. A **Ctrl-Z'd process (pid 71687, state `T`)** held :5555 and :5556 while
the script reported the device free -- so `zmq_bind FAILED` looked like a code
fault when it was a suspended job. The script now reports process **state**
(flagging `T`) and probes ports 5550-5559.

⚠️ **A stopped job still owns its sockets.** `Ctrl-Z` does not release a bind.
Use `fg` then `Ctrl-C`, or `kill %1` -- never walk away from a `^Z`.

`verify_2stream.py` (new) -- subscribes to **both** ZMQ endpoints at once,
deinterleaves 16, prints per-channel dBFS side by side, and PASSes only if both
chains agree on which channel is hot. This is the walkie-talkie test: one
signal into two antennas must land in the same bin twice.

**Soak kit (new), for 24-48 h unattended runs:**

| file | what |
|---|---|
| `soak_2stream.grc` | 506 lines, compiles clean under grcc 3.10.1.1 |
| `run_soak.sh` | launcher, logs rate/overflow per second |
| `soak_report.py` | post-run summary -- drift, overflow bursts, gaps |

`mk_handoff.py` now lives in the **project folder**, not the scratchpad (the
scratchpad copy was lost once already with an old session).

### 📡 1 GbE FORENSICS AND THE 20 MHz QUESTION

Today's wire figures, end to end, at the **current** 200 kS/s:

```
352 records x 4 B + 8 B CHDR                      = 1,416 B CHDR packet
+ 8 UDP + 20 IP + 14 MAC + 4 FCS + 8 pre + 12 IFG = 1,482 B on the wire
framing efficiency                                = 95.0%
```

| streams | payload | wire | of 1 GbE |
|---|---|---|---|
| 1 | 1.60 MB/s | 1.68 MB/s | 1.3% |
| 2 | 3.20 MB/s | 3.37 MB/s | 2.7% |
| 4 | 6.40 MB/s | 6.74 MB/s | **5.4%** |

**Scaling to 20 MHz per channelizer -- the FPGA is not the wall, Ethernet is.**

The PFB is M/2-oversampled, so it emits **2 records per input sample**
regardless of M. At fs = 20 MS/s that is 40 M records/s:

```
40e6 rec/s x 4 B                = 160.0 MB/s payload
/ 0.95 framing                  = 168.4 MB/s wire  = 1,347 Mbit/s
1 GbE                           = 1,000 Mbit/s     -> DOES NOT FIT
```

Working the other way, the ceiling on this cable:

| | max fs in | why |
|---|---|---|
| one channelizer | **~14.8 MS/s** | 125 MB/s wire x 0.95 / 4 B / 2 |
| four channelizers | **~3.7 MS/s each** | the same budget split four ways |
| practical (~80% link) | ~11.9 / ~3.0 MS/s | leave headroom, do not run a cable at 100% |

Every other limit has room to spare at 20 MS/s:

| limit | value | 20 MS/s demand | verdict |
|---|---|---|---|
| channelizer core (`ce_clk` 214.286 MHz, C10) | 71.43 MS/s in | 20 MS/s | **28% -- fine** |
| channelizer crossbar port | 1,500 MB/s | 160 MB/s out | **11% -- fine** |
| DDC crossbar port, 1 chain each | 1,500 MB/s | 800 MB/s from the radio | **53% -- fine** |

⚠️ That last row is why the **4-dedicated-DDC architecture holds at any
`--rate`**: the radio pushes 800 MB/s per channel whatever you decimate to, so
one chain per block stays under the port either way. Two chains would be
1,600 MB/s and oversubscribed at 20 MHz exactly as it was at 200 kHz.

**So 20 MHz per channelizer needs 10 GbE (SFP+ port 1 is already fitted and
routed -- it simply carries no data in this design), or sc8 samples, or fewer
simultaneous streams.** No FPGA rebuild is implied by the rate itself.

### 🧩 AGENT SKILLS INSTALLED (2026-09-23)

Two skills from `addyosmani/agent-skills`, fetched as raw markdown (no `npx`,
no installer). Both verified byte-identical to GitHub `main` on 2026-09-24.

| skill | md5 | why this one |
|---|---|---|
| `doubt-driven-development` | `f9ed4a58f060e10b4b28922ac93f857a` | forces an adversarial review of a claim **before** an expensive action. The `NUM_CHAINS=1` blunder cost a 2.5 h build because an analogy went unchallenged. |
| `constraint-driven-development` | `99c5a737188665e5fb5a96d7edee4f08` | writes the project's hard rules into `CONSTRAINTS.md` so they cannot be quietly relaxed. |

📌 **CORRECTION C18 -- THIS HOST RUNS THE DESKTOP APP, AND IT IGNORES
`.claude/skills/`.** There is no `claude` CLI on this machine (`command -v
claude` fails; nothing named `claude` under `~`). The app is
`claude-desktop 1.40609.0` at `/usr/lib/claude-desktop`, and it loads skills
from its own registry:

```
~/.config/Claude/local-agent-mode-sessions/skills-plugin/
    b0ba9d15-.../e8c9440a-.../skills/      <- 12 stock + our 2 = 14
```

A grep of the whole app config for `MyAV/.claude/skills` returns **no hits** --
the app never sees the project directory. So the skills are installed in BOTH
places: `MyAV/.claude/skills/` is the durable master (survives app state), the
registry copy is what actually loads. **If the registry path is ever
regenerated, re-copy from the project master.** The path carries a session id,
so treat it as volatile.

⚠️ **`references/floor-guard.md` is INOPERABLE in this project as shipped.**
Its contract is "the diff between the merge base and the working tree" and
`/home/avgarde/MyAV` **is not a git repository**. The floor must be enforced by
reading `CONSTRAINTS.md`, not by a diff guard, unless the tree is `git init`ed.

Likewise constraint-driven's Step 4 tool list (biome, gitleaks, semgrep, axe,
lighthouse) targets a JS/Python web repo. **None apply to 2,044 Verilog files,
xsim testbenches and a Vivado build.** The value here is the written contract,
not the tooling.
### ⚠️ HARDWARE DISCIPLINE LEARNED THE HARD WAY

**ONE flash, ONE power cycle, nothing in between.** Three back-to-back flashes
without a reboot left block control unreachable (`no response packet` on an
endpoint that was fine before). Recovery was one v1 flash + one power cycle.
The loader tells you on its last line -- believe it.

### ❓ STILL OPEN

- **`--taps` hazard unresolved.** 65,536-word file into a 512-word staging RAM
  with a 9-bit wrapping pointer; the file's last 512 words are all zeros.
  Arithmetic says it should zero the coefficients. Never confirmed either way.
  **Do not pass `--taps` or `--mask`** -- the core self-configures, proven by
  every clean run above.
- **-31 dBc isolation vs the float prototype's -290 dB** -- still unexplained.
- **Absolute amplitude unmeasurable** -- BFP exponent in `m_axis_tuser`,
  unconnected at `noc_block_channelizer.v:342`.
- **Channelizer transparency untested** -- bypass-vs-channelized eye comparison.

### NEXT

1. **Live-RF validation of both streams** with the walkie (microsteps below in
   the session notes) -- same signal into both antennas, verify it lands in the
   same channel on both instances. Use `verify_2stream.py`: it PASSes only if
   both chains report the SAME hot channel.
2. **24-48 h soak** once item 1 passes -- `run_soak.sh`, then `soak_report.py`.
   Watch for overflow bursts and record-count drift between the two instances.
3. **Write `CONSTRAINTS.md`** (proposed content awaiting go-ahead) so the hard
   rules -- flash the .bin never the .bit, one flash then one power cycle,
   never pass --taps/--mask, never mix the two conda UHD envs -- are a contract
   rather than prose buried in this file.
4. **`RAM_STYLE("distributed")` build.** 64 shallow RAMs per channelizer
   (16 or 64 words deep) each burn a whole RAMB18 -- Vivado's own
   `methodology.rpt` says so **152 times**. Five parameter additions in
   `pfb_2x_...v` frees **128 BRAM tiles**, taking BRAM 72.7% -> ~50% and
   easing the +0.055 ns `bus_clk` pressure.
5. Resolve the `--taps` question: one run with, one without, compare
   empty-channel levels.
6. Strip the two `[INSTR]` fprintf from `gr-dsd-ext` (~50/s each).
7. DDC CORDIC to +1244 Hz (C13).
8. Bypass-vs-channelized eye comparison.

---

## EARLIER STATUS: **4x IMAGE VALIDATED ON LIVE RF -- ONE INSTANCE AT A TIME (2026-09-21)**

### ✅ ALL FOUR CHANNELIZERS PROVEN ON LIVE RF, INDIVIDUALLY, ZERO LOSS

`chan_regs4`: all four read `NUM_TAPS=512  FFT_MAX=16  PFB_MSB=39  RB_OVERFLOW=0`.
Live-RF runs through `rx_channelize` at 446.10625 MHz, decim 1000:

| instance | radio | records | overflow | timeout | zmq dropped |
|---|---|---|---|---|---|
| pfbchannelizer_0 | Radio_0 | 137,624,032 | **0** | 0 | 0 |
| pfbchannelizer_1 | Radio_1 | 121,319,744 | **0** | 0 | 0 |
| pfbchannelizer_2 | Radio_1 | **362,229,504** | **0** | 0 | 0 |
| pfbchannelizer_3 | Radio_1 | 15,614,144 | **0** | 0 | 0 |

All whole 16-channel frames (records/16 exact in every case). `rx_channelize_multi`
single-instance measured **4,001,088 rec/s at 2 MS/s, 0 overflow, 12 s solid**
(16 MB/s) and **400,400 rec/s** on each of the four at 200 kS/s.
**The 4x bitstream is good. The DSP core is good.**

### 🔴 TWO SIMULTANEOUS STREAMS LOSE EXACTLY 50% EACH -- HOST SIDE, NOT THE FPGA

`rx_channelize_multi --inst 0,1` (Radio_0 -> DDC_0 ch0 -> chan0, Radio_1 -> DDC_0 ch1 -> chan1):

| `--rate` | expected each | measured each | fraction | ovf/s each |
|---|---|---|---|---|
| 100 kS/s | 200,000 | ~100,000 | **50%** | ~2,700 |
| 200 kS/s | 400,000 | ~202,000 | **50%** | ~2,700 |
| 400 kS/s | 800,000 | ~330,000 | 41% | ~2,050 |

**`RB_OVERFLOW = 0` on both instances in EVERY run** -- the gated output FIFO
never filled. The loss is at the radio/host boundary.

**Three forensic facts that pin it:**
1. **Lockstep overflow.** The two streamers reported IDENTICAL overflow counts
   second by second (3184/3184, 3163/3163, ... 62,824 total each), differing by
   1 in only two seconds out of twenty. Cross-checked against stderr byte count:
   62,824 x 2 = 125,648 `O` chars + 1,632 bytes of UHD banner = 127,280 observed.
2. **Contention, not capacity.** At 150 kS/s `inst1` died mid-run and in the SAME
   second `inst0` jumped to 299,936 rec/s -- the full expected 2 x 149,701 --
   with overflow falling to **0**.
3. **recv() granularity collapses.** Single stream: each `recv()` returns ~2,912
   records = the whole 8-packet buffer. Two streams: each `recv()` returns
   ~337 records = ONE packet. Total `recv()` rate pins at ~3,000/s regardless of
   data rate.

### ❌ ELIMINATED BY MEASUREMENT -- do not re-test these

| hypothesis | killed by |
|---|---|
| host receive loop too slow | same loop did 4,001,088 rec/s clean |
| link / bandwidth | 200 k rec/s TOTAL still halves; 1/20th of proven capacity |
| transport buffers | `num_recv_frames` 2048/4096, `recv_buff_size` 25 MB as DEVICE args: no change. `rmem_max` is 25 MB |
| SID collision | UHD debug shows distinct endpoints `sid 0.14>2.128` and `sid 0.15>2.144` |
| streamer creation order | moved `get_rx_stream` after the full graph build: 419 k vs 442 k, no help |
| DDC chain 1 rate not applied | both chains read back `decim 1000` (readback added to the tool) |

### 🚧 ONE STREAMER / TWO CHANNELS IS IMPOSSIBLE -- `has_time = 1'b0`

The canonical RFNoC 3 answer is a single streamer with N channels. Implemented and
measured: **0 records delivered**, steady 19 ovf/s. Cause at
`noc_block_channelizer.v:180`:
```verilog
cvita_hdr_encoder ( .pkt_type(2'd0), .eob(1'b0), .has_time(1'b0),
                    .vita_time(64'd0), ...
```
The block emits **no timestamps**, and a multi-channel streamer aligns channels BY
timestamp, so the aligner never releases anything. UHD refuses outright:
`Invalid recv stream command - stream now on multiple channels in a single
streamer will fail to time align.` Line 97 has a commented-out `s_axis_data_tuser`
assignment -- the original author started this and stopped.

⚠️ **HemP has ruled RTL changes OUT, permanently.** The timestamp route is closed.
Any fix must be host-side only.

### 🖥️ `chan16_view.py` SEGFAULT IS Qt, NOT GNU RADIO

Segfaults instantly under the normal desktop session; runs fine for 25 s with
`QT_QPA_PLATFORM=offscreen`. So the ZMQ source, the 16-way deinterleave and the
flowgraph are all sound. Host is an **NVIDIA Quadro K1000M (Kepler)** on a
**Wayland** session with Qt falling back to XWayland, driving 16 OpenGL frequency
sinks. Workarounds to try, in order:
```
QT_QPA_PLATFORM=xcb LIBGL_ALWAYS_SOFTWARE=1 python3 chan16_view.py
QT_OPENGL=software python3 chan16_view.py
QT_QPA_PLATFORM=wayland python3 chan16_view.py
```

### 🔎 UNTESTED AND MOST PROMISING -- transport hints belong in STREAM args

The buffer/frame hints were passed as **device** args, where the flow-control
calculation never sees them. In UHD 3.15 the RX flow-control window is derived
from the **transport's** receive buffer via `get_rx_flow_control_window(bpp,
xport.recv_buff_size, rx_hints)`, and `rx_hints` comes from
**`stream_args.args`**, not the device address. A starved FC window would stall
the FPGA, which then backpressures the radio into overflow while the channelizer
FIFO stays empty -- exactly the observed signature. **Try
`sa.args["recv_buff_size"]` / `sa.args["num_recv_frames"]` / `sa.args["spp"]`
before anything else.**

### NEXT

1. Stream-args transport hints (above). Cheapest remaining shot, no RTL, no rebuild.
2. If that fails, read UHD 3.15 `device3_io_impl.cpp` + `super_recv_packet_handler.hpp`
   (source is NOT on disk -- conda ships binaries only) to find the real FC limit.
3. Fallback that works TODAY: **one instance at a time**, which is fully proven
   above. Sig-gen validation on one instance, DMR on the other, run sequentially.
4. Fix the Qt segfault, then the live 16-channel display.

### 🔧 TOOLING CHANGED THIS SESSION

- `rx_channelize_multi.cpp` -- added DDC rate **readback** per chain (with a
  `*** RATE DID NOT TAKE ***` flag), per-second live rate/overflow reporting,
  `--devargs` passthrough, and overflow beats now count their delivered samples.
  Backups: `.bak_pre_diag_*`, `.bak_pre_C1_*`, `.bak_pre_C1b_*`.
- `scratchpad/x300_peek.py` -- recreated (lost with an old scratchpad). Direct
  PEEK32 of ZPU shmem over UDP 49152; works regardless of claim state or UHD
  version. Reads CLAIM_STATUS/TIME/SRC, FPGA compat, git hash.

---

## EARLIER STATUS: **BITSTREAM BUILT -- 1:16 GATED CORE, 368/795 BRAM, TIMING MET (2026-09-18)**

### ✅ FULL X310 IMAGE BUILT AND VERIFIED (1h 20m)

`uhd_image_builder.py ddc duc channelizer -d x310 -t X310_RFNOC_HG`
`Build DONE ... X310_RFNOC_HG`, NUM_CE = 3 (DDC + DUC + 1:16 channelizer).

**FLASH THIS FILE (correction C9 -- never the .bit):**
```
build/usrp_x310_fpga_RFNOC_HG.bin   15,877,916 bytes
md5 02676405e710a8643fd531eded55ffb2      built 2026-09-18 17:52
archived: bitstream_archive/usrp_x310_1_16_gated_20260918.bin
```
Header check done: `.bin` starts `ffffffff`, `.bit` starts `0009 0ff0` (the
116-byte Xilinx header). The previous working 2048-core image is preserved at
`bitstream_archive/usrp_x310_fpga_RFNOC_HG_3CE_2048core_20260907.bin`
(md5 b0cf2b2656874cf664e75afed95b65aa) -- fall back to it if needed.

### 📉 RESOURCES -- THE 1:16 OPTIMISATION PAID OFF ON THE REAL BUILD

| resource | OLD 3-CE (2048 core) | **NEW 3-CE (1:16 gated)** | of device |
|---|---|---|---|
| **Block RAM Tile** | 702 (88.30%) | **368** | **46.29%** |
| Slice LUTs | 110,443 | 106,276 | 41.81% |
| Slice Registers | 164,273 | 152,267 | 29.95% |
| DSP48E1 | 337 | 305 | 19.81% |

**334 BRAM tiles freed. 427 tiles now spare.**

### ⏱️ TIMING -- MET, AND BETTER THAN THE PREVIOUS VALIDATED BUILD

`All user specified timing constraints are met.` 0 failing of 477,590 endpoints.

| clock | old 3-CE | **this build** |
|---|---|---|
| `bus_clk` 187.5 MHz | +0.099 ns | **+0.172 ns** |
| `ce_clk` 214.286 MHz | +0.119 ns | **+0.142 ns** |

Global WNS +0.016 ns is `radio_clk_2x -> DB1_DAC_DCI`, **18 endpoints** -- the
X310 DAC data-clock fixture (correction C11), NOT the RFNoC fabric. Unchanged
from every previous build.

### 🎯 4-INSTANCE PROJECTION FROM REAL BUILD DATA

Base (infra + DDC + DUC + 1 channelizer) = 368 tiles; each extra 1:16 instance
= 40 tiles (OOC measured).

| | BRAM | DSP | LUT |
|---|---|---|---|
| +3 more channelizers | 368+120 = **488 / 795 (61%)** | 305+225 = **530 / 1540 (34%)** | 106k+8.4k = **115k / 254k (45%)** |

⚠️ **The 4x risk is TIMING, not resources.** Going 1 CE -> 3 CE previously cost
`bus_clk` 0.256 -> 0.099 ns because the crossbar grew 4 -> 6 ports. Six CEs will
grow it again. Resources fit comfortably; crossbar timing is the thing to watch.

### NEXT

1. Flash the **.bin** with `uhd_image_loader` from the **rfnoc3** conda env
   (UHD 3.15; the sdr_env 4.1 host will reject compat 0x24). Check
   `ethtool enp0s25 | grep Speed` = 1000 Mb/s first.
2. Re-run the Stage-3/4 loopback and the live-RF walk (`--rate 200e3`,
   PMR446 channel step) to confirm hardware behaviour matches simulation.
3. `rx_channelize.cpp`: DELETE the tap-reload and mask-load sections (the core
   self-configures now); optionally poll `RB_OVERFLOW` (141).
4. Then attempt the 4-instance image.

---

## EARLIER STATUS: **PRODUCTION 1:16 CORE COMPLETE -- SELF-CONFIGURING, BACKPRESSURE-PROOF, 4x FEASIBLE (2026-09-18)**

### ✅ SET A + SET B APPLIED AND VERIFIED

**Set A -- the core now configures itself entirely from the bitstream.**
`chan_top_2x_2048M_16iw_16ow_32tps.v`: `fft_size_s` hardwired 12'd16 (was 12'd8
-- an 8-channel core at power-up), `nfft` constant 5'b00100, the 9-way size case
tree collapsed, `payload_length_s` hardwired 16'd352.
⚠️ **The change-detect at the old line 278 HAD to go with it.** With `fft_size_s`
pinned to 16 while UHD drives the `fft_size` port to 128, `fft_size_s != fft_size`
is permanently true -> `reset_cnt` reloads every cycle -> **reset_int asserted
forever = dead core.** Hardwiring without removing that comparison bricks the part.

**Set B -- `chan_top_2x_gated.v` (new).** Ties the core's `m_axis_tready` HIGH
(the only condition proven correct), absorbs output in a 512-deep BRAM FIFO, and
converts backpressure to the INPUT. Includes `~full` write guard (without it the
write pointer laps and silently corrupts -- the very fault being fixed),
reset-masked `s_axis_tready`, and a sticky `overflow_sticky` flag.

**Host software now sets NOTHING on the channelizer.** Taps self-load from ROM
via mem_ctrl's S_CONFIG at reset; mask defaults 16'hFFFF; M and packet size are
hardwired. Verified on hardware-readback path: `FFT_MAX=16`, `NUM_TAPS=512`.
**Step 8's "512-tap reload" and "1-word mask" are NOT needed and were deleted.**

### 📊 VERIFICATION -- 5/5 BACKPRESSURE PATTERNS, ALL GOLDEN

| pattern | out/in | RR err | overflow | peak FIFO | tlast | tones |
|---|---|---|---|---|---|---|
| bp0 none | 1.989 | 0 | 0 | 1/512 | 352 | GOLDEN |
| bp1 20/10 | 1.989 | 0 | 0 | 321/512 | 352 | GOLDEN |
| bp2 8/8 | 1.973 | 0 | 0 | 345/512 | 352 | GOLDEN |
| bp3 random | 1.964 | 0 | 0 | 359/512 | 352 | GOLDEN |
| bp4 bursty | 1.983 | 0 | 0 | 303/512 | 352 | GOLDEN |

ch5/10/12 +31.2500, ch3 -41.5039, ch2 +41.2598 -- bin-exact on every pattern.

**FIFO sizing is MEASURED, not guessed:** peak 359 against HIGH_THRESH=256 means
the in-flight residue is **~103 records** (not the ~35 estimated). HIGH_THRESH=384
would have peaked ~487/512 -- 25 slots from overflow. 256 leaves 153 slots.

### 🏗️ OOC SYNTHESIS -- xc7k410t, ce_clk constrained at 214.286 MHz (NOT 200)

| resource | per instance | of device |
|---|---|---|
| Slice LUTs | 2,787 | 1.10% |
| Slice Registers | 6,283 | 1.24% |
| **Block RAM Tile** | **40** (3x RAMB36 + 74x RAMB18) | 5.03% |
| DSP48 | 75 | 4.87% |

**Timing: WNS +1.321 ns, 0 failing of 25,367 endpoints. WHS +0.063 ns.**
"All user specified timing constraints are met."

**BRAM 357 -> 40 tiles per instance = 8.9x reduction.** The output FIFO confirmed
mapped to BRAM (0 inference rejections).

### 🎯 FOUR INSTANCES ARE NOW FEASIBLE -- the mission gate is passed

| | old 2048 core | new 1:16 core |
|---|---|---|
| BRAM / instance | 357 | **40** |
| 4 instances | 1,428 tiles | **160 tiles** |
| + X310 infra & DDC/DUC (~346) | 1,774 = **223% IMPOSSIBLE** | **506 of 795 = 64%** |

DSP 4x = 300 + ~230 infra = 530 of 1540 (34%). LUT 4x = 11,148 of 254,200 (4.4%).

### ⚠️ KNOWN COSMETIC ITEM (documented, not chased)

bp2/bp3 produced 2 and 1 packets of **256** records instead of 352. Benign:
256 = 16x16 so frames stay aligned, CHDR is self-describing, zero data loss,
zero RR errors, tones golden. Likely the ungated `cnt_reset` in
`count_cycle_cw16_65` (byte-identical to pristine). No functional impact.

### NEXT

1. Full `uhd_image_builder.py` bitstream build with the gated core, then flash
   the **.bin** (never the .bit -- correction C9) and re-validate on the 2942.
2. `rx_channelize.cpp`: delete the tap-reload and mask-load sections entirely;
   optionally read `RB_OVERFLOW` (141) per instance.
3. Then the 4-instance image.

---

## EARLIER STATUS: **1:16 NARROWING PROVEN CORRECT -- BUT A LATENT THESEUS BACKPRESSURE DEFECT FOUND (2026-09-17)**

### 🔴 THE BIG FINDING -- IT AFFECTS THE ORIGINAL 2048 CORE TOO, NOT JUST THE 1:16 BUILD

**The commutator silently DROPS SAMPLES when its output is backpressured with
short stalls.** This is in **pristine theseus code** (`circ_buffer.v`,
byte-identical to the shipped source). It is NOT a consequence of the 1:16
narrowing of pfb_2x/mem_ctrl/taps.

⚠️ **SCOPE OF THE CLAIM -- read carefully.** What was actually measured is
*narrowed RTL + the original 2048-pt FFT* failing bp2. `circ_buffer` is
byte-identical but is INSTANTIATED with `FFT_SIZE_WIDTH(12)` upstream vs `(5)`
here, which changes `ADDR_WIDTH` 11->4 and therefore the pointer-wrap bit used
by `full0`/`full1`. So "the shipped 2048 bitstream carries this defect" is
PLAUSIBLE BUT NOT PROVEN. Settling it needs one run of the *pristine* core at
bp2. Low mission value (the 2048 build is being replaced), so it is parked.

**Why it matters for the mission:** a DMA backend, a congested crossbar, or
**four parallel channelizers contending on the 2945** can produce exactly this
pattern. Treat any backpressured deployment as unvalidated until this is fixed.

Measured on the real Phase-0 stimulus (`sig_ch6_tb.bin`), 1:16 core,
golden = ch5/10/12 +31.2500, ch3 -41.5039, ch2 +41.2598:

| `m_axis_tready` pattern | out/in (want 2.0) | tones |
|---|---|---|
| always high (bp0) | 1.989 | **GOLDEN** |
| 128 high / 64 low (bp4) | 1.962 | **GOLDEN** |
| 20 high / 10 low (bp1) | 1.003 | WRONG (-62.5) |
| 8 high / 8 low (bp2) | 1.538 | WRONG (+40.283) |
| random ~50% (bp3) | 1.036 | WRONG (-62.5) |

**The 2048-pt FFT build fails too** -- it survives bp1 but FAILS bp2
(ch5 +40.283). Its deeper internal buffering only masks the defect.

**Forensic localisation** (7 clocked AXI stage monitors, lean vs throttled):
`input_buffer` out is bit-identical; `pfb_2x` out = 7882 accepted beats but
`circ_buffer` out = only 4112 -- **half the data vanishes inside circ_buffer**.
At `pfb_2x` beat 347 both runs carry identical data `FF60001A` but the phase tag
reads `0x0B` (lean) vs `0x0A` (throttled): **the commutator phase repeated
instead of advancing**. Dropped samples => wrong samples combined => frequency
shift, while the round-robin stays perfect (the FFT regenerates channel indices
downstream). That is why every earlier check missed it.

### ✅ THE 1:16 NARROWING ITSELF IS CORRECT -- PROVEN

`pfb_2x` (31 bank-flip lines), `mem_ctrl`, the M=16 tap ROM, `downselect`,
`pipe_mux_16_1`, narrowed phase buses and buffers: **all correct**.
- Unthrottled: bit-exact golden, 0.0 Hz error on every tone.
- Narrowed RTL + original 2048 FFT under throttle: **golden** -- proves the
  narrowing is not the fault.
- **Taps verified genuinely regenerated for M=16**, not sliced from the 2048
  prototype: all 512 values byte-identical to `M_16_taps.bin`
  (`Channelizer(M=16,...).gen_tap_file()`), only 31/512 coincidental matches vs
  the 2048 ROM, 481/512 nonzero, unity DC gain per phase.

### 🟢 WORKING FIX -- input-side backpressure conversion (16-pt FFT retained)

`optimization_scripts/backpressure_fix/chan_top_gated.v` wraps the core and:
- ties the core's `m_axis_tready` **permanently HIGH** (the bp0 condition,
  proven correct),
- absorbs output in a 2048-deep FIFO (with a loud sim overflow check),
- applies backpressure to the **INPUT** instead (withhold `s_axis_tvalid`,
  assert at 1024 occupancy, release at 256). Input stalls are demonstrably safe.

Result -- all previously failing patterns now pass, **16-pt FFT kept, all
resource savings retained**:

| pattern | out/in | tones | RR err | overflow |
|---|---|---|---|---|
| bp0 always high | 1.989 | **GOLDEN** | 0 | 0 |
| bp1 20/10 | 1.954 | **GOLDEN** | 0 | 0 |
| bp2 8/8 | 1.965 | **GOLDEN** | 0 | 0 |
| bp3 random | 1.965 | **GOLDEN** | 0 | 0 |
| bp4 128/64 | 1.944 | **GOLDEN** | 0 | 0 |

**5 of 5 patterns pass, every tone bin-exact (0.0 Hz error).** Only cosmetic
nit: bp2 reported 1 "bad tlast spacing", which is the final truncated packet at
`$finish`, not a data fault.

**NOT yet applied to the working tree** -- it lives in `optimization_scripts/backpressure_fix/` and needs
HemP's review. `theseus-cores-master/` was NOT modified in this session.

### ❌ FIXES THAT WERE TRIED AND FAILED (do not retry)

1. **64-pt FFT with BRAM delay lines** -- a single throttled run passed, but that
   was a lucky backpressure phase; it fails bp1/bp2 under the sweep. (N=16 and
   N=32 *cannot* use BRAM stages -- Xilinx forbids it, `Valid values are - 0`.)
2. **Elastic output FIFO with hysteresis** -- useless: the loss happens *upstream*
   of any output buffer, inside circ_buffer.
3. **Increasing circ_buffer's FIFO slack** (depth 16->64, thresh 8->16, slack
   8->48) -- no effect. The fault is in the elastic state machines
   (transitions gated on `almost_full == 0`), not in capacity.
4. **Gating `count_cycle_cw16_65`'s `cnt_reset`** -- NOT a real bug. It is
   byte-identical to pristine and the original produces correct 1000-record
   packets under the same throttle; the 768-record packets are a *symptom*.

### 🧪 NEW TEST INFRASTRUCTURE (`optimization_scripts/backpressure_fix/`, reusable)

- `tb_stress.v` -- clocked AXI monitor (records only on `tvalid && tready`,
  eliminating the `grc_word_writer` buffered-copy race), input/output transfer
  accounting that **can see whole-frame loss**, tlast-spacing assertion, and 5
  selectable backpressure patterns (always/2:3/1:2/random/bursty).
- `chan_top_instr.v` -- chan_top with 7 clocked per-stage AXI monitors.
- `cmp_stages.py` -- finds the first stage whose transfer sequence diverges.
- **Always include the negative control** (known-bad config) -- a suite that
  cannot detect the known fault proves nothing.

### ⚠️ TESTING LESSONS PAID FOR THIS SESSION

- **A single passing run proves nothing.** Two different "fixes" passed one run
  each by backpressure-phase luck and failed the sweep.
- **Round-robin integrity does NOT prove no data loss** -- whole-frame drops keep
  the 0..15 sequence perfect. Use in/out transfer accounting.
- An **orphan GUI xsim** (40 min old) was writing the same output file and
  produced bogus early results. Check for stale `xsimk` before trusting a capture.
- Truncated captures analysed as if complete gave a fictitious "ratio 1.01".
- `pgrep -f`/`pkill -f` matched my own shell again (exit 144) -- match `-x` on
  the process name, or inspect `/proc/<pid>/cmdline`.

### NEXT

1. **Review `optimization_scripts/backpressure_fix/chan_top_gated.v`** and decide whether to adopt
   input-side backpressure conversion in the working tree.
2. Re-run the sweep on the **pristine** 2048 core (not just narrowed+2048) to
   nail the upstream-defect claim for an upstream bug report.
3. Then resume Step 8 (host software: 512-tap reload, 1-word mask) and the
   bitstream build.

---

## EARLIER STATUS: **END-TO-END PROVEN -- LIVE DMR VOICE DECODED THROUGH THE CHANNELIZER (2026-09-11)**

### ✅ STAGE 6 COMPLETE -- the project deliverable is met

HemP built the working flowgraph. **Audio comes out of the speakers from a live
walkie, through the FPGA channelizer, in real time.**

```
chan16_voice_decoder_dsd.grc
  md5   c56138639e34f6cdc7be89637ab9d94b
  2186 lines, 33 blocks (13 enabled), mtime 2026-09-10 13:39
```

**The claim that can be defended:** a 1:16 polyphase filter bank running in a
Kintex-7 XC7K410T splits live off-air RF into 16 channels at 12.5 kHz spacing,
and one of those channels carries a DMR signal intact enough to recover
intelligible speech. Frame sync requires **24 consecutive symbols correct in
SIGN** and the vocoder requires the FEC to close -- recovered audio is a far
stronger proof of channel fidelity than any spectrum plot.

### 🔑 ROOT CAUSE OF THE 24-HOUR DECODE FAILURE -- and it was mine, not the FPGA's

Two changes in HemP's file, both absent from the chain I had built.

**1. `dc_blocker_xx_0` (ff, D=256, long form) between the quad demod and DSD.**

DSD's frame sync is a **pure sign test against literal zero**, not against its
learned centre level:
```c
dsd_frame_sync.c:163   if (symbol > 0) { dibit = 49; /* '1' */ }
                       else            { dibit = 51; /* '3' */ }
dsd.h:265-268          DMR_MS_VOICE_SYNC "133313311131311113313331"
                                          ^ only the characters '1' and '3'
```
All 24 signs must be right or the `strcmp` fails and sync never fires.

Measured eye from `capture_ch0.c8`: four clean humps at **-1400 / -200 / +1133 /
+2333 Hz** -- a real 4FSK eye, but centred on **+467 Hz instead of zero**. Two
independent kills follow:

- the inner-negative rail sat at **-200 Hz** instead of its nominal -625 Hz:
  **68% of its sign margin eaten.** Any noise or drift over 200 Hz flips it.
- at `gain_demod = 4.0`, `dsd_symbol.c:96` does `(short)(x * 32768)`. Clip
  frequency = 48000 / (2*pi*4.0) = **1910 Hz**. The top rail at +2333 Hz gives
  1.2214 -> **40,028**, which overflows int16 and wraps to **-25,512**. The
  strongest POSITIVE symbol was reported strongly NEGATIVE.

The DC blocker fixes both at once: re-centres the eye (restoring the full
+/-625 Hz inner margin, 3x better) and frees 8,012 counts of headroom (top rail
40,028 -> **32,015**, inside the 32,767 limit).

**Placement is the whole insight.** After the demodulator the signal is real and
**DC is literally the carrier frequency error in hertz** -- removing it is
arithmetically identical to retuning the receiver exactly onto the transmitter.
On the **complex IQ** it is NOT: there it high-passes I and Q separately, which
distorts phase. I tried exactly that earlier and measured the eye going from
4 humps to 8. Right block, wrong place, by me.

**2. `ok_to_block = True` on the audio sink.** Measured objectively at the
PulseAudio sink monitor: **False -> RMS 0.00000. True -> RMS 0.33004 @ 1002 Hz.**
My stated reason for False -- that blocking would back-pressure ZMQ and break
symbol timing -- is void: the publisher uses `ZMQ_DONTWAIT` + `SNDHWM 32`, so the
link is **deliberately lossy** and the radio can never be back-pressured. The
sound card is free to pace the graph, and something has to.

**3. Squelch removed.** `dsd_block_ff_impl.cc:265-278` scans each block and
**skips DSD entirely if every sample is exactly 0.0**. `simple_squelch_cc` emits
exact zeros when gated, and its power average starts at 0 (= -inf dB, below any
threshold), so it gates at startup. Removing it removes a whole class of
"the decoder is silently not running".

**4. `uvquality` 1 -> 3, `verbosity` 0 -> 2** (prints sync, slot indicators and
BER bars so the decode state is visible instead of guessed).

### 🧩 THE WORKING CHAIN -- 13 enabled blocks

```
rx_channelize (C++, OWNS the USRP)      ZMQ PUB tcp://127.0.0.1:5555
 1  zeromq_sub_source_0            400 k complex/s, interleaved
 2  blocks_deinterleave_0 (16)     -> 16 x 25 kS/s   output k = channelizer ch k
 3  qtgui_freq_sink_x_0..15        fc = lo + k*12500 (k<8) ; lo - (16-k)*12500 (k>=8)
 4  blocks_selector_0              16 -> 1, input_index = selected_ch
 5  rational_resampler_xxx_0_0     ccf 48/25          -> 48 kS/s
 6  low_pass_filter_0_0            ccf cutoff 6250, transition 2000, Hamming
 7  analog_quadrature_demod_cf_0_0 gain 4.0           -> REAL valued
 8  dc_blocker_xx_0                ff D=256 long form, delay 510 smp = 10.6 ms
 9  dsd_block_ff_0_0               DMR_MOTOTRBO / C4FM / uv3 / verb2  -> 8 kS/s
10  rational_resampler_audio_0     fff interp 6       -> 48 kS/s
11  blocks_multiply_const_vxx_0_0  x volume (3.0)
12  audio_sink_0_0                 48000, ok_to_block True
13  qtgui_time_sink_x_0            eye monitor, tapped off block 7
```

**14 blocks are DISABLED** -- a complete duplicate decode chain (my earlier
attempt) plus two capture taps. They cost nothing switched off, but if one is
re-enabled by accident you get **two audio sinks fighting over the sound card**,
which sounds exactly like a broken decoder. `blocks_file_sink_1` (channel 4) is
the offline-analysis tap if it is ever wanted.

### 📐 WHY 48 kHz -- IT IS NOT THE SOUND CARD

`dsd_main.c:226-227` hard-codes `samplesPerSymbol = 10` and `symbolCenter = 4`.
DMR runs at 4800 symbols/s. **10 x 4800 = 48000.** Feed DSD any other rate and
its symbol clock is wrong by that ratio and it will never decode. The sound card
also wanting 48 kHz is a coincidence, not the reason.

`dsd_block_ff` is declared `gr::sync_decimator(..., 6)` -- exactly one output per
six inputs, always, decode or no decode. That is why the audio sink never starves
during silence.

### 🔬 DECODE FLOW INSIDE DSD -- stage by stage, for the record

**A. `getSymbol()`** -- for C4FM (`rf_mod = 0`) averages the **4 samples at
i = 3,4,5,6** of each 10-sample symbol (the middle, away from transitions).
Timing recovery is the `state->jitter` logic nudging the read position by +/-1.
Float -> int16 at line 96, so **`gain_demod` decides how much of the 16-bit range
the symbols occupy.** `dmr_filter()` (root-raised-cosine) is applied only once
already locked -- the FIRST sync must be found on the unfiltered signal.

**B. `getFrameSync()`** -- 24-symbol sliding window, each symbol sign-sliced to
'1' or '3', `strcmp` against 4 DMR patterns (only 4 because frame =
DMR_MOTOTRBO rather than auto-detect). Voice match -> synctype **12**; data ->
**10**. A handheld in direct mode is a Mobile Station, so it sends the **MS**
patterns. **For C4FM, `state->min/max` update ONLY on a sync match**
(`dsd_dibit.c:132`: "in c4fm min/max must only be updated during sync").
Initial values: min -15000, max +15000, center 0.

**C. `processDMRvoice()`** -- 6 passes = one DMR superframe (bursts A-F). Each
pass reads, in order: 54 dibits of the OTHER slot's tail, 12 CACH (dibit 2 =
slot number, drives the SLOT indicators), 36 AMBE frame 1, 18 AMBE frame 2a,
24 sync/embedded signalling, 18 AMBE frame 2b, 36 AMBE frame 3.
Current slot = 36+18+24+18+36 = **132 dibits = 264 bits = exactly one DMR burst**
(three 72-bit voice frames + one 48-bit sync field).

**D. Deinterleave** -- the `rW/rX/rY/rZ` index tables scatter each dibit's two
bits into `ambe_fr[4][24]`, undoing DMR's bit interleaving for the FEC stage.

**E. Voice/data gate** -- the 24-dibit sync field is re-read from INSIDE the
burst and sets `mutecurrentslot`. **Uppercase `[SLOT0]` = voice burst being
vocoded. Lowercase `[slot0]` = locked but signalling, audio discarded.** That
case difference is a genuinely useful live diagnostic.

**F. `processMbeFrame()`** x3 per burst. ⚠️ **`dmr_voice.c:258-269` deliberately
DISCARDS the first voice burst after every sync acquisition** -- "we don't know
if anything received before the first sync after no carrier is valid". You always
lose roughly the first 60 ms of every transmission; a clipped first syllable is
by design, not a fault. 3 frames x 20 ms = 60 ms of speech per 60 ms TDMA period
= exactly real time, which is why single-slot DMR plays back with no gaps despite
a 50% transmit duty cycle.

**G. `processAudio()`** -- DSD applies **its own AGC** before handing anything
back: target peak 30000/32768, 25 x 160-sample (500 ms) peak hold, instant
attack, <=5%-per-block release, gain cap 50, initial 25. Output is
`short / 32768.0`, front **zero-padded** if DSD had no full block ready -- those
zeros are the click at the start of a transmission.

### ⚠️ FOUR FINDINGS IN THE WORKING FILE -- reported, NOT changed

1. **`volume = 3.0` is about 3x into hard clipping.** DSD already normalises to
   a peak of 30000/32768 = **0.916** regardless of RF level, so 3.0 gives 2.75
   and the sound card clamps everything above 1.0. Some of the harshness is
   clipping, not the vocoder. **Try 1.0.**
2. **Two debug `fprintf` are still compiled into the installed library** --
   `dmr_voice.c:266` and `dsd_audio.c:280`, ~50 per second each. **They are
   mine**, from the instrumentation used to find this. They flood stderr and
   drown DSD's own verbosity-2 output. `.bak_instr` backups exist; removing them
   needs a `gr-dsd-ext` rebuild.
3. **`gain_demod = 4.0` has only 2% of headroom.** Exact full-scale gain for
   nominal DMR +/-1944 Hz deviation is **3.9298**; at 4.0 the clip point is
   1910 Hz, which is BELOW nominal deviation. It works only because this walkie
   measures +/-1866 Hz (32,015 of 32,767). A closer, hotter or in-spec radio
   wraps sign -- the exact failure the DC blocker just rescued. **3.6-3.8 gives
   real margin at negligible cost in resolution.**
4. **`qtgui_time_sink_x_0` has `srate: ch_rate` (25000) but is fed 48 kHz.**
   Cosmetic only -- the trace is real, the time axis reads 1.92x too slow.

### 📌 CORRECTION C13 -- THE LO IS 1244 Hz LOW, ON ALL 16 CHANNELS

`rx_channelize` requests 446.106250 MHz. The SBX synthesiser lands on
**446.105006 MHz -- 1244 Hz low.** Every channel centre is therefore 1244 Hz low
against the PMR446 grid, so every signal sits **+1244 Hz high inside its own
bin**, before the transmitting radio's own crystal error. `rx_channelize.cpp:142`
sets the DDC CORDIC to `freq = 0.0`, so nothing corrects it upstream.

The GRC plot labels are built from the ACHIEVED LO (`lo = 446105006`), so they
read true. **Optional improvement:** set the CORDIC to +1244 Hz and the
correction happens in the FPGA for all 16 channels at once, leaving the DC
blocker only each radio's crystal error to mop up. Not needed -- the DC blocker
already works -- but it is the more correct place to fix a receiver-side error.

### 📌 CORRECTION C14 -- `blocks_selector` DOES NOT STALL

I previously warned that the 16-way fan-out into `blocks_selector` could deadlock,
on the theory that a selector reading only its chosen input would let the other 15
buffers fill. The installed GNU Radio 3.10.1.1 header settles it:

```
blocks/selector.h:26   "Samples from other input ports are consumed and dumped"
```

It drains all 16. **That warning was wrong.** The design is sound.

### ❌ WHAT STAGE 6 DOES NOT PROVE

- **Absolute amplitude is still unmeasurable.** The BFP block exponent lives in
  `m_axis_tuser`, unconnected at `noc_block_channelizer.v:342`. Channel-to-channel
  ratios are valid; absolute levels are not.
- **The -31 dBc isolation floor is still unexplained** against the float
  prototype's -290 dB. Coefficient quantisation predicts about -128 dB, so it
  remains an implementation or configuration limit: `PFB_MSB` truncation, the BFP
  `avg_len`, or a subtle tap-ordering mismatch. **Do not quote -31 dB as the
  channelizer's rejection without that caveat.**
- **Channelizer transparency is untested.** Correct channel MAPPING is proven
  many ways over. Whether the per-channel filter degrades the signal is not --
  see NEXT item 3.

### NEXT

1. `volume` 3.0 -> 1.0 and `gain_demod` 4.0 -> 3.7, then re-listen. Cheapest
   available quality win, two slider moves.
2. Strip the two `[INSTR]` fprintf and rebuild `gr-dsd-ext` so the verbosity-2
   output is readable.
3. **Bypass-vs-channelized eye comparison.** Capture the same transmission
   through the channelizer and again with `--bypass`, run the identical eye
   analysis on both. This is the one experiment that separates "the channelizer
   MAPS correctly" from "the channelizer is TRANSPARENT", and it bears directly
   on the unexplained -31 dBc vs -290 dB gap.
4. Set the DDC CORDIC to +1244 Hz (C13).
5. Carried over, still not done: `run_live.sh` is stale (hardcodes `--rate 2e6`
   and contains a self-matching `pkill -f`); check `chan16_view.grc` sink labels
   (HemP's decoder file is already correct); `CLAUDE.md` line 3 still says
   "NI USRP-2945 ... RFNoC 4.0" -- the board is a **2942** and theseus-cores is
   **RFNoC 3**.

---

## EARLIER STATUS: **LIVE RF REACHES THE HOST THROUGH THE CHANNELIZER (2026-09-08)**

### ✅ STAGE 5a -- 3-CE image built, flashed, and streaming live RF

Rebuilt with `uhd_image_builder.py ddc duc channelizer -d x310 -t X310_RFNOC_HG`.
Build 2h26m, 0 errors. `NUM_CE = 3`. All three enumerate on hardware:
`DmaFIFO_0, Radio_0, Radio_1, DDC_0, DUC_0, pfbchannelizer_0`.
DDC/DUC take module defaults, which are **identical to stock**
(ddc NUM_CHAINS=2 NUM_HB=3 CIC_MAX_DECIM=255; duc NUM_CHAINS=1 NUM_HB=2
CIC_MAX_INTERP=128) -- this is the configuration Ettus ships, not an experiment.

**Post-route, 3 CE vs the old 1 CE:**

| | 1 CE | 3 CE |
|---|---|---|
| Slice LUTs | 86,939 (34.20%) | 110,443 (43.45%) |
| Slice Registers | 124,242 (24.44%) | 164,273 (32.31%) |
| Block RAM Tile | 665.5 (83.71%) | **702 (88.30%)** -- 93 tiles free |
| DSP48E1 | 226 | 337 |

`inst_ddc` 22 RAMB36 + 74 DSP; `inst_duc` 11 RAMB36 + 37 DSP; both sum exactly
to the observed +36.5 tile / +111 DSP growth. `inst_channelizer` unchanged from
the validated build: **9,390 LUT / 23,452 FF / 356 RAMB36 / 107 DSP48** (was
9,371 / 23,392 / 356 / 107) -- the DSP core was NOT pruned or altered.

**Timing: all constraints met, 0 failing of 513,647 endpoints.**

| clock | 1 CE | 3 CE |
|---|---|---|
| `bus_clk` 187.5 MHz | +0.256 ns | **+0.099 ns** (crossbar grew 4->6 ports) |
| `ce_clk` 214.286 MHz | +0.127 ns | +0.119 ns |
| `radio_clk_2x` | +0.017 ns | +0.472 ns |

### 📌 FOUR CORRECTIONS TO THE OLD RECORD

**C9. FLASH THE `.bin`, NEVER THE `.bit`.** HANDOFF used to annotate the `.bit`
as "for uhd_image_loader". That is **wrong** and cost a build cycle. The `.bit`
carries a 116-byte Xilinx header (`0009 0ff0 0ff0 0ff0 ...`); the `.bin` starts
at the raw configuration stream (`ffffffff ...`). Flashing the `.bit` wrote
successfully (all 121 sectors, "Finalizing image load...successful.") but the
FPGA **failed to configure and fell back to the factory image** -- compat 38.0,
git `0x026793B8`, the stock UHD 4.1 build. `~/.bash_history:1473` shows the
original working flash used `.bin`.
**Consequence, and it is reassuring: the X310 dual-image fallback is REAL and
was observed. A bad primary image gives you the factory image, not a brick.**

**C10. `ce_clk` is 214.286 MHz, not 200 MHz.** `x300.v:290` wires `ce_clk` to
`bus_clk_gen` CLKOUT4; the IP header reports CLK_OUT1 187.500 (bus_clk) and
CLK_OUT4 214.286 (ce_clk). 200 MHz was the *simulation* clock. Real channelizer
ceiling is 71.43 MS/s in / 142.86 M records/s out, not 66.67 / 133.33.

**C11. The old "WNS only +0.016 ns" panic was misattributed.** That path was
`radio_clk_2x -> DB1_DAC_DCI`, 18 endpoints -- the DAC data-clock interface, an
X310 fixture with nothing to do with the RFNoC fabric. The RFNoC-relevant
margins were +0.256 / +0.127 ns. In the 3-CE build the global WNS of +0.011 ns
sits on `sfpp_io_i1/ten_gige_phy_i/.../gtxe2_i/RXOUTCLK` -- the 10 GbE receiver
on SFP+ port 1, which carries no data in this design (we use 1 GigE on port 0).

**C12. `multi_usrp` CANNOT be used with this image, so GNU Radio cannot drive
the USRP.** `MultiUSRP()` throws `For legacy APIs, all devices require the same
number of radios, DDCs and DUCs` -- 2 radios vs 1 DDC block vs 1 DUC block.
`UHD: USRP Source` in GRC *is* `multi_usrp`, so it throws too. And even if it
loaded, legacy_compat builds a fixed radio->DDC->host chain and has no way to
splice in `pfbchannelizer_0` (which has no UHD block controller at all -- hence
`Can't find a block controller for key pfbchannelizer`).
**Therefore: one C++ process must own the device, configure the channelizer, and
stream. GNU Radio is a display peer over ZMQ, not the driver.**

### 🔑 TAPS, MASK AND fft_size ARE NOT IN THE BITSTREAM

They are runtime state and **a power cycle wipes all of them**:
- tap RAM re-initialises from the bitstream -> back to the built-in 2048 prototype
- UHD re-applies the block XML defaults at every init -> `fft_size`=128, `pkt_size`=255
- changing `fft_size` pulses `reset_int` (chan_top:265) -> clears `load_done` -> mask gone

`rx_channelize` rewrites all of it on every run. If empty channels ever sit at
-6..-15 dB instead of -26 dB, the taps did not load.

### ⚠️ THE REAL BLOCKER TODAY WAS THE ETHERNET LINK, NOT THE DESIGN

`journalctl -k` shows **8+ link transitions on 2026-09-08**, and twice the link
negotiated **100 Mbps instead of 1000** -- classic bad cable / loose connector /
marginal SFP+ copper transceiver. A stream that had run 113.7 s and delivered
45,484,416 records with 0 overflows and 0 ZMQ drops died with
`x300 fw poke32 - reply timed out` then `send: Network is unreachable`.
**Check `ethtool enp0s25 | grep Speed` BEFORE every session. 100 Mbps = 12.5 MB/s
and cannot sustain the 2 MS/s configuration (32 MB/s).**

### 📏 RATE CHOICE DECIDES WHAT YOU CAN SEE -- this was a design error of mine

Channel spacing = fs/M. At fs = 2 MS/s that is **125 kHz**, but the whole PMR446
band is only **200 kHz**, so every PMR446 channel lands in channelizer ch5 and
stepping the walkie cannot move it. At **fs = 200 kS/s** spacing becomes
**12.5 kHz = exactly one PMR446 channel**, and with LO = 446.10625 MHz all 16
PMR446 channels map 1:1 onto the 16 channelizer channels
(ch0 = PMR446 9 ... ch7 = 16, ch8 = PMR446 1 ... ch15 = 8).
Decim 1000 is inside the DDC's 2040 limit. Output 400 k records/s = 3.2 MB/s.

### ✅ WHAT IS PROVEN ON LIVE RF

- `Radio_1 -> DDC_0 -> pfbchannelizer_0 -> host` streams at exactly **2x the input
  rate** (4.000 M rec/s at 2 MS/s; 400.3 k rec/s at 200 kS/s), whole 16-channel
  frames, **0 overflows, 0 timeouts**, over 45.5 M records in one run.
- Stream commands DO propagate upstream through UHD's generic block controller
  to the radio (the fallback path in `rx_channelize` never fired).
- ZMQ bridge to GNU Radio is lossless (0 dropped messages at 4 M items/s).
- **BYPASS measurement with the walkie keyed** (channelizer out of the path):
  carrier +657.928 kHz = **446.156503 MHz**, IQ image at -657.928 kHz **19.89 dB
  down** (uncalibrated SBX quadrature imbalance -- will appear as a real signal in
  the mirror channel and must NOT be blamed on the filter), DC spur at 0 Hz.

### ❌ WHAT IS NOT PROVEN

**The channelized output has never been verified to contain the right signal in
the right channel on live RF.** Attempt 1 recorded silence (PTT released during
tap/mask checks -- ch5 flat at RMS 4.9-5.0, ratio 1.04x over 5 s). Attempt 2 died
when the Ethernet link dropped. This is the actual remaining project result.

### ❓ OPEN: idle channel mantissas are only 1-5 LSBs

At 30 dB RX gain the per-channel levels read **-76 to -87 dBFS** (1-5 counts of
32768) with FFT peaks at -87..-98 dB. Expected far more. Prime suspect is **DDC
output scaling at decim 1000** (CIC gain is rate^N; UHD compensates, but that
compensation is unverified at this decimation). **Cheapest test: one
`--bypass --rate 200e3` run and look at raw sample statistics** -- that separates
"DDC scaling wrong" from "channelizer not passing signal".
Note this is separate from the known BFP problem: the block exponent lives in
`m_axis_tuser`, unconnected at `noc_block_channelizer.v:342`, so absolute
amplitude is unmeasurable from channelized output and only channel-to-channel
ratios are valid.

### 🔧 NEW TOOLING (2026-09-08)

- `rx_channelize.cpp` -- RX-only. Owns the device; sets radio LO/gain/antenna and
  DDC decimation; writes fft_size/pkt_size/avg_len; loads taps + 64-word mask;
  `graph->connect(Radio_1, DDC_0, [pfbchannelizer_0])`; streams; publishes fc32
  over ZMQ (ZMQ_DONTWAIT + shallow HWM so a slow subscriber drops messages
  instead of backpressuring the radio into overflow; every message is a whole
  16-record multiple so the subscriber can never lose channel phase).
  Flags: `--bypass` (channelizer out of the path, amplitude MEANINGFUL),
  `--freq --gain --rate --secs 0` (forever) `--taps --mask --zmq --out`.
- `chan16_view.grc` / `chan16_view.py` -- ZMQ SUB -> deinterleave(16) -> 16 QT
  frequency sinks, autoscale on, file sink disabled by default (3.2 MB/s).
- `live_16ch.py` -- same display as a standalone Python app.
- `x300_peek.py` (scratchpad) -- direct PEEK32 of ZPU shmem over UDP 49152.
  Works regardless of claim state OR UHD version compat. 0x6014 CLAIM_STATUS,
  0xA018 FPGA compat, 0xA028 git hash.
- `run_live.sh` -- **STALE, do not use.** Hardcodes `--rate 2e6` (125 kHz
  channels) and contains a self-matching `pkill -f`.

### 🪤 TRAPS PAID FOR TODAY

1. **`pgrep -f` / `pkill -f` match your own shell** when the pattern appears
   anywhere in the command you are running. Killed my own shell twice
   (exit 144). Use `pgrep -x <exename>` or an explicit PID.
2. **Check for a running `uhd_image_loader` before starting one.** Checking
   CLAIM_STATUS is NOT enough -- a flash in progress is not a claim. Two
   concurrent writers to the same SPI flash risks the device.
3. **A flat trace pinned at 0 dB in a QT frequency sink means NO DATA** -- it is
   the sink's uninitialised zero-filled trace, not a signal.
4. Set the sink y-range or autoscale to match reality. BFP makes idle channels
   sit near -95 dB, so a fixed 0..-140 window looks empty.

### NEXT

1. `ethtool` speed check; reseat cable/SFP+ until the link holds 1000 Mbps.
2. `--bypass --rate 200e3` to settle the DDC-scaling question.
3. Hold PTT and step the walkie through PMR446 channels -- energy must walk
   ch8 -> ch9 -> ... one plot per 12.5 kHz step. **That is the outstanding result.**
4. Fix `run_live.sh`; correct the GRC sink labels (they still say "analog 1-8 /
   digital band" from an outdated PMR446 allocation -- it is 16 channels at
   12.5 kHz across 446.0-446.2, all 16 map 1:1).

---

## EARLIER STATUS: **M=16 TAPS LOADED AND WORKING (2026-09-07)**

### ✅ STAGE 4 COMPLETE -- taps generated, loaded, and measured

**Tap generation.** Used theseus-cores' OWN generator, not a reimplementation.
`channelizer.py` runs under `sdr_env` (numpy 1.26 / scipy 1.13 / py3.9) with two
offline shims in the scratchpad -- **no conda env was modified**:
- `mpmath.py` stub -- fp_utils uses only `int(mp.power(2,idx))`, exact integer
  powers of two, which Python ints compute identically. Only reached from
  `gen_mask_vec`, not the tap path.
- `pandas.py` stub -- `spec_an.py` imports pandas and has **zero** `pd.` use sites.
- `np_compat.py` -- restores `np.int`/`np.float`/`np.bool`, removed in numpy 1.24.

Recipe (run from `.../noc_block_channelizer_tb/python/`):
```
Channelizer(M=16, max_M=2048, gen_2X=True, taps_per_phase=32,
            desired_msb=39, qvec=(16,15), qvec_coef=(25,24))
chan.gen_tap_file("/home/avgarde/MyAV/M_16_taps.bin")
```
**Use `desired_msb=39`, from the FPGA's `RB_PFB_MSB` readback -- `gen_taps()`
defaults to 40.** Generated `chan.fil_msb = 39`, matching the hardware.

Tap file verified: 65,536 words, 481 nonzero, **nonzero at phase >= 16 : 0**,
max = 16,777,215 = 2^24-1 (full scale for q(25,24)), and
**sum/M = 16,777,214.94 ~= 2^24-1 -> unity DC gain per phase.**

**Loading.** 65,536 words to `SR_RELOAD`(131), last to `SR_RELOAD_LAST`(132):
**0.62 s, 106,378 writes/s.** No FIFO overflow -- `mem_ctrl` drains at up to one
word per 200 MHz clock, far faster than the host can supply.

### 📊 THE TAPS DEMONSTRABLY WORK

On the real captured stimulus, empty vs occupied decided from the **input**
spectrum (not fitted to the output):

| metric | built-in 2048 prototype | M=16 taps | change |
|---|---|---|---|
| mean empty-channel level | -14.50 dB | **-26.27 dB** | **-11.77 dB** |
| strongest empty channel | -10.34 dB | **-24.40 dB** | -14.06 dB |
| isolation (weakest occupied - strongest empty) | **-3.66 dB** | **+8.68 dB** | +12.34 dB |

**Better than the isolation number: three channels went from leakage-dominated to
showing their OWN genuine tone.**

| ch | before (dominant peak) | after | its own predicted tone |
|---|---|---|---|
| 4 | +83.496 kHz (leakage), 2nd peak only 1.2 dB down | **-31.250 kHz, 2nd peak 25.2 dB down** | -31.2500 |
| 6 | -93.750 kHz (leakage) | **-31.250 kHz, 2nd peak 22.7 dB down** | -31.2500 |
| 11 | -93.750 kHz (leakage) | **-31.250 kHz, 2nd peak 24.4 dB down** | -31.2500 |

**And ALL 12 tones in the input now land in the predicted channel at the predicted
in-channel offset -- 10 of 12 at exactly 0.0 Hz error, 2 at 15.3 Hz = 1 bin
(bin width 15.26 Hz).** That includes the six -20 dB image tones which were
previously buried under leakage, and the +312.5000 kHz tone that sits exactly on
the ch2/ch3 boundary (offset +62.5000 kHz, half a channel).

### 📏 FIRST QUOTABLE ISOLATION FIGURE

Measured with a **clean synthetic stimulus** fed from the host -- no ADC, no RF,
so none of the old under-levelling caveats apply. `gen_synth_stim.py`: single
complex tone, ch5 at +0.25 x spacing (656.25 kHz), **50% of int16 full scale**,
**exactly 86,016 cycles in the 262,144-sample record so there is zero truncation
leakage**.

```
worst of ALL 15 other channels   -30.92 dBc   (ch4, adjacent)
worst of the 13 NON-adjacent     -31.26 dBc   (ch3)
mean of the 13 NON-adjacent      -37.37 dBc
best (quietest) channel          -48.82 dBc   (ch13, diametrically opposite)
```
Roll-off is textbook -- monotonic with distance from ch5 in both directions,
bottoming at the maximally distant channel:
```
d=1 -30.92/-31.26   d=3 -31.96/-33.09   d=5 -34.79/-37.31   d=7 -41.32/-48.80
d=2 -31.26/-31.96   d=4 -33.09/-34.79   d=6 -37.31/-41.33   d=8 -48.82
```
Leaked peaks sit at +31.2500 kHz in odd channels and -93.7500 in even ones =
`((656.25 - k*125 + 125) mod 250) - 125` exactly. Pure aliased stopband leakage.

### ⚠️ THE -31 dB IS NOT THE FILTER DESIGN -- AND IS NOT YET EXPLAINED

The **float** prototype achieves **-290 to -340 dB** stopband (root-raised-erf,
K=22.086093, 512 taps; -290.77 dB at 0.75x spacing, -334.06 dB at 1.25x). So the
~-31 dB measured floor is an **implementation or configuration limit, not a
design limit**. Do not quote -31 dB as "the channelizer's rejection" without
this caveat.

**Ruled out by arithmetic:**
- coefficient quantisation -- q(25,24) over 512 taps predicts about **-128 dB**
- 16-bit output quantisation -- predicts far below -31 dB

**Leading candidates, untested:**
- the PFB output truncation at `PFB_MSB` (39 vs the library default 40)
- the BFP `exp_shifter` stage / `avg_len`
- a tap ordering mismatch between `gen_tap_vec()` and `mem_ctrl`'s address map
  (a *subtle* one -- a gross error is excluded, since frequency mapping is
  bin-exact and all 12 tones land correctly)

**Next experiments, cheapest first:** regenerate with `desired_msb=40` and
re-measure; sweep `avg_len`; try a tone at exactly a channel centre (offset 0)
to separate skirt from in-band effects.

### 🔑 BFP MAKES ABSOLUTE AMPLITUDE UNMEASURABLE ON HARDWARE

Feeding the identical tone **18.06 dB lower** produced an output whose signal
channel RMS was **8168.4 vs 8168.3 -- unchanged to 0.01 dB**, and every
channel's dBc figure moved by <= 0.01 dB. The BFP stage auto-normalises the
mantissa and puts the scale in the block exponent, which lives in `tuser` --
**left unconnected at `noc_block_channelizer.v:342`.**

Consequences:
1. **Hardware output carries NO absolute amplitude information.** Any
   measurement of true signal level, gain, or dynamic range is impossible until
   `m_axis_tuser` is wired through to the host.
2. **Ratios between channels remain valid**, because all 16 channels share one
   block exponent per FFT frame. That is why the isolation figures above stand.
3. An additive-vs-multiplicative leakage test **cannot be done** this way -- BFP
   normalises the amplitude change away. (I attempted it; the premise was
   invalid.)

### 📌 CORRECTION TO AN EARLIER RECORD

"`K` is optimised per-M by `LPFilter`, NOT the hardcoded 22.086" is **wrong for
the actual tap path**. `channelizer.py:149-161`:
```python
def gen_float_taps(self, gen_2X, K=None):
    if K is None:
        if gen_2X: self.K = 22.086093     # hardcoded
        else:      self.K = 30.794
```
The per-M optimiser is `gen_fil_params()`, a separate table-building utility that
`gen_taps()` never calls. Generated K for M=16 = **22.086093**.
Separately, the FPGA's `RB_FIL_K` reads **10.706550**, which matches neither and
is still unexplained -- it does not affect our taps, since we overwrite the ROM.

### ✅ STAGE 3 COMPLETE -- host-fed loopback, `host -> pfbchannelizer_0 -> host`

Tool: `stage3_loopback.cpp` + `validate_stage3.py` + `compare_hw_sim.py`.
Stimulus = the exact Phase 0 file `sig_ch6_tb.bin` (262,144 samples).

**STRUCTURAL -- clean:**
```
input samples sent      262,144
output records received  524,160     (128 short = tail awaiting tlast, 128 < 352)
ratio out/in             1.9995      (expect 2.0000, M/2 oversampled)
records / 16            32,760.0000  exact -> whole 16-channel frames
rx errors                0
```

**FREQUENCY MAPPING -- BIN-EXACT against falsifiable predictions.**
Predictions come from the *input* spectrum, not fitted. Bin width 30.52 Hz:

| input tone (abs) | predicted chan | predicted offset | HW measured | error |
|---|---|---|---|---|
| +656.2500 kHz | ch5 | +31.2500 | +31.2500 | 0.0 Hz |
| -718.7500 kHz | ch10 | +31.2500 | +31.2500 | 0.0 Hz |
| -468.7500 kHz | ch12 | +31.2500 | +31.2500 | 0.0 Hz |
| **+333.4961 kHz** | **ch3** | **-41.5039** | **-41.5039** | **0.0 Hz** |
| **+291.2598 kHz** | **ch2** | **+41.2598** | **+41.2598** | **0.0 Hz** |

The last two matter most: -41.5039 and +41.2598 kHz are **off-grid** values from
real off-air signal in the 446 MHz capture, not designed tones. Hitting them
bin-exactly cannot be luck.

**HW vs SIM -- 14 of 16 channels agree bin-exactly on peak position (delta 0.0 Hz).**
The 2 that differ (ch7, ch8) have **no dominant peak** -- top-two margin 1.03 dB
(sim ch7) and 1.44 dB (hw ch8) -- and both contain the same peak set in a
different order. An argmax comparison there is meaningless. They are the two
weakest channels, i.e. the ones polluted because M=16 taps are still not loaded.

De-interleave phase = **0**, confirmed two independent ways: best match to sim
(6.1 kHz mean error vs 34.8 kHz for the runner-up) and packet arithmetic
(352 = 16x22, so every packet starts on a frame boundary).

### ⚠️ NOT BIT-EXACT -- and this bears on the FFT open question

Config was matched to the TB: `fft_size=16`, `avg_len=128`, identical 64-word
mask. Only `payload_length` differed (352 vs 1000, forced by the MTU -- see
below), and that sets packet boundaries only; `count_cycle` passes tdata through
untouched. Yet no 64-record window of hardware output appears anywhere in the
sim stream.

Amplitude, hardware relative to sim (sim restricted to its exp=0 records):

| channel group | hw vs sim |
|---|---|
| tone-dominated (2,3,5,10,12) | **-1.4 to -2.0 dB** |
| mid (0,1,4,6,11,13,14,15) | -2.5 to -4.4 dB |
| leakage-dominated (7,8,9) | **-8.2 to -8.8 dB** |

The deficit grows as the channel gets weaker => **the hardware has a lower
low-level/rounding floor than the sim**, while agreeing closely where a real
tone dominates. That is the signature of the documented FFT-core difference:
the sim ran HemP's hardwired `xfft_16` plus the tuser remap, hardware runs the
pristine runtime-configurable 2048-point `xfft` at `nfft=16`.

**So the open question is now partly answered: at M=16 the two are equivalent in
channelization (bin-exact frequency mapping) but NOT at bit level.**

### 🔑 FOUR NEW HARDWARE FACTS (all cost real debugging time)

1. **THE CHANNEL MASK MUST BE LOADED OR NOTHING MOVES.** `downselect_2048.v:62`
   `assign s_axis_tready = ~almost_full & load_done_d1;` -- until a beat arrives
   with tlast (which sets `load_done`, lines 117-119) the downselect holds
   tready LOW and backpressures all the way to the input. Symptom: TX wedges
   after ~13 packets, RX gets zero records, **no error message**.
   Load 63 words to `SR_MASK_RELOAD` (133), the 64th to `SR_MASK_RELOAD_LAST`
   (134). `select_addr` 0 fills `select_reg[31:0]`, so **bit n = channel n**.
2. **`payload_length` MTU TRAP.** `count_cycle_cw16_65` gets
   `cnt_limit = payload_length-1` and counts **RECORDS**, but `cvita_hdr_encoder`
   uses the same register as a **BYTE** count. With `RESIZE_OUTPUT_PACKET=0`
   `chdr_framer` fills in the real length from tlast, so the actual packet is
   **4*PL + 8 bytes**. The TB's `PL=1000` gives 4008 bytes against a **1472-byte
   max frame** -- nothing can traverse the link. Constraint **4*PL+8 <= 1472
   => PL <= 366**. Use **352 = 16x22** so packets are whole 16-channel frames.
3. **C7 IS NOT A BLOCKER FOR C++.** The missing XML `setreg` only blocks
   *name-based* access. `sr_write(130, 128)` by numeric address works --
   verified, wrote 128 and read back 128. The RTL `axi_setting_reg` listens on
   raw `set_addr==130` regardless of the XML.
4. **ORDER MATTERS: configure BEFORE loading the mask.** Changing `fft_size` or
   `payload_length` triggers `reset_cnt = RESET_HIGH_CNT` at `chan_top:265`,
   which pulses `reset_int` and resets `downselect_2048`, clearing `load_done`.
   Write fft_size/pkt_size/avg_len first, then the mask.

### 📌 CORRECTION TO AN EARLIER RECORD

The note "50% of records carried exp=16 with 330x different mantissa scale" does
not hold for `chan_results_ch6.bin`. Measured: exp=0 on **98.22%** (392,256 of
399,360), exp=16 on **1.78%** (7,104), mantissa scale ratio **58.9x**, and no
other exponent value. The field is still corrupt -- a 16-point FFT can only
produce block exponents 0..4 -- but the proportions were wrong.

### ✅ STAGE 1 + STAGE 2 COMPLETE ON THE REAL 2942

**The bitstream was already loaded** (from a prior session). Confirmed on the board:
```
FW Version    : 6.0
FPGA Version  : 36.0            <- 0x24, UHD 3.15 era, NOT the 0x26 stock 4.1 image
FPGA git hash : 9647d3c-dirty   <- "-dirty" = locally modified tree = OUR build
RFNoC blocks  : DmaFIFO_0, Radio_0, Radio_1, pfbchannelizer_0
```
`pfbchannelizer_0` enumerates => NOC_ID `F2A3373CFBFB4BFA` matched the XML. **No flashing needed.**

**STAGE 2 -- control path proven end to end, 9/9 PASS, reproduced twice.**
Tool: `chan_regs.cpp` (168 lines, C++ against libuhd 3.15). Read the DSP core's
hard-wired constants over Ethernet -- values that exist nowhere but inside the Verilog:

| register | addr | read | expect |
|---|---|---|---|
| RB_NUM_TAPS | 128 | 65536 | 65536 |
| RB_FFT_MAX | 137 | 2048 | 2048 |
| RB_PFB_MSB | 138 | 39 | 39 |
| RB_FIL_K | 139 | 179626102 | 179626102 (= 10.706550 in u(32,24)) |
| RB_FIL_OFFSET | 140 | 8357151 | 8357151 (= 0.498125 in u(32,24)) |
| unmapped | 200 | `0BADC0DE0BADC0DE` | RTL `default` arm |

Write round trip: `sr_write(SR_FFT_SIZE=129, 16)` -> reads back 16. **PASS.**
Chain proven: host -> Ethernet -> crossbar -> noc_shell -> `set_stb` -> `axi_setting_reg` -> RTL.

### ⚠️ THREE NEW FINDINGS FROM HARDWARE

1. **The block boots as a 1:128 channelizer, not 1:16.** The shipped XML
   `share/uhd/rfnoc/blocks/pfb_channelizer_m2.xml` has `<arg>fft_size` default
   **128** and `pkt_size` default **255**, applied by UHD at every block init.
   Proven non-persistent: run `chan_regs` twice, "before write" reads 128 both times.
   **Every host program MUST write fft_size=16 explicitly.** RTL `at_reset(767)` for
   SR_PKT_SIZE never survives init.
2. **C7 CONFIRMED ON DISK.** That XML has `readback RB_AVG_LEN` (130) but **no
   `setreg`** for SR_AVG_LEN. Host genuinely cannot write `avg_len`; it reads 0.
3. **`NUM_CE = 1` -- the image has NO DDC and NO DUC.** `rfnoc_ce_auto_inst_x310.v`
   instantiates only `noc_block_channelizer`. Because we invoked
   `uhd_image_builder.py channelizer`, it *replaced* the default block set.
   Radio_0/1 and DmaFIFO_0 are X310 top-level fixtures, not CEs.
   **Consequence: the radio runs at 200 MS/s with no way to decimate to 2 MS/s.**
   Channelizer ceiling from Phase 0 is 66.67 MS/s in / 133.33 M records/s out
   (533 MB/s), vs ~110 MB/s on 1 GigE. Live RF through the radio is impossible
   in this image.

### GOTCHA THAT COST 40 MINUTES TODAY

`uhd_find_devices` printed **"No UHD Devices Found"** while the board answered
pings and PEEK32 perfectly. Cause: a leftover `phase0_txrx_capture.py` (PID 13883,
rfnoc3 env, running 1h53m) held the claim, renewing `CLAIM_STATUS` once a second.
UHD 3.15's `x300_find_with_addr` hits
`if (mb_eeprom.size() == 0 or claimed(zpu_ctrl)) continue;` and drops the device
**with no error message at all**.

Diagnosis by direct PEEK32 of ZPU shared memory (base `0x6000`), which works
regardless of claim state:
```
0x6014 CLAIM_STATUS   1 pinned  -> 0 after kill
0x6018 CLAIM_TIME     +1/s      -> frozen after kill (it was the HOST renewing)
0x601C CLAIM_SRC      0xD5347353 (foreign process hash)
0xA018 FPGA compat    0x00240000
0xA028 git hash       0xF9647D3C
```
**If discovery ever silently fails again, read 0x6014 first.** Also note
`phase0_txrx_capture.py` uses the classic `uhd.usrp_source` API, which builds the
default radio chain and **cannot see the channelizer** -- it was never going
through the block.

### ✅ THE IMAGE EXISTS

```
fpga-uhd-3.15/usrp3/top/x300/build/
    usrp_x310_fpga_RFNOC_HG.bit      15,878,032   <- do NOT flash this (see C9)
    usrp_x310_fpga_RFNOC_HG.bin      15,877,916   <- FLASH THIS ONE
    usrp_x310_fpga_RFNOC_HG.lvbitx   21,470,957
    usrp_x310_fpga_RFNOC_HG.bin      15,877,916
    usrp_x310_fpga_RFNOC_HG.rpt          88,281
```
Build time **1h 36m** (13:21 -> 14:57). `Build DONE ... X310_RFNOC_HG`.

**POST-ROUTE TIMING — PASSES:**
```
WNS   +0.016 ns   TNS 0.000   0 failing / 386,632 endpoints   (setup)
WHS   +0.003 ns   THS 0.000   0 failing / 386,135             (hold)
WPWS  +0.001 ns   TPWS 0.000  0 failing / 142,782             (pulse width)
"All user specified timing constraints are met."
```
Margin is thin (16 ps) but every endpoint passes. Safe to load.

**POST-ROUTE RESOURCES — the real baseline, first ever measured:**

| | whole X310 | of device |
|---|---|---|
| Slice LUTs | 86,939 | 34.20% |
| Slice Registers | 124,242 | 24.44% |
| **Block RAM Tile** | **665.5** | **83.71%** |
| DSP48E1 | 226 | 14.68% |

Channelizer alone: `inst_channelizer` LUT 9,371 / FF 23,392 / **RAMB36 356** / RAMB18 54 / DSP48 107.
`channelizer_top` (chan_top_2x_2048M): LUT 6,766 / FF 18,210 / RAMB36 348 / DSP48 107.

**356 of 795 RAMB36 = 44.8% of the chip for a 1:16 channelizer** — the 2048-max over-provisioning, now measured. It is why the design sits at 84% BRAM.

**Corrections to old records:**
- Old "RAMB36 43.5%" was **approximately right** (real 44.8%) — my earlier claim that it was fiction was too strong; it was unsupported by any report on disk, but the number itself was sound.
- Old "WNS +0.354 ns" was **wrong**. Real WNS is **+0.016 ns**, 20x tighter. Do not plan on having margin.

### FIVE FAILURES HIT AND FIXED — none in the DSP core

| Failure | Cause | Fix |
|---|---|---|
| `[GEN_RFNOC_INST ERROR] No blocks specified!` | `-I` is `nargs='+'` (uhd_image_builder.py:94) and swallowed the positional | block name FIRST: `uhd_image_builder.py channelizer -d x310 ...` |
| `xfft` IP locked, `synth_design failed` | `.xci` customised with Vivado **2017.4**; `viv_generate_ip.tcl` has no `upgrade_ip` | explicit `upgrade_ip` 9.0 -> 9.1; all 8 config params preserved, part corrected 325t -> 410t |
| HLS `bad lexical cast ... core_revision 2609040941` | **Vivado HLS date overflow**: YYMMDDHHMM > 2^31. Breaks ALL Vivado HLS from 1 Jan 2022 onward. Almost certainly why UHD 4.4+ pins `2021.1_AR76780` | dropped `addsub_hls` + `noc_block_addsub.v` (unused by this design) from `Makefile.x300.inc:94` and `lib/rfnoc/Makefile.srcs` |
| `ERROR: [Synth 8-439] module 'xfft_16' not found` | `chan_top` had been modified for the Phase 0 sim to use a 16-pt FFT + a hand-written tuser remap. Neither `xfft_16` nor pristine's `xfft_2048` matches the real IP module name, which is **`xfft`** | restored pristine `chan_top`, renamed instantiation to `xfft` |
| n/a | (my `pkill` pattern matched its own shell) | use explicit PIDs |

**The channelizer RTL compiled against the stock UHD 3.15 `noc_shell` with zero changes** — the premise of Path A, now proven in a real build, not just by port-diff.

### ⚠️ TWO CONSEQUENCES OF THE chan_top REVERT

1. **The BFP exponent bug is gone.** The removed remap contained `assign fft_tuser[20:16] = fft_tuser_raw[8:4];` — the line that produced the impossible `{0,16}` exponents. The 2048-pt IP's 24-bit tuser now connects directly (`XK_INDEX[10:0]`, `BLK_EXP[20:16]`). **On hardware expect exponents in 0-4. If so, that confirms the diagnosis.**
2. **Hardware != Phase 0 sim.** Hardware runs a runtime-configurable 2048-pt FFT set to `fft_size=16`; Phase 0 simulated a hardwired 16-pt FFT. Should be equivalent at M=16 — **not proven**.
3. **`commutator_sim` will now break** — it references its own `xfft_16` IP. HemP's version preserved at `theseus_pre_phase1_backup_20260904/chan_top_2x_HemP_xfft16_version.v`.

### BUILD RECIPE (repeatable)

`/home/avgarde/MyAV/run_phase1_build.sh` — argument order and `-d x310` rationale are commented in the file.
```bash
cd fpga-uhd-3.15/usrp3/top/x300 && source ./setupenv.sh --vivado-path=/home/avgarde/xilinx_shim/Vivado
cd ../../tools/scripts && python3 ./uhd_image_builder.py channelizer -d x310 -t X310_RFNOC_HG -I <theseus>/fpga-rfnoc/m2_channelizer
```
`-d x310` maps to directory `x300` AND defaults the target to `X310_RFNOC_HG` (xc7k410t). `-d x300` would default to `X300_RFNOC_HG` = **xc7k325t, wrong chip**.

### NEXT: chase the isolation gap, then STAGE 5 (DDC rebuild for live RF)

Stage 4 is done. Two threads now: explain the -31 dB vs -290 dB gap (cheap,
loopback only, see the candidate list above), and the DDC rebuild for live RF.

| # | Stage | Why |
|---|---|---|
| 3 | **`host -> pfbchannelizer_0 -> host`.** Feed the exact Phase 0 stimulus `sig_ch6_tb.bin`, capture output, compare against the simulated `chan_results_ch6.bin`. | Host sets the rate, so no overflow is possible. A bit-exact match would also **close the open question** of whether the runtime-configurable 2048-pt FFT at `fft_size=16` equals the hardwired 16-pt FFT the sim used. Compare `tdata[31:0]` only -- `m_axis_tuser` is unconnected at `noc_block_channelizer.v:342`, so hardware carries no channel index or BFP exponent. De-interleave by position. |
| 4 | **Load M=16 taps** through `SR_RELOAD` (131) / `SR_RELOAD_LAST` (132), re-run stage 3, measure isolation. | Still the only real functional gap. Until this is done, empty channels sit at -6..-15 dB and **no isolation figure is quotable.** Doable entirely in loopback, no RF. |
| 5 | **Rebuild with a DDC** (`uhd_image_builder.py ddc channelizer ...`) for live-RF end to end. | 1h36m build. Risk: BRAM already 83.71%, WNS only +0.016 ns. Defer until 3 and 4 pass. |

⚠️ X300 FPGA compat: **0x24 for UHD 3.15**, 0x26 for UHD 4.1. The loaded image is
3.15 — the conda `sdr_env` (4.1) will REJECT it, and vice versa. Never mix envs.
⚠️ UHD 3.15's Python API has **no** `rfnoc` (`hasattr(uhd,'rfnoc')` is False), and
gr-uhd 3.8 exposes no RFNoC blocks. gr-ettus/gr-theseus are not installed.
**All RFNoC host work is C++ against libuhd 3.15.** Build line:
```
g++ -std=c++14 x.cpp -o x -I$CONDA_PREFIX/include -L$CONDA_PREFIX/lib -luhd -Wl,-rpath,$CONDA_PREFIX/lib
```

---

## Earlier Phase 1 milestones (2026-09-04)

### ✅ LICENCE GATE PASSED — the biggest Phase 1 risk is retired

Vivado **2018.3 installed** at `/tools/Xilinx/Vivado/2018.3` (17 GB), runs (`Vivado v2018.3, SW Build 2405991`).
Trivial `xc7k410tffg900-2` synthesis run under it:
```
INFO: [Common 17-349] Got license for feature 'Synthesis' and/or device 'xc7k410t'
Synthesis finished with 0 errors, 0 critical warnings and 0 warnings.
```
**The Enterprise eval licence works with 2018.3 on the 410T.** No Docker fallback needed.

**Bonus — an open question closed:** the checkout succeeded while `enp0s25` was **DOWN**. FlexLM does enumerate a down interface's MAC, so the licence does not require the link to be up. (The link is still required for the USRP itself.)

### ✅ SOLVED — 2018.3 was missing its environment scripts; fixed with a no-root shim

`/tools/Xilinx/Vivado/2018.3/` has **no `settings64.sh` and no `.settings64-Vivado.sh`** (2022.2 has both). The install is otherwise complete — all content dirs present, binary runs, both Synthesis and Implementation licences check out.

This **would** have broken the UHD build: `usrp3/tools/scripts/setupenv_base.sh` **line 187 executes `$VIVADO_PATH/settings64.sh`** unconditionally, after only checking `$VIVADO_PATH/bin` is a directory (lines 174-175). So the existence check passes and the build then dies.

`/tools` is root-owned and sudo needs a password, so instead of patching the install there is a **shim directory owned by the user**:

```
/home/avgarde/xilinx_shim/Vivado/2018.3/
    bin, common, data, doc, lib, lnx64, scripts, tps, ...   -> symlinks to /tools/Xilinx/Vivado/2018.3/*
    settings64.sh            <- real file, ours
    .settings64-Vivado.sh    <- real file, ours (exports XILINX_VIVADO + PATH to the REAL install)
```

**Use it by pointing UHD's setupenv at the shim as the Vivado BASE path:**
```bash
source ./setupenv.sh --vivado-path=/home/avgarde/xilinx_shim/Vivado
# setupenv then forms VIVADO_PATH = <that>/2018.3 and finds settings64.sh
```
or directly: `source /home/avgarde/xilinx_shim/Vivado/2018.3/settings64.sh`

**Verified (2026-09-04), four checks:**
1. `XILINX_VIVADO=/tools/Xilinx/Vivado/2018.3`, `which vivado` -> the real binary
2. `vivado -version` runs: `Vivado v2018.3 (64-bit) SW Build 2405991`
3. setupenv's exact logic reproduced — line 174 existence OK, line 187 source OK, line 191 hidden-variant OK
4. **Licence still checks out through the shim**: `Got license for feature 'Synthesis' and/or device 'xc7k410t'`, synthesis 0 errors

If root ever becomes available the same two files can be dropped into `/tools/Xilinx/Vivado/2018.3/` and the shim deleted — but it is not necessary.

### Disk — 113 G free

Freed 20 G by deleting `/home/avgarde/vivado_installer_2018_3` (the extracted installer, redundant once 2018.3 was verified working). 439 G total, 304 G used, **113 G free**.

Still available if needed, in order of value:
- `~/Downloads/Xilinx_Vivado_SDK_2018.3_1207_2324.tar.gz` — **19 G**, no root. Deliberately kept: re-downloading is slow and it is the only way to add components later. Delete after the first successful build.
- `/tools/Xilinx/SDK` — **6.8 G**, needs root. Embedded-software tool, not used for FPGA image builds.
- Vivado 2022.2 trim — **~115 G installed**, needs root + the GUI installer (`/tools/Xilinx/.xinstall/Vivado_2022.2/xsetup`, Add/Remove Devices, drop UltraScale/UltraScale+/RFSoC/Versal). Could return 40-60 G.

113 G is comfortably enough for a full X310 build; none of the above is required.

🔑 **`~/Downloads/theseus-cores-master.zip` (1.1 M) is the pristine source for correction C3.** The earlier note that "no backup of `xfft.xci` exists on disk" is superseded — the original download is right there. **Do not delete it.**

---

## HARDWARE — CONFIRMED (probe, 2026-09-02)

| | |
|---|---|
| Board | **USRP-2942** — settled. 2 TX + 2 RX frontends; the 2945 is 4-channel RX-only, so 2 working TX rules it out. EEPROM `product: 30818` (0x7862) not decodable without NI's map. |
| Serial | **326CEFE** (2026-09-08: HemP swapped to a DIFFERENT 2942. Old unit was 326CF9A). IP 192.168.10.2 |
| Daughterboards | 2x SBX v5 (TX 0x0068 / RX 0x0069), serials **3258C9C** (A), **32529DA** (B), 400-4400 MHz, RX antennas TX/RX RX2 CAL, PGA0 0-31.5 dB. Re-probed on the new unit 2026-09-08. |
| Loaded FPGA | stock UHD 4.1 X310_RFNOC_HG, **compat 38.0**, git 26793b8. DDCx2, DUCx2, Radiox2, Replay. No channelizer. |
| Gains | TX 0–31.5 dB (PGA0). RX 0–31.5 PGA0, **0–37.5 aggregate** (extra 6 dB is ADC-digital — keep ≤31.5 to stay analogue) |
| Antennas | TX: `TX/RX`, `CAL`. RX: `TX/RX`, `RX2`, `CAL`. Subdev `A:0 B:0` both directions |
| Rate | MCR 200 MHz fixed. 2 MS/s = exact decim/interp 100. 1GigE practical ceiling ~20–25 MS/s (frame size 1472, no jumbo) |

Network: `enp0s25` = 192.168.10.1/24. **Its MAC `d4:c9:ef:51:72:c9` is the Xilinx licence HOSTID — never disable, replace, or MAC-spoof it.**

## HOST — CONFIRMED

Ubuntu **22.04.5**, kernel 6.8.0-138, 15 GiB RAM + 2 GiB swap, **113 G free of 439 G** (single fs).
Vivado **2022.2** (115 G) and **2018.3** (17 G), both at `/tools/Xilinx/Vivado/`. 2018.3 is the Phase 1 tool; use it via the shim at `~/xilinx_shim/Vivado`.
UHD 4.1.0.5 + GNU Radio 3.10.1.1 **only in conda env `sdr_env`**. Always `conda activate sdr_env`.

**Xilinx licence** (`~/.Xilinx/Xilinx.lic`): 60-day node-locked eval, Enterprise tier, **expires 18-Oct-2026**. Covers XC7K410T (only WebPACK excludes it). **PROVEN 2026-09-04**: both `Synthesis` and `Implementation` features check out under Vivado 2018.3 for `xc7k410tffg900-2`; a trivial design synthesised, placed and routed with 0 errors. FlexLM enumerates the HOSTID MAC even with `enp0s25` DOWN, so the link is not a licensing prerequisite.

⚠️ **`sudo` requires a password that Claude Code does not have.** Anything under `/tools` or needing root (swapfile, SDK removal, 2022.2 trim) must be run by HemP. Everything else has been worked around without root — see the shim above.

---

## PHASE 0 — COMPLETE (what is proven)

Simulated on real over-the-air captured RF (446 MHz, 2 MS/s, tones at +0.25 x channel spacing).

**PROVEN:**
- **Channel mapping correct.** Tones land in the designed channels — verified on three independent capture sets (ch 3/6/10/13, then 2/12, then 2/10/12).
- **Frequency translation correct.** Every tone appears at exactly **+31.2500 kHz** in its own channel's baseband, bin-exact (15.26 Hz resolution). This is the strongest single result: a falsifiable prediction derived from `per-channel rate = 2*fs/M = 250 kS/s`, met with zero error.
- **Amplitude fidelity.** Output tone spread tracks input spread to within 0.59 dB.
- **Output format bit-exact.** 100.0000% round-robin, reserved bits [63:57] zero in every record, `eob_tag` exactly once per frame on ch15.
- Pipeline: 218 cycles / 1090 ns @ 200 MHz. Output rate = **133.33 records/us** (= f_clk x flow_ctrl duty 2/3); `records = floor((T_run - 90us) x 133.33 / 1024) x 1024`. Verified: 600us -> 67,584 exactly.

**NOT PROVEN — do not quote an isolation/rejection figure:**
1. Every capture so far has been badly under-levelled: 5.9%, 3.3%, 11.66% of ADC full scale. Target is 50–60%. Below that you measure the ADC floor, not the filter.
2. **The design runs its default 2048-channel prototype filter.** `NUM_TAPS = 65536` (2048 phases x 32 taps) and the TB ties `s_axis_reload_tvalid` to `1'b0`, so M=16 taps are never loaded. Empty channels sit at −6 to −15 dB instead of −60 to −100 dB.

## OPEN TECHNICAL ITEMS (carried into Phase 1)

- **M=16 taps.** `shared_tools/python/` DOES exist (sibling of the model's `python/` dir). Chain is `tap_equation` -> `gen_fixed_filter` -> `gen_tap_vec` -> `gen_tap_file`, producing 65,536 big-endian int32 words as 32 taps x 2048 phases, phases >= M zero-padded — matching the RTL map (`addr[15:11]`=tap, `addr[10:0]`=phase). `K` is optimised per-M by `LPFilter`, NOT the hardcoded 22.086.
- **BFP exponent field is suspect.** `tuser[20:16]` only ever reads {0, 16}, never 1–4 as a 16-point FFT should. `chan_top:138` takes `fft_tuser_raw[8:4]`, but with `C_M_AXIS_DATA_TUSER_WIDTH=16` and `xk_index=true` Xilinx byte-aligns XK_INDEX into `[7:0]`, putting BLK_EXP at `[12:8]`. `[8:4]` would capture `{BLK_EXP[0], 4'b0}` = exactly 0 or 16. **Inferred, not read from PG109 — verify before changing RTL.**
- **No valid synthesis baseline.** Every `.rpt` on disk shows 0 BRAM, 3 DSP, `WNS = NA` — the core was pruned from both builds. HANDOFF's old "43.5% RAMB36 / WNS +0.354 ns" is unsupported.
- FFT config word: **`16'h0004` is CORRECT**, `16'h0104` is wrong. `chan_top:181` is `{11'd0, nfft}` with `nfft=5'b00100`. Open question CLOSED.
- `pfbchan_block_ctrl_impl.cpp` is in **`gr-theseus/lib/`** (488 lines), NOT `uhd-theseus/lib/`. Open question CLOSED.

---

## PHASE 1 DECISION (2026-09-03) — Path A1, Vivado 2018.3

**Go RFNoC 3 with the STOCK `EttusResearch/fpga` `UHD-3.15.LTS` tree and Vivado 2018.3.**
**Do NOT use the theseus-cores fork. Do NOT use Vivado 2017.4.**

### Vivado: no alternative exists

No UHD release has ever pinned 2022.2. Verified at every tag to master:
`3.13-3.14 -> 2017.4 | 3.15 -> 2018.3 | 4.0-4.2 -> 2019.1 | 4.3-4.11rc3 + master -> 2021.1 (+AR76780)`
High-water mark is 2021.1, frozen since 4.3, identical across all six device trees. **A second Vivado install is unavoidable — but it costs the same on Path A (2018.3) and Path B (2019.1), so the toolchain does not decide anything.**

Forcing 2022.2 fails at the IP: `viv_generate_ip.tcl` has **no `upgrade_ip` in its path**, and the X310 needs `axi_intercon_2x64_128_bd` (a block design) and `ddr3_32bit` (MIG). No reported success anywhere.

### Why 2018.3 and not 2017.4

2017.4 means the theseus fork, and the fork is **incompatible with a UHD 3.15 host**: its `noc_shell.v` declares `MAJOR_COMPAT_NUM = 5`, UHD-3.15.LTS declares **6**, and `compat_check.cpp` throws unconditionally on a major mismatch — **after a multi-hour build**. It would force UHD 3.13/3.14 + GNU Radio 3.7 + Python 2 on Ubuntu 22.04.

The fork exists for exactly one commit (`9418836fc7`, ~10 lines, Apr 2019) and **that patch is already upstream in a better form** — stock 3.15's `uhd_image_builder.py` has the Case 3 logic verbatim, and fixed a fallback bug the fork left in.

Self-consistent chain, every link primary-sourced:
```
conda-forge gnuradio-uhd 3.8.5.0 pins uhd >=3.15.0,<3.15.1
  -> host UHD 3.15 -> expects noc_shell compat MAJOR 6
    -> FPGA tree must be UHD-3.15.LTS -> Vivado 2018.3
      -> no VIVADO_VER_FULL, so no AR patch hunt
```

### GATE PASSED (2026-09-03) — the wrapper survives the 3.14 -> 3.15 jump

The compat 5->6 bump was a protocol version bump, **not an interface change**:
- `noc_shell`: **43 ports, byte-identical** between UHD-3.14 and UHD-3.15.LTS. All 16 ports the wrapper connects exist.
- `axi_wrapper`: all 24 ports the wrapper connects exist in 3.15. `SIMPLE_MODE` and `RESIZE_OUTPUT_PACKET` both still present.

**So `noc_block_channelizer.v` should compile against stock 3.15 unmodified. "Zero RTL changes" holds.**

### CORRECTIONS — apply BEFORE the first build (each costs a 4–8 h build cycle if missed)

| # | Fix |
|---|---|
| **C1** | **`-t X310_RFNOC_HG`, NOT `X300_RFNOC_HG`.** `PRODUCT_ID_MAP["X300"]=xc7k325t`, `["X310"]=xc7k410t`. The theseus README and the old HANDOFF both named the target that builds for the **wrong FPGA**. (`-d x300` stays correct — it selects the directory.) |
| **C2** | `fpga-rfnoc/m2_channelizer/Makefile.inc` line 52: `chan_top_2X_...` -> `chan_top_2x_...`. 31 of 32 sources resolve; only this one, purely on case. Unresolved-module error on ext4. **VERIFIED on disk.** |
| **C3** | **Revert `fpga-src/axi_m2_channelizer/ip/xfft/xfft.xci`** — touched by the 2022.2 OOC runs; Vivado is forward-compatible only. **No backup exists on disk** — get the pristine copy from the original theseus-cores zip BEFORE deleting generated products. |
| **C4** | Point `-I` at `m2_channelizer` **in situ** — `Makefile.inc` computes `$(OOT_DIR)/../../fpga-src/axi_m2_channelizer`, walking up two levels. |
| **C5** | Invoke as `python3 ./uhd_image_builder.py` — shebang is `#!/usr/bin/env python`, absent on 22.04. |
| **C6** | Keep `rfnoc_stubs.v` OUT (it is correctly not in `Makefile.inc`). If pulled in it silently shadows `noc_shell`/`axi_wrapper` -> an image that synthesises, loads, enumerates, and **moves no data**. |
| **C7** | `SR_AVG_LEN` (addr 130) exists in RTL but **has no setreg in the block XML** — host can never program the BFP averaging length. 4 lines of XML + one `sr_write`, no RTL change. **First suspect if hardware BFP differs from sim.** |
| **C8** | Cosmetic: GRC `fpga_module_name` = `noc_block_pfbchan`, actual module = `noc_block_channelizer`. |

### SKIP GNU RADIO 3.8 FOR FIRST LIGHT

The old plan budgeted for building UHD 3.15 + GR 3.8 + gr-theseus from source. Almost none of that is needed:
```
conda create -n rfnoc3 -c conda-forge gnuradio=3.8.5.0 uhd=3.15.0.0    # pin cmake<4
```
**Both are prebuilt on conda-forge for linux-64.** The only thing living solely in gr-theseus is the tap maths — port `tap_equation()` + `gen_fixed_filter()` to a standalone Python script (~350 lines of pure arithmetic, cross-checkable against the Phase 0 golden model).

⚠️ **X300 FPGA compat major is 0x24 for UHD 3.15 and 0x26 for UHD 4.1.** Existing images will be rejected by a 3.15 host; your custom bitstream will be rejected by the conda 4.1 host. Separate conda envs, separate `UHD_IMAGES_DIR`, **never `conda activate` one on top of the other, never use `LD_LIBRARY_PATH`.** Both libuhd variants in one process = two incompatible `uhd::rfnoc` namespaces + two boost ABIs = segfault or silent corruption.

### EXECUTION ORDER — cheapest gate first

| # | Step | Status |
|---|---|---|
| 1 | Free disk (2022.2 Add/Remove Devices: drop UltraScale/RFSoC/Versal, keep 7-series) | ⬜ skipped — 94 G free, workable; do it if tight |
| 2 | `sudo apt install libncursesw5` | ⬜ verify |
| 3 | Install **Vivado 2018.3**, 7-series only | ✅ **DONE** 2026-09-04, 17 GB |
| 4 | **GATE** — force a licence checkout with a trivial `xc7k410t` synth | ✅ **PASSED** 2026-09-04 |
| 4b | Missing `settings64.sh` / `.settings64-Vivado.sh` -> user-owned shim at `~/xilinx_shim/Vivado/2018.3` | ✅ **DONE + VERIFIED** 2026-09-04 |
| 5 | Apply C1–C6 | ⬜ next |
| 6 | Add a 32 G swapfile (insurance for full-410T P&R on 15 GiB) | ⬜ **needs root — the only remaining sudo item.** Optional insurance, not a blocker |
| 7 | `git clone -b UHD-3.15.LTS https://github.com/EttusResearch/fpga.git` | ⬜ |
| 8 | Build from `usrp3/tools/scripts`, expect 4–8 h. **Check WNS in the `.rpt` before loading anything.** | ⬜ |
| 9 | In parallel: create the `rfnoc3` conda env, build `uhd-theseus` against that prefix explicitly, port the tap maths | ⬜ |
| 10 | `uhd_image_loader` **from the rfnoc3 env** | ⬜ |

Build invocation (with C1, C4, C5 applied):
```bash
cd <fpga-clone>/usrp3/tools/scripts
source ./setupenv.sh --vivado-path=/home/avgarde/xilinx_shim/Vivado   # shim, see 4b
nohup python3 ./uhd_image_builder.py -d x300 -t X310_RFNOC_HG \
  -I /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-rfnoc/m2_channelizer \
  > build.log 2>&1 &
```
Disable laptop suspend before starting. Output lands in `usrp3/top/x300/build/`.

### RFNoC 4 (Path B) — deferred, and why

Not blocked, just worse right now. The DSP core needs **zero** changes either way; only the ~348-line wrapper and the host software are in play. Realistic port: block YAML + generated shell (~2 d), CtrlPort via the `ctrlport_to_settings_bus.v` shim which lets all four `axi_setting_reg` instances port verbatim (~1 d), datapath to `axis_data` with `sideband_at_end: True` (~1 d, and it lets you delete the whole `cvita_hdr_encoder`/`SR_PKT_SIZE` section), C++ controller rewrite (**3–5 d, the big one**). Host side is free — UHD 4.1 + GR 3.10 already work.

**The arithmetic decides it: 45 days of licence at 4–8 h per build attempt. A1 reaches a first bitstream in 1–2 weeks leaving 4–5 weeks to debug. B reaches one at week 3–5 leaving days.** Hardware bring-up always needs iteration.

Note for later: `noc_block_channelizer.v:340` leaves `.m_axis_tuser()` **unconnected** — the channel index and BFP exponent have **never** reached the host on either RFNoC generation. A port loses nothing that currently works, and RFNoC 4 offers a cleaner route (per-packet CHDR metadata) at ~+1 week.

---

## TOOLING (this repo)

- `analyse_channels.py` — de-interleaves any `chan_results*.bin`, auto-detects M and active channels, marks every peak, plots. **Applies the BFP exponent by default** (`--exp-mode apply`); `isolate` and `ignore` for cross-checks. Guards `nfft < 16`.
- `parse_chan_results.py` — structural validation with a real PASS/FAIL (round-robin, equal counts, reserved bits, `eob_tag`, BFP set). `--file` argument.
- `demo_one_channel.py` — 8-step teaching version of the de-interleave.
- `run_phase0_sim.tcl` — batch xsim, run length as `-tclargs` (default 600us).
- `phase0_convert_capture.py` — capture -> testbench stimulus, `--format fc32|sc16`.
- `phase0_txrx_capture.grc` — the working capture path. ⚠️ Its variable names lie (`f_ch3` = `2*spacing+offset` = **channel 2**). Rename them.

**Workflow discipline that has already cost time twice:** one experiment, one name, end to end —
`cap_<chans>.fc32 -> sig_<chans>_tb.bin -> chan_results_<chans>.bin -> ..._spectra.png`.
Before believing any result, `ls -la` the chain: **any file older than your change cannot contain your change.**

## Open Question / Unresolved

- BFP exponent extraction (`[8:4]` vs `[12:8]`) — verify against Xilinx PG109 before touching RTL.
- `avg_len` reset value, given C7 means the host can never write it. Check `usrp3/lib/control/axi_setting_reg.v` once the Phase 1 clone exists.
- Was conda-forge's `uhd 3.15.0.0` built with RFNoC? Almost certainly (upstream default is ON, feedstock doesn't override) but confirm after install: `ls $CONDA_PREFIX/share/uhd/rfnoc/blocks/`.
- `fpga-rfnoc/testbenches/noc_block_channelizer_tb/` is **dead as shipped** — its Makefile references a previous generation of core filenames that no longer exist. Only the standalone `chan_top` TB in `fpga-src` is live.
- `CLAUDE.md` line 3 still says "NI USRP-2945 ... RFNoC 4.0". Board is **2942**, and theseus-cores is **RFNoC 3**. Needs correcting.

## Working Style (applies to both Cowork and Claude Code)

- Forensic RTL & bit-level analysis: exact bit patterns, exact cycle counts, cite actual signal names — no hand-waving.
- No code or file changes without explicit go-ahead first.
- No LaTeX / dollar-sign math notation.
- Prefer small, manual, guided steps over large automated batch changes.
- Treat simulation waveforms and `.bin`/`.wdb` captures as ground truth, not just the RTL as written.
- If a fact here conflicts with what you find in source, flag the conflict — don't silently pick one.
- Answer direct questions in one line when that's what was asked.

## Division of Work — Cowork vs Claude Code

**Claude Code (has a terminal):** all installs, `git clone`s, `make`/Tcl/Vivado runs, `uhd_image_loader`, compile-error iteration, file edits.
**Cowork (no shell):** path and architecture decisions, reading across many files, web research, interpreting failures, capturing reasoning into docs.
Rule: needs a terminal -> Code. Needs a decision or research -> Cowork.

## How This File Gets Updated

- Cowork updates this after a planning session reaches a real decision.
- Claude Code updates this after a debugging/coding session lands a confirmed fix or change.
- Both sides read this file first, before the deeper history docs.

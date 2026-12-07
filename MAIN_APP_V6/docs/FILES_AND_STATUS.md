> **Note (2026-11-03):** this is the text of the earlier Python-based MON work. The current system is the C++ rebuild in `../cpp/` and the modules in `../modules/` (see `../README.md`).

> **Naming (2026-12-03):** written here with the FPGA lanes (lane 0, 1, 2, 3 = drone, terrestrial, radar, cellular; see
> `NAMING.md`). The Python code this file describes still says CH1..CH4 with the numbering of that time (CH3 = radar = lane 2,
> CH4 = cellular = lane 3; the C++ core later swapped these two numbers) and keeps its file and option names (`edge_ch2/`,
> `ch2_*.py`, `--ch2-gain`, `pin_chN.txt`).

# mon_update — every file, what it does, and what is not done yet

**GitHub repo:** https://github.com/shankarjatti/mon_update (public, branch `main`)
**Hardware:** NI USRP-2945 (Ettus X310 `31082D8` + 2 × TwinRX), 4 antennas, GNU Radio 3.8 + UHD 3.15 (`~/gnuradio-3.8`, `~/uhd-3.15`)
**Written:** 2026-11-02, from the code in this repo as it is now. Facts marked *(log)* come from
[WORK_LOG.md](WORK_LOG.md) (measured on the radio); everything marked *(read from code)* was checked in the source today.
Nothing here was run on the radio today.

Read order for a new session: this file → [README.md](../README.md) → the CURRENT STATE block of [WORK_LOG.md](WORK_LOG.md).

---

## 1. The system in one page

Four lanes, each on its **own LO**, each stepping through its own band list (a *frame* made of *looks*).

| lane | TwinRX port | content | frame (read from `scan_plan.py`) | Pub-Sub port |
|---|---|---|---|---|
| 0 | A/RX1 | drone + replay/DoS bands | **14,256 ms**, 47 looks | 5201 |
| 1 | A/RX2 | terrestrial radio + air/maritime | **9,156 ms**, 42 looks | 5202 |
| 2 | B/RX1 | radar | **850 ms**, 5 looks | 5203 |
| 3 | B/RX2 | cellular downlink | **270 ms**, 9 looks | 5204 |

```
X310 ── mon_server.py (GR 3.8, one scan thread per lane) ──┬─ ZMQ 5201 lane 0 ─┐
                                                           ├─ ZMQ 5202 lane 1 ─┼─► mon_ws_bridge ─ws 8780─► 5-panel UI (http 8099)
                                                           ├─ ZMQ 5203 lane 2 ─┤
                                                           ├─ ZMQ 5204 lane 3 ─┘
                                                           └─ ZMQ 5210 detections (1 JSON per dwell) ─► UI bridge / edge modules
lane 1 5202 ─► ch2_header_router ─► TCP 7001-7004 (dmr·nxdn·p25·tetra) ─► allinone.py (decoder) ─► audio ZMQ 9101-9104
            │                                                             └─► backupv1 bridge (ws 8787) ─► terrestrial console (http 8788)
            └► ch2_airmar_router ─► TCP 7009 (AIS) / 7010 (ADS-B) ─► airmaritime decoder ─► ZMQ 9201/9202 ─► bridge (ws 8887) ─► console (http 8789)
run_monitor.py = the watchdog that starts all of the above and restarts whatever stalls.
```

Run (X310 on, antennas connected) *(log 2026-10-22; hardware not run today)*:
```bash
sudo nmcli connection up usrp          # NIC must be 192.168.10.1/24 ; check: ping 192.168.10.2
cd ~/radar2/edge_ch2 && python3 -u run_monitor.py --gain 25 --ch2-gain 10 --samp-rate 1e6 --squelch -45
# UI: http://127.0.0.1:8099/securecom_ui.html     stop: ONE Ctrl-C (never kill the scanner by hand)
```

> Paths: the lab folders (`~/radar2/guru_mon_scan`, `~/radar2/edge_ch2`, `~/radar2/terrestrial38`) are the working
> copies; this repo holds copies made by [`sync.sh`](../sync.sh). Several scripts have `~/radar2/...` paths written in
> (see §5, item 17).

---

## 2. Files

### 2.1 Repo root and docs

| file | what it does | open / needs change |
|---|---|---|
| `README.md` | Landing page: layout, lanes, run command, status, what is deliberately not in the repo. | Status block is dated 2026-10-22; update after each stage. |
| `sync.sh` | Copies the published files from the lab folders into this repo. Refuses (exit 1) if it finds a secret, a private-design reference, or a file > 2 MB. `edge_ch2/` and `terrestrial38/` are mirrored with `rsync --delete`; `docs/` is **not** mirrored. | Its copy list is hard-coded: a new file in `guru_mon_scan/` is not published unless added to the `for f in …` list. |
| `docs/WORK_LOG.md` | The live log (1,018 lines): CURRENT STATE block at the top, then one entry per stage with measurements. Updated after every verified correct result. | The lower half is the older guru_switch log (DF work), which is long and partly superseded. |
| `docs/DSD38_PORT_PLAN.md` | Plan and findings for porting the DSD voice decoder (`gr-dsd`) from GR 3.10 to GR 3.8 (SWIG). | Historical; the port is done (decoders run in 3.8). |
| `docs/FILES_AND_STATUS.md` | This file. | Keep in step with the code. |
| `design/monitoring_sim.html` | Animated block diagram of the whole design: 4 lanes scanning, request queue, priority mode (drone ×5 / others ×2), emergency mode (module → bands, continuous, no approval), Back-to-MON, DF with all 4 lanes on one shared LO. **A design/simulation only — it controls no radio.** | It is the *spec* for the DF scheduler (§4C); nothing in it is implemented in the real code. |

### 2.2 `monitoring/guru_mon_scan/` — the scanner (GNU Radio 3.8 + UHD 3.15)

| file | what it does | open / needs change |
|---|---|---|
| `scan_plan.py` | **Single source of truth for every lane's bands, dwell and frame.** `FRAMES`, `BAND_SETS`, `WIDTHS` (full RF width per band), `expand_frame()` / `build_frames(look_bw)` (split wide bands into several looks), `pin_frame()` / `find_band()` (hold one band), `SWITCH_MS = 10`. | (a) Module docstring is stale: still says "SWITCH_MS … is an ASSUMPTION … nothing is measured yet", but the 10 ms is measured (worst 6.7 ms). (b) lanes 2 and 3 (CH3 / CH4 in the file) count the 10 ms switch twice (§5 item 4). (c) DroneID listen frequency is a placeholder (2442 MHz). (d) Splitting into 80 MHz looks exists in code but is off (`--look-bw 0`). |
| `mon_server.py` | **The scan scheduler (§4A).** Headless: opens the 4-lane USRP source (own LO per lane, DC removal), runs one scan thread per lane, tags + publishes IQ, runs the detector, writes the activity CSV, publishes detections on 5210. Contains lane 1 Mode 1 / Mode 2, band pin (`pin_chN.txt`) and live gain (`gain_chN.txt`) from the UI. | Retune and dwell timing use host `time.sleep` (§5 item 5). Detector reads one verdict per dwell. No DF code at all. |
| `mon_pub.py` | One GR block per lane right after the USRP source. Adds a stream tag `look` (ch, band, freq, look, frame, host_time) after each retune and publishes `[header_json, iq complex64]` on a ZeroMQ PUB socket (SNDHWM 16: a slow subscriber is dropped, never blocks the scan). Header also carries `samp_rate`. | Tag time is the **host** clock; no radio time and no LO-lock state in the tag (§5 item 5). |
| `look_power.py` | Sample-accurate per-look statistics keyed by the `look` tag: skips the settle time (14 ms), tracks the peak and mean of 0.5 ms power windows, a sustained-level measure (lane 1), and a narrowband spectral-line detector (2048-pt, ≥ 3 segments). | Lane 2 (radar) "active" = energy only (no radar-specific rule). Peak-over-whole-dwell detector was proposed, **not approved** (§5 item 2). |
| `mon_scan.py` | The older Qt GUI version of the scanner (tab per lane, GR spectrum + time sinks). | Superseded by `mon_server.py` + the 5-panel UI; not updated since 2026-10-12. Decide: keep as a bench tool or retire. |
| `mon_sub_example.py` | Example edge-module subscriber: prints each message header and IQ count for one lane. Shape of what a module consumes. | — |
| `mon_scan_retune.py` | **Step A1:** measures the real MON retune + LO-lock time per band per lane (pyuhd). Result *(log)*: lane 0 6.2 / lane 1 6.2 / lane 2 6.7 / lane 3 5.8 ms worst; the LO drops and re-locks every retune. | Re-run when hardware or band lists change. |
| `run_mon_scan.sh` | Checks the X310 link, sources the GR 3.8 env, launches the Qt scanner (`mon_scan.py`). | Launches the old GUI, not the watchdog pipeline (use `run_monitor.py`). |
| `securecom_ui.html` | **The 5-panel operator UI** (947 lines): per-lane spectrum / time / IQ / status, band lock, lane 1 mode, gain, activity, AOA polar plot area, embedded terrestrial and air/maritime consoles. Real data over ws 8780. | No DF controls (no Approve, no Emergency, no Back to MON). "Monitoring Backend" copy of lanes 1–3 is still the old saved list. ACTIVE flag always on (bridge floor bug) *(log)*. |
| `monitoring_ui.html` | The first, simpler control page (171 lines). | Superseded by `securecom_ui.html`. |
| `README_MON_SCAN.md` | How to run the scanner, the Pub-Sub message format, file list of the first build. | Predates the watchdog pipeline; partly out of date. |
| `BUILD_LOG.md` | Step log of the first monitoring build (A1–A6), written 2026-10-08…12. | Historical; the live log is `docs/WORK_LOG.md`. |
| `BLOCK_DIAGRAM.md` | **Leftover** from the old guru DF work (describes `guru.grc` with a B210). Not about monitoring. | Remove from the repo or replace with a real monitoring diagram. |
| `tools/render_gr_sinks.py` | Renders GR 3.8 Qt sinks off-screen to PNG, used once as the style reference for the UI graphs. | Dev tool only. |

### 2.3 `monitoring/edge_ch2/` — watchdog, UI bridge, lane 1 routing and consoles

| file | what it does | open / needs change |
|---|---|---|
| `run_monitor.py` | **Watchdog / supervisor.** Starts every component in order (scanner, UI bridge, lane 1 router, console bridge, web servers, decoder, air/maritime chain, audio player), checks each one (process alive, port listening, log still growing) and restarts only the one that stalls; waits for the radio to be released before restarting the scanner. | Component list and ports are hard-coded; paths use `~/radar2`. |
| `mon_ws_bridge.py` | Monitoring → UI WebSocket bridge (ws 8780). Subscribes to 5201–5204 and 5210; sends status JSON (2 Hz) and, for the one lane a client is viewing, a binary spectrum + I/Q frame (10 Hz). Writes `ch2_mode.txt`, `pin_chN.txt`, `gain_chN.txt` that the scanner reads. | The ACTIVE-flag floor bug *(log)*; the UI's per-lane band floor is computed here. |
| `ch2_header.py` | The lane 1 header format (one place, so the publisher and the router can never disagree): JSON header + raw complex64. | — |
| `ch2_header_router.py` | Edge router: reads each lane 1 block's `proto` header and drops its IQ on the matching decoder port (7001 dmr · 7002 nxdn · 7003 p25 · 7004 tetra). | — |
| `ch2_pub.py` | GR block that stamps and publishes the lane 1 header stream (older, scheduler-side publisher). | **Legacy** — not used by `run_monitor.py` / `mon_server.py` *(read from code)*. |
| `ch2_scheduler.py` | **Older lane-1-only scheduler (§4B):** one process owns the radio, hops 4 bands (DMR / NXDN / P25 / TETRA) on a fixed 1 s dwell timer, publishes through `ch2_pub`. | **Legacy / superseded** by lane 1 handling in `mon_server.py`. Decision needed: keep as an offline test tool (`--replay`) or remove. |
| `run_ch2_x310.sh` | Launcher for that old lane-1-only pipeline (`ch2_scheduler` → router → decoder → bridge). | Legacy; same decision as above. |
| `backupv1_bridge_ext.py` | Runs the working terrestrial console bridge (ws 8787) from the old repo **unchanged**, replacing only what does not fit the X310 (no Module 1, no second decoder). | Depends on `~/radar2/backupv1/…` which is **not** in this repo. |
| `ch2_airmar_router.py` | Air & maritime twin of the router: takes only the AIS / ADS-B blocks of lane 1 and serves them on TCP 7009 (AIS, 250 kS/s, 162.000 MHz at 0 Hz) / 7010 (ADS-B) in the form the old decoder expects. | Verified *(log 2026-10-22)*: router maths and a 25 s live run. |
| `airmar_decoder_ext.py` | Runs the old repo's air/maritime decoder unchanged, only the ADS-B input rate set to the real 200 kS/s. | Needs system GR 3.10 + gr-ais / gr-adsb and `~/radar2/terrestrial_src` (not in repo). |
| `airmar_bridge_ext.py` | The old repo's air/maritime bridge (ws 8887) on the X310 feed: real band table, detector-verdict ACTIVE, lane 1 dwell / LO lock / gain status. | Same dependency. |
| `auto_burst_monitor.py` | Diagnostic: watches a protocol port, logs each keyed burst (level, clipping, offset, bandwidth), saves the strongest to `.cf32`. | Bench tool. |
| `terr_audio_play.py` | Plays the live decoded terrestrial voice (ZMQ 9101–9104) through PulseAudio. | — |
| `system_block_diagram.html` | System block diagram page (monitoring + DF design, including the DF request / emergency text). | Design text for DF only; not implemented. |
| `ch2_console/securecom_gui.html` | X310 copy of the terrestrial console (centres match the scan plan, X310 label, verdict-gated recording). | — |
| `airmar_console/airmaritime_console.html` | X310 copy of the air/maritime console (http 8789). | — |
| `README.md` | Explains the lane 1 header pub/sub and the integrated pipeline. | Describes `ch2_scheduler.py` as part of it, which is no longer the live path. |

### 2.4 `monitoring/terrestrial38/` — terrestrial decoders in GR 3.8

| file | what it does | open / needs change |
|---|---|---|
| `decode_dsd.py` | One DSD chain (DMR / P25 / NXDN / D-STAR): ZMQ lane 1 → channel select → FM demod → 48 kHz → `dsd_block_ff` → wav + talkgroup / source / NAC. | Long-run behaviour and false locks still open *(log)*. |
| `decode_dmr_direct.py` | Standalone DMR decode straight off the X310 (no monitoring in the way) — used to prove the decoder port is correct. | Bench tool. |
| `decode_tetra.py` | TETRA π/4-DQPSK decode chain fed by the lane 1 feed. | I found no verified TETRA decode result in the log (searched by keyword, not read line by line). |
| `zmq_cc_source.py` | GR 3.8 source that subscribes to a lane feed (e.g. 5202) → complex stream; pads zeros on underrun. | — |
| `zmq_f32_sink.py` | GR 3.8 sink that publishes float32 audio on ZeroMQ in the wire format the old bridge reads. | — |
| `ch2_iq_tcp.py` | Serves per-protocol TCP ports 7001–7008 from the lane 1 feed (decimates to 200 kS/s) for the old console bridge. | Older path; the router in `edge_ch2` is the live one. |
| `ch2_proto_pub.py` | Fans the lane 1 feed out to per-protocol ports (DMR 7001 · NXDN 7002 · P25 7003 · TETRA 7004 · D-STAR 7006). | Older path. |
| `bridge_server_ext.py` | Runs the old repo's bridge in external-feed mode (it never touches the radio). | Older path. |
| `dmr_monitor.py` | Continuous DMR diagnostic: logs carrier offset and decoded-audio level when the band is active. | Bench tool. |
| `run_ch2_bridge.sh`, `run_terrestrial_ch2.sh` | Launchers for the older terrestrial paths. | Older; the watchdog is the live launcher. |
| `ch2_bridge_block_diagram.html` | Diagram of the lane 1 → console bridge. | — |
| `README_TERRESTRIAL38.md` | How the GR 3.8 terrestrial port is built and run. | — |

Not in this repo on purpose: the design sheet and timing slides (private), recordings, result CSVs, tarballs, build folders and the
decoder sources (`gr-dsd`, `gr-tetra`, `backupv1`, `terrestrial_src`). Runtime control files written by the UI
(`ch2_mode.txt`, `ch2_lock.txt`, `pin_chN.txt`, `gain_chN.txt`) are excluded by `sync.sh`.

---

## 3. Ports

| port | what |
|---|---|
| ZMQ 5201 / 5202 / 5203 / 5204 | lane 0 / 1 / 2 / 3 IQ + header (one PUB socket per lane) |
| ZMQ 5210 | scanner detections, one JSON per dwell |
| ws 8780 → http 8099 | monitoring UI bridge → 5-panel UI |
| TCP 7001–7004 | lane 1 router → decoder (dmr · nxdn · p25 · tetra) |
| ZMQ 9101–9104 (+ 9105 TETRA events) | decoded terrestrial audio |
| ws 8787 → http 8788 | terrestrial console bridge → console |
| TCP 7009 / 7010 | AIS / ADS-B for the air/maritime decoder |
| ZMQ 9201 / 9202 → ws 8887 → http 8789 | air/maritime decode → bridge → console |

---

## 4. The schedulers — what exists and what does not

"Scheduler" means three different things in this project. Only the first is built.

### 4A. Scan scheduler — BUILT (in `mon_server.py`, plan in `scan_plan.py`)

How it works *(read from code)*:
1. `start_scan()` starts **one thread per lane** (`scan_channel`). The four lanes run independently, each on its own LO and its own frame.
2. One **look** (`_measure`): apply any live gain change → `set_center_freq` to the band → `set_look(...)` (tag + header) → `sleep(SWITCH_MS = 10 ms)` → `sleep(dwell)` → read the detector verdict for that look (up to 40 ms wait for the last samples) → publish the verdict on 5210, append to the activity CSV if ACTIVE.
3. After the last look of a frame the frame counter increments and the frame repeats forever.
4. **Band lock (pin):** the UI writes a band name to `pin_chN.txt`; that lane then holds the one band (retuned once, then no retune) until the file is emptied; `--pin "2=DMR 446.100"` does the same from the command line.
5. **Active rule:** the dwell's peak window must be ≥ its own band's floor + 2.5 dB (floor = lowest peak seen on that band), **or** a narrowband spectral line ≥ 10 dB over the median bin. Lane 1's narrow protocols use the line rule only; ADS-B keeps the power rule.
6. **Lane 1 Mode 1 (default):** scan the whole lane 1 frame (8 terrestrial cycles + 1 air/maritime cycle).
7. **Lane 1 Mode 2 (auto-hold), set from the UI:** search the four decodable terrestrial bands (DMR, NXDN, P25, TETRA) for `SEARCH_CYCLES = 2` cycles; lock the **strongest** band that was active in **every** cycle and ≥ floor + 10 dB (`LOCK_MARGIN_DB`); tune once and hold it for its own dwell repeatedly; release after `HOLD_SILENT_DWELLS = 2` silent dwells in a row, then search again.

Frames as coded now *(read from `scan_plan.py`; switch 10 ms after every look)*:

| lane | looks | what a frame is | time |
|---|---|---|---|
| 0 | 47 | 10 × conventional [Wi-Fi 2.4 / 5.2 / 5.8 at 256 ms, LoRa SF7 at 257 ms] + DroneID listen 2,000 ms + 2 × unconventional [433 / FPV 1080–1280 / video 5645–5945 at 256 ms] | 14,256 ms |
| 1 | 42 | 8 × terrestrial [D-STAR 50, TETRA 142, DMR 150, P25 450, NXDN 200 ms] + air/maritime [AIS 400, ADS-B 400 ms] | 9,156 ms |
| 2 | 5 | L 1200–1400, S 2700–3100, S 3000–3500, C 5140–5900, C 5400–5900 at 160 ms | 850 ms |
| 3 | 9 | 2G ×3, B28, B5, B8, B1, B40, n78 at 20 ms | 270 ms |

What is **not finished in the scan scheduler** is listed in §5.

### 4B. Older lane-1-only scheduler — LEGACY (`edge_ch2/ch2_scheduler.py`, `ch2_pub.py`, `run_ch2_x310.sh`)

A separate process that owned the radio for lane 1 only, hopped DMR446 / NXDN96 / P25-Ph1 / TETRA on a fixed 1 s dwell timer
(`--dwell`), and published one lane 1 stream with a per-band header. It has `--replay <file>` (offline) and `--only <band>` (pin).
It is **not started by the watchdog and not used by `mon_server.py`**. Its job (own the radio, step the lane 1 bands, publish the
header stream) is now done inside `mon_server.py`. **Decision needed:** keep it as an offline test tool, or delete it and its launcher.

### 4C. DF request scheduler — NOT BUILT (design only, in `design/monitoring_sim.html`)

A grep of all `.py` and `.sh` files in this repo finds **no** DF request, priority, emergency, approve, Back-to-MON, AOA or DF
Pub-Sub code. The only DF-related items that exist are the design text in two HTML pages and the simulation. Everything below
still has to be built, in this order of dependency.

**What the design says (decided by the user; the simulation implements it as a model):**

| piece | design |
|---|---|
| DF request | any module (drone, terrestrial, radar, cellular, GNSS) can raise a DF request for a band; one pending request per module at a time; requests wait in a queue |
| Normal (priority) mode | the operator presses **Approve DF**; then DF serves the queue with **drone 5 cycles, all other modules 2 cycles** |
| Emergency mode (red button) | the operator picks one or more modules, then **All** of a module's bands or specific bands (multi-select, across modules); **DF starts at once, no approval**, and runs **continuously** until Back to MON |
| Drone / Replay band list | exactly 4: Wi-Fi 2412–2472, 5180–5240, 5745–5825 and LoRa 865–928 |
| Back to MON | a button, visible only during DF; the system returns to monitoring **only** when it is pressed (DF never returns by itself) |
| What DF does | all 4 lanes move to **one shared LO** on the same band, DF bursts give IQ + FFT, AOA gives azimuth / elevation |
| Data paths | monitoring: 4 Pub-Sub links (one per lane). During DF: those 4 are **off**; **one DF Pub-Sub** carries IQ + FFT + az/el to the module that asked, then its UI. A separate control Pub-Sub carries detections and DF requests |
| Mode changes | **manual only** (operator) — never automatic |

**What exists to build it from:**
* `guru_switch` — https://github.com/shankarjatti/guru_switch_mon-df — the **proven MON ↔ DF switch**: C++ engine (`twinrx_engine.cpp`, radio-clock timed, phase-correct timed tune, routing sent untimed after the old dwell), `switch_source.py`, MODE selector. *(log)*: DF phase after returning from MON ≤ 0.33°; request → first dwell 20–33 ms; 30-minute run with 0 errors.
* `design/monitoring_sim.html` — the queue / priority / emergency / Back-to-MON logic written out (JS: `startDF`, serve-list building, hold, re-queue on early exit).

**What has to be decided or done (nothing started):**
1. **Merge the two radio programs.** `mon_server.py` drives the radio from the host (`set_center_freq`, `time.sleep`); the DF switch lives in guru_switch's C++ engine with radio-clock timing. DF needs the engine's timed, phase-correct tune and shared-LO routing. Either bring MON scanning into the engine, or add the engine's mode switch to `mon_server.py`.
2. **Request path:** a control Pub-Sub (module → scheduler) with a message format (lane, band, module, priority), plus the queue inside the scheduler.
3. **Priority mode:** build the 5-cycle / 2-cycle serve list; decide the order *inside* the "others" group (the design only says drone first).
4. **Manual approve:** a UI button and the matching scheduler command (nothing auto-starts).
5. **Emergency mode:** UI (red button → module → bands, multi-select), scheduler command for a continuous band list, start without approval.
6. **Back to MON:** UI button + scheduler command; define what happens to a request that was not yet served (the simulation re-queues it).
7. **What MON does when DF ends:** resume each lane's frame where it was, or restart the frame? (not decided)
8. **DF side:** AOA block (other team), the **DF Pub-Sub** (IQ + FFT + az/el + tags), and turning the 4 monitoring links off / on around DF.
9. **Calibration:** DF needs the phase calibration (CALIBRATE) after every start / power cycle; with real antennas, field calibration without a transmitter is **still undecided** *(log)*.
10. **Hardware questions:** one antenna set shared by MON and DF, or a separate coherent array? The receiver has 4 ports only. The 5000–5140 MHz hole of the TwinRX and the weak lane 0 port apply to DF too.
11. **GNSS:** it appears in the design with no lane allotted; it cannot be requested or served until a lane is assigned.
12. **Emergency cycles:** emergency currently loops over its selection; whether it should also use cycles is open.

---

## 5. Not done yet / needs change (monitoring side)

Numbers 1–11 and 13–16 are from WORK_LOG 2026-10-22 unless marked *(read from code)*.

| # | item | where | note |
|---|---|---|---|
| 1 | **Look width.** Each look is ≈ 1 MHz at the band centre (lane 1: 200 kHz); the design assumes 80 MHz looks. Wide bands (200–760 MHz) are only sampled at one centre. | `mon_server.py`, `scan_plan.py` | `--look-bw` / `expand_frame()` exist but are off; 80 MHz looks need ≥ 100 MS/s per lane (dual 10 GbE); today's link is 1 Gb/s. |
| 2 | **Detector reads one verdict per dwell** (peak window). A peak-over-the-whole-dwell detector was **suggested, not approved**; it would affect every lane. | `look_power.py`, `mon_server.py` | Waiting for the user's decision. |
| 3 | **Lane 2 (radar) "active" is energy only** — no radar-specific rule (pulse width / PRI). | `mon_server.py` | |
| 4 | **Switch time counted twice for lanes 2 and 3** *(read from code)*: lane 2 dwell is 160 and lane 3 dwell is 20, which are the simulation's *whole look* times (dwell + switch), and the scanner adds 10 ms again → 170 ms / 30 ms per look (lane 2 850 ms, lane 3 270 ms). | `scan_plan.py` | Intended: lane 2 150 + 10, lane 3 10 + 10. (The DroneID 2,010 ms case is already fixed.) |
| 5 | **Timing is host-clock based:** retune and dwell use `time.sleep`; tags carry host time only; the LO-lock sensor is read at most every 2 s, not per look. The radio-clock timed tune (proven in guru_switch) is not used. | `mon_server.py`, `mon_pub.py` | Needed for DF anyway (§4C item 1). |
| 6 | **DroneID listen frequency** is a placeholder (2442 MHz); dwell 2,000 ms is set. | `scan_plan.py` | User to give the listen band. |
| 7 | **Lanes 1, 2, 3 not reviewed yet** for the "tell all edits at once" pass (only lane 0 was). | `scan_plan.py` | |
| 8 | **UI "Monitoring Backend"** shows the old saved lane 1–3 list, not the live plan. | `securecom_ui.html` | |
| 9 | **UI ACTIVE flag always on** (floor bug in the UI bridge). | `mon_ws_bridge.py` | |
| 10 | **Lane 1 power is dominated by the DC spur** (≈ 100 % within ±3 kHz of DC, about −57 dBFS on every band), so the floor is the spur; narrow protocols therefore use the line rule. | `look_power.py` | |
| 11 | **RX1 ports (lanes 0, 2) have a very large DC offset** (−6 / −8 dBFS) and ≈ 30 dB more noise than the RX2 ports; the lane 0 centre spike is DC; lane 0 can hardly read ACTIVE. | hardware / detector | Possibly cable/port; to be checked. |
| 12 | **CPU load** about 10 on 12 cores with all lanes and the decoder chain; risk of UHD overflow on a busy PC. | whole pipeline | `--samp-rate 1e6` and 2 ms chunks were the measured mitigations. |
| 13 | **Terrestrial decode:** DMR decodes after the channel-alignment fix *(log)*; long runs and false locks are open. D-STAR was verified on a **recorded** discriminator file (`README_TERRESTRIAL38.md`), not live. I found no verified decode result for TETRA, P25 or NXDN in the log (keyword search only — check before relying on this). | `terrestrial38/`, `edge_ch2/` | |
| 14 | **Lane 1 needs low gain (10 dB)** — higher gain clips the ADC and false-triggers every band. | `run_monitor.py` (`--ch2-gain`) | |
| 15 | **Pub-Sub is local only** (127.0.0.1). Where the edge modules run (same PC or other machines) is undecided; raw IQ at 80 MHz would be ≈ 800 MB/s per link. | `mon_pub.py` | |
| 16 | **GNSS monitoring** has no lane. | design | |
| 17 | **Hard-coded paths** (`~/radar2/...`) in the scanner, watchdog and launchers; the repo copy cannot run on its own — it needs the lab folders and the external decoder sources (`gr-dsd`, `gr-tetra`, `backupv1`, `terrestrial_src`). | many files | A proper install/layout step is not written. |
| 18 | **Repo clean-up** *(read from code)*: `BLOCK_DIAGRAM.md` is from the old B210 DF work; `mon_scan.py`, `monitoring_ui.html`, `run_mon_scan.sh`, `README_MON_SCAN.md`, `BUILD_LOG.md` describe the first build; the legacy lane 1 scheduler files (§4B); `scan_plan.py` docstring (item in §2.2). | various | Decide what to keep, mark or remove. |
| 19 | **The DF side** — all of §4C. | — | The next big phase. |

Rules that apply to everything above (user): everything real, no fake data or fallbacks; the receiver does all calculations and the
transmitter is only a source; plan first and build only after an explicit go; DF mode changes are manual only; keep the log updated
after every correct result; never change the old repos and never publish the private design sheet or timing slides.

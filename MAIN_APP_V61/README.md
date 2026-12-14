> **MAIN_APP (2026-11-25):** this is MON_final **with DF and the AoA module integrated** — see [`DF_INTEGRATION.md`](DF_INTEGRATION.md). `~/radar2/MON_final` is the unchanged monitoring-only version.

# MON_final — all monitoring (MON) work in one folder

> **Naming (2026-12-03):** lanes 0..3 are the FPGA lanes (lane 0, 1, 2, 3 = old CH1, CH2, CH4, CH3; see
> [`docs/NAMING.md`](docs/NAMING.md)); "channel" is one of the 4 outputs of a lane's channelizer. The Python code under `code/`
> still says CH1..CH4 with the numbering of before 2026-11-26 (CH3 = radar = lane 2, CH4 = cellular = lane 3) and keeps its file
> and option names (`edge_ch2/`, `--ch2-gain`, `pin_chN.txt`).

Snapshot made **2026-11-02** from the lab folders in `~/radar2` (the working copies, newest code, including the
Air & Marine view that is **not yet** in the GitHub repo `mon_update`). The lab folders were only read; nothing there was changed.
Hardware: NI USRP-2945 (Ettus X310 `31082D8` + 2 × TwinRX), GNU Radio 3.8 + UHD 3.15 (`~/gnuradio-3.8`, `~/uhd-3.15`).

## REMOVED from this copy (2026-11-02, user: "remove that integrated part" — both terrestrial and air/maritime)
The whole lane 1 decoding integration is gone from `MON_final`. Lane 1 is now scan + detection only, like lanes 0, 2 and 3.
* **Deleted:** `code/terrestrial38/`; all of `decoders/` (gr-dsd, gr-dsd-ext-38, gr-tetra, backupv1, terrestrial_src);
  in `code/edge_ch2/`: `ch2_header_router.py`, `ch2_header.py`, `ch2_pub.py`, `ch2_scheduler.py`, `run_ch2_x310.sh`,
  `backupv1_bridge_ext.py`, `ch2_airmar_router.py`, `airmar_decoder_ext.py`, `airmar_bridge_ext.py`, `ch2_console/`,
  `airmar_console/`, `terr_audio_play.py`, `auto_burst_monitor.py`, `README.md`.
* **Edited:** `run_monitor.py` — now starts only mon_server, mon_ws_bridge (ws 8780) and the UI web server (8099);
  `--squelch` / `--vol` removed. `securecom_ui.html` — the lane 1 tab ("CH2" in that UI) is a normal signal view (spectrum / time / waterfall, band
  lock, RX gain, detections table); the embedded consoles, Mode 1/2 selector, Land/Air-Marine switch and their JS are removed.
  Checked in the browser pane: tab renders, 0 iframes, only the expected "no bridge on 8780" errors.
* **Second strip (user: "Strip it"):** the lane 1 Mode 2 (auto-lock / hold) and the unsynced `air` mode are gone from
  `mon_server.py` (563 -> 434 lines: mode / lock files, lock constants, `is_terr_proto`, `read_ch2_mode`, `_set_ch2_status`,
  and the Mode 2 / air branches of `scan_channel`, which is now just "MON plan, or hold the band the UI pinned") and from
  `mon_ws_bridge.py` (`ch2_mode` / `ch2_lock` files, poller, command and snapshot messages).
  **Kept on purpose (detection, not decoding):** the lane 1 bands in `scan_plan.py` (D-STAR, TETRA, DMR, P25, NXDN, AIS, ADS-B),
  the lane 1 200 kHz low-pass + decimate, the sustained-level and narrowband-line rules, and the AIS / ADS-B centre-bin DC guard.
  Checked: both files parse; the stripped bridge was run on a spare port and a WebSocket client got the plan (lane 1 bands
  intact), pin and gain messages, and the old `ch2_mode` command is ignored. `mon_server.py` itself was only syntax-checked
  (needs GR 3.8 + the X310), so it is **not run**.
* **Scheduler change 1 (user: "lets build", monitoring only):** `scan_plan.py` lane 2 (radar, CH3 in that file) dwell 160 -> 150 ms and lane 3 (cellular, CH4 in that file) 20 -> 10 ms, so
  with the scheduler's 10 ms switch a look is 160 / 20 ms as in `monitoring_sim.html` (was counted twice: 170 / 30 ms per look).
  Frames: lane 2 850 -> 800 ms, lane 3 270 -> 180 ms; lane 0 (14,256) and lane 1 (9,156) unchanged. Checked by evaluating the plan
  offline (pure Python); not run on the radio. Docstring updated (SWITCH_MS is measured, no longer an assumption).
* **Not touched:** the lab folders `~/radar2/*`, GitHub `mon_update`. A pre-removal archive of this folder was kept at
  `scratchpad/MON_final_pre_removal.tar.gz` (38 MB, session-local); everything removed also still exists in the lab folders.
* **Not verified on the radio:** nothing was run on hardware (USRP not connected).
* `docs/FILES_AND_STATUS.md` and `docs/WORK_LOG.md` are the pre-removal text and still describe the integrated chain.

## Modules (2026-11-03) — `modules/`
The terrestrial and air & maritime modules of `c-conversion` are part of this folder now (everything C++; each module's own console runs separately next to the dashboard). Their Ingest is a client of the
core's lane 1 buffer; ADS-B is delivered at 2 MS/s, every other lane 1 band at 200 kS/s; a module can ask the core to hold a band. Build and run: `modules/terrestrial/README.md`, `modules/air_maritime/README.md`;
the integration and what was verified: `modules/docs/MON_BUFFER_INPUT.md`.
**GNSS** (`modules/gnss`, Qt6, copied from the private `main_sched/gnss-desktop` with all UHD code removed; IQ from the lane 1 buffer, L1 / L2 / L5 looks at 2 MS/s): `modules/gnss/INTEGRATION.md`. Do not publish `modules/gnss` (private origin) without the user's say.

## C++ rebuild (2026-11-02) — `cpp/`
New code written to the user's plan (stock X310 image + UHD 3.15, no AoA, all C++, Qt dashboard, same frequency list / dwell /
detector, 1 MHz looks on 1 GbE, 10 ms switch, IQ + CF in one buffer per lane with a ready-to-send / ready-to-receive handshake).
Build, run, what was verified and what was **not** (the real X310 was never run): see [cpp/README.md](cpp/README.md);
wire formats: [cpp/PROTOCOL.md](cpp/PROTOCOL.md). The Python code under `code/` is unchanged and remains the reference.

## Layout
| path | what | source (lab folder) |
|---|---|---|
| `code/guru_mon_scan/` | scanner `mon_server.py`, band plan `scan_plan.py`, `mon_pub.py`, detector `look_power.py`, UI `securecom_ui.html`, `oot/` radio blocks + engine, `environment/`, `docs/` | `~/radar2/guru_mon_scan` |
| `code/edge_ch2/` | watchdog `run_monitor.py`, UI bridge `mon_ws_bridge.py`, `system_block_diagram.html` (design) | `~/radar2/edge_ch2` |
| `modules/` | **the lane 1 modules (terrestrial, air & maritime)**: backends, decoders, Qt consoles, C++ launchers, tools, docs - taken from the repo `shankarjatti/c-conversion` with the integration changes (buffer input, plan frequencies, ADS-B 2 MS/s, hold request); see `modules/docs/MON_BUFFER_INPUT.md` | `~/radar2/c-conversion` (copy, 2026-11-03) |
| `cpp/` | **C++ scheduler + module buffers + Qt dashboard** (the rebuild), tests against the Python reference | new, 2026-11-02 |
| `design/mon_block_diagram.html` | block diagram of the current work + design (USRP, scheduler, AOA, modules, UI); built vs design-only marked | new, 2026-11-02 |
| `design/monitoring_sim.html` | animated design (monitoring + DF) — a model, controls no radio | `~/radar2` |
| `docs/` | `FILES_AND_STATUS.md`, `WORK_LOG.md`, `DSD38_PORT_PLAN.md` (pre-removal text) | `mon_update/docs` |
| `sync.sh` | publishes to GitHub `mon_update` (copies from the LAB folders, not from here — do not run it expecting this copy to go up) | `mon_update` |
| `MANIFEST.sha256` | checksum of every file here (regenerated after the removal) | — |

## Left out on purpose
Recordings (`*.wav`, `*.cf32`, 10 GB `terrestrial38/decode_dmr.wav`, console `recordings/`, `gui/recordings` 1.8 GB), result
CSVs (`guru_mon_scan/results`), build folders (`gr-dsd/build` etc.), map tiles (`world_zoom12.mbtiles`), `__pycache__`,
the DF-only `third_party/gr-doa`, runtime control files (`ch2_mode.txt`, `ch2_lock.txt`, `pin_chN.txt`, `gain_chN.txt`),
and the private design sheet / timing slides (`main_sched/` — never published).

## Run — still from the lab folders
Scripts have `~/radar2/guru_mon_scan` / `~/radar2/edge_ch2` paths written in, so **this folder is not runnable on its own yet**.
This copy's watchdog starts the scanner and UI only:
```bash
sudo nmcli connection up usrp          # NIC must be 192.168.10.1/24 ; check: ping 192.168.10.2
cd ~/radar2/MON_final/code/edge_ch2
python3 -u run_monitor.py --gain 25 --ch2-gain 10 --samp-rate 1e6
# NOTE: run_monitor.py's MON_DIR / EDGE point at the LAB folders (~/radar2/guru_mon_scan, ~/radar2/edge_ch2), so this starts the
# LAB mon_server / bridge / UI, not the files in MON_final. Make those paths relative before treating MON_final as self-contained.
# UI: http://127.0.0.1:8099/securecom_ui.html     stop: ONE Ctrl-C
```

## Known state
Open items of the scanner side: `docs/FILES_AND_STATUS.md` §5 (look width, detector, lane 2 / lane 3 dwell, DroneID frequency, DF not built).
Items about decoding (§5 item 13, the DMR/AIS/ADS-B decode notes) no longer apply to this copy.

# MON_final/cpp — the monitoring system in C++ (scheduler + buffers + Qt dashboard)

> **Naming (2026-12-03):** lane 0..3 = the FPGA lanes (lane 0, 1, 2, 3 = old CH1, CH2, CH4, CH3; see `../docs/NAMING.md`).
> The dated sections below are from before 2026-11-26, when the radar was numbered CH3 and the cellular lane CH4: they are
> written here with the lane of each role (radar = lane 2, cellular = lane 3).

Built 2026-11-02 (updated 2026-11-03: lane 1 2 MS/s stream for the ADS-B look, module hold request, UHD errors caught) from the user's plan: **stock X310 image + UHD 3.15, no AoA, everything C++ (UI in Qt), same frequency
list / dwell / detector logic, 1 GbE with a fixed 1 MHz look bandwidth, 10 ms switch, IQ + CF header in one buffer per
lane with a ready-to-send / ready-to-receive handshake.**
**Everything in `cpp/` is C++** (scheduler, supervisor, Qt dashboard, reference module, tests, the dev-root helper); the only other
files are the CMake build files, docs and two reference-data text files. The Python code in `../code/` is untouched and is only the
reference this port was checked against (its numbers are stored in `tests/golden/`; no Python or shell script is needed to build, run or test).

## Status — read this first
| | |
|---|---|
| Compiles warning-clean | yes (`mon_scheduler`, `mon_dashboard`, `mon_module_example`, tests) |
| Plan = `scan_plan.py` | **verified**: 103 looks, names / CF / dwell / order / frame times identical to `tests/golden/plan.txt`, a dump of the Python plan (`ctest`: `plan_matches_python`) |
| Detector = `look_power.py` | **verified**: peak, mean, narrowband line, sustained level equal to 0.01 dB on three test signals, reference numbers produced once by the ORIGINAL Python class, stored in `tests/golden/detector.txt` (`ctest`: `detector_matches_python`) |
| Scheduler logic, timing, buffers, feed, control lines | verified end-to-end (`ctest`: `pipeline_end_to_end`, 37 checks) **with a synthetic radio** (test only: noise, DC offset, retune transient, emitters). This proves the software, not the X310. |
| Thread safety | the end-to-end test was run under ThreadSanitizer: **0 data races** (it found and I fixed one: `localtime()` in the four scan threads). Under TSan the timing checks fail by design (the instrumented build is several times slower); the normal build passes them. Run it with `setarch x86_64 -R` (this kernel's address randomisation breaks TSan otherwise). |
| Qt dashboard | verified offscreen against the real scheduler feed (screenshot read) and against a test feed (garbage lines, reconnect, control lines) |
| **Real X310** | **First run 2026-11-02 (stable ~15 min, 0 overflows, 10 ms switch held, real detections on lanes 0, 2 and 3).** Since then the radio layer changed (below) and has **not** been run on the X310: `uhd_radio.cpp` (two streams) compiles, never drove hardware. |

Supervisor: tested with a stub scheduler (C++) only (crash, silent, wedged scan thread, healthy, SIGTERM); never with the real one.

Not measured on hardware yet (do these first when the X310 is up): retune+lock time per lane on the stock image,
whether the retunes (serialised by one radio lock since 2026-11-05) keep the 10 ms switch, UHD overflows
at 4 x 1 MS/s on 1 GbE, the tag accuracy of the host clock (see "Known limits").

## 2026-11-05: air and GNSS work like terrestrial (user: "all should work like terrestrial")
* Lane 1 looks of AIS, ADS-B and GNSS L1 / L2 / L5 are 1 s (were 400 ms), in every cycle: cycle ~22 s, frame 104 looks / 177 s.
* Holds like the DMR one: the air Ingest asks the core to hold AIS / ADS-B while its decoder DECODES targets (exact topics `air/ais/target`, `air/adsb/target`;
  not raw power, not the periodic `.../targets` lists), released 10 s after the last decode; the GNSS module holds a band while its Sweep detector finds ramps
  (released 5 s after the last one). All holds: max 30 s in a row, then 5 s of plan.
* The air bridge now publishes a spectrum for every 0.1 s window of a look (was 2 per look: a frozen display).
* Every radio control call (tune, gain, bandwidth, LO-lock sensor) holds the board lock: lanes 0 + 1 (or 2 + 3) talking to one radio block at once
  gave "Block ctrl ... packet parse error / Expected packet index" and a crash (seen 2026-11-05). `[ovf]` log lines name the stream and looks of each overflow.
* Open: since the 2026-11-05 reboot UHD reports sequence errors ("D", a lost Ethernet packet, ~4/min) on the r8169 NIC with no drop counted by the driver;
  the same code ran 0 overflows on 11-03 / 11-04 morning. Likely NIC power saving / CPU "powersave" after the reboot (needs sudo to change).

## B210 test source for the GNSS module (lab, TEST ONLY): `tools/gnss_test_tx.cpp` -> `build/gnss_test_tx`
A USRP B210 transmits a CW tone or a saw-tooth sweep (the pattern of a chirp jammer, +-800 kHz / 2 ms) on L1 / L2 / L5 (or `--freq`) so the whole chain (radio -> core lane 1 look -> GNSS module IQ spectrum + Sweep detector)
can be checked end to end. It refuses to run without `--cabled` (cable + attenuator, `--atten-db N` raises the gain cap) or `--closed-env` (the user states a licensed test in a closed environment; TX gain <= 40 dB, <= 300 s per run).
Status 2026-11-05: NOT yet validated end to end. With the antennas within 1 m the X310 saw nothing from the B210 on L1 (up to 40 dB) nor on 453.0 MHz (40 dB); the B210 side reported LO locked, no underflows.
Open: key DMR to check A/RX2 still has its antenna, then find whether the B210 radiates (connector / port / antenna) - or use a cable + attenuator.

## Lane 1 frame since 2026-11-04 (user: "noise should show for all")
8 cycles of [8 terrestrial protocols, AIS, ADS-B, GNSS L1 / L2 / L5]: 104 looks, 153 s per frame. The air and GNSS looks are in EVERY cycle (before: once per frame, so their consoles showed
nothing for ~2 min between looks), so each of them is refreshed about every 19 s, like the terrestrial bands. To go back, change `frame_for(1)` in `src/common/plan.cpp` (and the lane 1 block of `tests/test_plan_golden.cpp`).

## GNSS on lane 1 (user, 2026-11-03): three more looks
`GNSS L1 1575.42`, `GNSS L2 1227.60`, `GNSS L5 1176.45` MHz, 400 ms each (no dwell was given), delivered at 2 MS/s like ADS-B (names containing "ADS-B" or "GNSS" are the wide looks; they use the peak rule and the mean spectrum).
Lane 1 frame: 69 looks, 138.7 s. The GNSS module (`../modules/gnss`, Qt6, UHD removed) reads them from the lane 1 buffer. Verified on the X310: its input connected to the real core and fed the Sweep detector from the three GNSS looks (no jammer in the air: 0 ramps).

## Lane 1 plan changed by the user, 2026-11-03 (later)
* Lane 1 now has the **8 terrestrial protocols** of the module repo (D-STAR 439.4125, TETRA 420.0, DMR 446.118528, P25 450.09375, NXDN 451.09375, NXDN48 451.00625, X2-TDMA 452.0, ProVoice 453.0 MHz) + AIS 162.0 + ADS-B 1090,
  with the **repo's frequencies** (not the Python plan's) and **dwell: DMR 10 s, every other terrestrial protocol 1 s** (AIS / ADS-B stay 400 ms). 8 terrestrial cycles + 1 air cycle per frame = 66 looks, 137.5 s.
  Lanes 0, 2 and 3 are still the Python plan; `tests/test_plan_golden.cpp` says so. A pin / hold on another band waits for the look in progress (up to 10 s for DMR).

## Changes of 2026-11-03 (user: "ADS-B 2 MS/s ONLY", complete the pending work)
* **Two radio streams** (`Radio` has stream groups): lanes 0, 2 and 3 at 1 MS/s, **lane 1 at 2 MS/s** (own DDC rate, own rx streamer, own receive thread). Every lane 1 band except ADS-B is low-passed and
  decimated to 200 kS/s on the host (as before); the **ADS-B look is delivered at 2 MS/s**, detected on its own full-rate detector (peak rule + mean spectrum). A look carries its delivered rate (`Look.rate_hz`,
  `rate` in the plan message, `span_hz` in the look message). Link load ~20 MB/s of ~110 MB/s. `bw` sent per look = the stream rate of the lane (lane 1 2 MHz, others 1 MHz).
* **Module hold request** (`H` / `U` in the buffer protocol, see `PROTOCOL.md`): a module asks the core to hold a lane 1 band so its decoders get a continuous stream (the dashboard's PIN has priority); the status
  message has `hold`. Tested in `pipeline_end_to_end` (holds DMR, refuses a CF that is no band, releases, back to plan, status shows it).
* **UHD / stream errors no longer abort the process**: exceptions in the scan, receive and status threads are caught, logged, and the scheduler stops with exit code 3 (the supervisor restarts it). Found on the
  first radio run (the link dropped, UHD threw in a scan thread, SIGABRT).
* Verified with the synthetic two-stream radio (39+ checks); **not on the X310**: whether UHD accepts two streamers with different rates on radio A (lanes 0 + 1 on one board) and whether the X310 gives clean 2 MS/s
  on lane 1 next to 1 MS/s on lane 0 is the first thing to check on the radio.

## Build
```bash
cd ~/radar2/MON_final/cpp
g++ -std=c++17 toolchain/make_devroot.cpp -o toolchain/make_devroot && toolchain/make_devroot   # once: private Qt5 dev root (no sudo, nothing installed system-wide)
cmake -S . -B build && cmake --build build -j8
ctest --test-dir build --output-on-failure      # plan + detector + end-to-end + supervisor (about 40 s, no radio needed)
```
Needs: CMake, g++ 11, UHD 3.15 in `~/uhd-3.15` (stock `x310` HG/XG images are in its `share/uhd/images`), FFTW3f, and the Qt5 dev debs
in `~/Downloads/tutorials/cpp_ui_devroot` (made earlier; `make_devroot` only repairs their links). The dev root and
`build/` are generated: do not copy them around.

## Run
```bash
sudo nmcli connection up usrp                     # NIC must be 192.168.10.1/24 ; check: ping 192.168.10.2
cd ~/radar2/MON_final/cpp
build/mon_supervisor --with-dashboard -- --gain 25 --lane1-gain 10   # supervisor (auto-restart) + scheduler + dashboard; Ctrl-C stops all
# or the parts by hand:
build/mon_scheduler --gain 25 --lane1-gain 10     # real X310; Ctrl-C stops; exit 3 = radio stream died
build/mon_dashboard                               # Qt dashboard (127.0.0.1:5310)
build/mon_module_example --lane 2 --name radar    # reference module: reads lane 2's buffer, prints CF / samples / power
```
Options: `mon_scheduler --addr --gain --lane1-gain --samp-rate --dc-alpha --results --module-port --feed-port --bands FILE --pin 'LANE=band' --only 'LANE=text'`.
Per lane (L = 0..3): `--lane0-rate --lane1-rate --lane2-rate --lane3-rate`, `--lane3-module-rate`, `--off L`, `--disable L`,
`--module-driven L` (`--module-idle-s S`). The old `--chN-*` options (and CH numbers 1..4) are refused with a message.
`--only '1=GNSS'` (repeatable): a lane scans only its bands whose name contains the text, one look each (a module test; the plan itself is unchanged). Used 2026-11-05 to verify the GNSS module: lane 1 = L1 / L2 / L5 only, 3.03 s per cycle.
`--bands FILE.csv`: per-band gain (and bw) from you, lines `lane,band name,gain_db[,bw_hz]` with lane 0..3 (`#` comments), e.g. `1,DMR 446.118528,8`;
an unknown lane / band / number stops the start. `--pin '1=DMR 446.118528'` (repeatable) starts a lane locked on a band.
`mon_supervisor` (the C++ replacement of `run_monitor.py`): restarts the scheduler when it dies (pause 2, 4, 8, 10 s), is silent for
15 s, or reports a scan thread older than 15 s (checked after a 20 s grace, 20 s stall); the dashboard is restarted if it exits.
Activity log: `results/activity_*.csv` (same columns as the Python log).

## What each part does
| path | |
|---|---|
| `src/common/plan.*` | the frequency list: every lane's bands, dwell, order (port of `scan_plan.py`); each look also carries BW (1 MHz) and gain |
| `src/common/scheduler.*` | Freq Scheduler: one scan thread per lane (CF + BW + gain to the radio, 10 ms switch, dwell, verdict), one IQ thread (DC removal, lane 1 200 kHz low-pass + decimate, look tagging), heartbeat/status thread |
| `src/common/detector.*` | per-look statistics (port of `look_power.py`): 0.5 ms power windows, Hann spectrum, narrowband line, sustained level |
| `src/common/module_server.*` | the 4 module buffers (127.0.0.1: lane 0 5301, lane 1 5302, lane 2 5304, lane 3 5303), credit-based handshake, drop-and-count |
| `src/common/feed_server.*` | dashboard feed + control (127.0.0.1:5310) |
| `src/common/radio.hpp` | what the scheduler needs from a radio; `src/sched/uhd_radio.cpp` is the X310 implementation |
| `src/sched/supervisor.cpp` | `mon_supervisor`: watchdog for the scheduler (+ dashboard); options after `--` go to `mon_scheduler` |
| `src/dash/` | Qt5 dashboard (4 lane cards, spectrum, band table, modules, gain + band lock, activity log) |
| `src/module/mon_module_example.cpp` | reference module client |
| `tests/` | TEST ONLY (synthetic IQ, stub scheduler, `golden/` reference numbers from the Python originals): never linked into the product |
| `toolchain/make_devroot.cpp` | one-time helper that makes the Qt5 dev root CMake needs, without sudo |
| `PROTOCOL.md` | exact wire formats |

## Behaviour that follows the spec
* Per look the scheduler sends **CF, BW (fixed 1 MHz), gain, dwell**; switching = 10 ms; plan gains 25 dB (lane 1 10 dB), a dashboard
  gain overrides one lane until `AUTO` (floors of that band are reset when its gain changes).
* The USRP (stock image) gives IQ only; the **scheduler adds the CF header**. When the custom image delivers tags, only
  the tagging step in `MonScheduler::process_chunk` / `begin_look` changes; buffers and modules stay as they are.
* Buffer entry = **IQ of one look + CF** (`EntryHeader`: magic, CF, n). Sample rate and `lane` (0..3, protocol version 2) are told once at connect (`StreamHello`):
  lanes 0 and 2 1 MS/s, lane 3 500 kS/s (host low-pass + decimate by 2 of the 1 MS/s stream, `CELL_BW_HZ`), lane 1 200 kS/s. The first 14 ms after a retune are not in the entry (nor in the detector).
* A module takes an entry only against its own `R` (ready to receive). No credit -> the look is dropped for that module and
  counted; the scan never waits. A module that wants to pre-buffer sends several `R`.

## Differences from the Python mon_server (deliberate or forced)
1. Band lock (UI pin) without a retune no longer skips the 14 ms settle: the old code skipped 14 ms of a 10 ms lane 3 look, so a locked lane 3 band produced no verdict.
2. Module data is one entry per look (up to 250 ms; longer looks / a locked band = a series of entries), not a 2 ms chunk stream.
3. Lane 1 is always cut to 200 kHz (the unused full-rate path, Python `--ch2-bw 0`, is gone).
4. Retunes on one board are serialised by a mutex (the Python threads relied on UHD internals). Needs the on-radio check above.
5. BW: the TwinRX analog bandwidth is fixed and the stream rate is shared by the four lanes, so BW per look is the common
   1 MHz; `Radio::set_bandwidth` reports what is in effect and the scheduler logs once if it differs from the plan.
6. Band lock and gain come over the dashboard TCP feed, not the `pin_chN.txt` / `gain_chN.txt` files.
7. Dropped on purpose (out of this phase): DF / AoA, the MON<->DF switch, ZMQ ports 5201-5204 / 5210, the Python UI bridge and the `run_monitor.py` watchdog.

## Known limits / open
* Timing is the host clock (as in the Python version): the CF tag is only as accurate as the scheduler's timing. Samples just
  before a retune could carry the old CF; the 14 ms guard covers the transient. The custom image's own tags remove this.
* The dashboard has no "App config" / CALIB cards yet (the diagram has them; their content is not defined).
* Modules (drone, terrestrial, AIRMARIN, radar, IMSI, ...) are not ported: only the buffer they read from and a reference client exist.
* Port numbers 5301-5304 and 5310 and the `R` credit handshake are my choices from the spec; change them in `protocol.hpp` if they clash.
* The frequency list is unchanged: no GNSS / SATCOM / RA bands, DroneID listen is still a placeholder at 2442 MHz, 1 MHz looks sample only the band centre.

# DF + AoA hardware test — step by step (MAIN_APP, written 2026-11-26)

Naming (2026-12-03): the old CH1..CH4 are the FPGA lanes 0, 1, 3, 2 (CH3 = lane 3, CH4 = lane 2); dated sections below keep the names used at the time. See docs/NAMING.md.

What this test answers, on the USRP-2945 with the real AoA array and a real transmitter:
**does DF give the right direction, how accurately, and does it stay right?** (hardware test I6 of `DF_INTEGRATION.md`).
Everything below has been run only against simulated data and the core's test radio so far.
Receive only: nothing in MAIN_APP transmits. The transmitter is yours, on your side.

Rules that hold throughout: stop programs with **Ctrl-C only** (never `kill -9` while the radio streams); never power off
the X310 while an FPGA image is being written.

---

## 0. Before you start — decide and write down

| Item | What to decide | Where it goes |
|---|---|---|
| Antennas | Which 4 X310 inputs the AoA array is on, and in which order. Today DF uses the same 4 inputs as monitoring (A/RX1, A/RX2, B/RX1, B/RX2 = our channels 0, 1, 2, 3). | `AOA/aoa_bridge/config/aoa_bridge.cfg` `channel_to_antenna` (channel k -> antenna index). If unsure, leave `0,1,2,3`: step 5 finds the real order. |
| Antenna 0 | Mark it on the array. Azimuth is measured **clockwise from antenna 0** (looking from above); antenna k sits at 90·k deg. | — |
| Transmitter | Device, frequency, power. The array is for **3–6 GHz**. Avoid **5.00–5.14 GHz** (refused: an LO fallback there can flip a channel 180°). | — |
| Frequencies | 1–2 test CFs, e.g. 4.1 GHz and 5.5 GHz. Calibration holds within ±2.5 MHz of the calibrated CF only. | — |
| DF gain | `DF/config/df_scheduler.cfg` `gain_db` (30 now). **Do not change it after calibrating** (phase depends on gain). | — |

## 1. Start the system

```bash
cd ~/radar2/MAIN_APP/cpp && build/mon_supervisor --with-dashboard -- --gain 25 --ch2-gain 10 --bands runtime/air_gain.csv --df ../DF/config/df_scheduler.cfg --ch1-rate 1e6 --ch3-rate 22222222.222222 --ch3-module-rate 0
```
```bash
cd ~/radar2/MAIN_APP/AOA/aoa_bridge && ./build/aoa_bridge --config config/aoa_bridge.cfg
```

Look for:
- core: `[setup] ... CH3 20000000 (B/RX2), CH4 1000000 (B/RX1) ...`, then `[server] DF Freq Scheduler running inside`, and `[hb] ... overflows=0`
- bridge: `calibration control port 127.0.0.1:5805`, `connected to the scheduler`,
  `phase calibration: none yet in this session -> no angles until a calibration`

From here on, until step 4, DF gives **no angles** (correct: nothing is calibrated).

## 2. Check that the transmitter is seen (optional but quick)

```bash
cd ~/radar2/MAIN_APP/AOA/aoa_bridge && python3 tools/aoa_calibrate.py --status
```
should print `STATUS connected=1 calibrated_cfs=0 ...`.

## 3. Place the transmitter — position 1

- Line of sight to the array, at least 2–3 m away, away from metal walls / large reflectors (reflections bend the result).
- Measure its **azimuth** (clockwise from antenna 0) and **elevation**. Elevation is the AoA team's convention:
  **el 90 = horizon (same height as the array), 180 = straight up**; a transmitter 10° above the array is el 100. Their
  search covers el 90–179 only, so the transmitter must be at or above the array's height. Write both down.
  **Every degree of error in this measurement becomes a degree of error in every DF result** — measure it as well as you can.
- Transmit a steady signal on the CF (a CW tone or a modulated signal both work). Nothing else strong on that CF.

## 4. Calibrate (position 1)

```bash
python3 tools/aoa_calibrate.py --az AZ1 --el EL1 --cf 4.1e9
```
Monitoring pauses while DF runs (as always). Pass: `RESULT cf=4100000000 phases_deg=... spread_deg=... dominance_db=... OK`.

| If it says | Means | Do |
|---|---|---|
| `does not dominate` | another signal, multipath, or the transmitter is too weak | more power / move closer / clear the CF |
| `not stable` | the phases move between captures | check the transmitter is steady and not moving; reflections |
| `timeout: no DONE` | no DF data on that CF | is the core running with `--df`, is the bridge connected? |

## 5. VERIFY from a second direction (position 2) — do not skip

Move the transmitter (or use a second one) to a clearly different direction, at least ~60° away in azimuth. Measure AZ2/EL2.

```bash
python3 tools/aoa_calibrate.py --verify --az AZ2 --el EL2 --cf 4.1e9
```
Why this step exists: with one transmitter the calibration fits **any** direction you state, so a wrong bearing or wrong
cabling cannot show up in step 4. Only a second known direction can show it.

Pass: `VERIFY cf=... PASS ... median X deg off` **and** a `CABLING ... OK` line.

| CABLING line says | Do |
|---|---|
| `OK: the configured lane_to_antenna ... is the only mapping` | nothing — cabling confirmed |
| `the configured ... does NOT fit ...; fitting: a,b,c,d` | put `lane_to_antenna = a,b,c,d` in `config/aoa_bridge.cfg` (the old key `channel_to_antenna` is still accepted), restart the bridge (Ctrl-C, start again), back to step 4 |
| `... fits, but so do: ...` | VERIFY again from a third direction |
| `no lane_to_antenna mapping fits both directions` | re-measure both directions (az clockwise from antenna 0!), check for reflections, then step 4 again |

## 6. Accuracy (I6)

With the transmitter at several known directions (e.g. every 45° around, and at 1–2 elevations if possible), for each:

```bash
python3 tools/df_accuracy.py --az AZ --el EL --cf 4.1e9 --requests 3 --label "pos 1, 3 m"
```
Prints every AZ/EL and `PASS/FAIL: N answers, error median / 95% / max`. All runs collect in
`results/df_accuracy_summary.csv` (one line per run) — that file is the accuracy table.
Target to discuss: median error within ~3° (the AoA team's resolution at their defaults is ~10°, their simulation shows
0.2–2°).

Repeat steps 4–6 for the second frequency (calibrate that CF too).

## 7. Stability (how long does a calibration last?)

Leave the transmitter at one known spot. Run `df_accuracy.py` again after 10, 30 and 60 minutes **without recalibrating**.
Earlier bench measurements (guru, 2026-09) saw ~2° drift at 5.1 GHz and ~4° at 5.8 GHz over time (LO cable).
The summary CSV shows the drift.

## 8. Restart behaviour (expected)

Stop and start the core (Ctrl-C the supervisor, start again): the bridge logs `calibration table dropped`, and DF gives no
angles until step 4 is done again. Same after any X310 power-cycle. This is on purpose (new LO phases at every start).

## 9. What to send back

- `AOA/aoa_bridge/results/aoa_cal_*.txt` (calibration, VERIFY and CABLING results)
- `AOA/aoa_bridge/results/df_accuracy_*.csv` and `df_accuracy_summary.csv`
- the bridge terminal output, `cpp/mon_scheduler.log`
- a sketch: antenna 0 direction, transmitter positions with AZ/EL, distances, frequencies, transmitter power

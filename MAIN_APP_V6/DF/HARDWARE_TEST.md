# DF stage 3 — hardware test plan (run when the USRP-2945 is connected)

Naming (2026-12-03): the old CH1..CH4 are the FPGA lanes 0, 1, 3, 2 (CH3 = lane 3, CH4 = lane 2); dated sections below keep the names used at the time. See docs/NAMING.md.

Stage 3 code is written and builds against UHD 3.15, but **nothing in it has run on the radio yet**.
These tests are what turns "written" into "verified". Run them in order; stop at the first failure.

All commands from `~/radar2/DF`. Build first: `make && make test` (all software checks must pass).

## Before starting

- [ ] X310 powered on, 1 GbE link up, `ping 192.168.10.2` answers.
- [ ] `~/uhd-3.15/bin/uhd_find_devices --args addr=192.168.10.2` lists the X310
      (use the UHD 3.15 tools, not the system UHD 4.10 ones).
- [ ] LO cables: board B J3 → board A J4 (LO1) and board B J1 → board A J2 (LO2). These are the ones that work.
- [ ] MON is not running (one program owns the radio at a time).
- [ ] Stop programs with Ctrl-C or SIGTERM only, never SIGKILL while the radio is busy.
- [ ] Remember: the inter-channel phase offsets are new after every power-up.

## H1 — radio opens, captures arrive (no signal needed)

```
./build/df_radio_check --cf 2.437e9 --count 10
```
Pass: `10 of 10 captures OK`, no `stream error`, no `burst started ... samples away`; capture time close to
65536 / 5 MS/s = 13 ms plus the 20 ms lead; all four channels show a noise level (no channel far below the others).

## H2 — all four channels receive, phase is steady (tone needed)

Tone source at CF + 200 kHz (e.g. 2.4372 GHz), the same signal reaching all four antenna inputs
(splitter, or radiated from a fixed spot).
```
./build/df_radio_check --cf 2.437e9 --count 20
```
Pass: every channel `tone SNR` > 6 dB (a channel with `NO TONE` is not receiving — check its LO before its RF cable);
no clipping (lower `--gain` if `clip` > 0 %); `phase spread` for ch1/ch2/ch3 − ch0 within ~2°.

## H3 — phase repeats over retunes (the timed two-pass tune)

```
./build/df_radio_check --cf 2.437e9 --count 20 --retune 915e6
```
Pass: same as H2 — spread within ~2° (the guru work measured 1.5° with this tune method). A spread of
~90° or ~180° steps means the tune is not phase-correct: stop and report.

## H4 — 5 GHz band and the 5.00–5.14 GHz retune trap

```
./build/df_radio_check --cf 5.2e9 --count 10 --retune 2.437e9     # needs a tone at 5.2 GHz
./build/df_radio_check --cf 5.1e9 --count 10 --retune 2.437e9     # trap band
```
Pass at 5.2 GHz: as H3. At 5.1 GHz expect the log line `low-side LO1 fallback` and then a lock; note whether
ch2 − ch0 steps by 180°. If it does, DF in 5.00–5.14 GHz needs a calibration after every tune (open point).

## H5 — the most the 1 GbE link carries

```
./build/df_radio_check --cf 2.437e9 --bw 6.25e6 --n 1048576 --count 20
```
Pass: `20 of 20 captures OK`, no overflow. If it overflows, lower `max_samp_rate_hz` in the config.

## H6 — the real chain, steps 1–4 (real IQ to the AoA port)

Three terminals:
```
./build/df_scheduler --config config/df_scheduler.cfg
python3 python/tools/df_listen.py --port 5802 --save run1.dfpk          # stands in for the AoA: records only
python3 python/tools/df_send_request.py --cf 2.437e9 --src DRONE --velocity 15
```
Pass: the scheduler log shows `cycle 1 start`, then steps 2–4 three times (frames 1, 2, 3); the listener prints a CycleStart and three P2s with
4 × 262144 samples, sensible dBFS levels and velocity 15 m/s (copied from the request). Then the log shows `no P3 from AoA` and the cycle ends — **expected**:
nothing makes up a P3. `run1.dfpk` is real recorded IQ in the agreed format: give it to the AoA team.
`./build/df_decode run1.dfpk` must read it without errors.

## H7 — clean stop

While H6 is capturing, press Ctrl-C on the scheduler. Pass: `Freq Scheduler stopping`, exit, and a new
`./build/df_radio_check --cf 2.437e9 --count 3` works straight after (the radio was left healthy).

## Steps 5–12

Need the AoA team's module on port 5802 (it sends P3, then answers each P4). With it connected, run H6 again
with the UI listener too: `python3 python/tools/df_listen.py --port 5803`. Pass: steps 5–12 in the scheduler log,
P4 with AZ/EL at the module tool and the UI listener.

## Write down for every run

Date, power-up time, CF, gain, tone source and level, and the printed results (copy the terminal).

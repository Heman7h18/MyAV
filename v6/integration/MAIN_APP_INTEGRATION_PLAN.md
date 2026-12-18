# MAIN_APP + v6 channelizer: integration plan (rev 0, 2026-12-02)

Naming (2026-12-03): the old CH1..CH4 are now the FPGA lanes 0, 1, 3, 2 (CH3 = lane 3 cellular, CH4 = lane 2 radar); this dated plan keeps the names used at the time. See `~/MAIN_APP_V6/docs/NAMING.md`.

Input: `~/Downloads/MAIN_APP_TRANSFER_20261202` (sha256 of the zip = the .sha256 file; `MANIFEST.sha256` 57,436 files OK).
Nothing from the bundle was run or installed; it was read only. Hardware facts below marked **[HW 12-02]** were measured
today on the 2945 (31082D8) with the v6 image.

## 1. What MAIN_APP is (from its code and docs)

- **One core process `mon_scheduler`** (C++, UHD 3.15 `multi_usrp`, stock HG image, 192.168.10.2 on 1 GbE) owns the X310.
  Four independent single-channel raw streams, one per input:
  CH1 drone A/RX1 (UHD 0), CH2 terrestrial + air A/RX2 (UHD 1), CH3 cellular B/RX2 (UHD 3), CH4 radar B/RX1 (UHD 2).
  Rates from `config/channels.conf`, each 100 MHz / N, total capped by `link_limit` 24 MS/s (1 GbE). Today: CH1 20 MS/s
  (module-driven), CH2 200 kS/s (but ADS-B needs a 2 MS/s stream), CH3 1 MS/s, CH4 off.
- **Monitoring (MON):** each channel walks its own look plan (CF, dwell, gain); every look = untimed `set_rx_freq` while
  streaming, 10 ms switch + 14 ms settle cut, then the look's IQ goes to the channel's module.
- **Module interface:** TCP 127.0.0.1:5301-5304 (CH1-4). cf32 only. `MONB`/`MONT` entries (CF, n, t0_ns, gap flag),
  credit `R`, hold `H cf ms` / `U`; module-driven channels tune to any CF the module asks for. Feed / control JSON on 5310.
- **Modules:** drone (CH1, needs >= 20 MS/s contiguous, uses t0 + gap flag), terrestrial (CH2, 200 kS/s, 8 protocols),
  air_maritime (CH2, AIS 200 kS/s, ADS-B 2 MS/s), gnss (CH2, currently no looks), cellular (CH3, LTE resampled to
  up to 23.04 MS/s, GSM). A newer cellular package (`incoming/cellular_imsi_new`) takes **wide fixed slices** over raw TCP
  (fc32 / sc16, centre + rate in its config) = a natural consumer of channelizer outputs.
- **DF inside the core:** on an approved request, MON pauses, LO shared from board B (ch2 internal + export, ch0/ch1
  external, ch3 companion), DDCs pinned at 0 Hz untimed, timed two-pass staggered tune, then timed NUM_SAMPS_AND_DONE
  bursts of 262,144 samples at 5 MS/s at ONE radio time on all 4 inputs -> AoA bridge (5802) -> results 5803.
  AoA config is a **4-element circle (r 1.85 cm, 3-6 GHz)**; phase table lost at every core start / power cycle.
- **Their hard-won rules (match ours):** never a command time on a DDC (wedges after ~72); X310 packet stamps step at 2x
  (= our tick_rate 200 vs radio 100 MHz finding; they use t0 = first stamp + n/rate); no SIGKILL while streaming;
  never `pkill -f`. Their own memory: integrate the custom 2 x 10 GbE image only AFTER the flow is validated on the
  factory image, one change at a time; core changes need their lead's OK.

## 2. Where v6 and MAIN_APP do not fit today

| # | MAIN_APP expects | v6 today | Consequence |
|---|---|---|---|
| M1 | its core owns the USRP via `multi_usrp` | our host owns it via the device3 graph | only one owner possible |
| M2 | `multi_usrp` with 4 inputs A:0 A:1 B:0 B:1 | **[HW 12-02]** `multi_usrp` opens v6; A:0 + B:0 stream at 1 MS/s; **A:1 alone: receive timeout** (4 inputs: timeout). legacy_compat feeds A:1 / B:1 into DDC_0 / DDC_1 chain 1, which has no DSP in v6 (E10) | their core as-is on v6: CH1 + CH4 work, **CH2 + CH3 get nothing** |
| M3 | contiguous raw IQ of one band per channel at 100/N MS/s | per lane 4 sub-channels of BW/4 at BW/2 MS/s, ch2 = band edge | modules would need re-routing / resampling |
| M4 | continuous IQ (LTESniffer, gr-gsm, drone continuity) | gated: only channels the detector opens; **no register to force channels open** | gaps; decoders lose sync |
| M5 | per-look retune in 10 ms while streaming | retune = halt, arm, timed start: ~68 ms (LO), 185-295 ms with a tap reload | MON plan timing breaks |
| M6 | t0_ns per entry, gap flag | open item O2: no time or frame index in the IQ stream | drone continuity / DF alignment |
| M7 | DF: shared LO + timed bursts at one time | DF mode = coherent start on one tick; **LO source / export never set** by our host | phase between inputs not fixed across retunes |
| M8 | 192.168.10.2, NIC `enp3s0`, 1 GbE limits | 192.168.40.2 + 192.168.30.2, enp101s0 / enp180s0 | config + run_all.sh edits |
| M9 | Ubuntu 22.04, GCC 11.4, Py 3.10, user `shankar` (paths compiled in) | this PC: Ubuntu 26.04, GCC 15, user avgarde-imsi-2 | cannot run the bundle as-is here |
| M10 | CPUs: cellular pinned 8-11, drone DJI worker ~4 cores | our host at 4 x 72: net CPUs 0-9 + 16-25, host threads 10-15 + 26-31 | CPU clash on one Xeon 4216 |
| M11 | UCA 4 elements | HemP connected a **linear array** today | AoA geometry config (AoA team) |

No port clashes: v6 uses 5590 / 5591 / 5600-5615; MAIN_APP 5301-5310, 5558-5599 (not 5590/5591), 5801-5812, 8099, 8780.

## 3. Recommended architecture

**One radio owner = the v6 host, extended into a "radio service"; MAIN_APP's core gets one new `mon::Radio`
implementation (`V6Radio`) that is a client of it.** The `mon::Radio` interface (radio.hpp) was built for exactly this
("tests supply their own implementation; the scheduler never knows the difference"), so the scheduler, modules, DF
scheduler and UI stay unchanged.

Per lane the service runs one of two modes (chosen at start, switchable with a restart of that lane):
- **RAW**: Radio_r:p -> DDC_l -> host, 100/N MS/s contiguous, untimed fast retune while streaming, t0 per message.
  = what every MAIN_APP module consumes today, now over 2 x 10 GbE with each input on its own DDC (fixes M2).
- **CHAN**: Radio -> DDC -> resampler -> 1:4 PFB -> gate -> host, as verified on HW (4 x 72 MS/s, 68 min, 0 loss).
  For wide surveillance looks and the slice-based cellular package.
- **DF**: their verified rules (LO routing from board B, DDC pinned untimed, timed two-pass tune, timed bursts at one
  time) executed by the service on RAW lanes; later coherent CHAN DF (all 4 lanes, one release edge).

Why this and not their core owning the radio directly (alternative A): the 2 x 10 GbE know-how (queue retry, CPU
placement, num_recv_frames 256, restart logic, lane sync, taps, SR_N_TICK = m x N) stays in one verified program;
their core change is one file + a factory switch. Cost: one IPC hop (REQ/REP for control, local stream for IQ);
20 MS/s cf32 = 160 MB/s on loopback, small next to what the host already moves. Alternative A (port our lane code into
their core) avoids the hop but duplicates the UHD layer in two codebases. **Decision D1.**

## 4. Phases (each ends in a gate; stop at the first failure)

| Phase | What | Who | Gate |
|---|---|---|---|
| **P0 decisions** | D1-D8 below | HemP + MAIN_APP lead | written answers |
| **P1 environment** | Run MAIN_APP on this workstation: Ubuntu 22.04 container (podman/distrobox, host network, user `shankar` paths) or a second PC; UHD 3.15 from their bundle inside it, never mixed with our rfnoc3 in one process | HemP (sudo) + Claude | `verify.sh` ALL FILES OK inside, core + modules rebuilt, offline ctest + DF tests pass |
| **P2 baseline** | MAIN_APP unchanged on the **stock HG image** over link A 10 GbE (`--addr 192.168.40.2`, NIC enp101s0) | MAIN_APP team + HemP | their own acceptance: drone 20 MS/s no steady overflow, DMR voice, LTE MIB, DF I1-I5 |
| **P3 service RAW** | v6 host: RAW lane mode, fast untimed retune while streaming, t0 + gap per message, cf32, REQ/REP API mirroring `mon::Radio` (rate, start/stop, tune, gain, lo_locked, drain) | Claude | HW: 4 RAW lanes at MAIN_APP rates; retune-to-first-good-sample measured (target <= 10 ms switch); 0 loss 30 min; no DDC command time (count FIFO-safe >= 1,000 retunes) |
| **P4 V6Radio** | `V6Radio : mon::Radio` client + factory switch `--radio v6` in their core (their OK) | MAIN_APP team (Claude can draft) | P2 acceptance list repeated on v6 RAW = parity; then drone 20 + cellular 20 MS/s together (the 10 GbE gain) |
| **P5 DF on v6** | service DF on RAW lanes with their LO routing + bursts; AoA geometry for the linear array; calibration per session | Claude + AoA team | phase repeat <= 1.5 deg across 100 retunes on a cabled CW (their bar), bursts start exactly at T on all 4, AoA I1-I6 |
| **P6 CHAN lanes** | channelized looks to modules: forced-open channels, time / frame index (O2), retune budget | Claude (RTL if needed) | per-module decode parity on a CHAN slice vs a RAW look of the same signal |
| **P7 soak + CPU** | full stack (service + core + all modules) CPU layout on the Xeon 4216; 2 h soak | both | 0 loss, no lane death, modules decoding |

## 5. Decisions needed (P0)

- **D1** Architecture: service + `V6Radio` client (recommended) or their core owns the radio (A).
- **D2** Where MAIN_APP runs: Ubuntu 22.04 container on this workstation (recommended: keeps their paths + toolchain) or a separate PC (then the IQ crosses a network: our O1 `--zbind` and their 127.0.0.1-only module ports).
- **D3** Order: RAW first (parity, no RTL change) then CHAN (recommended) vs CHAN first.
- **D4** Image switching on the shared USRP: P2 needs the HG image, P3+ need v6; agree a schedule with the team (each switch = one flash + one power cycle).
- **D5** Continuous CHAN output (M4): test whether `thr` at its minimum keeps all 4 channels open (no build), or add a force-open bit to the gate (image build, licence ends 04-Jan-2027).
- **D6** Time in CHAN output (M6 / O2): frame counter word in the packet (image build) vs DF on RAW lanes only.
- **D7** Antennas: does MON use band antennas and DF the array (RF switch?), and is the array now linear for good? (AoA team owns geometry.)
- **D8** Who changes their core (`V6Radio`, `channels.conf` rate rules, `run_all.sh` addr / NIC / link_limit): their lead's OK per their rule.

## 6. Risks

- CPU (M10): 4 x 72 CHAN alone takes almost the whole Xeon (NIC work on CPUs 0-8 + 16-24, host threads on 10-15 +
  26-31); MAIN_APP's cellular + drone need ~8 more. RAW at MAIN_APP
  rates (~45 MS/s total) is far lighter; full CHAN + all modules on one PC is unproven.
- Retune speed (M5) is the main CHAN limit for a hopping MON plan; RAW lanes keep their 10 ms.
- DF phase: offsets re-randomise each power cycle (their measurement); calibrate every session.
- Shared USRP: a team flash between steps resets the image; check `fpga: XG` before every v6 step.

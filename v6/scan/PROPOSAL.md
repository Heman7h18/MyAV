# v6 scan mode -- design proposal (rev 0, 2026-11-18). NOTHING IMPLEMENTED

Status: proposal only. No RTL, host or image change has been made. Every change below needs HemP's go, then its own
offline gate, and for RTL a fresh image build + HemP's flash decision. Decisions needed: section 7.

## 1. Requirement (HemP, 2026-11-18)

The X310 will be driven by a frequency scheduler on the edge computer (single board computer) beside a drone detector.
Each frequency gets a **dwell of about 150 ms (normal) to 200-300 ms (worst case)**. Inside one dwell:

1. LO (and sometimes BW) tuned and settled,
2. the 4 channels of each lane decided (signal / no signal),
3. IQ of the open channels sent to the host.

Derived targets (proposal, to agree with the team):

| item | target | today (measured / from code) |
|---|---|---|
| command -> first sample (T), LO change, 2 lanes | <= 15 ms | ~68 ms measured (section 3.3) |
| command -> first sample, BW change | <= 20 ms | ~68 ms if no tap reload, ~185-295 ms with one |
| first channel decision after T | <= 5 ms | floor not valid inside a dwell (section 3.1) |
| signal already on when the dwell starts | reported | **never reported** (section 3.1) |
| noise only | no channel open | all channels open (section 3.2) |
| IQ of consecutive dwells | separable | mixed in the ZMQ stream (section 3.4) |

## 2. What is verified on hardware today (not in question)

B210 tones and band-limited noise, wireless, both lanes, BW 8 / 24 / 40 / 60 MS/s: every tone landed in the predicted
channel at the predicted offset (e.g. BW 24: +-4.5 MHz -> ch1 / ch3, +10.5 MHz -> ch2, all at +-1.500 MHz in-channel,
58-62 dB above the channel median). Channel plan: ch0 = LO, ch1 = LO + BW/4, ch2 = LO +- BW/2 (band edge),
ch3 = LO - BW/4; channel rate = BW/2. Side effects seen and expected: SBX IQ image on the mirror channel (~37 dB down
for the tones), DC spur in ch0. The PFB, fft4, gate, packet format, start proof and host demux are not the problem.

## 3. Defects against the requirement (all read from source, file:line)

### 3.1 BLOCKER: a signal present from the start of a dwell becomes the floor and is never reported

- Every release resets the detector: `v6/rtl/core/src/v6_chan_top.v:426`
  `det_rst = reset_int | ((DET_START_AT_RELEASE != 0) & rel_r)`, enabled by `v6/rtl/sync/src/v6_lane.v:112`
  `.DET_START_AT_RELEASE(1)`; every `freq` / `bw` command is a new release.
- The reset sets `minc`, `minp`, `Freg` to all-ones (`v6_chan_activity_det.v:238-239`). At the first evaluation the
  floor `b1f = min(minc, minp)` (`:280`) is all-ones, so nothing can open; pass 2 then writes `minc <= P` (`:317`).
  From the second evaluation on, the floor is the minimum of P since the release. The window roll (`:247-253`) first
  happens `win_half` = 818 ticks x 1.2233 ms = 1.0 s after the release, i.e. never inside a 150-300 ms dwell.
- So the floor of a dwell = the lowest P seen in that dwell. A continuous signal (FPV / video downlink / telemetry
  carrier) already on at T is its own floor; it opens only if it later rises T_on above its own minimum.
- Hardware: 2026-11-18 14:58, B210 noise on before the start -> both lanes mask 0 for 45 s.
- The file header already says it (`v6_chan_activity_det.v:24`): "A channel that always holds some carrier takes that
  carrier as its floor".

### 3.2 BLOCKER: noise opens every channel -- integration, floor, debounce and hang are counted in samples, not time

| element | line | value | what it means at BW 24 MS/s (frame rate 12 M/s) |
|---|---|---|---|
| power integrator | `:46`, `:144-147` | EMA alpha 2^-6 = 64 frames | 5.3 us (1.3 us at 100 MS/s, 1.3 ms at 0.1 MS/s) |
| floor | `:280`, `:317` | minimum of that EMA since release | follows every short dip of the input |
| on / keep | `:308-309` | P > F x T, keep P > F x T / 2 | T >= 6 dB (`:55`, `:244`) |
| debounce | `:50`, `:210` | 2 evaluations, one per ~2 frames | ~0.3 us |
| hang | `:49`, `:219-223` | 286 ticks = 350 ms, refreshed by any keep hit | longer than a whole dwell |

The site background is not thermal: a 60.000 Hz envelope with harmonics, 50 Hz lines, spurs at integer MHz and
microsecond-scale dips. Replaying this detector on today's noise captures gives P / floor maxima of 14-21.5 dB: every
channel opens within the dwell and the 350 ms hang holds it open for the rest of the dwell.

Measured on the same captures (`cap_l0c1` 12 MS/s 1 s, `cap_l2c2` 12 MS/s 2 s, `cap_l2c3_stuck` 30 MS/s 0.5 s;
power-of-two blocks):

| block | block mean above the median of all blocks (worst) | below the median (worst) | max / min |
|---|---|---|---|
| ~0.3 ms | +1.6 / +2.9 / +4.6 dB | -5.4 / -8.6 / -8.8 dB | 6.9 / 11.5 / 13.3 dB |
| ~0.6 ms | +1.4 / +2.8 / +4.1 dB | -5.0 / -7.1 / -8.3 dB | 6.4 / 9.9 / 12.4 dB |
| ~1.1-1.4 ms | +1.3 / +2.6 / +2.6 dB | -2.6 / -4.7 / -4.6 dB | 3.9 / 7.2 / 7.2 dB |

**The dips are what kill a minimum floor; the peaks are small.** Against a reference floor near the median noise level, a
~1 ms block mean of this noise never rose more than 2.6 dB, so a 6 dB threshold has >= 3.4 dB of margin. Against the
minimum of the same blocks, the noise reaches 7.2 dB, above a 6 dB threshold. Limitation: 3 captures, 3.5 s in total,
one site, one afternoon.

### 3.3 MAJOR: retune takes most of the dwell (host `v6/host/rx_channelize_v6.cpp`)

The `freq` / `bw` path (`:718-726`):

1. `halt_lane` for every lane, one after another (`:723`). Each: stop stream, `SR_HALT`, then wait until no packet
   for 10 ms (at least 5 ms, up to `--drain-ms` 200), then poll `arm_quiet` up to 50 ms (`:240-256`).
2. `configure_lane` for every lane, one after another (`:724`). Each: `set_rx_frequency` (also on a `bw` command),
   gain, DDC rate, then wait at least `--lo-min-ms` 7 ms and poll the lock sensor (`:259-279`).
3. `start_group`, which halts every lane **again** (`:310`), writes the registers, then sets
   T = now + 30 ms `--margin-ms` (+ 2 x 57 ms per tap load) (`:327`). If r changed, it loads 8,224 tap words
   (7.0 us each, measured) (`:323`, `:342-366`).
4. Timed start, then the reply waits for the proof at T + 20 ms (`:391`).

Measured in today's log `v6/runs/rx_v6_20261118_145800_319199.log`, from back-to-back `freq` then `bw` commands. The
interval runs from one start time T to the next, so it includes the 20 ms proof wait of the first command:

| pair (log lines) | T to T | cmd_slack of the 2nd |
|---|---|---|
| 2907 -> 2913, 2957 -> 2963, 2982 -> 2988, 3008 -> 3014, 3085 -> 3091 | 89.3-90.7 ms | 29.7 ms |
| 3033 -> 3039 | 94.6 ms | 29.7 ms |
| 2932 -> 2938 (tap load) | 205.7 ms | 88.4 ms |
| 3058 -> 3066, 3581 -> 3589 (tap load) | 314.2, 317.6 ms | 59.7 ms |

So **command -> T is ~68 ms without a tap load (LO change) and ~185-295 ms with one**. The reply comes 20 ms after T.
`cmd_slack` 29.7 ms means the start commands needed only ~0.3 ms of the 30 ms margin.

### 3.4 MAJOR: IQ of consecutive dwells is mixed and untagged (host)

- A packet with a different LO only counts `lo_mismatch` and is still published: `v6/host/v6_stream.hpp:92`.
- Nothing marks the dwell boundary in a ZMQ data message: raw fc32, no dwell id / LO / T; the partial message is only
  flushed by the 10 ms timer (`rx_channelize_v6.cpp:182`).
- The message size is fixed from the start BW: `msg_samples_for(L.plan.bw)` (`:162`, `v6_stream.hpp:150-153`).
- No per-dwell decision summary on the meta port (S lines are once a second, with `open` %).

### 3.5 MAJOR: the guards hide real signals

- Leak guard: a channel must exceed `Emax >> 9` (27 dB below the strongest) to turn on (`:47`, `:299`).
- Image guard: ch1 / ch3 must exceed its mirror `>> 4` (12 dB) (`:48`, `:300`).
- A real drone signal 12-27 dB below Wi-Fi in a neighbour or mirror channel is never opened. Both are parameters,
  not registers.

### 3.6 MEDIUM / LOW

- Packet length: `fcap` 349 frames (`rx_channelize_v6.cpp:70`, gate `fmax` 349 / 174 / 116 / 87 by open count,
  `v6_chan_pkt_gate.v:82-87`). At 0.1 MS/s a 349-frame packet is 7 ms of signal before the host sees anything. The
  open packet is lost at the halt (block 4 finding). At >= 24 MS/s it is < 30 us and does not matter.
- ch2 sits on the DDC halfband edge at r = 1: aliasing not measured.
- Host race: the `freq` / `bw` handler takes `C.grp` only for the halt (`:723`), not for configure; an automatic
  restart can interleave.
- `fault0` baseline read once at start; thresholds below 6 dB are silently clamped (`:244`, host accepts 0..24).

### 3.7 Checked and correct

Detector arithmetic and widths (62-bit 46.16, 78-bit product), BLK_EXP remap (`v6_chan_top.v:181-184`), threshold
8.8 format, evaluation sequencer, tick / hang counting, gate ordering, register map, start proof (every start PASS).

## 4. Proposed design

### 4.1 RTL: a block-power detector with a host reference floor (`v6_scan_det.v`, new file)

Same input as today (the fft4 output with BLK_EXP, before exp_shifter), same power per sample
p = (I*I + Q*Q) << 2e plus `qnoise(e)` (`:131-138`). Then:

- **Block mean.** Per channel, sum p over 2^K frames (K = host register `SR_BLK_LOG2`, 4..16). Mean = sum >> K, back in
  today's 46.16 format. Proposed K per BW (block ~0.6-1.4 ms):

  | BW MS/s | frame rate | K | block |
  |---|---|---|---|
  | 0.1 | 50 k/s | 6 | 1.28 ms |
  | 1 | 500 k/s | 9 | 1.02 ms |
  | 24 | 12 M/s | 14 | 1.37 ms |
  | 60 | 30 M/s | 15 | 1.09 ms |
  | 100 | 50 M/s | 16 | 1.31 ms |

  Width: p <= 2^61 in 46.16, x 2^16 -> 78-bit accumulator, or sum the 46-bit integer part only (2^61 max) and add the
  qnoise term per block. Settle in the RTL design note.
- **Reference floor from the host.** Per channel `F_ref[c]` (host registers, same 46.16 format, latched at the arm like
  the other lane registers). No floor is learned from the dwell's own samples, so a signal present at T is compared
  with the real noise level and reported in the first block.
- **Decision once per block.** on: mean > F_ref x T_on; keep: mean > F_ref x T_off (both 8.8 registers; T_off default
  T_on / 2 = today's rule). Open after `N_on` consecutive on blocks (register, default 2). Close after `N_hang`
  consecutive blocks without keep (register, default ~10 ms of blocks). Both counted in blocks = time.
- **Guards as registers.** Leak shift and image shift, 0 = off. Defaults: decision D4.
- **Per-channel readback.** Last block mean, and min / max block mean since the release, per channel (new RB). The host
  reports them per dwell (section 4.4) and uses them to keep `F_ref` up to date (section 4.2).
- **Kept from today:** reset at release (the dwell epoch), `SKIP_FRAMES` 64 (flush content), the mask -> gate interface,
  `mask_update`, occupancy. `WARM_FRAMES` is no longer needed (there is no EMA to settle); the first decision is at
  64 + N_on x 2^K frames after the release, e.g. BW 24: 2.7 ms; BW 0.1: 3.8 ms.
- **Old detector:** keep `v6_chan_activity_det` selectable by parameter for the regression gates; in the image either
  replace it (fewer resources) or keep both behind a mode register (decision D9).

Expected behaviour with today's site noise (section 3.2 table): ~1 ms blocks, F_ref near the median noise, T_on 6 dB ->
noise peaks <= +2.6 dB, no false opens in 3.5 s of captures. To be confirmed by the bit-exact model on more data
(step S2) before any RTL.

### 4.2 Where F_ref comes from (host)

F_ref must not come from the dwell itself, or continuous signals hide again. Proposed, in this order:

1. **Calibration table** per (frequency band, BW, gain step): noise per channel measured once with no signal present.
   Candidates: a 50-ohm load on RX2, or the SBX `CAL` antenna with TX off (**does CAL terminate the input? unverified:
   test T-CAL**). Stored in a file next to the host.
2. **Tracking.** Per (LO, BW, gain, lane, channel), the host keeps a low percentile of the per-dwell minimum block mean
   over the last visits and moves F_ref toward it. It stays clamped to calibration -3 / +3 dB, so a carrier that is on
   at every visit cannot become the floor.
3. Gain: the table holds a few gain steps (e.g. 0 / 10 / 20 / 30 dB). Between steps the floor is interpolated in dB,
   to be checked against the measurement (ADC noise dominates at low gain).

### 4.3 Host scan path: retune in ~10-15 ms (new command, old commands unchanged)

New control command `tune <id> <lo_Hz> [bw] [gain]` (DF: every lane; one reply per dwell):

| step | today | proposed |
|---|---|---|
| stop | serial per lane, twice, quiet 10 ms, arm_quiet <= 50 ms | stop every lane, then one shared quiet wait (target 1-2 ms after the last packet, fcap small at low BW) |
| LO | serial per lane, >= 7 ms each + lock poll | set every LO, then one lock poll for all (measure SBX lock time first: test T-LOCK) |
| registers | ~15 writes / lane, 7 us each | same, plus F_ref / K / N_on / N_hang |
| T margin | 30 ms (+ tap load) | 3-5 ms (today's commands need ~0.3 ms) |
| taps | reload on every r change (57 ms) | scan BW list = 200/N MS/s only (r = 1, identity) -> no reload; else tap banks in RTL (D3) |
| reply | after the proof at T + 20 ms | right after the start commands: `OK <id> T=<ticks>`; proof checked in the background and published as a T line with the id |

The expected time comes from the code and must be measured (step S0). Without a BW change: stop ~2 ms, LO + lock
~1-8 ms, registers < 0.5 ms, margin 3-5 ms, total ~10-15 ms to T. With a BW change and r = 1: the same plus the DDC rate
writes.

### 4.4 Dwell tagging (host)

- A packet whose `lo_half` differs from the current dwell is dropped, not published (`v6_stream.hpp:92`).
- At every halt the partial ZMQ messages are flushed **before** the new dwell's data.
- Tagged output (opt-in flag, so GNU Radio raw fc32 subscribers keep working): each message starts with a fixed header
  {magic, dwell id, lane, channel, LO Hz, BW, T ticks, sample index of the first sample}. Exact layout: decision D6,
  together with the drone-detector team.
- One `D` line per dwell per lane on the meta port: `D <id> lane=<l> lo= bw= T= mask_first= t_first_open_ms= pow=c0,c1,c2,c3 max= min=`.
- Message size follows the dwell's BW.
- fcap per BW: frames in <= 1 ms, capped at 349 (host only, `SR_FCAP` exists). The open packet at the halt is lost
  unless the gate gets a "close on halt" (RTL, D8).

### 4.5 Tests that come with it

- T-LOCK: SBX LO lock time vs step size (sensor poll at 100 us), both radios.
- T-CAL: noise per channel on the `CAL` antenna with TX off vs a 50-ohm load.
- T-EDGE: ch2 aliasing: tone swept across +-BW/2 at r = 1.
- T-BG: noise captures with antennas, with 50-ohm loads, and with the monitors / PC switched off one at a time (find the
  60.000 Hz envelope and the integer-MHz spurs).
- T-SCAN: scheduler-like run, N frequencies x 150 ms, signals on before / during / after each dwell: P(detect),
  false opens per dwell, cmd -> T, first-decision time, IQ per dwell matches its LO.

## 5. Order of work (each step needs HemP's go; RTL only after S2)

| step | what | changes | evidence |
|---|---|---|---|
| S0 | host timing log per retune phase (stop / LO / regs / T / reply) | host log lines only | T-LOCK + 100 hops on hardware |
| S1 | host scan path: `tune`, parallel stop, single lock wait, margin, async proof, dwell tags, fcap per BW, drop lo_mismatch, `grp` held across configure | host, new code beside the old commands | offline gate (unit + replay + CLI); hardware: 1000 hops cmd -> T, 0 mixed-LO messages |
| S2 | bit-exact Python model of `v6_scan_det`, replay on captures + synthetic signals; pick K, T_on, N_on, N_hang, guards | model + captures only | false opens / detection vs SNR / latency tables |
| S3 | RTL `v6_scan_det.v` + registers + XML + testbench vs model, mutants, OOC 214.286 MHz, block 3 / 4 / 7 / 8 regressions | new RTL file, edits in v6_chan_top / noc block | gate ALL EXPECTATIONS MET |
| S4 | image build (licence until 04-Jan-2027), verify, archive | image | timing met; HemP flash decision |
| S5 | calibration table + tracking (4.2), T-CAL, T-SCAN on hardware | host | T-SCAN report |

S0-S2 change no RTL and can run now. S1 alone brings the retune from ~68 ms to an expected ~10-15 ms with today's image.
The detector problems (3.1, 3.2) need S3-S4.

## 6. Risks

- The site background (60.000 Hz envelope, spurs) may need a higher T_on or must be found and removed (T-BG).
- SBX lock time and UHD's `set_rx_frequency` call time are unknown until T-LOCK; they set the floor of 4.3.
- F_ref depends on gain and temperature; the tracking clamp is a guess until S5 data.
- The SBC: receive rate at the scheduler's BWs is untested (2026-11-17: this workstation already limits the rate).

## 7. Decisions for HemP / the team

- **D1** block length: ~1 ms (recommended, from 3.2) or ~0.5 ms (faster, +1.5-2 dB noise peaks).
- **D2** floor source: calibration table + clamped tracking (recommended); calibration by 50-ohm load or CAL (after T-CAL).
- **D3** BW set for scanning: 200/N MS/s only (no tap reload, host-only) or RTL tap banks for other BWs.
- **D4** guard defaults: leak off or 30+ dB; image ~6 dB below the measured SBX image (measured ~20-37 dB down).
- **D5** N_on / N_hang / T_on / T_off defaults (after S2).
- **D6** tagged stream layout + D line: agree with the drone-detector team.
- **D7** dwell budget split: e.g. 150 ms = <= 15 ms retune + <= 5 ms decision + >= 130 ms IQ.
- **D8** gate "close on halt" (RTL) or accept losing the last packet of a dwell.
- **D9** old detector: replace, or keep selectable in the image (costs resources, keeps MON / v5 behaviour).
- **Go / no-go** for S0 + S1 (host only) now.

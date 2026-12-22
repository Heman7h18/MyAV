# Passive Radar Pulse Detector — Full Architecture (Antenna to Detector Output)

**Version:** Verified golden-model design (`2026-12-21`)  
**Reference Implementation:** [`radar_detector/testbench/`](testbench/) (`run_bench.py`: `32/32` checks pass; `live_bench.py`: real-time PyQt6 lab)  
**Target Hardware:** USRP X310 / 2945 (`10 GbE`, full `80 MHz` lane) and USRP-2942 (`1 GbE` + `40 MHz` SBX analog BW; requires FPGA gating or reduced lane BW)

---

## 1. End-to-End Architecture Diagram

```mermaid
flowchart TD
    ANT["1. Antenna + RF Front-End\n(TwinRX / SBX / UBX)"] --> DDC["2. USRP Radio + DDC\n80 MS/s complex baseband (12.5 ns/sample)\n2.56 Gb/s raw int16 IQ"]
    DDC --> PFB["3. v6.1 FPGA 1:4 PFB Channelizer\ntheseus M=4, 2x oversampled, 128 taps\n4 x 40 MS/s (25 ns/tick) · 20 MHz spacing\nGroup delay: 64 input samples (800 ns)\nContinuous un-gated rate: 5.12 Gb/s"]

    PFB --> CH0["Ch 0 (0 MHz)\n40 MS/s"]
    PFB --> CH1["Ch 1 (+20 MHz)\n40 MS/s"]
    PFB --> CH2["Ch 2 (±40 MHz, edge)\n40 MS/s"]
    PFB --> CH3["Ch 3 (-20 MHz)\n40 MS/s"]

    CH0 --> DET0["4. Per-Channel Integer Detector\n(FPGA Muscle / Phase-B RTL)\nP=I²+Q² → L=4 Sum → Gated IIR Floor\n→ T_hi/T_lo → Confirm C=2 → Hangover H=40"]
    CH1 --> DET1["4. Per-Channel Integer Detector"]
    CH2 --> DET2["4. Per-Channel Integer Detector"]
    CH3 --> DET3["4. Per-Channel Integer Detector"]

    DET0 & DET1 & DET2 & DET3 --> WIRE["5. Wire Contract (Pulse-Only, W3 Time)\n(a) Per-channel PDW {ch, toa, end, peak, floor}\n(b) Gated Raw IQ Slice [toa - PRE : end + PRE]\nPRE = 16 samples (400 ns pre-trigger)"]

    WIRE --> STITCH["6. Adjacent-Channel Stitcher\nFrequency neighbours ONLY:\n(3-0, 0-1, 1-2, 2-3)\nOverlap / gap ≤ 0.5 µs (20 samples)"]
    STITCH --> REFINE["7. 50%-of-Peak Edge Refinement\nSub-sample TOA50, END50, PW50\n(SNR-independent; 8–11 ns rms @ 15 dB)"]
    REFINE --> FEAT["8. Intra-Pulse Feature Extractor\nKay/pulse-pair f[n] (SM=8)\nf_mhz · bw_mhz · slope · R² · jumps · order"]
    FEAT --> CLS["9. Waveform Classifier\nRule-based stand-in → AI Model (Tabular / CNN)\n{cw, lfm, nlfm, barker13, phase-coded}"]
    CLS --> PRI["10. Deinterleaver & PRI Extractor\nBucket: (class, f±1 MHz, PW±15%)\nDiff Histogram orders 1..4 (bin 100 ns)\nPattern: const / stagger / jitter"]
    PRI --> OUT["11. Detector Output\nPulse Log · Emitter Table · UI ·\nDF Request → df_gate (127.0.0.1:5811)"]
```

### Compact ASCII Signal Flow

```text
  [Antenna]
      │  RF
      ▼
  [USRP Radio + DDC]  ──── 80 MS/s int16 IQ (12.5 ns/tick) ────  (2.56 Gb/s)
      │
      ▼
  [v6.1 1:4 PFB Channelizer]  (128 taps, 2× oversampled, delay = 800 ns)
      ├── ch0 (  0 MHz, 40 MS/s) ──► [Det 0: P→S→N→T→FSM] ──┐
      ├── ch1 (+20 MHz, 40 MS/s) ──► [Det 1: P→S→N→T→FSM] ──┤  (un-gated: 5.12 Gb/s)
      ├── ch2 (±40 MHz, 40 MS/s) ──► [Det 2: P→S→N→T→FSM] ──┼──► PDWs + Gated IQ (±16 PRE/POST)
      └── ch3 (-20 MHz, 40 MS/s) ──► [Det 3: P→S→N→T→FSM] ──┘         (gated @ 1%: ~50 Mb/s)
                                                                            │
                                                                            ▼
                                                [Stitcher: freq-wrap neighbours 3-0, 0-1, 1-2, 2-3]
                                                                            │
                                                                            ▼
                                                [50%-of-Peak Refinement: TOA50, END50, PW50]
                                                                            │
                                                                            ▼
                                                [Features: f[n] (SM=8), BW, slope, R², jumps, order]
                                                                            │
                                                                            ▼
                                                [Classifier (Rule / AI)] ──► [Deinterleaver + PRI]
                                                                            │
                                                                            ▼
                                                     [Emitter PDWs / UI / DF Gate :5811]
```

---

## 2. Stage-by-Stage Specification

### Stage 1–2: Antenna, RF Front-End & DDC
* **Input:** Unknown passive RF radar signal (no TX reference available).
* **DDC output:** Complex baseband `int16` (`I`, `Q`) at $f_s = 80\text{ MS/s}$ ($12.5\text{ ns}$ per sample).
* **Hardware limits:**
  * **USRP-2942:** SBX daughterboards have **`40 MHz` analog BW** (only the middle `40 MHz` of an `80 MHz` lane carries real RF) and **`1 GbE`** (cannot carry continuous `5.12 Gb/s` channelized IQ).
  * **USRP-2945 / UBX-160 (`10 GbE`):** Required for the full continuous `80 MHz` use case.

---

### Stage 3: `v6.1` `1:4` PFB Channelizer (`rbt/channelizer.py`)
* **Core:** stock `theseus` `Channelizer(M=4, gen_2X=True, taps_per_phase=32, qvec_coef=(25,24))`, `128` integer taps from `v6/sim/s2_pfb4/gen/taps_m4.npy` (`v6_tap_rom_m4.v`).
* **Model equation** (verified to `1e-9` against RTL checker `chk_s2.py`):
  $$y_k[f] = 2^{-24} e^{-j 2\pi k/M} \sum_{l=0}^{127} h[l]\, x\!\left[f\frac{M}{2}-1-l\right] e^{-j 2\pi k (f M/2 - 1 - l)/M}$$
* **Output rate:** $f_{s,\text{ch}} = f_s / 2 = \mathbf{40\text{ MS/s}}$ per channel (**`25 ns` tick**).
* **Real FFT-ordered channel map** *(critical — NOT linear `ch0..ch3`!)*:

| Channel | Centre Frequency | Covers (nominal `20 MHz` spacing) | Frequency Neighbours |
| :---: | :---: | :---: | :---: |
| **`ch0`** | **`0 MHz`** | `−10 .. +10 MHz` | `ch3`, `ch1` |
| **`ch1`** | **`+20 MHz`** | `+10 .. +30 MHz` | `ch0`, `ch2` |
| **`ch2`** | **`±40 MHz` (band edge)** | `+30 .. +40` & `−40 .. −30 MHz` | `ch1`, `ch3` |
| **`ch3`** | **`−20 MHz`** | `−30 .. −10 MHz` | `ch2`, `ch0` |

* **Measured prototype filter response:**
  * Flat (`−0.01 dB`) to `±8 MHz`, **`−6.0 dB` at `±10 MHz` crossover**, `−62 dB` at `±12 MHz`.
  * **Group delay:** **`64` input samples (`800 ns` at `80 MS/s`)**.
  * **Noise gain (channel vs full lane):** **`−6.18 dB`** (real filter, vs ideal `−6.02 dB`).
  * **Sample-to-sample correlation:** `0.43` (due to `2×` oversampling!).
* **Time reference (`v6.1` `W3`):** In channelizer mode, **`W3` already counts per-channel samples directly** (do **not** multiply by frame size). Input-relative time of channel sample index `i`:
  $$t_{\text{in}}(i) = \frac{2i - 1 - 64}{f_s}$$

---

### Stage 4: Per-Channel Integer Detector — FPGA Muscle (`rbt/detector.py`)
*Bit-true golden model for Phase-B Verilog (`v6_pulse_det_ch.v`) and Phase-A C++ inside the radar detector module. **Integers and bit-shifts only — zero floating point, zero division.***

Per sample $n$ of one channel (`I`, `Q` = signed `int16`):

1. **Instantaneous Power** (`31`-bit unsigned, `2` DSP48s):
   $$P[n] = I[n]^2 + Q[n]^2$$
2. **Moving Sum of Length `L`** (`L ∈ {1, 2, 4, 8}`, short shift register + adder):
   $$S[n] = \sum_{m=0}^{L-1} P[n-m]$$
   *Effective independent samples (`L_EFF` measured on real oversampled output):* `L=1 → 1.0`, `L=2 → 1.40`, `L=4 → 2.39`, `L=8 → 4.38`.
3. **Gated IIR Noise Floor** ($N_f = N \cdot 2^F$ with $F=10$ fractional bits):
   $$N_f[n] = N_f[n-1] + \bigl((P[n] \ll F) - N_f[n-1]\bigr) \ggg K$$
   * **Warm-up:** First `warmup = 2048` samples (`51.2 µs`) mute detection; first half uses fast `K_warm = 5` ($\tau = 32$ samples), then switches to `K = 10` ($\tau = 1024$ samples = `25.6 µs`).
   * **Gating:** Update `Nf` **ONLY** in `IDLE` when no candidate is open and $S \le T_{\text{hi}}$.
4. **Zero-Divide Threshold Comparison** ($\alpha$ stored in eighths, $\alpha_8 = 8\alpha$):
   $$S \cdot 2^F \cdot 8 \;>\; (\alpha_8 \cdot L) \cdot N_f$$
   * `Proposed`: `a_hi8 = 97` (`12.125`), `a_lo8 = 39` (`4.875`).
5. **State Machine (`IDLE` ↔ `ACTIVE`):**
   * **`IDLE` (`state = 0`):** If $S > T_{\text{hi}}$: record `cand_toa` on hit #1 and track `cand_pk`. After **`C` consecutive hits**, switch to `ACTIVE`, latch `toa = cand_toa`, `floor_at = Nf / 2^F`, `hang = H`. Any single sample $\le T_{\text{hi}}$ resets `cand = 0` and updates `Nf`.
   * **`ACTIVE` (`state = 1`):** Track `peak = max(peak, S)`. If $S > T_{\text{lo}}$: `last = n`, reload `hang = H`. Else `hang -= 1`.
   * **Close:** When `hang == 0` OR `n - toa >= max_pw` (flags `timeout = true` so floor can re-learn). Drop pulses with `last - toa + 1 < min_pw`.
   * **Emit:** `Pdw{ch, toa, end=last, pw=end-toa+1, peak, floor, timeout}`.

#### Verified Detector Parameters: `Proposed (bench)` vs Earlier `Design notes`

| Register | Proposed (Verified) | Earlier Notes | Why Changed |
| :--- | :---: | :---: | :--- |
| **`L`** (moving sum) | **`4`** | `1` | Smooths oversampled spikes; better weak-pulse `Pd` |
| **`a_hi`** (`T_hi / N`) | **`12.125`** (`a_hi8=97`) | `6.0` (`a_hi8=48`) | Compensates for `0.43` sample correlation (`70×` higher real `Pfa`!) |
| **`a_lo`** (`T_lo / N`) | **`4.875`** (`a_lo8=39`) | `3.0` (`a_lo8=24`) | Fixes hangover trap (`3·N` stretched `2 µs` pulse to `~9 µs` avg / `92 µs` max!) |
| **`C`** (confirm) | **`2`** (`50 ns`) | `3` | Pair with `L=4`, `T_hi=12.125·N` |
| **`H`** (hangover) | **`40`** (`1.0 µs`) | `80` (`2.0 µs`) | Prevents noise tail stretching |
| **`K` / `F`** (IIR) | **`10` / `10`** | `8–10` / `8–10` | `τ = 25.6 µs`, fine fractional precision |
| **`min_pw`** | **`4`** (`100 ns`) | `2` | Rejects short glitches |
| **`max_pw`** | **`40000`** (`1 ms`) | — | Timeout escape if floor shifts |
| **`warmup`** | **`2048`** (`51.2 µs`) | `1024` | Fast `K_warm=5` settle then `K=10` |
| **`gap`** (stitcher) | **`20`** (`0.5 µs`) | `80` (`2.0 µs`) | Prevents 3-emitter chain false merges |
| **Neighbour map** | **`3-0, 0-1, 1-2, 2-3`** | `\|a-b\|=1` | Fixes missing `ch3–ch0` wrap-around at `0 MHz` |

**Estimated FPGA Resource Cost (4 channels total):** `~8` DSP48s, `0` BRAMs, `~1,500` LUTs.

---

### Stage 5: Wire Contract (FPGA → Radar Detector Module)
For each confirmed pulse, ship **only pulse data** (empty sky is dropped):
1. **Per-channel PDW** (compact 16-byte format for FPGA export):
   * `W0`: `magic` / `ch_id[1:0]` / `flags` (`timeout`)
   * `W1`: `toa_lo[31:0]`
   * `W2`: `toa_hi[7:0]` / `pw_ticks[23:0]` (`end = toa + pw`)
   * `W3`: `peak_pwr[31:0]` (or `dBFS` code)
2. **Gated Raw IQ slice** of active channel(s): `[toa - PRE : end + PRE]`, where **`PRE = 16` samples (`400 ns` at `40 MS/s`)** enables sub-sample `50%`-of-peak leading/trailing edge refinement!
* **Data-rate win:** Un-gated 4-channel stream = **`5.12 Gb/s`** (`4 × 40 MS/s × 32b`). At 1% duty cycle, gated IQ + PDWs drops by ~`100×` (~`50 Mb/s`).

---

### Stage 6: Adjacent-Channel Stitcher (`rbt/pdw.py:stitch`)
Transitively merges per-channel PDWs `A` and `B` into one pulse **only if**:
1. Time overlaps or gap ≤ `gap` (`20` samples = `0.5 µs`): `B.toa <= A.end + gap`
2. Channels are **frequency neighbours** (or same channel):
   `NEIGH = {(3,0), (0,3), (0,1), (1,0), (1,2), (2,1), (2,3), (3,2)}`

* `ch3` + `ch0` sweeping through `0 MHz` stitches cleanly into **1 pulse**.
* Simultaneous `ch0` + `ch2` (non-neighbours) stay **2 separate pulses**.

---

### Stage 7: `50%`-of-Peak Edge Refinement (`rbt/pdw.py:features`)
Removes threshold/SNR-dependent timing bias using sub-sample linear interpolation:
* Peak reference: `half = 0.5 * median(max_ch(|x|²) over first ≤64 pulse samples)`.
* **`toa50`:** First crossing `≥ half` searching `[t0 - PRE : t0 + 2*PRE]`.
* **`end50`:** Last crossing `≥ half` searching `[t0 : t1 + PRE]` (from the back so a late noise spike cannot stretch the pulse end).
* **`pw50 = end50 - toa50`**.
* **Measured accuracy (after constant calibration offsets):**
  * `15 dB` per-channel SNR: **`TOA` spread `8 ns`**, **`PW` spread `11 ns` rms**
  * `20 dB`: `PW` error **`6 ns` rms**
  * `30 dB`: `PW` error **`2 ns` rms**

---

### Stage 8–9: Feature Extraction & Classifier (`rbt/pdw.py:features`, `classify`)
From the gated IQ slice of member channels (`SM = 8` smoothing window):

1. **Smoothed instantaneous frequency** (Kay / pulse-pair):
   $$f[n] = f_{c,\text{best}} + \frac{f_{s,\text{ch}}}{2\pi}\,\arg\!\left(\sum_{w=0}^{7} x[n-w]\,x^*[n-w-1]\right)$$
   At each sample, the channel with largest smoothed power selects the frequency estimate.
2. **Extracted feature vector** (also serves as the input to a future ML/AI tabular classifier):
   * `f_mhz` — median frequency (`MHz`)
   * `bw_mhz` — `97.5th − 2.5th` percentile of `f[n]` (`MHz`)
   * `slope` — least-squares chirp slope $k$ (`MHz/µs`, i.e., `k / 1e12`)
   * `r2` — linearity $R^2$ of linear fit to `f[n]` (middle `80%` of pulse)
   * `jumps` — count of phase-step runs where `|Δφ − median_filter(Δφ, 9)| > π/2` (removes steady chirp acceleration so Barker `π` flips stand out cleanly)
   * `order` — mean sign of channel opening order (`±1` = sequential sweep, `0` = simultaneous crossover)
   * `pw50`, `chans`, `mask`, `peak`, `floor`
3. **Current rule classifier (stand-in for AI model):**
   * `swept = (bw_mhz > 4) and (r2 > 0.6 or |order| > 0.5)`
   * If `jumps >= 3` and not `swept`: `barker13` if `4 <= jumps <= 8` else `phase-coded`
   * Else if not `swept`: `cw` *(covers NB crossover pulses on two simultaneous channels!)*
   * Else: `lfm` if `r2 > 0.95` else `nlfm`
4. **AI upgrade path:**
   * **Tabular ML (Random Forest / MLP):** Directly consumes the feature vector above + `PRI`.
   * **2D CNN:** Consumes a `64×64` STFT spectrogram image of the gated IQ slice for hard/overlapping pulses and emitter fingerprinting.

---

### Stage 10–11: Deinterleaver, PRI Extractor & Output (`rbt/pdw.py:deinterleave`)
1. **Bucket by emitter identity:** `(class, round(f_mhz / 2.0))`, then split sub-buckets where `PW` differs by `> ±15%`.
2. **Cumulative difference histogram** (orders `1..4`, bin width `100 ns`):
   * Candidate PRI = smallest difference whose 2-bin window holds `≥ 30%` of pulses in the bucket.
   * Fallback for jittered trains: median of `d1 < 1.5 × P25(d1)` (ignores `2×PRI` missed-pulse gaps).
3. **PRI pattern classification:**
   * **`const`:** `> 90%` of `d1` within `±2%` of an integer multiple of `PRI`.
   * **`stagger`:** `2..8` repeating distinct levels (filtering out missed-pulse sums); `≥ 90%` of `d1` explained by sums of up to 5 levels.
   * **`jitter`:** Spread `> 2%` around one nominal `PRI`.
4. **Output:** Emitter track table, `live_bench.py` display, and DF request trigger to `df_gate` (`127.0.0.1:5811`).

---

## 3. Verified Benchmark Summary (`run_bench.py`: `32 / 32` Checks Pass)
* **`2 µs` test pulse:** Reads **`2.00 µs`**, **`0` false pulses on noise**.
* **Sensitivity:** `1 µs` pulse needs **`~12 dB` per-channel SNR** for reliable detection.
* **4 simultaneous emitters (`E6`):**
  * `E1` CW (`3 MHz`, `1 µs`, `50 µs` const) → `50.001 µs`
  * `E2` LFM chirp (`−5 MHz`, `60 MHz BW`, `20 µs`, `180/230 µs` stagger) → stagger recovered
  * `E3` Barker-13 (`−20 MHz`, `6.5 µs`, `125 µs` jitter `5%`) → jitter recovered
  * `E4` CW (`10.5 MHz` boundary, `2 µs`, `80 µs` const) → `80.000 µs`
  * Every non-overlapping pulse found and classified `100%` correctly.

---

## 4. Known Open Items (Future Work)
1. **Overlapping radars in neighbouring channels** still merge into one pulse (marked as collisions in the bench).
2. **`NLFM` and `P4` classifiers** are generated in `waveforms.py`, not yet tuned with dedicated rules/ML.
3. **Phase-A C++ / Phase-B Verilog:** `rbt/detector.py` is the golden model for `v6_pulse_det_ch.v` (not yet implemented in RTL).
4. **Real RF testing:** All verification so far is AWGN simulation (no DDC/resampler/FPGA output scaling or real air captures yet).


# Passive Radar Detector Design Notes (FPGA + AI)

**Date Range:** `2026-12-19 11:15` → `2026-12-21 10:59` (IST)  
**Scope:** Complete record of the conversation starting from `https://github.com/fahmeddd/radarbench` through the finalized `80 MHz`, `1:4` channelized passive radar detector architecture (FPGA + AI model).  
**Companion Interactive Lab:** `/home/avgarde-imsi-2/.gemini/antigravity/brain/acf0eee0-8f3d-4441-8ff2-9fe55fce8e4f/radar_fpga_detector_chat1.html`  
**Companion GRC Lab:** `/home/avgarde-imsi-2/MyAV/radar_envelope_detector_lab.grc`

---

## 1. Repository Check: `fahmeddd/radarbench`
*2026-12-19 11:15*

**User:**
> https://github.com/fahmeddd/radarbench
> check wts in this repo

**Summary:**
**`fahmeddd/radarbench`** (`Python`, 38 stars, 7 forks, last updated `2026-12-17`) is an open-source **pure Python / NumPy radar signal-processing, simulation, and visualization toolkit** (`cv2`-style functional API + pipeline + desktop **RadarBench Studio** UI).

### Core Modules Inside `radarbench/`

| Area | Modules | What it covers |
| :--- | :--- | :--- |
| **Waveforms & Simulation** | `waveforms/` (`cw.py`, `fmcw.py`, `pulsed.py`, `pmcw.py`, `mimo.py`, `stepped.py`, `codes.py`), `simulate.py`, `ambiguity.py`, `clutter.py`, `multipath.py`, `interference.py` | FMCW, CW, Pulsed, PMCW, MIMO, Stepped-freq, Barker/phase codes, ambiguity functions, clutter/multipath/interference modeling |
| **Detection & CFAR** | `cfar.py`, `detection.py`, `detection_theory.py`, `processing.py` | Range-Doppler FFTs, noncoherent integration, 1D/2D CA-CFAR / OS-CFAR, detection theory |
| **Angle Finding & Beamforming** | `angle.py`, `angle_cleansc.py`, `angle_doatools.py`, `angle_srp.py`, `beamforming.py`, `calibration.py`, `pointcloud.py` | DoA estimation, beamforming, MUSIC/CLEAN-SC/SRP, Toeplitz calibration, 3D point clouds |
| **Tracking & Micro-Doppler** | `tracking.py`, `tracking_gnn.py`, `tracking_stonesoup.py`, `microdoppler.py`, `ml.py`, `vitals.py`, `egomotion.py` | Target tracking (GNN, Stone Soup / filterpy ports), micro-Doppler classification, vital signs |
| **SAR** | `sar/` (`backprojection.py`, `omegak.py`, `pfa.py`, `autofocus.py`, `compress.py`) | Synthetic Aperture Radar imaging & autofocus |
| **Hardware & File Adapters** | `devices/` (`sigmf.py`, `ti_mmwave.py`, `adi_phaser.py`, `acconeer.py`, `infineon.py`, `omnipresense.py`, `radarsimpy.py`, `ros.py`, `cw_audio.py`) | SigMF IQ recordings, TI mmWave, ADI Phaser, RadarSimPy, ROS, audio/coffee-can radar |
| **Desktop UI & Acceleration** | `studio/` (`app.py`, `core.py`), `accel/` (`_numpy.py`, `_numba.py`, `_cupy.py`) | **RadarBench Studio** desktop GUI (Linux/Windows packaging) + optional Numba/CuPy acceleration |

* **13 runnable tutorials** in `docs/tutorials/` (with matching Colab notebooks in `notebooks/`).
* **Validation & Benchmarks:** `radarbench/validation/`, `benchmarks/`, and extensive `tests/` suite.

---

## 2. How CFAR Gives Pulse Width & Pulse Info
*2026-12-19 11:28*

**User:**
> how does CFAR gives the pulse width or what kind of pulse info

**Explanation:**
**CFAR by itself does NOT directly output "Pulse Width" or "PRI".** CFAR only answers one YES/NO question at every sample: *"Is this sample above the local noise floor?"* → outputting a **`0 / 1` binary gate**.

You get **Pulse Width (PW)** and all other radar pulse parameters by measuring the **shape and edges of that `0 / 1` CFAR gate** (a **PDW — Pulse Descriptor Word**).

### Sliding Window Concept
```text
  [ Leading Ref Cells ] [ Guard ] [ CUT ] [ Guard ] [ Lagging Ref Cells ]
  └─────── N/2 ───────┘ └─ G ──┘     │     └── G ─┘ └─────── N/2 ───────┘
                                     ▼
       Noise Estimate (P_noise) = average (or OS percentile) of Ref Cells
       Adaptive Threshold (T)   = alpha * P_noise
       CFAR Output              = 1 if (CUT > T) else 0
```

* **Guard Cells (`G`):** Buffer around the Cell Under Test (`CUT`) so the pulse's own energy doesn't leak into `P_noise` and raise the threshold against itself (**self-masking**).
* **Wide-pulse trap:** In 1D time-domain CFAR, if a pulse is wider than `Guard + Ref`, the flat top of the pulse fills the reference cells and pushes the threshold above the pulse, chopping it into just leading/trailing edges.

### PDW Parameters Extracted From the CFAR `0 / 1` Gate

| Pulse Info (PDW) | How it is computed from CFAR + IQ |
| :--- | :--- |
| **TOA (Time of Arrival)** | Sample index of rising edge (`0 → 1`) ÷ `samp_rate` |
| **PW (Pulse Width)** | `(falling_edge_idx - rising_edge_idx) / samp_rate` |
| **PRI (Pulse Repetition Interval)** | `TOA[k] - TOA[k-1]` (consecutive rising edges) |
| **Peak Amplitude / SNR** | `max(envelope[start:end])` and `max / P_noise` |
| **RF Freq & Bandwidth / Modulation** | Raw IQ slice `[start:end]` gated by CFAR → FFT / instantaneous frequency (distinguishes Single Tone vs LFM vs NLFM vs Barker) |

* **1D Time-Domain CFAR** (ESM/EW, `.grc` lab): Slides across time samples → gives **TOA, PW, PRI, Peak Power**.
* **2D Range-Doppler CFAR** (`radarbench`): Slides across `(range_bin, doppler_bin)` cells after 2D FFT → gives **Range, Velocity, RCS/SNR** (not RF pulse width).

---

## 3. Is CFAR Useful for Passive Detection (No TX Info)?
*2026-12-19 11:33*

**User:**
> will this CFAR logic usefull for passive detection , i mean we will hv only recevied radar signal but no info abt tx radar signal

**Answer:**
**Yes — 1D Envelope + CFAR is the standard front-end for passive radar intercept (ESM / RWR / ELINT)**, precisely because you do **not** need to know the transmitted waveform.

* **2D Range-Doppler CFAR** (`radarbench`) **needs the TX reference** to correlate/dechirp → **not usable** here.
* **1D Time-Domain (or Spectrogram) Envelope CFAR** only looks at **received energy (`|x|` or `|x|²`) vs local noise floor**:
  * Works blindly on CW, Narrowband, LFM, NLFM, or Barker-13 pulses.
  * Automatically adapts to changing RF gains, bands, and noise floors.

### Two Passive CFAR Traps & Fixes

| Trap in Passive Detection | What goes wrong | How to fix it |
| :--- | :--- | :--- |
| **1. Wide-pulse self-masking** | Pulse fills reference cells → `P_noise` shoots up → chops wide pulse in half | **Gate the noise tracker** (freeze/slow average while `gate == 1`), or use long-window **OS-CFAR / percentile floor**. |
| **2. Low-SNR wideband pulses** | Wide LFM/phase-coded radar in `50–80 MHz` pulls in `50–80 MHz` of thermal noise | Run **CFAR per frequency channel / STFT bin** (narrower noise BW = higher SNR), plus **Schmitt hysteresis + min-PW filter**. |

### Practical Passive Detection Chain
```text
  USRP Raw IQ
      │
      ├──► Envelope (|x|² or smoothed |x|) ──► Gated 1D CFAR + Hysteresis ──► Gate [TOA : TOA+PW]
      │                                                                            │
      └────────────────────────── slice raw IQ inside the gate ────────────────────┴──► PDW:
                                                                                        • TOA, PW, PRI, Peak dBFS
                                                                                        • FFT -> Center Freq & BW
                                                                                        • Phase/Freq -> LFM vs NLFM vs Barker
```

---

## 4. Chat 1: Big Picture — `80 MHz` `1:4` Channelized Radar Pulse Detector
*2026-12-19 11:45*

**User:**
> U know my radar detection work on my FPGA using channelizer , this will b build to detect the radar signals all i need is what ever the signal i get from antenna will b channelized (1:4) i will be looking at 80mhz signal , i need time of arrival , end time pulse width & if possible PRI
> to achive the above wt should we need to do , i already hv channelizer , all i need is the detector logic for both narrow band & wideband , how to impliment this & wts the math behind this explain all like im a caveman who learns with good interactive visuals (u can take multiple chats to explain )

**Interactive Lab Built:** `/home/avgarde-imsi-2/.gemini/antigravity/brain/acf0eee0-8f3d-4441-8ff2-9fe55fce8e4f/radar_fpga_detector_chat1.html`

Your FPGA already splits the **80 MHz** pipe into **4 channels** (`1:4` PFB, `2×` oversampled):

```text
  Antenna / DDC             Your 1:4 Channelizer             NEW: Detector Logic              Host
  80 MS/s        ──────►    Ch 0 (-40..-20 MHz) @ 40 MS/s ─► [P = I²+Q² → Gate] ─┐
  (12.5 ns/samp)            Ch 1 (-20..  0 MHz) @ 40 MS/s ─► [P = I²+Q² → Gate] ─┼─► Stitcher ─► PDW
                            Ch 2 (  0..+20 MHz) @ 40 MS/s ─► [P = I²+Q² → Gate] ─┤   (NB / WB)   (TOA, End,
                            Ch 3 (+20..+40 MHz) @ 40 MS/s ─► [P = I²+Q² → Gate] ─┘                PW, PRI)
```

* **Exact time tick per channel:** `40 MS/s` → **1 sample = `25 ns`**.
* **Why per-channel beats raw `80 MHz`:** Splitting `80 MHz` into `4 × 20 MHz` cuts each channel's noise by **4× (`+6 dB` better SNR)**.
* **Narrowband** wakes up **1 channel** (`Ch 1`).
* **Wideband LFM chirp** sweeps across **multiple channels** (`Ch 0 → Ch 1 → Ch 2 → Ch 3`), so the **Stitcher** glues them back into **one pulse**.

### Core Zero-Divide FPGA Math
1. **Power:** $P[n] = I[n]^2 + Q[n]^2$
2. **Noise Floor (slow gated IIR):** $N[n] = N[n-1] + \frac{P[n] - N[n-1]}{256}$ (`>>> 8` on FPGA; freeze while pulse is ON!)
3. **Hit:** $\text{Hit}[n] = 1$ if $P[n] > \alpha \cdot N[n]$ else $0$
4. **PDW (using `v6.1` `W3` frame time):**
   * `TOA = t0 + n_start × 25 ns`
   * `End = t0 + n_end × 25 ns` (trimmed of hangover tail)
   * `PW = (n_end - n_start) × 25 ns`
   * `PRI = TOA[k] - TOA[k-1]` (best done after deinterleaving)

---

## 5. CFAR Multiplier (`α`) & Hangover / Gap Bridge
*2026-12-19 11:59*

**User:**
> what is this CFAR multiplier & hangover bridge explain it & later we shall move to nxt chat

### 1. CFAR Multiplier (`α`) — *"How much taller than noise must a signal be?"*
$$\text{Threshold } T = \alpha \times N$$

```text
  Power
    │          ███  ◄── Real radar pulse (way above red fence -> HIT = 1!)
    │          ███
    │  ─ ─ ─ ─ ─ ─ ─ ─ ─ ─  T = α × N   (Red fence = α times higher than noise)
    │    ▄       ▄   ▄
    │ ▄▀▄▀▄▀▄▀▄▀▄▀▄▀▄▀▄▀▄   N (background noise floor)
    └──────────────────────► Time
```

* Too low (`α = 1.5–2×`) → false alarms everywhere.
* Too high (`α = 10×`) → weak radars missed.
* Sweet spot: `α = 4×` to `8×` in power (`6–9 dB` above noise).
* FPGA shift tricks: `α = 4` → `N << 2`, `α = 8` → `N << 3`, `α = 6` → `(N << 2) + (N << 1)`.

### 2. Hangover / Gap Bridge — *"Glue broken pieces of ONE pulse back together"*
```text
  Without Hangover (0 µs):
    Raw Hit:  ████░░██████░░████   ──► Looks like 3 pulses! (WRONG PW & fake PRI!)
                    ▲      ▲
                 tiny dip  border gap

  With Hangover (2 µs bridge):
    Gate:     ██████████████████   ──► 1 clean pulse! (TRUE start, TRUE end, TRUE PW!)
```

* When `HIT = 1`: set `gate = 1`, reload `hang_cnt = 80` (`80 × 25 ns = 2.0 µs`), save `last_hit_time = current_time`.
* When `HIT = 0`: decrement `hang_cnt` while keeping `gate = 1`.
* When `hang_cnt == 0`: close pulse and report `End = last_hit_time` *(trimmed of the `2 µs` wait!)*.

---

## 6. Chat 2: Inside One FPGA Channel Detector (Zero Divide, Zero Float)
*2026-12-19 12:11*

**User:**
> chat 2

Give each step its own register stage so `ce_clk = 214 MHz` (`4.67 ns/clock`) closes timing cleanly:

```text
  I[15:0], Q[15:0]  (40 MS/s, valid strobe once every ~5 ce_clk ticks)
          │
          ▼
   ┌──────────────────┐
   │ Stage 1: Square  │  I2 <= I * I;   Q2 <= Q * Q;     (2 DSP48, 32-bit)
   └────────┬─────────┘
            ▼
   ┌──────────────────┐
   │ Stage 2: Power   │  P  <= I2 + Q2;                  (33-bit unsigned)
   └────────┬─────────┘
            ▼
   ┌──────────────────────────────────────────────────────────────┐
   │ Stage 3: Gated Noise Floor (NO DIVIDE — wire right-shift!)   │
   │   if (!in_pulse)                                             │
   │       N <= N + ((P - N) >>> 8);   // τ ≈ 256 × 25ns = 6.4 µs │
   │   (freeze N while in_pulse == 1 so wide pulses never hide!)  │
   └────────┬─────────────────────────────────────────────────────┘
            ▼
   ┌──────────────────────────────────────────────────────────────┐
   │ Stage 4: Threshold (NO MULTIPLIER — shift + add!)            │
   │   T_hi <= (N << 2) + (N << 1);   // α = 6× (≈ +7.8 dB)       │
   │   T_lo <= (N << 1) + N;          // β = 3× (hysteresis!)     │
   └────────┬─────────────────────────────────────────────────────┘
            ▼
   ┌──────────────────────────────────────────────────────────────┐
   │ Stage 5: Schmitt Hit + Hangover FSM                          │
   │   hit_hi = (P > T_hi)    // turn ON  only above 6× noise     │
   │   hit_lo = (P > T_lo)    // stay ON  above 3× noise          │
   │   if (in_pulse==0 && hit_hi) -> SAVE toa, in_pulse=1         │
   │   if (hit_lo)                -> SAVE last_hit, reload hang   │
   │   else if (hang_cnt > 0)     -> hang_cnt--                   │
   │   else                       -> EMIT PDW! in_pulse=0         │
   └──────────────────────────────────────────────────────────────┘
```

### Key Fixed-Point Tricks
* **`>>> K` instead of divide:** 0 LUTs, 0 DSPs (just wires).
* **Keep `K` fractional bits (`Q33.8` / `Q33.10`):** Prevents small updates like `(P - N) >>> 8` from rounding to `0` and freezing the floor.
* **Freeze `N` when `in_pulse == 1`:** Stops wide-pulse self-masking.
* **Schmitt hysteresis (`T_hi = 6×N`, `T_lo = 3×N`):** Hard to turn ON, easy to stay ON.
* **Track `last_hit_time` and `peak_p`**, and apply a **`min_pw` filter**.

### Estimated FPGA Footprint (4 Channels Total)
* **DSP48s:** `2/ch × 4` = **8 DSP48s** (< 1% of chip)
* **BRAMs:** **0 BRAMs**
* **LUTs:** **~1,500 LUTs total**

---

## 7. How to Decide `in_pulse = 1` (Confirm Logic)
*2026-12-19 12:48*

**User:**
> how do u decide inpulse is 1, what logic do we need to use for tht

* **Option 1 (Simple):** Flip `in_pulse <= 1` on **1 sample** `P > T_hi`. Catches `25 ns` pulses, but freak noise spikes falsely trigger it.
* **Option 2 (Recommended — 3-Sample Confirm):** Require `P > T_hi` for `K` consecutive samples (e.g., `K = 3` → `75 ns` at `40 MS/s`) *before* declaring `in_pulse = 1`.

```text
   ┌──────────────────┐
   │  IDLE            │   P <= T_hi: keep learning noise floor N!
   │  (in_pulse = 0)  │
   └────────┬─────────┘
            │  P > T_hi  (save candidate_toa = t_now, confirm_cnt = 1)
            ▼
   ┌──────────────────┐
   │  CONFIRM         │   Wait until confirm_cnt == 3
   │  (still 0!)      │   • Drops <= T_hi before 3 -> FAKE SPIKE! Back to IDLE
   └────────┬─────────┘   • Stays > T_hi for 3 ticks -> REAL PULSE!
            │
            ▼
   ┌──────────────────┐
   │  ACTIVE          │   • Freeze noise floor N!
   │  (in_pulse = 1)  │   • Save toa = candidate_toa (don't lose first 2 samples!)
   │                  │   • Track peak_p = max(peak_p, P)
   │                  │   • While P > T_lo: update last_hit = t_now, reset hang_cnt
   └────────┬─────────┘
            │  P <= T_lo AND hang_cnt == 0
            ▼
   ┌──────────────────┐
   │  EMIT PDW        │   Send {TOA, End=last_hit, PW=last_hit-TOA, Peak} -> IDLE
   └──────────────────┘
```

```verilog
if (!in_pulse) begin
    if (pwr_r > t_hi) begin
        if (confirm_cnt == 0) begin
            cand_toa <= t_r2;              // remember the FIRST sample!
            cand_pk  <= pwr_r;
        end else if (pwr_r > cand_pk) begin
            cand_pk  <= pwr_r;
        end

        if (confirm_cnt >= cfg_confirm - 1) begin
            in_pulse    <= 1'b1;           // OFFICIALLY inside a pulse!
            toa_r       <= cand_toa;
            last_hit    <= t_r2;
            peak_r      <= cand_pk;
            hang_cnt    <= cfg_hang_ticks;
            confirm_cnt <= 0;
        end else begin
            confirm_cnt <= confirm_cnt + 1'b1;
        end
    end else begin
        confirm_cnt <= 0;                  // freak spike! reset & keep tracking noise
    end
end
```

---

## 8. Chat 3: Adjacent-Channel Stitcher & PRI Deinterleaver
*2026-12-19 13:02*

**User:**
> chat 3

### Adjacent-Channel Stitcher (Fixes Wideband vs Dual-NB)
```text
  MERGE(A, B)  ONLY IF:
     1. Time overlaps (or gap <= stitch_gap, e.g. 2 µs):
            B.toa  <=  A.end + stitch_gap
     2. Channels are NEIGHBOURS (|ch_A - ch_B| == 1):
            e.g. Ch0-Ch1, Ch1-Ch2, Ch2-Ch3
```

* **Wideband LFM Chirp (`Ch0 → Ch1 → Ch2 → Ch3`):** Adjacent + overlapping → **1 WIDEBAND pulse** (`ChMask = 1111`, `TOA = Ch0.toa`, `End = Ch3.end`).
* **Dual Simultaneous Narrowband (`Ch0` + `Ch3`):** `|0 - 3| = 3 ≠ 1` → **2 separate NARROWBAND pulses**!

### 3-Step PRI Deinterleaver
1. **Bucket by `(ChMask / WB-vs-NB, PW ± 15%)`** so two simultaneous radars don't mix TOAs.
2. **Sort by `TOA`** inside each bucket and compute $\Delta\text{TOA}_k = \text{TOA}_k - \text{TOA}_{k-1}$.
3. **Histogram peak (mode)** of $\Delta\text{TOA}$ = **PRI** (resilient to missed pulses and finds staggered/jittered PRIs).

---

## 9. Chat 4: Wiring Into `v6.1` FPGA (`pfbquad` + `W3` + Radar Detector Module)
*2026-12-19 13:38*

**User:**
> lets keep that on detector side not even at host , we directly keep it on radar detector which will start later this month
> lets go nxt chat

**Architecture decision:** Keep the **adjacent-channel stitcher + PRI deinterleaver directly inside the radar detector module** (not on the host).

### Using `v6.1` `W3` for Exact `25 ns` Time
$$\text{sample\_time} = (\text{W3} \times N_{\text{frame}}) + n_{\text{in\_frame}}$$
* `TOA (ns) = toa_ticks × 25`
* `End (ns) = end_ticks × 25`
* `PW (ns) = (end_ticks - toa_ticks) × 25`

### Compact 16-Byte PDW Format

| Word | Bits | Field | Purpose |
| :--- | :--- | :--- | :--- |
| **W0** | `[31:24]` / `[1:0]` | `magic` / `ch_id` | Identifies PDW packet + channel (`0..3`) |
| **W1** | `[31:0]` | `toa_lo` | Lower 32 bits of `sample_time` (`TOA`) |
| **W2** | `[31:24]` / `[23:0]` | `toa_hi` / `pw_ticks` | Upper 8 bits of `TOA` + `PW` in `25 ns` ticks (`End = TOA + PW`) |
| **W3** | `[31:0]` | `peak_pwr` | Peak `I² + Q²` during the pulse |

### Two-Phase Rollout
* **Phase A (No FPGA rebuild):** Run detector logic in C++ inside the radar detector module using `v6.1` `W3 + IQ` stream to tune parameters live.
* **Phase B (FPGA):** Drop `4× v6_pulse_det_ch` after `pfbquad` (keep existing `W0..W4 + IQ` path untouched), emit 16-byte PDWs to the radar detector module.

---

## 10. How to Detect the Noise Floor `N` (Exact Math)
*2026-12-21 10:20*

**User:**
> but how do we detect the "N" noise floor wts the math behind tht

`N` is the **long-term average power of the quiet samples** (`in_pulse == 0`):

$$N[n] = (1 - \lambda)\,N[n-1] + \lambda\,P[n] = N[n-1] + \lambda\bigl(P[n] - N[n-1]\bigr)$$

With $\lambda = 2^{-K}$:
$$N[n] = N[n-1] + \bigl((P[n] - N[n-1]) \ggg K\bigr)$$

* `K = 8` (`256` samples) → $\tau \approx 6.4\ \mu\text{s}$ @ `40 MS/s`
* `K = 10` (`1024` samples) → $\tau \approx 25.6\ \mu\text{s}$ @ `40 MS/s`
* Keep `K` extra fractional bits (`Q33.8` / `Q33.10`) so tiny differences don't truncate to `0`.
* **Gate update:** Only update `N` when `in_pulse == 0` AND `P <= T_hi`.
* **Startup warmup:** Mute detection (`det_enable = 0`) for the first `256–1024` samples (`6.4–25.6 µs`) so `N` settles before hunting pulses.

| Method | How it computes `N` | Best Place | Cost |
| :--- | :--- | :--- | :--- |
| **Gated IIR (`>>> K`)** | Slow running average of quiet samples | **FPGA** | Tiny (1 sub, 1 shift, 1 add, 0 BRAM) |
| **CA-CFAR window** | Average of `M` reference cells (skipping guards) | FPGA / Host | Medium |
| **OS-CFAR / Median** | Percentile (e.g. 50th) over window | **Detector Module (C++)** | Higher, immune to continuous CW/interferers |

---

## 11. Threshold Logic — Proper Mathematical Derivation
*2026-12-21 10:37*

**User:**
> teach me the threshold logic again , i need proper math

### 1. Noise Power Distribution
For complex white Gaussian noise $I, Q \stackrel{\text{i.i.d.}}{\sim} \mathcal{N}(0, \sigma^2)$:
$$P[n] = I[n]^2 + Q[n]^2, \qquad N = \mathbb{E}[P[n]] = 2\sigma^2$$
$$p(P) = \frac{1}{N} e^{-P/N}, \qquad P \ge 0$$

### 2. Probability of False Alarm ($P_{fa}$) & Multiplier $\alpha$
$$P_{fa} = \Pr(P > \alpha N) = \int_{\alpha N}^{\infty} \frac{1}{N} e^{-P/N}\,dP = e^{-\alpha}$$
$$\alpha = -\ln(P_{fa}), \qquad \alpha_{\text{dB}} = 10 \log_{10}(\alpha)$$

| Desired single-sample $P_{fa}$ | Exact $\alpha = -\ln(P_{fa})$ | Threshold above $N$ (dB) | False hits/sec @ `40 MS/s` (no confirm) |
| :--- | :---: | :---: | :---: |
| $10^{-2}$ | `4.61` | `+6.6 dB` | `400,000 / s` |
| $10^{-3}$ | `6.91` | `+8.4 dB` | `40,000 / s` |
| $10^{-4}$ | `9.21` | `+9.6 dB` | `4,000 / s` |
| $10^{-6}$ | `13.82` | `+11.4 dB` | `40 / s` |
| $10^{-8}$ | `18.42` | `+12.7 dB` | `0.4 / s` |

*(Finite CA-CFAR window of $M$ samples: $\alpha_{\text{CA}} = M(P_{fa}^{-1/M} - 1) \xrightarrow{M \to \infty} -\ln(P_{fa})$.)*

### 3. `K`-Sample Confirmation Gain
$$P_{fa,\text{confirm}} = \bigl(P_{fa}\bigr)^K = e^{-K\alpha}$$

With **`K = 3`**:
* **`α = 6` (`+7.8 dB`):** $P_{fa,3} = e^{-18} \approx 1.5 \times 10^{-8}$ → `~0.6` false triggers/s at `40 MS/s`.
* **`α = 8` (`+9.0 dB`):** $P_{fa,3} = e^{-24} \approx 3.8 \times 10^{-11}$ → **`~1` false trigger every `11 min`**.

### 4. Hysteresis Thresholds (Zero Multipliers on FPGA)
$$T_{\text{hi}} = \alpha_{\text{hi}} \cdot N, \qquad T_{\text{lo}} = \frac{\alpha_{\text{hi}}}{2} \cdot N \quad (-3\text{ dB})$$

* **Balanced (`6× / 3×`):** `T_hi = (N << 2) + (N << 1)` (`+7.8 dB`), `T_lo = (N << 1) + N` (`+4.8 dB`).
* **Ultra-clean (`8× / 4×`):** `T_hi = N << 3` (`+9.0 dB`), `T_lo = N << 2` (`+6.0 dB`).

---

## 12. Finalized Split: FPGA (Muscle) vs Radar Detector + AI Model (Brain)
*2026-12-21 10:46*

**User:**
> ok now lets finalize wt are the things FPGA will do or compute & what r all the things the detector (AI model which we will build) do , explain with good visuls & math like i am caveman

### Master Architecture
```text
                        ┌──────────────────────────────────────────────────────────┐
                        │                  FPGA  (THE MUSCLE)                      │
                        │       "Fast · Dumb · Zero Float · Exact 25 ns Clock"     │
                        │                                                          │
  Antenna ──► 80 MS/s ──► 1:4 PFB ──► Ch 0 (40 MS/s) ──► [Power → Noise → Gate] ──┐│
              DDC         Channelizer Ch 1 (40 MS/s) ──► [Power → Noise → Gate] ──┼┼──► (1) Tiny 16-Byte PDW
                          (20 MHz     Ch 2 (40 MS/s) ──► [Power → Noise → Gate] ──┼┤        {ch, TOA, PW, Peak}
                          spacing)    Ch 3 (40 MS/s) ──► [Power → Noise → Gate] ──┘│
                        │                                                          ├──► (2) Gated Raw IQ Slice
                        │         Uses v6.1 W3 frame index for exact time!         │        (ONLY while pulse ON!)
                        └──────────────────────────────────────────────────────────┘
                                                     │
                                         Ethernet (only real pulses,
                                          ~95% empty noise skipped!)
                                                     ▼
                        ┌──────────────────────────────────────────────────────────┐
                        │        RADAR DETECTOR + AI MODEL  (THE BRAIN)            │
                        │    "Smart · Flexible · Retrainable · No FPGA Rebuild"    │
                        │                                                          │
                        │  Step 1: Adjacent-Channel Stitcher  (glue WB LFM chirps) │
                        │  Step 2: PRI Deinterleaver          (separate 2+ radars) │
                        │  Step 3: Feature Extractor / FFT    (BW, chirp slope, φ) │
                        │  Step 4: AI Classifier              (CW/NB/WB/LFM/NLFM/  │
                        │                                      Barker + Radar ID!) │
                        │  Step 5: Action                     (Log / Alert / DF!)  │
                        └──────────────────────────────────────────────────────────┘
```

### Division of Labor

| Job | FPGA (Muscle) | Detector + AI (Brain) | Why it lives there |
| :--- | :---: | :---: | :--- |
| **1:4 Channelization (`80 MHz → 4×20 MHz`)** | ✅ | | Already built in `v6.1` `pfbquad` |
| **Exact `25 ns` Timestamp (`W3`)** | ✅ | | Hardware clock never jitters across Ethernet |
| **Instant Power `P = I² + Q²`** | ✅ | | 2 DSP48s/ch (`8` total) |
| **Noise Floor `N` (Gated IIR `>>> 10`)** | ✅ | | 1 sub + 1 shift + 1 add, `0` BRAM |
| **Thresholds `T_hi`, `T_lo` (Schmitt)** | ✅ | | Pure wire bit-shifts (`N<<3`, `N<<2`) |
| **3-Sample Confirm + Hangover (`in_pulse`)** | ✅ | | Kills noise spikes & tiny fades in real time |
| **Per-channel `TOA`, `End`, `PW`, `Peak`** | ✅ | | Sample-accurate (`25 ns` resolution) |
| **Gate Raw IQ Slice (pulse-only capture)** | ✅ | | Drops empty noise, keeps waveform for AI |
| **Adjacent-Channel Stitching (NB vs WB)** | | ✅ | Tune `stitch_gap` live without FPGA rebuild |
| **Deinterleaving (2+ radars at once)** | | ✅ | Sorting/clustering across many pulses |
| **PRI Extraction (Constant / Staggered / Jitter)** | | ✅ | History buffer & histogram/clustering |
| **Bandwidth & Chirp Slope / Phase Features** | | ✅ | FFT, `dφ/dt`, spectrogram (float math) |
| **AI Waveform & Emitter Classification** | | ✅ | PyTorch / ONNX (retrainable anytime) |
| **DF Request (`df_gate :5811`)** | | ✅ | Software decision logic |

### AI Input Features (From Gated Raw IQ Slice `x[0..L-1]`)
* **Instantaneous Frequency:** $f[n] = \frac{f_s}{2\pi}\,\arg\!\bigl(x[n]\,x^*[n-1]\bigr)$
  * Flat → CW / Narrowband
  * Straight diagonal → LFM Chirp (slope = $BW/PW$)
  * S-curve → NLFM Chirp
  * Sharp `±π` flips → Barker / Phase-Coded
* **Occupied Bandwidth:** FFT of `x[n]` → `99%` energy span.
* **AI Options:**
  * **Tabular ML (Random Forest / Small MLP):** `[PW, PRI, BW, ch_count, peak_SNR, chirp_slope, slope_linearity_R2, phase_jump_count]` → `{CW, NB_Pulse, WB_Noise, LFM, NLFM, Barker, Confidence}`
  * **2D CNN (Upgrade):** `64×64` STFT spectrogram image of gated pulse IQ slice → modulation class + emitter ID.

### Bandwidth Savings
```text
  WITHOUT gating:  80 MS/s × 4 bytes  = ~2.56 Gb/s nonstop (mostly thermal noise!)
  WITH gating:     1% radar duty cycle = ~25 Mb/s of pure radar pulses!  (100× less data!)
```

### Final Rollout Checklist
1. **Step 1 (Data + AI first):** Record/generate labeled pulses (`radar_envelope_detector_lab.grc` + live USRP `v6.1` captures), train & validate Detector + AI in Python/C++.
2. **Step 2 (FPGA Muscle):** Add `4× v6_pulse_det_ch.v` after `pfbquad` with live registers (`cfg_alpha`, `cfg_confirm`, `cfg_hang`, `cfg_min_pw`).
3. **Step 3 (Connect):** Feed 16-byte PDWs + gated IQ slices into Detector + AI, and forward alerts to `df_gate :5811`.


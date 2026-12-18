# Polyphase Filter Bank (PFB) Channelization vs. Traditional FFT
## The Ultimate Guide to FFT Duality, 2D Matrix Analysis, Filter Physics, and Phase Coherence

---

## 1. Visual Overview: The Master Poster

An infographic summary of this entire architecture is available in the workspace:
* **Interactive HTML Poster:** [PFB_GOD_POSTER.html](file:///home/avgarde/MyAV/PFB_GOD_POSTER.html)
* **High-Resolution Poster Image:** [pfb_god_poster.jpg](file:///home/avgarde/MyAV/pfb_god_poster.jpg)

```
                       THE DUALITY OF FFT
┌─────────────────────────────────────────────────────────────────┐
│  HORIZONTAL AXIS: FREQUENCY SPECTRUM (Spectrum Analyzer View)   │
│  [Ch 0]   [Ch 1]   [Ch 2]   [Ch 3]   [Ch 4]  ...  [Ch 15]       │
└─────────────────────────────────────────────────────────────────┘
                              │
                    ┌───────────────────┐
                    │   Kintex-7 FPGA   │
                    │   16-Point FFT    │
                    └───────────────────┘
                              │
┌─────────────────────────────────────────────────────────────────┐
│  VERTICAL AXIS: TIME-DOMAIN CONTINUOUS STREAM (Channelizer View)│
│  Tick 0 (0 us)   ───>  y_4[0] =  0.70 + j0.20                   │
│  Tick 1 (40 us)  ───>  y_4[1] =  0.55 + j0.45                   │
│  Tick 2 (80 us)  ───>  y_4[2] =  0.10 + j0.71                   │
│  Tick 3 (120 us) ───>  y_4[3] = -0.35 + j0.62                   │
│  Tick 4 (160 us) ───>  y_4[4] = -0.68 + j0.22                   │
│                                │                                │
│                                ▼                                │
│                FM Demodulator & DSD Voice Decoder               │
└─────────────────────────────────────────────────────────────────┘
```

---

## 2. Executive Summary

A common misconception among DSP and SDR engineers is that because a Polyphase Filter Bank (PFB) channelizer contains an FFT core inside the FPGA, its output must be in the "frequency domain" (like FFT spectral bins).

**This is fundamentally incorrect.**

* **A Traditional FFT** acts like a **camera**: it captures a snapshot of one signal over a past time window and outputs a static graph of frequencies (Frequency Domain).
* **A PFB Channelizer FFT** acts like an **electronic sorting machine**: it splits a single wideband antenna cable into multiple independent, continuous, time-domain radio streams centered at 0 Hz baseband (Time Domain).

Each output port of a PFB channelizer can be plugged directly into an FM demodulator, a low-pass filter, a digital voice decoder (such as DSD for DMR), or an audio sink.

---

## 3. The Core Revelation: Rows vs. Columns in the 2D Matrix

The fundamental reason for confusion is the assumption that the FFT block itself changes behavior. **It does not.** The FFT equation and silicon arithmetic are identical.

What changes is **which dimension of the output data matrix you read**:

```
                  Port 0        Port 1        Port 2        Port 4 (Ch 4) ...  Port 15
                 (0 kHz)       (25 kHz)      (50 kHz)      (100 kHz)          (375 kHz)
═══════════════════════════════════════════════════════════════════════════════════════════════════
Tick 0 (0 us):   [ 0.12 ]      [ 0.85 ]      [ 0.01 ]      [ 0.70 ]      ...    [ 0.05 ]  <── HORIZONTAL ROW: Spectrum Snapshot (Frequency Domain)
Tick 1 (40 us):  [ 0.10 ]      [ 0.81 ]      [ 0.00 ]      [ 0.55 ]      ...    [ 0.04 ]
Tick 2 (80 us):  [ 0.08 ]      [ 0.76 ]      [ 0.02 ]      [ 0.10 ]      ...    [ 0.06 ]
Tick 3 (120 us): [ 0.11 ]      [ 0.70 ]      [ 0.01 ]      [-0.35 ]      ...    [ 0.03 ]
Tick 4 (160 us): [ 0.09 ]      [ 0.65 ]      [ 0.00 ]      [-0.68 ]      ...    [ 0.05 ]
                                                             │
                                                             ▼
                                             VERTICAL COLUMN: Continuous Time-Domain Waveform!
```

### Reading Across a Horizontal Row (Traditional FFT View)
* At any single instant (say, Tick 0), reading across all 16 ports shows the power present in each channel at that moment.
* Plotting this single row onto a screen produces a classic **Spectrum Analyzer** or Waterfall plot.

### Reading Down a Vertical Column (PFB Channelizer View)
* Following **Port 4** downwards as clock ticks progress (`0.70, 0.55, 0.10, -0.35, -0.68...`) yields a continuous, oscillating complex I/Q voltage wave.
* This is a **live time-domain baseband stream** sampled at 25,000 samples per second.
* Feeding this column into an **FM Demodulator** and **DSD Decoder** produces audible voice speech!

---

## 4. Why a Raw FFT Fails vs. Why the PFB Succeeds

If a raw repeated FFT already produces columns over time, why do we need the **Polyphase Filter Bank (PFB)**? Why not just connect an FFT directly to the ADC?

### Why a Raw FFT Fails ("Paper Walls")
* A raw rectangular FFT has an intrinsic frequency response shaped like a **sinc function** (sin(x)/x).
* Sinc sidelobes are notoriously high: the first sidelobe is only **13 dB** below the main peak!
* **The Apartment Analogy:** A raw FFT is like an apartment building where the walls between rooms are made of thin paper. If someone speaks loudly in Room 1 (Channel 1), everyone in Rooms 0, 2, and 3 hears the noise.
* If a high-power transmitter keys up on Channel 1, its 13 dB spectral bleed spills into Channel 2, completely drowning out weaker signals.

### How the PFB Solves This ("80 dB Reinforced Concrete Walls")
* In a PFB channelizer, a high-order prototype FIR filter (e.g. `M_16_taps.bin` with hundreds of taps) is applied **before** the FFT.
* The polyphase decomposition slices this large filter across the 16 branches, running at decimated speed.
* This replaces the flimsy 13 dB sinc sidelobes with a **brickwall bandpass filter offering > 80 dB adjacent channel rejection**.
* The FFT then performs the phase rotations to separate the 16 filtered bands without any cross-channel interference.

---

## 5. Detailed Architectural Comparison Table

| Feature | Traditional FFT (Spectrum Analyzer) | PFB Channelizer FFT |
| :--- | :--- | :--- |
| **Primary Objective** | Spectral estimation: View frequency power over a past block of time. | Signal separation: Extract multiple independent communication channels from wideband RF. |
| **Input Arrangement** | Sequential samples from 1 single wire collected across time: `x[0], x[1], ... x[N-1]`. | Parallel samples sitting across M separate polyphase filter branches at the **exact same instant**. |
| **Filtering Before FFT** | Single window function (e.g. Hamming, Blackman, or rectangular) across the time block. | High-order prototype FIR filter decomposed into M polyphase sub-filters. |
| **Filter Profile per Channel** | **Sinc function** with high sidelobes (-13 dB). | **Flat-top bandpass filter** with steep transitions and deep stopband rejection (> 60 dB to 80 dB). |
| **Adjacent Channel Bleed** | **Severe.** Strong signals bleed into neighboring bins due to spectral leakage. | **Negligible.** Polyphase filter taps suppress adjacent channel energy completely. |
| **Role of the FFT Core** | Transforms a block of Time samples into a vector of Frequency bins. | Acts as an instantaneous **phase-shifting network** to align phases across parallel branches. |
| **Execution Trigger** | Runs once per block of N samples (e.g. 30 times a second to refresh a display). | Runs continuously at the decimated sample rate (e.g. **25,000 times per second**). |
| **What One Output Pin Represents** | Power at one frequency bin averaged over the past time window. | Instantaneous complex I/Q baseband voltage for that channel at the current clock tick. |
| **Output Domain** | **Frequency Domain** (Static snapshot). | **Time Domain** (Continuous, streaming waveform). |
| **Downstream Compatibility** | Spectrum displays, waterfalls, energy detection blocks. | **FM Demodulators, FIR filters, DSD voice decoders, audio sinks, and DoA covariance matrices.** |

---

## 6. Full Numerical Example: From ADC Samples to Channelized Time Streams

The following walk-through uses concrete complex numbers for a **4-channel channelizer**.

### System Parameters
* **ADC Sample Rate:** 100 kHz (1 sample every 10 microseconds).
* **Number of Channels (M):** 4
* **Channel Spacing:** 25 kHz (100 kHz / 4).
* **Decimated Output Rate:** 25 kHz (1 sample per channel every 40 microseconds).

Two transmitters are active on the antenna at the same time:
* **Signal A (Channel 0):** Frequency offset = 0 Hz (DC). Amplitude = 1.0. Antenna phase = 0 degrees.
* **Signal B (Channel 1):** Frequency offset = +25 kHz. Amplitude = 0.5. Antenna phase = 45 degrees (Direction of Arrival phase).

---

### Step 1: Raw Samples at the ADC

**Signal A** (0 Hz offset, phase does not rotate over time):
```
Signal A at sample 0:  1.000 + j0.000
Signal A at sample 1:  1.000 + j0.000
Signal A at sample 2:  1.000 + j0.000
Signal A at sample 3:  1.000 + j0.000
```

**Signal B** (+25 kHz offset, rotates 90 degrees per sample at 100 kHz, starting at 45 degrees):
```
Phase rotation per sample = (25,000 / 100,000) * 360 = +90 degrees

Signal B at sample 0: Phase =  45 deg  --> 0.5 * (cos 45 + j sin 45)  = +0.354 + j0.354
Signal B at sample 1: Phase = 135 deg  --> 0.5 * (cos 135 + j sin 135) = -0.354 + j0.354
Signal B at sample 2: Phase = 225 deg  --> 0.5 * (cos 225 + j sin 225) = -0.354 - j0.354
Signal B at sample 3: Phase = 315 deg  --> 0.5 * (cos 315 + j sin 315) = +0.354 - j0.354
```

**Combined Signal on the ADC Cable (Signal A + Signal B):**
```
ADC Sample 0 = (1.000 + 0.354) + j(0.000 + 0.354) = 1.354 + j0.354
ADC Sample 1 = (1.000 - 0.354) + j(0.000 + 0.354) = 0.646 + j0.354
ADC Sample 2 = (1.000 - 0.354) + j(0.000 - 0.354) = 0.646 - j0.354
ADC Sample 3 = (1.000 + 0.354) + j(0.000 - 0.354) = 1.354 - j0.354
```

---

### Step 2: Commutator Distribution to 4 Branches

The round-robin commutator routes incoming fast samples to parallel wires:
* **Wire 0:** ADC Sample 0 = `1.354 + j0.354`
* **Wire 1:** ADC Sample 1 = `0.646 + j0.354`
* **Wire 2:** ADC Sample 2 = `0.646 - j0.354`
* **Wire 3:** ADC Sample 3 = `1.354 - j0.354`

Notice: Wire 0, Wire 1, Wire 2, and Wire 3 represent **successive time delays** of 0, 10, 20, and 30 microseconds.

---

### Step 3: The 4-Point FFT Calculation (Tick 0)

The discrete transform formula for output port `k` is:
```
Output[k] = Wire_0 * W(k,0) + Wire_1 * W(k,1) + Wire_2 * W(k,2) + Wire_3 * W(k,3)

Where twiddle factors are rotations by multiples of 90 degrees:
  exp(-j *   0 deg) =  1 + j0  ( 1)
  exp(-j *  90 deg) =  0 - j1  (-j)
  exp(-j * 180 deg) = -1 + j0  (-1)
  exp(-j * 270 deg) =  0 + j1  (+j)
```

#### Output Port 0 (Channel 0, k=0):
Twiddle factors: `W = [1, 1, 1, 1]`
```
Wire 0 *  1 =  1.354 + j0.354
Wire 1 *  1 =  0.646 + j0.354
Wire 2 *  1 =  0.646 - j0.354
Wire 3 *  1 =  1.354 - j0.354
              ───────────────
Sum Real:     1.354 + 0.646 + 0.646 + 1.354 = 4.000
Sum Imag:     0.354 + 0.354 - 0.354 - 0.354 = 0.000

OUTPUT PORT 0 = 4.000 + j0.000
```
* **Signal A** (amplitude 1.0, phase 0 deg) is extracted with gain N=4: `4.000 + j0.000`.
* **Signal B** cancels out completely (sum of its imaginary components is 0.0).

---

#### Output Port 1 (Channel 1, k=1):
Twiddle factors: `W = [1, -j, -1, +j]`
```
Wire 0 * ( 1) = ( 1.354 + j0.354) * ( 1) =  1.354 + j0.354
Wire 1 * (-j) = ( 0.646 + j0.354) * (-j) =  0.354 - j0.646   [since -j * j = +1]
Wire 2 * (-1) = ( 0.646 - j0.354) * (-1) = -0.646 + j0.354
Wire 3 * (+j) = ( 1.354 - j0.354) * (+j) =  0.354 + j1.354   [since +j * -j = +1]
                                            ───────────────
Sum Real:     1.354 + 0.354 - 0.646 + 0.354 = 1.414
Sum Imag:     0.354 - 0.646 + 0.354 + 1.354 = 1.414

OUTPUT PORT 1 = 1.414 + j1.414
```
* **Magnitude:** `sqrt(1.414^2 + 1.414^2) = sqrt(4.0) = 2.0` (which is `4 * 0.5`).
* **Phase:** `atan2(1.414, 1.414) = +45.0 degrees`.
* **The original 45-degree antenna phase of Signal B is preserved with 100% fidelity!**
* **Signal A** cancels out to `0.000 + j0.000`.

---

#### Output Ports 2 & 3 (Empty Channels, k=2 and k=3):
Computing the sum with twiddle factors `[1, -1, 1, -1]` and `[1, +j, -1, -j]` yields:
```
OUTPUT PORT 2 = 0.000 + j0.000  (Silence)
OUTPUT PORT 3 = 0.000 + j0.000  (Silence)
```

---

### Step 4: The Second Clock Tick (Streaming in Time)

40 microseconds later, ADC samples 4, 5, 6, and 7 arrive. 
Suppose the speaker on Channel 0 begins talking quietly, so Signal A's amplitude drops from 1.0 to **0.8**:

```
ADC Sample 4 = (0.800 + 0.354) + j(0.000 + 0.354) = 1.154 + j0.354
ADC Sample 5 = (0.800 - 0.354) + j(0.000 + 0.354) = 0.446 + j0.354
ADC Sample 6 = (0.800 - 0.354) + j(0.000 - 0.354) = 0.446 - j0.354
ADC Sample 7 = (0.800 + 0.354) + j(0.000 - 0.354) = 1.154 - j0.354
```

The FFT executes again:
* **Port 0 (Channel 0):** `3.200 + j0.000` (Signal A amplitude scaled: 4 * 0.8 = 3.2).
* **Port 1 (Channel 1):** `1.414 + j1.414` (Signal B unchanged, phase still 45 degrees).

---

### Step 5: The Resulting Time-Domain Streams

Tracing each physical output pin across successive clock ticks demonstrates the time-domain nature:

#### Port 0 (Channel 0 Time Stream):
```
Time:     Tick 0 (0 us)       Tick 1 (40 us)      Tick 2 (80 us)
Sample:   (4.000 + j0.000),   (3.200 + j0.000),   (2.400 + j0.000) ...
```
This is a continuous time waveform tracking Channel 0's modulation over time.

#### Port 1 (Channel 1 Time Stream):
```
Time:     Tick 0 (0 us)       Tick 1 (40 us)      Tick 2 (80 us)
Sample:   (1.414 + j1.414),   (1.414 + j1.414),   (1.414 + j1.414) ...
```
This is a continuous time waveform tracking Channel 1's modulation over time, with the 45-degree spatial phase intact.

---

## 7. Phase Coherence & Direction of Arrival (DoA)

Direction of Arrival algorithms (MUSIC, ESPRIT, Monopulse, Beamforming) rely strictly on the preservation of phase differences across multiple physical antennas.

### 1. Temporal Phase Coherence (Within One Channel Over Time)
* **Status:** Preserved.
* The prototype FIR filter is linear-phase (symmetric coefficients), guaranteeing constant group delay across all frequencies.
* The FFT is an orthogonal, unitary matrix transformation with zero random phase noise.
* **Proof:** Digital voice decoders (like DSD) rely on 4FSK frequency/phase deviation. The fact that DMR voice decodes with zero bit errors proves temporal phase fidelity is intact.

### 2. Spatial Phase Coherence (Across Multiple Antennas for DoA)
* **Status:** Fully Preserved.
* In a multi-antenna setup (e.g. two TwinRX or UBX daughterboards on a USRP X310 sharing a common 10 MHz reference clock and local oscillator), each antenna feeds an identical digital PFB channelizer in the FPGA.
* Because FPGA logic is fully deterministic, `PFB_Antenna1(Port 4)` and `PFB_Antenna2(Port 4)` maintain the exact physical RF phase difference created by the antenna spacing.
* You can construct the spatial covariance matrix directly from the channelized time streams:
```
R_xx = E[ x_k * x_k^H ]
```
and compute DoA for all channels simultaneously.

---

## 8. Summary of Key Principles

1. **Why the output is time-domain:**
   Across all 16 pins at a single clock instant, the FFT separates channels. Along any single pin as clock ticks progress, it emits a continuous time-series stream of complex I/Q samples.
2. **How channelization works:**
   Different RF frequencies create specific phase gradients across time-delayed branches. The FFT applies counter-rotations: matching channels interfere constructively, while non-matching channels cancel out destructively.
3. **The Polyphase advantage:**
   The FIR filter taps (`M_16_taps.bin`) turn leaky 13 dB "paper walls" into 80 dB "concrete walls", eliminating adjacent-channel interference.
4. **Phase fidelity:**
   The entire channelizer pipeline is linear and deterministic, preserving both modulation phase for voice decoding and inter-antenna spatial phase for Direction of Arrival estimation.

# Strategic Mission Briefing & PFB Channelizer Optimization Roadmap

**Target Platform:** NI USRP-2942 (Initial Validation) → NI USRP-2945 (Operational Deployment)  
**FPGA Architecture:** Xilinx Kintex-7 XC7K410T-2FFG900I (Vivado 2018.3, RFNoC 3.15)  
**Core Under Optimization:** `theseus-cores` 1:16 Polyphase Filter Bank (PFB) Channelizer  
**Status:** Steps 0–4 Complete (323 BRAM tiles recovered) | **Next Step:** Step 5 (`downselect_16`)

---

## 1. Executive Strategic Context (The "Bigger Picture")

### 1.1 The Actual Mission: Tactical EW / SIGINT & C-UAS
The system under development is **not** a standard land-mobile radio receiver. **DMR446 was solely an initial proof-of-concept verification vehicle** used to validate channelization filter shapes, frequency isolation, and baseband eye-diagrams.

The real-world operational mission is a multi-role Electronic Warfare (EW) and Signals Intelligence (SIGINT) platform executing:
1. **Counter-UAS / Drone Detection & Tracking:**
   - Real-time detection and interception of drone command-and-control (C2) links and video downlinks across ISM 2.4 GHz and 5.8 GHz bands (e.g., DJI OcuSync, ExpressLRS, TBS Crossfire).
   - Instantaneous monitoring of fast Frequency-Hopping Spread Spectrum (FHSS) signals.
2. **GNSS Surveillance & Anti-Spoofing:**
   - Monitoring GPS L1/L2/L5, Galileo E1, GLONASS, and BeiDou carriers.
   - Detecting GNSS spoofing and high-power barrage/chirp jammers.
3. **Cellular Interception & IMSI Capture:**
   - Slicing wideband cellular spectrum into distinct 5 MHz / 10 MHz LTE carriers or GSM ARFCN blocks for parallel base-station decoding and IMSI catching.
4. **Targeted RF Replay & Reactive DoS / Jamming:**
   - Isolating a specific victim uplink/channel, capturing raw IQ bursts into high-speed FPGA buffers, and executing precision sub-band replay or reactive jamming without polluting adjacent friendly spectrum.

---

## 2. Hardware Evolution: USRP-2942 to USRP-2945

### 2.1 The Validation Platform (USRP-2942)
* **Configuration:** 2 TX / 2 RX RF paths (WBX/UBX architecture), up to 120–160 MHz bandwidth.
* **Role:** Single-channel and dual-channel verification of the newly downscaled 1:16 channelizer, host AXI-Stream interfaces, and RFNoC register control.

### 2.2 The Target Platform (USRP-2945 with 4 Coherent Antennas)
* **Configuration:** Dual **TwinRX** daughterboards providing **4 superheterodyne, phase-aligned RX channels**.
* **Key Capability:** Shared Local Oscillators (LO1 & LO2) provide **nanosecond-accurate phase coherence** across all 4 RF inputs.
* **Operational Goal:** Run **four (4) independent 1:16 PFB Channelizers in parallel** (one per antenna).
* **Tactical Impact:**
  - **Direction Finding (DF) & Angle of Arrival (AoA):** Channel $k$ on Antenna 1, 2, 3, and 4 represents the exact same frequency slice with preserved phase relationships. Enables instantaneous AoA calculation (MUSIC / ESPRIT / Interferometry) on hopping drone signals.
  - **CRPA / Spatial Nulling:** 4-element Controlled Reception Pattern Antenna processing to null GNSS jammers while preserving satellite signals.

---

## 3. FPGA Resource Feasibility: Why This Optimization Was Mandatory

Both the USRP-2942 and USRP-2945 house the **Xilinx Kintex-7 XC7K410T** FPGA (795 BRAM36 tiles, 1,540 DSP48E1 slices).

### 3.1 The 4-Channel PFB Feasibility Table

| Metric | Old Baseline (2048-ch core) | Our Optimized (1:16 core) |
| :--- | :--- | :--- |
| **BRAM per PFB instance (`pfb_2x`)** | **357 tiles** | **34 tiles** (-90.5%) |
| **BRAM for 4 PFBs (USRP-2945)** | **1,428 tiles** | **136 tiles** |
| **Base UHD + RFNoC Infrastructure** | ~250 tiles | ~250 tiles |
| **Total Kintex-7 BRAM Required** | **1,678 / 795 tiles (211%)** | **~386 / 795 tiles (48.5%)** |
| **Hardware Feasibility** | ❌ **IMPOSSIBLE** (Vivado overflow) |  **FEASIBLE with >400 tiles free** |
| **Room for Replay / DoS Buffers** | **0 tiles** (Exhausted) | **>400 tiles** (Ample room for capture FIFOs) |

### 3.2 Dynamic Tap Reloading: Fast Tactical Profile Switching
* **Dual-Port Architecture Maintained:**
  - **Port B (Read):** Pre-initialized ROM with golden 512 coefficients for immediate zero-config operation at power-up.
  - **Port A (Write):** Writable via RFNoC `SR_RELOAD` host bus.
* **Reload Latency:**
  - Old 2048-channel design: 65,536 coefficients = **~620 ms** over AXI-Stream.
  - New 1:16-channel design: 512 coefficients = **< 5 ms**.
* **Tactical Benefit:** The host software or an agile cognitive engine can dynamically switch filter profiles on the fly between:
  - Narrowbrick bandpass for cellular/IMSI capture.
  - Root-Raised Cosine for drone telemetry demodulation.
  - Flat-top passband for wideband GNSS surveillance.

---

## 4. Work Completed to Date (Steps 0–4)

1. **Step 0 (Baseline Lockdown):**
   - Pristine archive preserved at `/home/avgarde/MyAV/theseus-cores-master_KNOWNGOOD_20260915_175152.tar.gz`.
2. **Step 2 (RAM Primitives Parameterization):**
   - `dp_block_read_first_ram.v` and `dp_block_write_first_ram.v` parameterized with `RAM_STYLE="block"`.
   - Confirmed in Vivado synthesis: exactly 1 RAMB18 per tap (16 tiles total, 0 LUTs burned).
3. **Step 3 (Bank-Flip Addressing Audit & Narrowing):**
   - Audited and updated [pfb_2x_2048Mmax_16iw_16ow_32tps.v](file:///home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/pfb_2x_2048Mmax_16iw_16ow_32tps.v).
   - Narrowed all 31 bank-flip lines from 13-bit down to 6-bit (`rd_addr[5:0]`) and phase addressing to 4-bit (`rd_addr[3:0]`).
4. **Step 4 (mem_ctrl Narrowing & ROM Baking):**
   - Narrowed `mem_ctrl_pfb_2x_2048Mmax_16iw_16ow_32tps.v` address bus from `[10:0]` to `[3:0]`.
   - Baked 512 prototype taps into [pfb_2x_2048Mmax_16iw_16ow_32tps_dp_rom.v](file:///home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/pfb_2x_2048Mmax_16iw_16ow_32tps_dp_rom.v).
   - Standalone synthesis verified: **BRAM tiles dropped from 357 to 34 (-323 tiles)**.

---

## 5. Next Immediate Objective: Step 5 Execution

### 5.1 The Step 5 Objective
Downscale the channel routing and output multiplexer:
1. Downscale `downselect_2048.v` to `downselect_16.v` (or update in-place for 16 channels).
2. Eliminate the massive, timing-critical **6,812-line multiplexer tree** (`pipe_mux_2048_1.v`).
3. Replace it with an efficient, low-latency **16:1 multiplexer structure** (`pipe_mux_16_1.v`).
4. Narrow channel selection registers, bitmasks, and counters from 11-bit / 2048-bit down to 4-bit / 16-bit.

### 5.2 Commitments & Constraints
* **Project Naming:** Any standalone or gate simulation/synthesis project must be named `pfb_1_16`.
* **No Git:** Do not use `git commit` or `git checkout`. All scripts and transformations must be saved in `/home/avgarde/MyAV/optimization_scripts/`.
* **Verification:** Assert zero port-width mismatches and verify syntax with `xvlog`.

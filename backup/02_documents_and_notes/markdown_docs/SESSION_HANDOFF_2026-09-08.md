# RFNoC Session Handoff & Continuity Guide

**Date:** 2026-09-08  
**Purpose:** Comprehensive continuity document capturing the exact state, build artifacts, learnings, and next steps for the next conversation session.

---

## 1. Hardware & System Context

- **SDR Hardware:** NI USRP-2942 (USRP X310, Kintex-7 XC7K410T, 2x SBX v5 daughterboards, Serial `326CF9A`).
- **Software Environment:** 
  - Conda environment: `rfnoc3` (contains UHD 3.15.0.0 with RFNoC support, GNU Radio 3.7/3.8 compatible stack).
  - Toolchain: Xilinx Vivado 2018.3.
- **Network Interface:**
  - Host NIC: `enp0s25` (1G Ethernet port).
  - Default USRP IP: `192.168.10.2` (Host IP configured to `192.168.10.1 / 255.255.255.0`).

---

## 2. Work Completed in Previous Session

### A. Custom FPGA Bitstream Built & Verified
- **Bitstream File:** `/home/avgarde/MyAV/usrp_x310_fpga_RFNOC_HG_ddc_duc_chan.bit` (16 MB, compiled Sep 7, 2026).
- **Block Configuration (6 RFNoC Engines):**
  1. `DmaFIFO_0` (AXI-Stream FIFO)
  2. `Radio_0` (Daughterboard 0 RF frontend)
  3. `Radio_1` (Daughterboard 1 RF frontend)
  4. `pfbchannelizer_0` (Theseus 1:16 Polyphase Filter Bank Channelizer)
  5. `DDC_0` (Digital Downconverter)
  6. `DUC_0` (Digital Upconverter)
- **Timing & Logic Verification:**
  - **Timing Closure:** Passed 100% with positive slack (WNS = `+0.011 ns`).
  - **Logic Audit:** Confirmed Vivado did not prune any of the 3 custom processing blocks.
  - **RTL Bug Fix:** Verified that the critical non-blocking assignment fix (`<=`) in `input_buffer.v` was compiled into this image.

### B. Gate 4 Validation Flowgraph Created
- **Flowgraph GRC:** `/home/avgarde/MyAV/gate4_rf_loopback.grc`
- **Compiled Python:** `/home/avgarde/MyAV/gate4_rf_loopback.py`
- **Parameters:**
  - Host sample rate: 2 MSps (via DDC decimation / DUC interpolation from 200 MSps master clock).
  - RF Center Frequency: 446 MHz.
  - Test Tone: Single tone at +656.25 kHz offset.
  - Purpose: Prove clean RF loopback streaming and DDC/DUC clock-rate conversion prior to connecting channelizer streams.

---

## 3. Key Findings & Technical Learnings

1. **FPGA Volatility & Boot Procedure:**
   - FPGA SRAM does not retain configuration across reboots.
   - Running `uhd_image_loader` writes the bitstream to onboard SPI flash memory.
   - For the FPGA to load the new image from SPI flash, a **manual physical power cycle** is mandatory:
     - Turn power switch **OFF**
     - Wait **5 seconds** for capacitors to discharge
     - Turn power switch **ON**
2. **Dynamic Host-Side Configuration:**
   - The FPGA hardware image provides the blocks (DDC, DUC, Channelizer), but **does not retain run-time rate parameters**.
   - Host software (UHD / GNU Radio) must explicitly set DDC decimation and DUC interpolation on each connection.
3. **RFNoC Enumeration Signature:**
   - Successful image initialization is confirmed when `uhd_usrp_probe` lists all **6 blocks**:
     - `DmaFIFO_0`, `Radio_0`, `Radio_1`, `pfbchannelizer_0`, `DDC_0`, `DUC_0`.
4. **Physical Link vs. Power State:**
   - The USRP power switch can be ON (internal fans spinning) while the PHY link remains down (`NO-CARRIER`).
   - Software cannot communicate with the device until physical Ethernet link carrier is established (green RJ45 link LED lit, `ethtool enp0s25` shows `Link detected: yes`).

---

## 4. Current Status & Active Blocker

- **Current Status:** Host NIC `enp0s25` reports `NO-CARRIER` / `Link detected: no`.
- **Cause:** Ethernet cable disconnected, unseated, plugged into wrong port, or SFP/PHY link partner inactive.

---

## 5. Execution Plan for Next Session

Once physical link is restored (green light visible on USRP Ethernet port):

### Step 1: Verify Host Link
```bash
ethtool enp0s25 | grep "Link detected"
# Must return: Link detected: yes
ping -c 2 192.168.10.2
```

### Step 2: Flash FPGA Image to SPI Flash
```bash
conda run -n rfnoc3 uhd_image_loader \
  --args="type=x300,addr=192.168.10.2" \
  --fpga-path=/home/avgarde/MyAV/usrp_x310_fpga_RFNOC_HG_ddc_duc_chan.bit
```

### Step 3: Cold Power Cycle Hardware
- Flip USRP power switch to **OFF**.
- Wait **5 seconds**.
- Flip USRP power switch to **ON**.

### Step 4: Verify RFNoC Block Enumeration
```bash
conda run -n rfnoc3 uhd_usrp_probe --args="type=x300,addr=192.168.10.2"
```
*Verify output contains: `pfbchannelizer_0`, `DDC_0`, `DUC_0`, `Radio_0`, `Radio_1`, `DmaFIFO_0`.*

### Step 5: Execute Gate 4 RF Loopback Test
```bash
conda run -n rfnoc3 python /home/avgarde/MyAV/gate4_rf_loopback.py
```

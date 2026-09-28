# 1:16 PFB Channelizer — Complete Operations Manual

**System:** NI USRP-2942 (X310, Kintex-7 XC7K410T, Serial 326CEFE)
**Date:** 2026-09-19
**Bitstream MD5:** `02676405e710a8643fd531eded55ffb2`

---

## Table of Contents

1. [System Overview](#1-system-overview)
2. [Hardware Setup](#2-hardware-setup)
3. [Software Environments](#3-software-environments)
4. [Architecture Explained](#4-architecture-explained)
5. [FPGA Core — What Is Baked In](#5-fpga-core--what-is-baked-in)
6. [Flashing the Bitstream](#6-flashing-the-bitstream)
7. [Validation Procedure](#7-validation-procedure)
8. [Live RF Operation](#8-live-rf-operation)
9. [DMR Voice Decoding](#9-dmr-voice-decoding)
10. [Key Register Map](#10-key-register-map)
11. [Resource Utilization](#11-resource-utilization)
12. [Critical Rules (Do Not Violate)](#12-critical-rules)
13. [Troubleshooting](#13-troubleshooting)
14. [File Inventory](#14-file-inventory)
15. [Rollback Procedure](#15-rollback-procedure)

---

## 1. System Overview

The 1:16 PFB (Polyphase Filter Bank) Channelizer is a custom RFNoC FPGA block that splits a wideband RF signal into 16 independent narrowband channels inside the USRP X310 hardware. Each channel is exactly 12.5 kHz wide when sampling at 200 kS/s, which matches the PMR446/DMR channel spacing 1:1.

**What it does in plain English:**
One antenna receives the entire PMR446 band (446.0 - 446.2 MHz). The FPGA hardware simultaneously filters and separates all 16 walkie-talkie channels in real time, at 214 MHz clock speed, with zero CPU involvement. The host PC then receives 16 independent channel streams and can decode digital voice on any of them.

**Key specifications:**
- Channels: 16 (M=16, 2x oversampled)
- Filter taps per phase: 32
- Inter-channel isolation: -26.3 dB stopband
- FPGA clock: 214.286 MHz (ce_clk)
- Crossbar clock: 187.5 MHz (bus_clk)
- Self-configuring: Filter taps baked into on-chip ROM (512 words)
- Backpressure proof: 512-deep BRAM output FIFO with gated wrapper

---

## 2. Hardware Setup

### Physical Connections

```
+-------------------+        CAT6 Ethernet        +--------------------+
|    HP EliteBook   |<===========================>|    USRP-2942       |
|    8570w Laptop   |   1 GbE (enp0s25)           |    (X310 Chassis)  |
|    192.168.10.1   |   Speed: 1000 Mb/s           |    192.168.10.2    |
+-------------------+                              +--------------------+
                                                    |  RF B — RX2 port  |
                                                    |     [ANTENNA]     |
                                                    +--------------------+
```

### Checklist Before Any Operation

1. USRP powered ON, front LED steady green.
2. CAT6 cable from USRP SFP+ Port 0 (1 GbE side) to laptop `enp0s25`.
3. Antenna connected to **RF B** section, **RX2** SMA port.
4. Laptop on mains power, suspend/sleep DISABLED.
5. Verify link:
   ```
   ethtool enp0s25 | grep -E "Speed|Link detected"
   ```
   Must show: `Speed: 1000Mb/s` and `Link detected: yes`.
6. Verify ping:
   ```
   ping -c 3 192.168.10.2
   ```
   Must show 0% packet loss, round-trip under 2 ms.

---

## 3. Software Environments

Two separate conda environments exist because UHD 3.15 and UHD 4.1 cannot coexist in one process.

| Environment | UHD Version | GNU Radio | Python | Purpose |
|:---|:---|:---|:---|:---|
| `rfnoc3` | 3.15.0 | 3.8.5 | 3.11 | Owns the USRP. Runs rx_channelize, chan_regs, stage3_loopback. |
| `sdr_env` | 4.1.0 | 3.10.1.1 | 3.9 | Runs GNU Radio decoder GUI with DSD voice decoding. |

### Activating an Environment

```bash
source ~/miniconda3/etc/profile.d/conda.sh
conda activate rfnoc3       # For USRP commands
```

or

```bash
source ~/miniconda3/etc/profile.d/conda.sh
conda activate sdr_env      # For GNU Radio
```

**NEVER activate one environment on top of the other. Always use separate terminal windows.**

---

## 4. Architecture Explained

### Why Two Processes?

The FPGA bitstream was compiled for RFNoC 3.15 (FPGA compat major 0x24). UHD 4.1 expects compat major 0x26 and will reject the board. Meanwhile, the DSD (Digital Speech Decoder) block only works with GNU Radio 3.10 (which requires UHD 4.1).

### The ZeroMQ Bridge

```
Terminal 1 (rfnoc3)                    Terminal 2 (sdr_env)
+---------------------------+          +---------------------------+
| rx_channelize             |   ZMQ    | chan16_voice_decoder_dsd   |
| (C++ binary)              |--------->| (GNU Radio 3.10 GUI)      |
|                           |  PUB/    |                           |
| - Owns USRP hardware      |  SUB     | - 16x spectrum plots      |
| - Tunes Radio_1           |  5555    | - Channel selector        |
| - Configures DDC           |          | - DSD AMBE+2 decoder      |
| - Streams from channelizer|          | - Audio sink (speakers)   |
+---------------------------+          +---------------------------+
```

rx_channelize publishes interleaved 16-channel IQ data (fc32 format) over `tcp://127.0.0.1:5555`. The GNU Radio flowgraph subscribes and deinterleaves.

### Why GNU Radio Cannot Talk to the Channelizer Directly

GNU Radio's `UHD: USRP Source` block uses the `multi_usrp` legacy API which assumes matching numbers of Radios, DDCs, and DUCs. Our custom image has 2 Radios, 1 DDC, 1 DUC, and 1 Channelizer — multi_usrp throws an exception. Additionally, pfbchannelizer_0 has no UHD block controller in GNU Radio; it requires raw register access.

---

## 5. FPGA Core — What Is Baked In

### Self-Configuring Filter Taps

The 512 filter coefficients (16 phases x 32 taps, 25-bit precision) are permanently stored in FPGA Block ROM inside `pfb_2x_2048Mmax_16iw_16ow_32tps_dp_rom.v`.

On every FPGA reset or power-up:
1. An internal state machine (`mem_ctrl`) automatically walks address 0 through 510.
2. Each 25-bit coefficient is clocked from ROM into the PFB filter RAM.
3. Total load time: 512 clock cycles at 214 MHz = **2.4 microseconds**.
4. The channelizer is operational immediately — no host intervention required.

### Self-Configuring Channel Mask

The channel selection register `select_reg` in `downselect_2048.v` resets to `16'hFFFF` (all 16 channels enabled), and `load_done` resets to `1'b1` (ready to stream). No mask file needs to be loaded from the host.

### Backpressure Protection (chan_top_2x_gated.v)

The gated wrapper:
- Ties the core's `m_axis_tready` permanently HIGH so the commutator never stalls mid-frame.
- Absorbs output in a 512-deep synchronous BRAM FIFO (HIGH_THRESH=256, LOW_THRESH=64).
- Guards writes with `if (wr_en)` to prevent pointer lapping when full.
- Masks `s_axis_tready` with `~sync_reset` during reset.
- Exposes a sticky `RB_OVERFLOW` flag (register 141) that reads 1 if the FIFO ever overflowed.

### Hardwired Parameters

| Parameter | Value | What It Controls |
|:---|:---|:---|
| `fft_size_s` | 12'd16 | 16-point FFT (not runtime configurable) |
| `nfft` | 5'b00100 | log2(16) = 4 |
| `payload_length_s` | 16'd352 | 16 channels x 22 sweeps = 1,408 bytes (fits 1500B Ethernet MTU) |

---

## 6. Flashing the Bitstream

### Flash the New 1:16 Image

```bash
source ~/miniconda3/etc/profile.d/conda.sh
conda activate rfnoc3
uhd_image_loader --args="type=x300,addr=192.168.10.2,fpga=HG" \
  --fpga-path=/home/avgarde/MyAV/fpga-uhd-3.15/usrp3/top/x300/build/usrp_x310_fpga_RFNOC_HG.bin
```

Expected output: `Loading HG FPGA image: 100% (121/121 sectors)` followed by `Finalizing image load...successful.`

### Power Cycle (Mandatory)

1. Turn the USRP power switch OFF.
2. Wait 10 seconds.
3. Turn the USRP power switch ON.
4. Wait 45-60 seconds for Ethernet link to negotiate.

The X310 only loads the new image from SPI flash at power-up.

### Verify the New Core

```bash
cd /home/avgarde/MyAV
./chan_regs
```

Pass criteria:

| Register | Old Core | New 1:16 Core |
|:---|:---|:---|
| `RB_NUM_TAPS` (128) | 65536 | **512** |
| `RB_FFT_MAX` (137) | 2048 | **16** |
| `RB_OVERFLOW` (141) | 0xBADC0DE | **0** |

---

## 7. Validation Procedure

### Phase 3: Register Verification

```bash
cd /home/avgarde/MyAV && ./chan_regs
```

All 9 checks must PASS.

### Phase 4: Loopback Test (No RF Required)

```bash
cd /home/avgarde/MyAV
./stage3_loopback
python3 validate_stage3.py
```

Pass criteria:
- `ratio out/in: 1.9995` (2x oversampled core)
- `records / 16` is a whole integer (zero framing loss)

### Phase 5: Live RF

```bash
cd /home/avgarde/MyAV
./rx_channelize --freq 446.10625e6 --gain 30 --rate 200e3 --secs 30 \
  --out rx_live.bin --zmq tcp://127.0.0.1:5555
```

Pass criteria:
- `overflows: 0`
- `timeouts: 0`
- `RB_OVERFLOW (141) : 0 (PASS: 0 FIFO overflows)`

---

## 8. Live RF Operation

### Start the Channelizer Publisher

In Terminal 1 (rfnoc3):

```bash
source ~/miniconda3/etc/profile.d/conda.sh
conda activate rfnoc3
cd /home/avgarde/MyAV
./rx_channelize --freq 446.10625e6 --gain 30 --rate 200e3 --secs 0 \
  --zmq tcp://127.0.0.1:5555
```

Key parameters:
- `--freq 446.10625e6` : Center of PMR446 band (MHz)
- `--gain 30` : LNA gain in dB (adjust for your signal strength)
- `--rate 200e3` : 200 kS/s -> 12.5 kHz per channel -> exact PMR446 match
- `--secs 0` : Run continuously until Ctrl+C
- `--zmq tcp://127.0.0.1:5555` : Publish samples for GNU Radio

**DO NOT pass `--taps`** — the ROM is 512 words; the old 65,536-word file wraps 128 times and corrupts the filter.

**`--mask` is optional** — defaults to 0xFFFF (all 16 channels) from hardware reset.

---

## 9. DMR Voice Decoding

### Start the GNU Radio Decoder

In Terminal 2 (sdr_env):

```bash
source ~/miniconda3/etc/profile.d/conda.sh
conda activate sdr_env
cd /home/avgarde/MyAV
python3 chan16_voice_decoder_dsd.py
```

Or open the visual flowgraph editor:

```bash
gnuradio-companion chan16_voice_decoder_dsd.grc
```

### PMR446 Channel Mapping

At 200 kS/s with center frequency 446.10625 MHz:

| PMR Ch | Frequency (MHz) | Channelizer Output Index |
|:---|:---|:---|
| 1 | 446.00625 | 8 |
| 2 | 446.01875 | 9 |
| 3 | 446.03125 | 10 |
| 4 | 446.04375 | 11 |
| 5 | 446.05625 | 12 |
| 6 | 446.06875 | 13 |
| 7 | 446.08125 | 14 |
| 8 | 446.09375 | 15 |
| 9 | 446.10625 | 0 (DC bin — has center spike) |
| 10 | 446.11875 | 1 |
| 11 | 446.13125 | 2 |
| 12 | 446.14375 | 3 |
| 13 | 446.15625 | 4 |
| 14 | 446.16875 | 5 |
| 15 | 446.18125 | 6 |
| 16 | 446.19375 | 7 |

---

## 10. Key Register Map

All registers are accessed through `user_reg_read64()` / `sr_write()` on block `0/pfbchannelizer_0`.

| Register | Address | Type | Description |
|:---|:---|:---|:---|
| `RB_NUM_TAPS` | 128 | Read | Number of tap words in staging ROM (512 for 1:16) |
| `SR_FFT_SIZE` / `RB_FFT_SIZE` | 129 | R/W | FFT size (hardwired to 16 in RTL) |
| `SR_AVG_LEN` / `RB_AVG_LEN` | 130 | R/W | Averaging length |
| `SR_RELOAD` | 131 | Write | PFB coefficient stream input |
| `SR_RELOAD_LAST` | 132 | Write | Last tap word (asserts tlast) |
| `SR_MASK_RELOAD` | 133 | Write | Channel mask word |
| `SR_MASK_RELOAD_LAST` | 134 | Write | Last mask word (sets load_done) |
| `SR_PKT_SIZE` / `RB_PKT_SIZE` | 135 | R/W | Packet size (hardwired to 352) |
| `RB_FFT_MAX` | 137 | Read | Maximum supported FFT size (16 for 1:16) |
| `RB_PFB_MSB` | 138 | Read | PFB mantissa MSB position (39) |
| `RB_FIL_K` | 139 | Read | Filter gain constant |
| `RB_FIL_OFFSET` | 140 | Read | Filter offset constant |
| `RB_OVERFLOW` | 141 | Read | Sticky output FIFO overflow flag (0=ok, 1=overflow) |

---

## 11. Resource Utilization

### Full Chip (X310 with DDC + DUC + 1 Channelizer)

| Resource | Used | Available | Percentage |
|:---|:---|:---|:---|
| Block RAM Tile | 368 | 795 | 46.29% |
| Slice LUTs | 106,276 | 254,200 | 41.81% |
| Slice Registers | 152,267 | 508,400 | 29.95% |
| DSP48E1 | 305 | 840 | 36.31% |

### Single Channelizer Instance Only

| Resource | Used |
|:---|:---|
| Block RAM Tile | 49 (11 RAMB36 + 76 RAMB18) |
| DSP48E1 | 75 |
| LUTs | ~14,000 |

### 4-Instance Scaling Projection

4 channelizers: 196 BRAM (4x49) + 319 base = 515 total (64.78%), leaving 280 BRAMs free.

### Timing Closure

| Clock | Frequency | Slack | Status |
|:---|:---|:---|:---|
| bus_clk | 187.5 MHz | +0.172 ns | MET |
| ce_clk | 214.286 MHz | +0.142 ns | MET |
| Failing endpoints | 0 of 477,590 | — | CLEAN |

---

## 12. Critical Rules (Do Not Violate)

1. **Flash `.bin` only, NEVER `.bit`** — The `.bit` file loads "successfully" but the FPGA falls back to the factory image on the next boot. (Correction C9)

2. **Never pass `--taps` to rx_channelize** — The staging ROM was optimized to 512 words (9-bit address). The old 65,536-word tap file wraps the write pointer 128 times and destroys the baked M=16 filter taps.

3. **Never mix rfnoc3 and sdr_env in one terminal** — UHD 3.15 and UHD 4.1 have incompatible Boost ABIs and FPGA compat numbers. Mixing them causes segfaults.

4. **Only one UHD process at a time** — Two processes claiming the USRP simultaneously corrupts the device claim register at 0x6014.

5. **Power cycle after flashing** — The X310 only loads the new SPI flash image at power-up. Skipping the power cycle means you are still running the old image.

6. **Keep rfnoc_stubs.v OUT of the build** — If accidentally included, it silently shadows `noc_shell`/`axi_wrapper` producing an image that synthesizes, loads, enumerates, and moves zero data. (Correction C6)

---

## 13. Troubleshooting

### rx_channelize shows `overflows: N` (N > 0)
The host cannot keep up with the 200 kS/s stream. Close background processes, ensure 1 GbE (not 100 Mb/s), and increase socket buffer: `sudo sysctl -w net.core.rmem_max=50000000`.

### chan_regs shows RB_NUM_TAPS = 65536 after flashing
The FPGA fell back to the old image. Verify you flashed the `.bin` (not `.bit`), power cycle, and wait 60 seconds.

### rx_channelize exits immediately with `no samples via streamer`
The RFNoC graph connection failed. Run `uhd_usrp_probe` to confirm `pfbchannelizer_0` enumerates.

### GNU Radio GUI shows flat noise on all 16 channels
Ensure Terminal 1 (rx_channelize) is running and streaming. The ZMQ SUB source will show noise if no publisher is active.

### Error: `cannot open mask file:`
You are running the OLD rx_channelize binary. Recompile:
```
cd /home/avgarde/MyAV
g++ -std=c++14 rx_channelize.cpp -o rx_channelize \
    -I~/miniconda3/envs/rfnoc3/include -L~/miniconda3/envs/rfnoc3/lib \
    -luhd -lzmq -lpthread -Wl,-rpath,~/miniconda3/envs/rfnoc3/lib
```

### `RB_OVERFLOW (141) = 1` after a long run
The 512-deep output FIFO overflowed. This means the host network stack or rx_channelize dropped behind. The gated wrapper prevents data corruption but flags the event. Power cycle clears the sticky flag.

---

## 14. File Inventory

### FPGA RTL Source (Modified Theseus Cores)

| File | Purpose |
|:---|:---|
| `chan_top_2x_2048M_16iw_16ow_32tps.v` | Main channelizer core (Set A: hardwired fft_size=16, nfft=4, payload=352) |
| `chan_top_2x_gated.v` | Set B: backpressure-proof wrapper with 512-deep FIFO |
| `pfb_2x_2048Mmax_16iw_16ow_32tps_dp_rom.v` | 512-word coefficient ROM with baked M=16 taps |
| `mem_ctrl_pfb_2x_2048Mmax_16iw_16ow_32tps.v` | Auto-load state machine (S_CONFIG -> S_IDLE) |
| `downselect_2048.v` | Channel mask gating (reset to 0xFFFF = all 16 channels) |
| `noc_block_channelizer.v` | RFNoC wrapper (instantiates chan_top_2x_gated) |

### Host Software

| File | Purpose |
|:---|:---|
| `rx_channelize.cpp` / `rx_channelize` | C++ USRP controller + ZMQ publisher |
| `chan_regs.cpp` / `chan_regs` | Register readback validator (Stage 2) |
| `stage3_loopback.cpp` / `stage3_loopback` | Host-fed loopback test (Stage 3) |
| `validate_stage3.py` | Tone mapping validation script |
| `chan16_voice_decoder_dsd.grc` / `.py` | GNU Radio 3.10 flowgraph with DSD decoder |
| `build_1_16.sh` | Full bitstream build script |

### Bitstreams

| File | Description |
|:---|:---|
| `fpga-uhd-3.15/.../build/usrp_x310_fpga_RFNOC_HG.bin` | Production 1:16 gated (MD5: 02676405e710a8643fd531eded55ffb2) |
| `bitstream_archive/usrp_x310_1_16_gated_20260918.bin` | Archived copy of above |
| `bitstream_archive/usrp_x310_fpga_RFNOC_HG_3CE_2048core_20260907.bin` | Fallback old 2048 core |

### Documentation

| File | Purpose |
|:---|:---|
| `PFB_1_16_OPERATIONS_MANUAL.md` | This file — complete operations guide |
| `HANDOFF.md` | Detailed engineering handoff with all corrections C1-C11 |
| `PFB_1_16_MASTER_TECHNICAL_BIBLE.md` | Deep technical reference |
| `VALIDATION_PROCEDURE.md` | Step-by-step hardware validation checklist |
| `PFB_CHANNELIZATION_AND_FFT_EXPLAINED.md` | Theory of operation |

---

## 15. Rollback Procedure

If anything goes wrong, restore the previous working image:

```bash
source ~/miniconda3/etc/profile.d/conda.sh
conda activate rfnoc3
uhd_image_loader --args="type=x300,addr=192.168.10.2,fpga=HG" \
  --fpga-path=/home/avgarde/MyAV/bitstream_archive/usrp_x310_fpga_RFNOC_HG_3CE_2048core_20260907.bin
```

Power cycle. Confirm `RB_NUM_TAPS` reads 65536 again with `./chan_regs`.

The old image MD5: `b0cf2b2656874cf664e75afed95b65aa`.

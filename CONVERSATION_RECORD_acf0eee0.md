# Conversation Session Record: acf0eee0-8f3d-4441-8ff2-9fe55fce8e4f
**Title / Topic**: 16-Channel PFB Channelizer, 10G Streaming, Hardware Coherence, Vivado Licensing, and Doubt-Driven Development
**Primary Workspace**: `/home/avgarde-imsi-2/MyAV`
**Date Archived**: 2026-11-06

---

## 1. System & Hardware Baseline
- **Platform**: NI USRP-2942 (X310 chassis, Kintex-7 `xc7k410tffg900-2`, 2x SBX v5 daughterboards, Serial `326CEFE`).
- **Interfaces**:
  - 10 GbE SFP+ Port 1 (`enp3s0`, MAC `ec:b9:31:ae:be:62`, IP `192.168.40.2`).
  - 1 GbE RJ45 Port 0 (`enp4s0`, MAC `9c:6b:00:3e:73:93`, IP `192.168.10.2`).
- **Host Workstation**: `avgarde-imsi-2` running Ubuntu Linux.

---

## 2. Key Accomplishments & Technical Findings
1. **10 GbE High-Throughput Validation**:
   - Streamed dual-antenna data at 40 MS/s and 50 MS/s over 10G SFP+.
   - Reached up to 6.85 Gb/s wire throughput across ~1 billion frames with zero drops.
   - Fixed onset overflows permanently by tuning host defaults: `recv_frame_size=1472` and `reconstructor lag = 20 ms` for rates > 1 MS/s.
2. **Wire-Level Bit Inspector Built & Hardened**:
   - Created and bug-fixed `v5/tools/v5_wire_decode.py` (+622 lines / +427 -268 refactor).
   - Capable of decoding raw Ethernet, IPv4, UDP, 64-bit RFNoC CHDR, and W0/W1/W2 gate metadata down to individual bits.
3. **Vivado Licensing Resolved**:
   - Tied 60-day Vivado Enterprise Evaluation license (`Xilinx.lic`) to verified active 1G interface MAC (`9c6b003e7393`).
   - Unlocked synthesis, implementation, simulation, and bitstream generation for Kintex-7 410T.
4. **Doubt-Driven Development (DDD) Enforced**:
   - Created and installed `doubt-driven-development` skill globally and locally.
   - Proved physical 40 MHz analog filter vs 200 kHz digital DDC lower limit.
   - Audited real-time 1:4 vs 1:16 channelizer reconfiguration, establishing the single dual-engine bitstream architecture and defining its 5 core bottlenecks.

---

## 3. Reference Files & Artifacts
- **Host Streamer**: `v5/host/rx_channelize_v5.cpp`
- **Wire Decoder**: `v5/tools/v5_wire_decode.py`
- **Onset Test Harness**: `v5/tools/onset_test.py`
- **Hardware Validation Reports**:
  - `v5/docs/coherence_hw_20261027/report.html` (Lag-0 RF Coherence)
  - `v5/docs/rate40_20261028/report.html` (10G 40/50 MS/s wire validation)
- **License**: `~/.Xilinx/Xilinx.lic`


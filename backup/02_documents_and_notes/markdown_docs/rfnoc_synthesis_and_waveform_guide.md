# RFNoC Synthesis & Vivado Waveform Debugging Guide

## 1. Bitstream & Synthesis Artifacts
- **Target Hardware**: Kintex-7 410T (`xc7k410tffg900-2`) for NI USRP-2945 / Ettus X310.
- **Top Module**: `noc_block_channelizer.v` from `theseus-cores` baseline.
- **Generated Bitstream**:
  `/home/avgarde/MyAV/rfnoc_channelizer_synth/rfnoc_channelizer_synth.runs/impl_1/noc_block_channelizer.bit`
- **Build Script**: `/home/avgarde/MyAV/build_rfnoc_channelizer_bitstream.tcl`
- **Helper Stubs**: `/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-rfnoc/m2_channelizer/rfnoc_stubs.v`

---

## 2. RFNoC Control Registers (theseus-cores)
- `SR_FFT_SIZE` (`129`): FFT size configuration.
- `SR_AVG_LEN` (`130`): Exponent shifter averaging window.
- `SR_RELOAD` (`131`): Polyphase FIR reload trigger.
- `SR_MASK_RELOAD` (`133`): Channel selection 2048-bit mask reload.
- `SR_PKT_SIZE` (`135`): Host streaming packet size (default: 1024 complex samples / 4096 bytes).

---

## 3. Vivado Waveform Display Guide (`m_axis_tdata` Analog Plotting)
`m_axis_tdata[31:0]` is a packed 32-bit complex IQ sample:
- **Bits `[15:0]`** = I (Real component)
- **Bits `[31:16]`** = Q (Imaginary component)

### Quick TCL Commands to Add Slices in Vivado Waveform:
Run these commands in the Vivado TCL console:
```tcl
add_wave -into {Waveform 1} /chan_top_2x_2048M_16iw_16ow_32tps_tb/m_axis_tdata[15:0]
add_wave -into {Waveform 1} /chan_top_2x_2048M_16iw_16ow_32tps_tb/m_axis_tdata[31:16]
```

### GUI Virtual Bus Method:
1. Expand `m_axis_tdata[31:0]`.
2. Select bit `[15]`, hold `Shift`, click bit `[0]`.
3. Right-click $\rightarrow$ **New Virtual Bus** $\rightarrow$ Name: `I_data`.
4. Select bit `[31]`, hold `Shift`, click bit `[16]`.
5. Right-click $\rightarrow$ **New Virtual Bus** $\rightarrow$ Name: `Q_data`.
6. Set Radix to **Signed Decimal** and Waveform Style to **Analog**.

# Optimized 1:16 PFB Channelizer — VERSION 1

Frozen: 2026-09-22. This is the **validated, working** state.

## What this is

The 1:16-narrowed, self-configuring, backpressure-gated channelizer core, in the
4-instance X310 image that was proven on live RF (each instance individually,
zero loss) and through which live DMR voice was decoded end to end.

## Image contents (NUM_CE = 6)

| CE slot | block |
|---|---|
| 0 | noc_block_ddc   (NUM_CHAINS=2, module default) |
| 1 | noc_block_duc   (NUM_CHAINS=1, module default) |
| 2 | noc_block_channelizer  inst_channelizer  |
| 3 | noc_block_channelizer  inst_channelizer2 |
| 4 | noc_block_channelizer  inst_channelizer3 |
| 5 | noc_block_channelizer  inst_channelizer4 |

## Measured, post-route (reports/ in this folder)

| resource | used | of device |
|---|---|---|
| Slice LUTs | 124,244 | 48.88% |
| Slice Registers | 188,942 | 37.16% |
| Block RAM Tile | 516.5 | 64.97% |
| DSP48E1 | 530 | 34.42% |

Timing: **All user specified timing constraints are met.**
WNS +0.016 ns, 0 failing of 608,802 endpoints (the +0.016 path is the
DB1_DAC_DCI fixture, correction C11 — not RFNoC fabric).
Per clock: bus_clk +0.186 ns · ce_clk +0.125 ns · radio_clk +0.091 ns.

Per channelizer instance: 5,14x LUT / 11,46x FF / 11 RAMB36 + 76 RAMB18
(= 49 tiles) / 75 DSP48.

## Known state at freeze time

- All four instances read `NUM_TAPS=512  FFT_MAX=16  PFB_MSB=39  RB_OVERFLOW=0`.
- Each instance proven individually on live RF at 446.10625 MHz, decim 1000:
  zero overflow, zero timeout, whole 16-channel frames.
- TWO SIMULTANEOUS STREAMS LOSE ~50% EACH. Leading hypothesis at freeze time:
  both chains share ONE 64-bit crossbar port on DDC_0 (noc_shell has a single
  crossbar port regardless of NUM_CHAINS), and 2 x 200 MS/s x 4 B = 1,600 MB/s
  exceeds the 1,500 MB/s a bus_clk 64-bit port can carry. Version 2 addresses
  this with four dedicated single-chain DDC blocks.

## HAZARD carried in host_tools/

`rx_channelize.cpp` still uploads `M_16_taps.bin` (65,536 words) when `--taps`
is given, but the narrowed core's staging RAM is only 512 words with a 9-bit
wrapping write pointer (`mem_ctrl_...v:43`, `pfb_2x_..._dp_rom.v:42`). The last
512 words of the tap file are all zeros. Arithmetic says this should zero the
coefficients. UNRESOLVED — the core self-configures from its bitstream ROM, so
**run without `--taps` and `--mask`.**

## Restore

    cp -a rtl_dsp_core/.        <repo>/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/
    cp -a rtl_rfnoc_wrapper/.   <repo>/theseus-cores-master/theseus-cores-master/fpga-rfnoc/m2_channelizer/
    cp build_config/rfnoc_ce_auto_inst_x310.v <repo>/fpga-uhd-3.15/usrp3/top/x300/

Flash the **.bin** (never the .bit — correction C9), from the rfnoc3 conda env.

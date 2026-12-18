# radar_detector -- one v6.1 1:4 channelizer lane on the USRP-2942 (2026-12-18)

The v6.1 build (`v6/rtl/v61/`, four lanes) cut down to ONE lane, for the USRP-2942 (serial 326CEFE, 2x SBX)
on 1 GbE. Same RTL as v6.1 (`v6/rtl/v61/top/oot`, unchanged); only the top-level fragment and the build target differ.

| | 4-lane v6.1 | this image |
|---|---|---|
| top fragment | `v6/rtl/v61/top/rfnoc_ce_auto_inst_x310_v61.v` | `top/rfnoc_ce_auto_inst_x310_v61_1lane.v` |
| CEs | 4 x DDC + 4 x `noc_block_channelizer_v6` | 1 x DDC (Radio_0, daughterboard A) + 1 x `noc_block_channelizer_v6` (INST_ID 0) |
| sync controller | `v6_sync_ctrl #(.NL(4))` | `v6_sync_ctrl #(.NL(1))` |
| target | X310_RFNOC_XG (both SFP+ 10 GbE) | **X310_RFNOC_HG** (SFP+ 0 = 1 GbE at 192.168.10.2, SFP+ 1 = 10 GbE at 192.168.40.2) |

## Image
`bitstream_archive/usrp_x310_1x4_v61_hg_20261218.bin`, md5 `2965c8bf7d18eba453202628029b4936` (not in git: `*.bin`
is ignored, like every image). Build 10:37-11:38: timing met WNS +0.016 / WHS +0.003 / WPWS +0.001 ns, 0 failing
(bus_clk +0.308, ce_clk +0.236, radio_clk +0.183); LUT 40.2 %, BRAM 46.5 %, DSP 19.9 %; lane BRAM 67 / DSP 151.
Record: `image/record/` (RESULT.txt, POST_BUILD, run log, LIVE.log). Elaboration gate before the build:
`top/results/20261218_102114/` PASS 2 / FAIL 0 (incl. a negative control).

## On the hardware (2026-12-18)
- Flashed over 1 GbE (`image/scripts/flash_1lane.sh`) after loading the same .bit over JTAG
  (`image/jtag/jtag_load.tcl`; Digilent cable drivers installed from Vivado 2018.3). One power cycle.
- After the power cycle: blocks DmaFIFO_0, Radio_0, Radio_1, DDC_0, pfbquad_0; FPGA 36.0;
  `v61/host/tools/v61_image_id 192.168.10.2 1` -> pfbquad_0 RB_VERSION 5636000400000002 = v6.1, INST_ID 0, FFT_MAX 4.
- Workstation side: `eno2` (igb 1 GbE), NetworkManager profile `usrp2942` = 192.168.10.1/24; the old `direct-link`
  profile (10.10.10.2, grabbed any free port) has autoconnect off.
- NOT yet done: a host stream test (`rx_channelize_v6 --lanes 0 --addr 192.168.10.2`, 1 GbE: <= ~12 MS/s lane BW).

## Rebuild / reflash
```
bash radar_detector/top/scripts/run_top_check_1lane.sh      # elaboration gate (~5 min)
bash radar_detector/image/scripts/launch.sh                 # full image build + verification (~1 h)
bash radar_detector/image/scripts/flash_1lane.sh            # flash over eno2, then power-cycle, then: ... probe
```
`image/record/scripts_used/` are the copies the build ran with (they still name the old folder `v6/rtl/v61_1lane`).

# MAIN_APP_V6 naming = the FPGA's names (2026-12-03)

HemP 2026-12-03: "channels -> channelizers / lanes, subchannels -> channels ... naming should be according to my FPGA terms".
Since then every current document, file, interface and the code use the FPGA's words. Dated logs and reports
(docs/WORK_LOG.md, results/, run_logs/, the hardware test records) are kept as they were written and still say CH1..CH4.

## The two words

| word | what it is in the v6 FPGA | numbers |
|---|---|---|
| **lane** (= one channelizer) | Radio -> DDC -> resampler -> 1:4 PFB channelizer (`pfbquad_<lane>`) -> activity gate -> 10 GbE | lane 0..3 |
| **channel** | one of the 4 outputs of a lane's channelizer: ch0 = LO, ch1 = LO + BW/4, ch2 = band edge (+-BW/2), ch3 = LO - BW/4; each BW/2 wide | ch0..ch3 |

The core reads channel 0 of every lane (V6Radio, `--v6-decim 2`: lane BW = 4 x the lane's IQ rate to the core).
A frequency channel of a radio system keeps its own name: Wi-Fi ch36, GSM ARFCN 54, a DMR channel, "the requested radio's
channel" in DF (DF/src/df_channel.hpp). Those are RF channels, not FPGA channels.

## Old -> new

| old | new | antenna input | role | module buffer port (unchanged) |
|---|---|---|---|---|
| CH1 | **lane 0** | A/RX1 | Drone | 5301 |
| CH2 | **lane 1** | A/RX2 | Terrestrial + Air/Maritime (+ GNSS module) | 5302 |
| CH4 | **lane 2** | B/RX1 | Radar (no module); DF LO master | 5304 |
| CH3 | **lane 3** | B/RX2 | Cellular DL / IMSI | 5303 |
| "channelizer channel" / "sub-channel" | **channel** | | | |

CH3 and CH4 were crossed against the lanes; with lane numbers the cross is gone everywhere except the port numbers, which
stay where they were so no module moves (lane 2 = 5304, lane 3 = 5303: `mon::lane_port()`).

## What changed on each interface

| interface | old | new |
|---|---|---|
| core options | `--off N` `--disable N` `--module-driven N` `--pin N=band` `--only N=text` (N = 1..4) | same options, N = lane 0..3 |
| core options | `--ch1-rate` `--ch2-rate` `--ch3-rate` `--ch4-rate` `--ch2-gain` `--ch3-module-rate` | `--lane0-rate` `--lane1-rate` `--lane3-rate` `--lane2-rate` `--lane1-gain` `--lane3-module-rate` (the old names are refused with a message, never mapped) |
| `--bands` CSV | `channel,band,gain[,bw]` (1..4) | `lane,band,gain[,bw]` (0..3) |
| module buffer `StreamHello` (20 B) | `uint32_t ch` = 1..4, version 1 | `uint32_t lane` = 0..3, version 2 (same size and layout) |
| feed JSON (5310) | `"nch"`, `"ch"` 1..4 | `"nlanes"`, `"lane"` 0..3; every per-lane array of the status line is in lane order [lane 0, 1, 2, 3] |
| feed control (5310) | `GAIN/PIN/UNPIN/DISABLE/ENABLE <ch 1..4>` | same commands, `<lane 0..3>` |
| plan names | `CH1 Drone` `CH2 Terrestrial` `CH3 Cellular DL` `CH4 Radar` | `Lane 0 Drone` `Lane 1 Terrestrial` `Lane 2 Radar` `Lane 3 Cellular DL` |
| settings file | `config/channels.conf`, keys `chN_enabled/rate/schedule`, `ch3_module_rate` | `config/lanes.conf`, keys `laneL_enabled/rate/schedule`, `lane3_module_rate` (run_all.sh converts an old channels.conf once: ch1->lane0, ch2->lane1, ch3->lane3, ch4->lane2) |
| results CSV | column `ch` | column `lane` |
| DF capture rows, AoA | "channels" (already in lane order) | lanes; AOA config `channel_to_antenna` -> `lane_to_antenna` |
| IMSI | `modules/cellular` (`buffer_streamer`, core buffer 5303) | unchanged names; it is the lane 3 module. `modules/ch4_imsi` is an older copy from before 2026-11-26 (it still reads 5304 = lane 2, the radar): run_all.sh never starts it, so it is left as received, not renamed |

## Where the rename touched untracked parts
`modules/` and `AOA/` are not in this git repository (kept as received, `MANIFEST.sha256`). For the rename they were edited
in place (StreamHello field `lane`, comments / READMEs / log text, AOA `lane_to_antenna` with the old key still accepted), so
`MANIFEST.sha256` no longer matches those 53 files. Their sources before the rename:
`~/MAIN_APP_V6_backup_pre_lane_rename_20261203/modules_AOA_sources.tar.gz` (plus `channels.conf.pre_lane`, `air_gain.csv.pre_lane`).
Built here: `AOA/aoa_bridge` (rebuilt, tests pass). Not rebuilt (built on another PC; Qt6 headers / devroot missing here):
`ops_console` (its binary still speaks the old feed: rebuild before use), `main_ui` (only its menu labels changed, in
`config/main_ui.json`), the modules (only text and an unread struct field changed).

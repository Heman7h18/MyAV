# v6.1 manual bench (2026-12-13)

A Vivado GUI project of the 4-lane bench, with the waveforms already added. Each lane is the real v6.1 RTL: sync lane,
resampler, channelizer core, packet gate (W3 / W4) and raw packer with the channelizer / raw switch. The 4 lanes share
one `v6_sync_ctrl`.

## Open it
```
vivado ~/MyAV/v6/rtl/v61/manual/project/v61_manual.xpr
```
1. Sources window, "Simulation Sources": right-click a set, then "Make Active".
2. Flow Navigator: SIMULATION, then "Run Behavioral Simulation".
3. The waves script `waves61.tcl` adds the signals and runs until the testbench ends. Press "Break" (pause) at any time
   to look at the waves; "Run All" continues.

Speed: about 20-50 clocks per second, so a full scenario takes 1-2 hours. Waves are visible from the start.

| simulation set | what it shows |
|---|---|
| `sim_sw4` | 4 lanes, each its own group (MON). Mode switched 6 times on EVERY lane: toggles 1, 3 and 5 on all 4 lanes in the same clock, toggles 2, 4 and 6 staggered 700 clocks apart; 7,000 clocks between toggles. Lane cadences 2 / 3 / 2 / 4 clocks per sample. |
| `sim_aoa4` | DF group of all 4 lanes, released on one edge. Each lane gets the signal antenna l of the AoA team's array sees (5.8 GHz CW from azimuth 137, horizon). The channel closes in the quiet gap and reopens. Cadences 2 / 3 / 2 / 3. |
| `sim_aoa4m` | Same as `sim_aoa4` with a modulated source. |
| `sim_df4` | The block 6 DF test on 4 lanes, identical input on every lane (short run). |

## What to look at (per lane, in `waves61.tcl` order)
- `RELEASE`: in a DF set, one pulse on the SAME clock on all 4 lanes.
- `mode request` / `mode ACTIVE`: ACTIVE follows the request only at a packet boundary. A packet is never cut.
- `detector mask`: the open channels.
- `out data`: the packet words.
  - W0 `A6xx0000` = channelizer, `A7xx0000` = raw (xx = lane).
  - W1 = LO / 2.
  - W2 = channel slots (`FEFFFFFF` = raw).
  - **W3 = frame index** (raw: sample index).
  - W4 = dBFS codes (dBFS = -code / 2).

## Read the packets as a table
```
python3 ~/MyAV/v6/rtl/v61/manual/pkt_table61.py ~/MyAV/v6/rtl/v61/manual/scn/sw4
python3 ~/MyAV/v6/rtl/v61/manual/pkt_table61.py ~/MyAV/v6/rtl/v61/manual/scn/aoa4
```
It prints:
- every packet per lane;
- one table lined up by W3: which lanes sent each frame index, and whether their payloads are bit-identical;
- the mode switches per lane.

For a block 9 system run, add `--sys` (the logs then carry the clock).

## The automatic versions (same scenarios, batch, with pass / fail)
- `bash ~/MyAV/v6/rtl/v61/scripts/run_proof61.sh`: sw4, sw4c, aoa4, aoa4s, aoa4m, then `aoa/aoa_proof.py`. The
  checker runs THE AoA TEAM's MUSIC (MAIN_APP_V6 aoa_engine) on channel 0 rebuilt by W3, with negative controls:
  1. lane 2 one frame late;
  2. lanes lined up by packet arrival order;
  3. today's cross-correlation alignment.
- `bash ~/MyAV/v6/rtl/v61/sys/scripts/run_mode4.sh`: the full system bench (Ettus radio cores, DDCs, crossbar, 4
  wrappers).
  1. SR_MODE switched on all 4 lanes while streaming.
  2. A DF group of 4 lanes with raw requested on every lane. Raw must be refused, and W3 must be equal on all 4 lanes.

The project is never overwritten: `create_manual61.sh` refuses if `project/` exists.

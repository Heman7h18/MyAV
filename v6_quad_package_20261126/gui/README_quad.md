# v6 4-lane operator GUI (`quad_v6_operator`) -- 2026-11-25

One window for `rx_channelize_v6` on the NI 2945 (two TwinRX: lanes 0,1 on Radio_0, lanes 2,3 on Radio_1) with two
10 GbE links: 4 lanes x 1:4 PFB, per-lane status, per-link load, start proof, controls, ONE channel viewer.
GNU Radio 3.10.12, **system python, no conda**. **Offline-tested only (fake host); not yet run against the real host.**
The 2-lane window (`chan4_v6_operator`, README.md) is unchanged and still works.

## Run (host first)

Terminal 1 (rfnoc3 env), 4 lanes on two links (lanes alternate links in `--lanes` order: lane 0 -> A, 1 -> B, 2 -> A, 3 -> B):
```
cd ~/MyAV && source ~/miniforge3/etc/profile.d/conda.sh && conda activate rfnoc3
./v6/host/rx_channelize_v6 --lanes 0,1,2,3 --addr 192.168.40.2 --addr2 192.168.30.2 \
    --bw 1e6 --freq 2.4e9 --gain 30 --thr-db 9
```
Terminal 2 (a NEW terminal, no conda), with the SAME start values as the host:
```
cd ~/MyAV && /usr/bin/python3 v6/grc/quad_v6_operator.py --lanes 0,1,2,3 --lo-mhz 2400 --bw-msps 1 --gain-db 30 --thr-db 9
```
- Host `--mode mon` -> add `--mode mon`. Per-lane host values (`--freq a,b,c,d`) -> give the same lists in MHz / MS/s in
  the same `--lanes` order: `--lo-mhz 2400,2410,2420,2430 --bw-msps 1,1,2,2`.
- Host with fewer lanes (e.g. `--lanes 0,2`) -> the same `--lanes 0,2` here; the other rows say "not in --lanes".
- Host `--zfmt sc16` -> `--zfmt sc16`. Other ports -> `--meta`, `--ctl`, `--zbase`. One link only (no `--addr2`):
  every lane reports link A; the B row stays "-".

## What each row shows

| row | content |
|---|---|
| Lane 0 .. Lane 3 | one row per lane from its S line (1 / s): link A / B the lane's data really uses (`link=`), run / STOPPED, the host's second counter `t=` (it advances every second: a frozen row is visible), LO, BW, Gb/s, open % per channel, restarts, seq gaps, host drops, UHD overflows. No S line for 3 s -> **SILENT n s** (the other rows keep updating). A lane the host sends but the GUI's `--lanes` does not list is shown with "(not in GUI --lanes)" |
| Links | per link: sum of the lanes' Gb/s (`gbps=` grouped by `link=`) and % of 10 Gb/s, which lanes; total; silent lanes are named and NOT counted |
| Start | DF: the last start: proof PASS / FAIL, lanes whose first sample is T+1, failing lanes with the host's reasons, same release edge, first-sample spread in clk, slack. MON: each lane's latest start, compact, a FAIL first |
| Alerts | silent lanes first, then per lane: seq gaps, overflows, host drops, rejected, restarts, proof fails, LO mismatch, late, fragments, record fails, NEW RB_FAULT bits, host LO / BW != GUI; then host ERR replies, host E lines (last 3, 60 s), local refusals, DF / MON mismatch between host and GUI |
| Last | last command and the host's reply |
| Viewer | the viewed (lane, channel): power dBFS, MS/s arriving = % of the host's channel rate, how much is shown |
| controls | Viewer lane / channel / **View**; LO / BW **all lanes** (DF only); gain 0 .. 93 dB (every lane; TwinRX 0 .. 93, UBX clips at 31.5); threshold 0 .. 24 dB; START / RESTART; STOP; LO / BW **per lane** (MON only) |
| tab Activity | 16 bars = open % per lane x channel (what the FPGA detector opened, from the S lines), a 30 s raster per lane, link A / B load in % of 10 Gb/s |
| tab Channel | spectrum, waterfall, I/Q of the ONE viewed channel; axes follow that lane's LO / BW as the host reports them |

Channels per lane: ch0 = LO, ch1 = LO + BW/4, ch2 = LO +/- BW/2 (band edge), ch3 = LO - BW/4; each BW/4 wide, sampled at
BW/2. ch2's spectrum is drawn centred on LO + BW/2 (its upper half is really the bottom band edge).

**View (off at start):** ticked = the GUI subscribes the selected (lane, channel) and the host converts and sends it at
full rate (BW/2 x 8 bytes per second: 320 MB/s at 80 MS/s). **Keep it off in throughput tests.** Only ONE channel is
ever subscribed; changing lane or channel moves that one subscription. Everything else costs the host nothing.

Nothing is sent to the host until a control changes (also a focus change without an edit sends nothing).
DF: only "all lanes" LO / BW are sent (`freq <Hz>`, `bw <S/s>`, no lane number); per-lane entries are refused here.
MON: only per-lane entries are sent (`freq <Hz> <lane>`, `bw <S/s> <lane>`); "all lanes" is refused here, so a stale
field can never retune every lane. Gain is sent as `gain <dB>` (every lane). Changing LO / BW restarts the lane(s)
(coherent start, new proof). The host does not report gain / threshold back: pass the host's values at start.

## Files

| file | what |
|---|---|
| `build_quad_v6_operator.py` | generates the .grc (templates from the v5 GRC; reads `v6_link4_epy.py` and the 2-lane `v6_chan_src_epy.py` unchanged). Refuses to overwrite an existing .grc unless `V6_GRC_OVERWRITE=1` |
| `v6_link4_epy.py` | host link for 4 lanes / 2 links: metadata SUB, control REQ, rows, link totals, proof, alerts, open % + link-load vectors |
| `quad_v6_operator.grc` / `.py` / `_v6link.py` / `_src.py` | generated (`/usr/bin/grcc v6/grc/quad_v6_operator.grc -o v6/grc`) |
| `test_quad_v6_gui.py` | offline gate: fake 4-lane / 2-link host on ports 6690 / 6691 / 6700..6715 (never the real host's 5590 / 5591 / 5600..), `/usr/bin/python3 v6/grc/test_quad_v6_gui.py` |

## Evidence

- `test_quad_v6_gui.py`: **61 / 61 PASS** (3 runs), no Qt cross-thread warnings. Covers: nothing sent at construction /
  start, no subscription with View off; 4 status rows; per-link totals checked against the test's own table; link-load
  and open % vectors; DF proof for 4 lanes; ONE viewer subscription moving with lane / channel, axes follow the host;
  exact DF commands, gain 0 / 93 sent, 93.5 refused, per-lane refused in DF, BW range, host ERR -> alert + retry,
  START / STOP; a lane whose S lines stop: flagged in row / alerts / link totals while lanes 0..2 keep updating and the
  viewer keeps streaming; visibility at 1366 / 1920 px with worst-case texts, no horizontal scroll; MON window (second
  instance): per-lane start values from a list, per-lane commands, "all lanes" refused, per-lane proofs (FAIL first),
  viewer axis follows the selected lane's LO; lane not in GUI --lanes; no host. **Negative controls:** a wrong fake
  gbps and a wrong fake `link=` are caught by the link-total check, a wrong fake LO raises the alert, an over-long label
  is reported hidden. The 2-lane gate `test_v6_gui.py` still 46 / 46.
- Not tested: the real host / real 2945, real rates above 1 MS/s into the GUI, a real display (only Qt offscreen).

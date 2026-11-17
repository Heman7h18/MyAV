# v6 operator GUI (`chan4_v6_operator`) -- 2026-11-17

The v6 counterpart of v5's `chan16_v5_operator_indiv`: one window for `rx_channelize_v6` (2 lanes x 1:4 PFB).
GNU Radio 3.10.12, **system python, no conda**. Offline-tested only (fake host); not yet run against the real host.

## Run (host first)

Terminal 1 (rfnoc3 env), e.g.:
```
cd ~/MyAV && source ~/miniforge3/etc/profile.d/conda.sh && conda activate rfnoc3
./v6/host/rx_channelize_v6 --lanes 0,2 --bw 1e6 --freq 2.4e9 --gain 0 --devargs recv_buff_size=100000000
```
Terminal 2 (a NEW terminal, no conda), with the SAME start values as the host:
```
cd ~/MyAV && /usr/bin/python3 v6/grc/chan4_v6_operator.py --lo-mhz 2400 --bw-msps 1 --gain-db 0 --thr-db 9
```
- Host `--mode mon` -> add `--mode mon`. Host `--lanes 0` (one lane) -> add `--lane-b -1`.
- Host `--zfmt sc16` -> add `--zfmt sc16`. Other ports -> `--meta`, `--ctl`, `--zbase`.

## What it shows / does

| row | content |
|---|---|
| Host | per lane: run / STOPPED, LO, BW, Gb/s, open-channel mask (host S lines, 1 / s) |
| Start | last start: proof PASS / FAIL, each lane's first sample (T+1 = proven), same release edge, clk apart, slack. MON: each lane's own start, a FAIL first |
| Alerts | lane errors first (seq gaps, overflows, host drops, rejected, restarts, proof fails, LO mismatch, NEW RB_FAULT bits, host LO / BW != GUI), then host ERR replies, host E lines, local refusals |
| Last | last command and the host's reply |
| Lane A / B | selected channel: power dBFS, MS/s arriving = % of the host's channel rate, how much the displays show |
| controls | LO A / BW A (DF: all lanes), LO B / BW B (MON only), gain (all lanes), threshold, START / RESTART, STOP, channel per lane, **View A / View B** |
| tab Activity | per channel open % (what the FPGA detector opened, from the S lines) + 30 s raster |
| tab Channel | spectrum, waterfall, I/Q of the selected channel |

Channels per lane: ch0 = LO, ch1 = LO + BW/4, ch2 = LO +/- BW/2 (band edge), ch3 = LO - BW/4; each BW/4 wide, sampled at
BW/2. The axes follow the LO / BW the host reports. ch2's spectrum is drawn centred on LO + BW/2: its upper half is
really the bottom band edge (LO - BW/2 ...).

**View A / B (off at start):** ticked = the GUI subscribes the selected channel and the host then converts and sends it
at full rate (BW/2 samples/s x 8 bytes: 320 MB/s at 80 MS/s). **Leave both off during throughput tests**; everything
else in the window costs the host nothing. The rate cap (`--max-rate`, 4 MS/s) only protects the GUI, not the host.

Nothing is sent to the host until a control changes. Changing LO / BW restarts the lanes (coherent start, new proof).
The host does not report gain / threshold back: the GUI starts with `--gain-db` / `--thr-db`, so pass the host's values.

## Files

| file | what |
|---|---|
| `build_chan4_v6_operator.py` | generates the .grc (templates from the v5 GRC). Refuses to overwrite an existing .grc unless `V6_GRC_OVERWRITE=1` (HemP may have edited it in GRC) |
| `v6_link_epy.py` | host link: metadata SUB, control REQ, status / start / alert lines, open % vectors |
| `v6_chan_src_epy.py` | channel source: one (lane, channel) subscription, only while View is ticked |
| `chan4_v6_operator.grc` / `.py` / `_*.py` | generated (`/usr/bin/grcc v6/grc/chan4_v6_operator.grc -o v6/grc`) |
| `test_v6_gui.py` | offline gate: fake host on ports 6590 / 6591 / 6600+ (never the real host's), `/usr/bin/python3 v6/grc/test_v6_gui.py` |
| `screenshots/` | the window against the fake host |

## Evidence and review

- `test_v6_gui.py`: **46 / 46 PASS**, repeated runs, 0 Qt cross-thread warnings. Covers: nothing sent at start, View
  off = no subscription, subscription follows channel / View, exact host commands (DF / MON), local refusals, host ERR
  -> alert + retry, NOT SENT with no host, start proof (DF and MON per lane), alerts, RB_FAULT baseline, single lane,
  displays follow host LO / BW, full rate at 0.5 / 1 MS/s, rate cap, sc16, fc32 / sc16 mismatch, visibility at 1366 /
  1920 px incl. worst-case labels + negative control, no horizontal scroll, host silence, fast stop().
- Found while testing: probe threads changing the spectrum axes from outside the Qt thread (segfault) -> a Qt timer
  does it; GNU Radio's Qt vector / number sinks draw nothing at a few items/s (likely also v5's "power bars freeze",
  2026-10-15) -> the link repeats each value 4000 / s; a source returning 0 is called only ~10 / s -> it waits up to 100 ms.
- Fresh-context review (single model; cross-model skipped, HemP's preference): 1 blocker (GUI subscribed a channel per
  lane at start = full-rate load on the host) -> View boxes, off by default; should-fix acted on: sc16 decoded only when
  kept + format check, `--gain-db` / `--thr-db`, host ERR in Alerts and retry, single lane, MON proof per lane, RB_FAULT
  new bits only, REQ socket recovery, rate shown against the host's rate; minor acted on: T-line reasons, t_rel check,
  last 3 E lines, QMAX, 2nd press message, closed channel = "zeros". Not changed: refused entries keep their text
  (the alert says so); a NO REPLY after 20 s may still have been applied (the message says so); ch2 axis (above).
- Not tested: the real host, real rates above 1 MS/s into the GUI, a real display (only Qt offscreen).

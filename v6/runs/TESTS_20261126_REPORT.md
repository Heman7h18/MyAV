# Hardware tests 2026-11-26 -- NI 2945 (31082D8), v6 image, dual 10 GbE

Written 2026-12-02 from the host run logs `v6/runs/rx_v6_20261126_*.log` (30 logs, 07:16 - 12:23), parsed by
script (per-run SUMMARY lines, per-second link totals, G / T start lines, META E lines). No hardware test has run
since 2026-11-26 12:23. All runs: LO 446.106 MHz, gain 60 dB, threshold 6 dB, `--oversubscribe`, HackRF noise hopped
over the band (taskset 0,16), quad GUI open. 72 MS/s all four channels open = 413.8k pkt/s = 4.89 Gb/s per lane.
Total moved: 31.0 TB.

## 1. One link at a time (2 lanes x 72 MS/s = 98 % of one 10 GbE)

| time | link | lanes | length | result |
|---|---|---|---|---|
| 07:16 | B (30.2) | 0, 2 | 47 s | PASS, 9.79 Gb/s mean, 0 loss (queue clash warned: lanes 0+2 on IRQ CPU 24) |
| 07:17 | B | 0, 2 | 229 s | **lost packets: 925k sequence gaps per lane**, link only 8.5 of 9.8 Gb/s; both lanes on one NIC queue (IRQ CPU 18); stopped by hand, no verdict |
| 07:31 / 07:43 / 07:44 | B | 0, 2 / 1, 3 / 0, 2 | 8 - 10 s each | PASS, 9.77 - 9.80 Gb/s, 0 loss |
| 07:31 / 07:43 | A (40.2) | 0, 2 / 1, 3 | 6 - 10 s | PASS, 9.76 - 9.81 Gb/s, 0 loss |
| 07:35 | A | 1, 3 | 223 s | PASS, 0 loss (lane 1 ch0 never opened: 8.56 Gb/s at the end) |
| 07:39 | A | 0, 2 | 177 s | PASS, 0 loss, 9.79 Gb/s = 98 % at the end |
| 07:45 | B | 1, 2 | 46 s | PASS, 9.79 Gb/s, 0 loss |

Each link alone carries 98 % with 0 loss as long as the two lanes land on different NIC queues.

## 2. Both links, 4 lanes x 72 MS/s (2 x 98 %)

| time | host | length | result |
|---|---|---|---|
| 07:47 | old binary, no CPU placement | 52 s | FAIL: lanes 0 + 1 died once each (radio overflow), restarted |
| 07:48 | same | 226 s | FAIL: 15 deaths, 2.44 M host-ring drops, 532 sequence gaps, 1 start proof FAIL; peak 17.65 Gb/s |
| 08:14 | same + **`taskset -c 9-15,25-31`** | 62 min | **19.78 Gb/s max, >= 19 Gb/s in 3,122 of 3,720 s**, 8.7 TB; 0 drops; **1 death** (lane 3 at t = 3,190 s, restarted 1 s later, 3 gaps); 4 BW / start changes by hand, all proof PASS -> verdict FAIL (the one death) |
| **09:18** | **`--net-cpus avoid` built into the host, no taskset** | **68 min** | **PASS: 19.57 Gb/s mean, every one of 4,095 s >= 19 Gb/s (2 x 98 %), 10.1 TB, 0 deaths / gaps / drops / overflows / restarts** |
| 11:35 | built-in placement | 28 min | FAIL: link B lanes 1 + 3 hashed to one NIC queue (IRQ CPU 22) -> **15.0 M sequence gaps each** (16.6 Gb/s instead of 19.6); link A lanes 0 + 2 clean |

- **The CPU-placement fix is proven on hardware**: the 09:18 run is the best result so far (68 min at 2 x 98 %,
  zero loss). The taskset run allowed CPU 9 (link A's 9th interrupt CPU) and its twin 25; the built-in rule leaves
  both out. That this explains the taskset run's single death is my inference, not proven.
- **The NIC queue collision (11:35) is what the queue retry fixes** -- see section 3.

## 3. Queue retry (`--queue-check retry`, binary 11:51)

| start | tries (re-exec, same pid) | then |
|---|---|---|
| 12:03 (pid 863147) | 3 clashes (0+1, 2+3, 0+3), 4th placement clean | log ends at device open (stopped; cause not logged) |
| 12:05 (pid 863558) | 3 clashes, 4th clean | ran 644 s, PASS (section 4) |
| 12:17 (pid 864154) | 5 clashes, 6th clean | ran 323 s, **PASS, 0 loss**, 15.9 Gb/s max |

The retry works: every attempt that started streaming had each lane on its own queue. It needed up to 6 tries (5 s each), and the limit is 8.

## 4. DF / MON switch and BW changes (GUI, HackRF on)

- **10:29 run, 65 min, PASS** (binary 09:09: mode command + net-cpus, before the BW 51 fix): 27 group starts
  (2 mode -> MON, 9 BW, 9 start), BW 1 / 20 / 40 / 50 / 72 / 80 MS/s per lane in MON, every start proof PASS,
  0 loss on all 4 lanes, 6.8 TB.
- **12:05 run, 644 s, PASS** (final binary 11:51): **51 group starts -- 11 mode switches (5 x DF, 6 x MON), 10 BW,
  11 start -- every start proof PASS, 0 deaths / gaps / drops on all 4 lanes**. BWs used: 10, 20, 40, 50, 51, 72,
  80 MS/s.
- **BW 51 on hardware (lane 2, MON):** step f5f5f5f6 (r 0.510, above 2^31), start proof `bad=-` twice, the host's NOTE
  line printed; ch2 open streamed **25.50 M words/s = exactly BW/2** at 73k pkt/s, 0 gaps. So the FPGA resampler runs
  at the right rate with a step above 2^31. **Not measured: spectral quality** (alias rejection / ripple) on hardware
  or in RTL simulation. BW 60 was not tried.

## 5. What is now proven vs still open

Proven on hardware 2026-11-26: built-in CPU placement (68 min, 2 x 98 %, 0 loss); queue retry; DF / MON switch
(13 switches, 0 proof failures); per-lane BW in MON incl. 72 + 72 and 80; BW 51 start + rate.

Still open: RTL / spectral check of the resampler at r < 2/3; BW 60 on hardware; a run longer than 68 min at
2 x 98 %; why the 12:03 retry attempt stopped at device open; PDF report of the 11-25 Q1 / Q2 worst case.

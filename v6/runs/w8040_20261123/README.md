# 2026-11-23 -- worst case on BOTH lanes: lane 0 BW 80 + lane 2 BW 40, LO 446.106 MHz, all 4 channels of both lanes

PC: Xeon Silver 4216, **untuned** (rebooted 11-22: rmem_max 32 MB, NIC ring 2048, backlog 1000, RPS off, schedutil;
`pc_state.txt`). B210 on USB 3 + 6 V. v6 image b3fc398a re-flashed this morning (stock compat-38 image found again).
Plan rev 2 after a fresh-context review (thr is clamped >= 6 dB in the RTL and a steady tone becomes its own floor, so
"all open" is held by keying). Scripts: `start.sh` (host + sampler + GUI), `phases.sh`, `sampler.py` (10 ms sockets /
softnet, 100 ms NIC), `analyze.py` -> `analysis.txt`. Every host line carries a wall-clock epoch.

## Main run (`host.log`) -- MON, --bw 80e6,40e6, B210 4-tone comb at LO -10 / -5 / +15 / +30 MHz
| phase | lane 0 (BW 80, DDC 100 MS/s x r 0.8) | lane 2 (BW 40, DDC 40 MS/s x r 1) |
|---|---|---|
| P0 idle, thr 9 (55 s) | 0 pkt/s | 57k pkt/s: background opens one channel at thr 9 |
| PA bursts 1.5/1.5 s (79 s) | running 35 s, 18 deaths, max 346k pkt/s | running 65 s, 1 death, up to 244k pkt/s |
| PB bursts 0.25/0.25 s (52 s) | running 9 s, 9 deaths | running 14 s, 0 deaths |
VERDICT FAIL: lane 0 28 deaths, lane 2 2; both lanes never fully open in the same second; restarts held 15 times
(10 per 60 s budget shared by both lanes).

**Packet loss = the PC's receive side, one core.**
- NIC InDroppedDma +2,508,496 of 24.77M packets on the wire (~10 %).
- All 22.26M delivered packets came in on ONE RX queue (Queue[1]) and ONE core's softirq (softnet CPU 2: 22,230,927,
  589 squeezes). The two lanes come from one source IP, so they hash to the same queue: nearly identical seq-gap counts
  on both lanes every second (shared drop bursts).
- Kernel socket drops (UdpRcvbufErrors) +7,491 only.
- The link is not the limit: max 6.37 Gb/s received (~64 %).
- PAUSE frames are not a path: the PC's NIC has RX/TX pause on, but the X310 MAC (`xge_mac`) only flags a received
  PAUSE frame; its TX path has no pause logic.

## Discriminating single-lane runs (lane 0 alone, ONE tone in ch1, bursts 1.5/1.5 s, thr 18)
| run | BW | lane config | load | deaths in ~72 s |
|---|---|---|---|---|
| x1 | 80 | DDC N 2 = 100 MS/s x r 0.8 | ~115k pkt/s (ch1); 2-3 ch at each onset | **12** |
| x2 | 66.67 | DDC N 2 = 100 MS/s x r 0.667 (host rounding: not N 3) | ~96k pkt/s | **6** (+1 proof fail) |
| x3 | 50 | DDC N 4 = 50 MS/s x r 1.0 | ~70k pkt/s | **0** (145 seq gaps) |

**Lane deaths follow the lane configuration, not the packet rate.**
- x1 has half the packet rate of the main run's lane 2 (all 4 open at 233k pkt/s, 2 deaths), yet died 12 times.
- One x1 death had no NIC or socket drops in the 500 ms before it.
- Every death is `eob_seen fifo_full_seen gate_closed`: the 2048-sample hold FIFO is full, so the radio overflowed.
- Leading candidate, not proven: the lane path with a 100 MS/s DDC output and resampling (r < 1) cannot absorb a
  hard switch-on. The BW 80 onsets also opened the spectral neighbours (mask 7); the BW 50 onsets did not (mask 2).
  This is the same 100 MS/s resampler / PFB input rate that 11-21 blamed for BW 100.
- Not separated yet: resampler input acceptance, PFB, or gate backlog_hold.

## Corrections from the review of my first conclusions
- "Lane 2 died while lane 0 stormed": wrong. Lane 0 was stopped before both lane 2 deaths.
- "The ring is the root cause": wrong. It is one queue on one core; a bigger ring only absorbs bursts.
- "UHD's receive thread is the limit": not shown. 98 % was a single sample, and socket drops are 0.3 % of NIC drops.
- "Deaths coincide with host loss": no evidence. Host-side drops were present in 28 of 30 half-second windows anyway.

## Notes
- `start.sh` slip: `pgrep -x rx_channelize_v6` (16 characters) found nothing (the 15-character comm limit);
  fixed to `pgrep -f`. The GUI and samplers were started by hand. The GUI needed the Xwayland auth file
  (`XAUTHORITY=/run/user/1000/.mutter-Xwaylandauth.*`, `QT_QPA_PLATFORM=xcb`).
- `phases.sh` ended on `S: unbound`. The final counters were taken by hand right after.

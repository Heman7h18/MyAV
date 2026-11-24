# 2026-11-21 afternoon -- worst case: all 4 channels open (B210 two-tone comb + threshold 0 dB). Workstation (Xeon 4216)

Signal: `v6/tools/b210_tx.py --mode tone --comb -BW/4,+BW/4 --freq LO+BW/8 --rate 50e6 --lo-offset 0 --burst 3`
(tones on the ch3/ch0 and ch1/ch2 boundaries; new `--comb` + interpolation-1 path). B210 underflows ~370-660/s at
50 MS/s and ran on this PC (CPU load), so its keying was NOT clean (a65: mask 9 for 20 s; a50: 25 s nothing).
`thr0_*`: no B210, `--thr-db 0` = every channel open on noise from the start.

| run | lanes / BW | state | result |
|---|---|---|---|
| a40, b40 | 1 and 2 x BW 40, all 4 open | 230k pkt/s per lane, ~41 lane-s all-open | 0 deaths, 0 kernel drops (short exposure) |
| a50 t=36-47 | 1 x 50, all 4 open | 287.9k pkt/s steady 12 s | clean; died at the next transition |
| thr0_65 | 1 x 65, all 4 open | 374.5k pkt/s steady 14 s, 0 gaps | deaths when open% dipped to 93-95 % |
| thr0_80 | 1 x 80, 3 open | 345.7k pkt/s steady 27 s, 0 gaps | t=31: host fell behind, then 10 s of ~20 seq gaps/s (135,845 kernel drops, lane alive), then death |
| a80, s80 | 1 x 80 | first opening | death ~50 ms after the FIRST opening at 5 % open (socket cannot be full) |
| tl65 | 1 x 65 | B210 bursts | 8 deaths ~1.0-1.3 s apart; kernel drop bursts within ~16-77 ms of each (60 ms / 100 ms sampling: order not decidable) |
| pin65 | 1 x 65, host on CPUs 12-15,28-31 | | 9 vs 9 deaths: no effect (IRQ / RPS not moved, HT siblings shared) |

Findings (after fresh-context review, which withdrew the first claim "fixed per-lane packet-rate ceiling ~250-290k"):
1. Steady all-open is sustainable for tens of seconds up to 375k pkt/s per lane on this PC.
2. Failures start at TRANSITIONS: first opening, channels flickering, and every automatic restart (detector reset =
   a 4-channel switch-on) -> death cascades ~1 s apart.
3. Once the host falls behind at >= ~330k pkt/s it does not catch up (thr0_80: 4 % loss for 10 s). Hypothesis, not
   proven: reading from a full 200 MB socket is slower than from an empty, cache-hot one.
4. Two loss modes: packet loss with the lane alive (seq gaps) and lane death (hold FIFO full -> radio overflow).
5. NOT explained: death within ~50 ms of the first opening (a80, s80). Candidate: FPGA-internal at a simultaneous
   4-channel onset (gate backlog_hold at 448 of 1024 words, `v6_chan_pkt_gate.v:262-267` -> gate_hold ->
   `v6_sync_lane.v:249`), or UHD flow-control credit at burst start. Needs an RTL sim of the onset + host timing.

# DF hardware verification 2026-12-11 (2945 31082D8, link A only, all 4 lanes channelizer)

## Setup
- USRP found on a stock HG image -> re-flashed v6 b3fc398a (flash.log), power cycle by HemP; probe_after_flash.txt: XG, 36.0, DDC_0..3, pfbquad_0..3.
- PC: second AQC113 (enp180s0, was 0000:b4:00.0 behind root port b2:02.0, x4) NOT enumerated this boot (root port b2:02.0 absent too).
  Previous boot (12-09 12:35 .. 12-10 17:45) had enp180s0 but not enp101s0. -> card not seated / not trained at POST; needs power-off + reseat.
- Host by hand: rx_channelize_v6 --mainapp --lanes 0,1,2,3 --mode mon --addr 192.168.40.2 --queue-check warn, gain 30, thr 9.
- HackRF: hackrf_burst.py --freq 2437e6 --bw 4e6 --rate 10e6 --on 0.25 --off 0.25 --vga 30 --level 0.3, through 1:4 divider into all 4 inputs.
  ch0 dBFS at VGA 30: L0 -53.3, L1 -39.8, L2 -43.4, L3 -45.2 (L0 ~13 dB weaker: same leg as 11-25).

## Results
- MON start: 4 lanes proof PASS. Host runs ended VERDICT PASS (0 gaps / ovf / drops), host_A1.log and host_A.log.
- Host `mode df`: 175 ms (7 more round trips), one group lanes=f, vita_first == T on all 4, t_rel equal, port_skew 222-235, proof PASS (20/20 in df_probe).
  `mode mon` ~300 ms. S lines: mode=df lo_share=1, same lo / bw / n.
- df_probe 2437/2438 MHz x 10, DF bw 5 MHz (lane BW 20, ch0 10 MS/s), gain 30, n 262144 (df_probe_2.log):
  - 2437 MHz, 9 of 10 captures (each after an LO relock at 2438): phase vs L2  L0 37.1..37.8, L1 -11.5..-11.2, L3 159.2..159.7 deg,
    coherence 0.98 / 0.99 / 1.00 -> shared LO coherent, spread <= 0.7 deg.
  - 2437 tune 8: lane 2 lag 260120 > window -> zeros (lane gates open at different times; correlation-alignment limit).
  - 2438 MHz: 10 of 10 captures "0 samples delivered" on every lane, although the FPGA streamed (mask 9 = ch0 + ch3, 100 % open).
- df_probe_1.log: aborted before DF: df_probe's V6Options decim 2 asked lane 0 BW 80 -> host refused, link budget 9.51 > 9.0 Gb/s on one link (setup error).

## Bug found (core, NOT fixed yet: needs HemP's go)
- After the DF restart ch3 opened before ch0; the host pads closed ch0 with zero samples while another channel of the lane is open
  (measured: 4,472,086 zero samples = 0.45 s on lanes 0 and 2, from +0.21 s after `mode df 2438e6`; runs_2438e6_*.txt).
- V6Radio reader (MAIN_APP_V6/cpp/src/sched/v6_radio.cpp:523-531) stores them in df_buf up to want + 65536 samples; then no room is left,
  first_nz finds nothing -> "delivered 0 of 524288".
- Proposed fix: per lane flag df_nz; while no non-zero sample has been stored, skip the leading zeros of each message (zeros after the first
  real sample are kept: time-aligned padding). Reset at df_capture start (:322) and at a gap reset (:527).

## Next
1. PC power-off, reseat the second AQC113 (link B / USRP SFP+ port 0), boot, check enp180s0.
2. Core fix (HemP's go) -> rebuild mon_scheduler + df_probe -> repeat the 20-tune df_probe (pass: 20/20 captured, stable phases at both CFs).
3. Full chain: lanes.conf channelizer in MON, df_send_request -> df_gate -> approve -> scan / track (aoa_bridge flowtest) -> exit.

## 08:37 reboot after HemP reseated the card: both NICs back
- lspci 65:00.0 + b4:00.0 (root port b2:02.0 back), both 10 Gb/s carrier, ping 40.2 + 30.2 OK, ring 8184 / IRQ / RPS by 90-v6-net,
  governor performance, USRP still XG (31082D8). Cause = card seating (root port absent at POST), not kernel -48 / USRP image.

## 09:00 core fix applied (HemP's go): DF capture skips leading zeros (v6_radio.cpp reader, backup .bak_pre_dfzeros_20261211)
- df_probe_3 (both links, HackRF at 2437.0): 2438 now 10/10 captured (was 0/10); 2437 6/10 ("lane 2 no sharp peak").
- Cause of the 2437 failures: HackRF LO leakage (CW) exactly at DC on top of the receivers' DC offset -> flat correlation.
  df_probe_4 with the HackRF at 2437.5 MHz: 20/20 captured; phase vs L2 per CF spread <= 0.4 deg over 20 relocks
  (2437: L0 -141.3..-141.7, L1 169.4..169.6, L3 160.4..160.6; 2438: L0 -139.9..-140.3, L1 170.8..171.1, L3 160.1..160.6).
- Host restart (session 1 -> 2): L0 and L1 vs L2 moved by -178.7 / +180.8 deg, L3 +0.7 -> board A vs board B 180 deg ambiguity at
  every new UHD session: DF calibration is lost at a host restart (confirms run_all.sh comment).
- Improvement candidate (not done): v6_align should remove each lane's mean before correlating (a target carrier sits at DC).
- (cap4.py results discarded: the scratchpad was cleared by the reboot, its mode-switch helper was missing.)

## 09:04 full chain, run_all.sh, all lanes channelizer (lanes.conf backup .bak_pre_dfchan_20261211; lane 2 100 MS/s raw -> 20e6)
- AOA_BRIDGE_CFG=flowtest; df_send_request --cf 2437e6 --src DRONE -> df_gate #1 WAITING -> approve 1 (control port 5812) at 09:04:45.519
- DF ACTIVE + MONITORING PAUSED 45.548; host: mode df, ONE group lanes=f proof PASS port_skew 219; first frame IQ 47.730 (+2.2 s);
  3 scan frames 2 s apart; P3 50.662: 2 sources; first AZ 51.670 (+6.15 s after approve); 17 P4 answers (S1 AZ 345, S2 AZ 142-143, EL 90:
  UNCALIBRATED flowtest, cabled divider = no real direction); 4 track looks in the HackRF off gaps -> NO SIGNAL (-59/-61 vs scan -36 dB),
  not sent to the AoA (2 of them also refused by v6_align: only the HackRF LO leakage CW present = correct);
  09:05:11.368 cycle end after 10 track answers -> mode mon, every lane restarted proof PASS, MONITORING RESUMED. 0 proof fails.

## 09:33 D3 + lane BWs applied (MAIN_APP_V6 b9c1639), restart-core
- lanes.conf BW 80 / 0.8 / 10 / 80 MHz (rates 40e6 / 4e5 / 5e6 / 40e6), all start proofs PASS, core delivers 40 / 0.4 / 5 / 40 MS/s.
- df_scheduler.cfg request_track_answers 0, request_max_s 86400. HW: request 2 tracked 23 answers in 35 s (past the old 10),
  End via df_gate 09:34:24 -> "no requester left" -> MONITORING RESUMED the same second.

## 10:00-10:12 LO-share proof (host) + D2 (df_gate)
- Host (MyAV v6/host/rx_channelize_v6.cpp, binary 0331f083 + tree cmd, backups *.bak_pre_loproof_20261211): after every DF tune
  "D lo_proof" per lane from the TwinRX tree (radio_ctrl::get_rx_lo_source looks for los/LO1/source: not in UHD 3.15 TwinRX;
  real paths los/all/source/value, los/all/export, los/LO1|LO2/freq/value) + lo_locked sensor; verdict FAIL refuses DF.
  HW 5.8 GHz: lanes 0/1 external, lane 2 internal + export, lane 3 companion, all locked=1, LO1 4550000000 / LO2 1400000000
  on every lane, RF equal -> PASS. Commands: `lo` (read back now), `tree <path>`. S line lo_proof=.
- Drone "drops" = empty captures (1091 in 168 cycles; receiver overflows 0; core module drops 0): lane 0 ch0 gated closed by the
  FPGA detector when nothing is > 9 dB above floor -> nothing to deliver. Not a buffer problem. Options to HemP.
- D2 (MAIN_APP_V6 19d4d12): AUTO by priority drone > radar > imsi > terrestrial, live changes, pre-emption with resume, user wins.
  First live run found an edge bug (DF stayed active across the hand-over), fixed by matching the core's df_cf. HW: terrestrial
  auto -> drone pre-empts -> drone done -> terrestrial resumes -> done; every DF entry lo_proof PASS + one-group proof PASS.

## 10:37-11:14 live test, all lanes channelizer, BW 80 / 0.8 / 10 / 80: the PC loses USRP packets (measured)
- Host exited 6 (control path lost) 13x in 16 min, lanes died 111x (lane 3 67, lane 1 26, lane 0 18: eob_seen = radio overflow),
  seq gaps; core restarted 11x (freq reply timeout 20 s). Modules then see overflows / drops, nothing decodes.
- 60 s baseline: NIC InDroppedDma A +32,098 B +7,019, UdpRcvbufErrors +28,575, 8 deaths. Lane 3 alone 401k pkt/s 4.75 Gb/s
  (all 4 channels open on LTE); its queue CPU 66 % softirq. CPU budget: NIC IRQ 1-8 / 17-24 (= each other's HT twins), host
  10-15 / 26-31 -> only 0, 9, 16, 25 left; modules (drone 370 %, buffer_streamer 250 %, LTESniffer 100 %) float everywhere.
- Experiment: modules confined off the active queue CPUs + host CPUs: link A 0 drops, UDP 0, deaths 0 in 60 s (link B: the
  host restarted with new ports, its queues landed in the module set again). -> CPU competition at the network path is the cause;
  static pinning is not a fix (queues move at every host start). Affinity restored to 0-31.
- Structural: a BW-80 channelizer lane sends up to 4 channels (~400k pkt/s) although the modules use channel 0 only; the gate
  has no per-channel enable (mask_in = detector mask): channel-0-only needs RTL.
- Drone option 1 (quiet visits) built and running: 0 "receive stalled" reconnects since 10:37 (were every few s). The orange now
  shown is real receiver overflow = the packet loss above.

## 11:44 FIRST FULL LIVE CHAIN on the 2945 (option B, all lanes channelizer, DMR walkie keyed by HemP) -- df_chain_20261211_113911.log
- Root cause of "no decode": terrestrial chain expects iq_rate_sps 200000; lane 1 had been set to 400 kS/s (BW 0.8) today ->
  DSD silent. lane1_rate back to 200000 (MAIN_APP_V6 commit) -> decoded within seconds.
- 11:44:28 MODULE decoded DMR voice -> request 446.1062 MHz -> GATE AUTO approved -> CORE DF ACTIVE, monitoring paused ->
  USRP mode df, lo_proof lane 0/1 external, 2 internal+export, 3 companion, all locked=1, LO1 2791106228 / LO2 2495000000 ->
  verdict PASS; one-group start proof PASS -> scan -> P3 1 source -> track -> (PTT released) 3 x NO SIGNAL -> lost ->
  MONITORING RESUMED 11:44:38. Request #2 11:44:49: same + P4 AZ 1.00 EL 90.00 delivered to the module (11:44:55).
- Limitation seen: DMR is narrowband -> v6_align refuses (no sharp correlation peak) -> 3 of 4 lanes zeros in most captures
  (C2). The chain works; the AZ/EL from such captures is not meaningful (and uncalibrated, flowtest).

# v6 receive path on the workstation: PC-side analysis + fix plan (rev 3, 2026-11-23; tools review cycle 4 folded in)
rev 0 -> 1 -> 2: two fresh-context reviews + the 11-23 logs. rev 3: third review + an offline measurement of UHD's own
receive thread (section 2.4) = the leading cause, fix by a device argument (F0). Nothing on the PC has been changed.
Tools for section 4 are written and tested offline (section 7); nothing has been run on the USRP.

## 1. Link arithmetic (host `v6_plan.hpp:63-73`: F = min(fcap, floor(349 / k)) frames; wire = 4 w + 86 B)
All 4 channels open, fcap 349: F = 87 frames, w = 348 IQ words + 3 header = 351 words, 1412 B UDP payload (1420 B CHDR
packet incl. its 8 B header, rounded to 8 B in the FPGA), **1478 B on the wire**.
10 GbE ceiling = 10e9 / (1478 x 8) = 845,737 pkt/s = 294.3 M IQ words/s = all-open lane BW sum <= 147 MS/s.

| lanes (BW MS/s, all open) | pkt/s | wire Gb/s | % 10 GbE | lane config (`plan_bw`) |
|---|---|---|---|---|
| 40 | 229,885 | 2.72 | 27 | DDC N 5 (40 MS/s), r 1 |
| 80 | 459,770 | 5.44 | 54 | DDC N 2 (100 MS/s), r 0.8 |
| 100 | 574,713 | 6.80 | 68 | N 2, r 1 |
| 80 + 40 | 689,655 | 8.15 | 82 | |
| 80 + 60 | 804,598 | 9.51 | 95 | above the host's 90 % budget: needs `--oversubscribe`; one port = MAC back-pressure possible |
| 80 + 66.67 | 842,912 | 9.97 | 99.7 | 66.67 = N 2, r 0.667 (66.66 = N 3) |

## 2. What is inside this PC (measured 2026-11-23, no USRP connected)
### 2.1 Hardware / OS (not limits)
- Xeon Silver 4216: 16 physical cores / 32 threads (CPU n and n+16 = one core, `lscpu -e`), one NUMA node, NIC on it.
- NIC AQC113 `enp101s0`: PCIe Gen3 x4 = 3x the 10 GbE need. 8 RX queues, IRQ 95-102 -> CPUs 1-8 (queue q -> CPU q+1,
  effective affinity, fixed; IRQ 103 = link, CPU 9, 0 interrupts). Interrupt moderation rx 112 us, ntuple on.
- No cgroup CPU quota, no memory pressure, swap unused, receive ring pre-touched.
### 2.2 Settings that are not right for streaming
- Power profile **power-saver**: **energy-performance bias 15 (maximum saving) on every CPU**; intel_cpufreq passive +
  governor performance (tune_pc.sh). C-states C1E / C6 enabled. No real-time priority (not in `usrp`).
- RSS uses the UDP ports: each lane lands on a random queue per run (1 in 8: both on one). RPS `fff` (CPUs 0-11).
- `/etc/sysctl.d/99-uhd-x310.conf` sets rmem_max 32 MB at every boot; tune_pc.sh's 128 MB is lost at reboot.
### 2.3 Evidence from the 11-23 runs (w8040b logs)
- In all 7 runs the first lane death was logged 70-420 ms after the first lost packet; no lane died before any loss
  (the host checks every 0.1 s: order not proven). In tuned 2-lane runs only the dying lane's socket dropped.
- Deaths happen at onsets (4 of 7 runs: B210 tool start-up, inferred all-4-channel opening); every auto-restart resets
  the detector = a new onset -> cascades.
- tuned r4 (one lane, BW 80): socket grew linearly ~20 MB per 50 ms (kernel memory) for ~0.35 s to ~155 MB, 2,349
  drops, death; afterwards drained ~50 MB per 50 ms. Reading = drain / (drain + growth) = ~71 % of arrivals
  (inferred: assumes the drain rate = the read rate during the growth; independent of bytes per packet).
- Morning (untuned PC): lane 0 with ONE channel: BW 80 (N 2, r 0.8) 12 deaths, BW 66.67 (N 2, r 0.667) 6, BW 50
  (N 4 = 50 MS/s, r 1) 0. Not explained by the PC alone (H-FPGA stays open).
### 2.4 UHD 3.15's receive path (read from UHD-3.15.LTS source, measured offline)
- Per lane UHD has its OWN receive thread "zero_copy_recv" (`eth_manager.cpp:350-353`, `zero_copy_recv_offload.cpp:47`):
  it calls recv() and hands each packet to the host's rx thread through a queue of depth `num_recv_frames`, **default
  2** for the X310 data stream (`eth_manager.cpp:338`). The host never sets it (devargs today: recv_buff_size only).
  Per lane = 3 busy threads (UHD receive, host rx, host work) + the NIC softirq.
- Offline, UHD's real transport + this thread, consumer doing nothing but take/release (`offline_cores.txt`,
  `offload_ceiling.cpp`): **depth 2: 360-366k pkt/s; depth 8-1024: 554-593k pkt/s (1.6x)**; UHD thread on the
  consumer's own core: 78k (depth 2) / 140k (depth 256); on the hyperthread sibling: 314k / 566k.
- The 2-deep figure matches the ~330k read rate inferred from tuned r4 within the accuracy of that inference: the
  leading explanation of H-SLOW. Not yet proven on hardware; the margin at depth 256 over 460k is ~20 % before the
  host rx thread's own per-packet work (CHDR handler, flow control, copy), which the benchmark does not include.
- Device args with "recv" in the key reach the data transport (`x300_impl.cpp:213`, `eth_manager.cpp:182, 338`);
  control transports do not take num_recv_frames (`eth_manager.cpp:312-317`). Stream args do not reach it.
- UHD's receive thread drops a packet SILENTLY when its hand-off push times out after 0.1 s (`enqueue_recv` ignores the
  `push_with_timed_wait` result; `x300_defaults.hpp:53`): visible only as a CHDR sequence gap (status `gap`).
- Flow control: window = 0.8 x recv_buff_size - frame (80 MB of packet bytes at 100e6); UHD re-credits bytes the
  FPGA sent but the host never consumed at every FC ACK (`device3_flow_ctrl.hpp` handle_rx_flowctrl_ack), so a
  dropped packet is not a permanent loss of credit. Whether the 11-23 deaths came from the window closing (an FPGA
  output stall) is NOT proven: at ~3 KB kernel memory per packet the window (~56.7k packets) would close before the
  socket limit (~65.7k), yet 2,349 drops were seen.
### 2.5 Hypotheses
- H-SLOW (leading): the 2-deep UHD hand-off limits one lane to ~365k pkt/s -> fix F0.
- H-PC: the three lane threads do not get whole cores at the onset (softirq, B210 tool, GUI, each other, C6).
- H-FC: the window / socket sizes interact badly (see 2.4).
- H-FPGA: the DDC 100 MS/s + resampler config fails at a hard onset (morning discriminator).

## 3. PC-side fix plan (each step one change; root = HemP; all reversible)
| # | fix | how | root | restore |
|---|---|---|---|---|
| **F0** | **UHD hand-off depth** | `--devargs recv_buff_size=100000000,num_recv_frames=256` (no code change) | no | command line |
| F1 | power profile performance (EPB 15 -> performance) | `powerprofilesctl set performance` | polkit / HemP | `set power-saver` |
| F2 | permanent tuning | edit the EXISTING `/etc/sysctl.d/99-uhd-x310.conf`: rmem_max 134217728, netdev_max_backlog 250000 (not rmem_default); ring 8184 as NetworkManager `ethtool.ring-rx` on usrp10g; governor performance unit | yes | restore the old file |
| F3 | softirq off the lane cores | NIC IRQs stay on CPUs 1-8 (CPU 9 = link IRQ only); RPS `1ff` = CPUs 0-8 (`sudo bash tune_cores.sh rps 1ff`) | yes | `tune_cores.sh restore` (same boot) |
| F4 | lane threads on their own cores (no root) | `pin_threads.py`: lane k UHD receive 10 / 13, rx 11 / 14, work 12 / 15, everything else CPU 9 + 25; siblings 26-31 free; monitors on CPU 16. Identifies UHD's thread by name, host threads by creation order + context-switch check; checks siblings, NIC IRQ CPUs and RPS (refuses with RPS fff). A plain `taskset` on the whole process must NOT be used: it can put UHD's thread on the rx thread's core (78k pkt/s) | no | ends with the process |
| F5 | no deep sleep on the hot cores | `sudo bash tune_cores.sh cstate 10,11,12,13,14,15` | yes | `tune_cores.sh restore` |
| F6 | flow-control window vs socket | recv_buff_size / recv_buff_fullness variants, only if deaths remain after F0 + F3 | no | command line |
| F7 | host software (needs HemP's go) | **fix the crash first** ("terminate called without an active exception": inferred = an exception escaping run_main while threads are joinable; start_group in the auto-restart path has no try/catch); gap marker on the packet after a sequence gap (today the flag is dropped, `rx_channelize_v6.cpp:150`); lane UDP port + gate flags at death; per-lane restart budget; num_recv_frames default in the host | -- | git |
| F8 | real-time priority (only if needed) | group `usrp`; SCHED_FIFO on the hot threads only | yes | remove group |
| F9 | strongest isolation (only if needed) | boot `isolcpus=9-15,25-31` | yes + reboot | remove params |
| F10 | second 10 GbE link for > ~9.5 Gb/s | X310 SFP0 -> enp180s0, host `--addr2` (untested) | yes + cable | -- |
Backup, not planned: "flow control off" (host writes SR_FLOW_CTRL_EN = 1 on each pfbquad): the X310 would never wait
for the host, overload = counted socket drops instead of a stall. Risks found in review: the write resets the FC module
and drops ALL input for >= 4096 idle cycles, so only while the lane is halted and quiet; it cannot be read back; after
a host crash nothing stops the X310 sending ~5 Gb/s until the next UHD open; it does not help H-FPGA.
Not PC-side: bigger packets (FPGA, 349-word cap), drop whole packets instead of stopping the radio (FPGA).

## 4. Hardware test (when the USRP is back), one change per step
- Runner `RPS=<fff|1ff> [C6OFF=0|1] run_cores.sh <tag> <num_recv_frames> <pin 0|1> [lanes] [bw] [cycles]` (no root,
  no B210). It refuses to start when: the tag exists; a host / B210 / benchmark / operator GUI runs or anything uses
  ports 5590-5591 / 5600-5615; the device is busy; rmem_max < 128 MB, backlog < 250000 or NIC ring != 8184 (root
  tuning lost at reboot until F2); the RPS mask or the hot cores' C1E / C6 state differ from what the step expects.
  Host: `--auto-max 60 --devargs recv_buff_size=100000000,num_recv_frames=<N>` (2 = UHD default, passed explicitly),
  started in its own process group with SIGINT restored, so it gets exactly ONE SIGINT from the runner on every exit
  path (Ctrl-C of the runner, crash, end), 60 s for its SUMMARY, SIGKILL only after that (logged). Then thread map,
  monitors on CPU 16, onsets from gain UP-steps 0 -> 30 dB (`onset_v6.py`, 4 s up / 4 s down), per-onset analysis
  (`onsets.py`, also written to `<tag>.onsets_result.txt`). Before the first step: `uhd_usrp_probe` shows the v6 image
  (FPGA 36.0, pfbquad_0..3); the host also refuses a non-v6 image (exit 3). Close the operator GUI first.
- Metric per VALID onset (lane running just before it, command answered OK; restarts add onsets, so never per minute):
  died within the window or not; channels opened (stimulus check); per lane pkt/s, CHDR gaps (+ UHD's silent drops),
  host ring drops; socket / softnet / NIC drops; fullest socket; per hot thread max ms on CPU, saturated samples,
  ms waiting, voluntary switches/s (hand-offs), softirq % on its CPU; NIC queues used by the run.
- Steps (BW 80, lane 0):
  | step | command (from `~/MyAV`) | changes |
  |---|---|---|
  | S0 | `RPS=fff bash v6/runs/cores_20261123/run_cores.sh s0_stim 2 0 0 80e6 3` | stimulus check: every valid onset must open 4/4 channels; if not: raise `--hi` (max 31.5) / lower thr, or use the B210 |
  | S1 | `RPS=fff bash v6/runs/cores_20261123/run_cores.sh s1_base 2 0` | baseline (today's behaviour) |
  | S2 | `RPS=fff bash ... run_cores.sh s2_nrf256 256 0` | + F0 only |
  | S3 | `sudo bash v6/runs/cores_20261123/tune_cores.sh rps 1ff`, then `RPS=1ff bash ... run_cores.sh s3_rps 256 0` | + F3 |
  | S4 | `RPS=1ff bash ... run_cores.sh s4_pin 256 1` | + F4 |
  | S5 | `sudo bash .../tune_cores.sh cstate 10,11,12,13,14,15`, then `RPS=1ff C6OFF=1 bash ... run_cores.sh s5_c6 256 1` | + F5 |
  | S6 | `RPS=1ff C6OFF=1 bash ... run_cores.sh s6_8040 256 1 0,2 80e6,40e6` | worst case both lanes all open (onsets on both lanes at once) |
  F1 (power profile) before S0 if HemP sets it today (then every step has it); otherwise its own step. After the
  steps: `sudo bash .../tune_cores.sh restore` (same boot).
  Not discriminated by these steps: H-FPGA (a gain step opens ALL channels; the morning one-channel case needs a
  single-tone stimulus = the B210) and the RSS queue / RPS CPU each run lands on (random per run; reported per run).
  20 onsets per step is little statistical power: repeat a step when S1 / S2 differ by only a few deaths.
- Afterwards: F6 variants only if deaths remain; H-FPGA pair BW 66.67 (N 2, r 0.667) vs 66.66 (N 3, r 1) with the B210.

## 5. Not able to answer yet
Whether one lane sustains 80 MS/s all open with F0 (offline margin ~20 % before the host's own per-packet work), and
whether > 9 Gb/s on one cable is reachable: section 4.

## 6. Review record (fresh context, single model; cross-model skipped by HemP each cycle)
Cycle 1 (rev 0): B1 ramp confounded FPGA config with pkt rate; B2 four changes at once -> one per step; B3 omitted
contrary evidence; S1-S10 (packet size, IRQs fixed, RSS hashes ports, FC window, schedstat, onset stimulus, restore
paths, RT risks, second port) -- all acted on. Cycle 2 (rev 1): IRQ parity mapping could put both lanes on one CPU ->
IRQs not moved, RPS 1ff; existing sysctl file caps rmem_max at 32 MB -> F2 edits it; 66.67 / 66.66 pair; H-SLOW added;
C-states per hot core; restore refuses across boots. Cycle 3 (FC-off proposal): B1 the FC explanation contradicts its
own numbers (window closes before the socket at 3 KB per packet; UHD re-credits drops) -> marked unproven, FC off
demoted to backup; B2 UHD has its own receive thread with a 2-deep queue, the plan profiled the wrong thread ->
measured offline (2.4), F0 added, pinning by thread name; S1 gap flag dropped / seq_gaps counts events (12-bit wrap)
-> F7; S2 crash risk -> fix first (F7); S3 SR 3 write side effects -> listed under backup; S4 80 + 60 needs
--oversubscribe and cannot discriminate -> noted in section 1; S5 count per controlled onset -> section 4; S6 budget
(image fallback, root re-tuning, B210 supply) -> checks in section 4; M1-M8 noted (1412 B payload / 1420 B packet,
inferred figures marked, hold FIFO stall tolerance larger than 25.6 us via the gate buffer, UHD "D" prints per gap).
Cycle 4 (tools): B1 background jobs of a script start with SIGINT ignored -> the host could outlive the runner or get two
SIGINTs -> launcher with SIGINT / SIGQUIT / SIGPIPE / SIGXFSZ default + own process group, one SIGINT on every path,
HUP trapped (verified: launched process SigIgn 0, one SIGINT ends it); B2 restart budget hides deaths -> --auto-max 60,
only valid onsets counted; B3 stimulus unverified -> S0 + per-onset open count; S1 hand-offs invisible as CPU -> voluntary
switches + softirq per thread, dt recorded; S2 softnet / gap / ring drops added; S3 preconditions enforced (RPS, C-states,
tuning); S4 S3 split into RPS and pinning, one-channel discriminator removed (needs B210); S5 NIC queues reported;
S6 --show retries, labelled "not pinned"; S7 monitors flush on SIGTERM, wait for the host first, bounded waits, analysis
on crash paths; S8 tag reuse refused; S9 pin_threads checks siblings / IRQs / RPS (found the link IRQ on CPU 9 ->
hot cores moved to 10-15); S10 GUI / port check. Minor: windows from the onset log, per-lane fields, md5 / load / ethtool
-c / MTU in pc_state, "Flow Control" grep removed. Not changed: the frame-counter death line starting with a newline
(host), "OK" for a gain on a non-existent lane (host), send time logged before delivery (< 1 ms).

## 7. Tools in this folder
| file | what | tested |
|---|---|---|
| `offload_ceiling.cpp` (+ `inc/`) | UHD 3.15 X300 RX transport ceiling vs num_recv_frames and thread placement | results in `offline_cores.txt` |
| `udp_ceiling.c`, `uhd_xport_ceiling.cpp` | raw recv() / UDP transport ceilings (rev 0-2) | `offline_cores.txt` |
| `onset_v6.py` | gain-step onsets on :5590, logs commands + metadata :5591 | fake control port (lane 0 and all lanes); real all-channel opening NOT yet shown (step S0) |
| `pin_threads.py` | role-checked pinning (UHD receive / rx / work per lane, rest) + machine checks | fake host with real UHD receive threads, 1 and 2 lanes; wrong lane count and RPS fff refused |
| `thread_mon.py` | per-thread CPU / wait / switches every ~100 ms + thread names, dt per sample | fake host; flushes on SIGTERM |
| `onsets.py` | per-onset analysis (valid onsets, opened channels, losses, threads, NIC queues) | tuned r4 logs + synthetic thread / TIMEOUT lines |
| `run_cores.sh` | one section-4 step | refused correctly with the operator GUI running; scratch copy without USRP: host exits at device open, runner ends cleanly with counters + analysis, no process left |
| `tune_cores.sh` | root: RPS mask, C-states per CPU, restore within the same boot | rev 2 |
| `run_cores.sh.rev0_obsolete` | the rev 0 runner, kept for the record | -- |

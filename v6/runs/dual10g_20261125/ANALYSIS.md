# Dual 10 GbE: every open issue, its evidence and the proposed fix -- rev 3 FINAL (2026-11-25, USRP disconnected)

## Rev 3 corrections (third and last review cycle; each re-checked by me against source / raw files) -- THESE OVERRIDE rev 2 below
- F2 "RPS off" WITHDRAWN: Linux net/core/dev.c (master-branch copy, scratchpad/kern/dev_master.c:6643-6644, not the
  exact 7.0.0-44 source; same logic in 7.0 is inferred) netif_receive_skb_list_internal enqueues to the backlog of
  the RPS-chosen CPU even when it is the current CPU, so S19 / s30_linkB / 11-23 S11 were RPS-to-self (with the 250,000
  backlog), NOT RPS off. RPS off is untested here.
- The split layout (IRQ CPU does only IRQ work, protocol on another CPU) is the only one never seen to lose: at 72 MS/s
  d2a, d2b_dual, d3, s30_dual: p99 <= 64 %, no sample >= 90 %, time_squeeze <= 11; at 100 MS/s in the SAME run
  s30_dual100 the split lane (enp180s0, IRQ 24 -> RPS 22) had 0 NIC drops while the self lane (CPU 5) dropped 1,444,487.
  d3: both lanes' protocol on ONE RPS CPU (19, processed 504,136,878, mean 43 %, p99 55) lost nothing -> sharing an RPS
  target is cheap; the lossy case is an IRQ CPU that also takes protocol work (self at 100, cross at 72 + sibling load).
  NEW RECOMMENDATION F2b: per NIC 4 IRQ CPUs + 4 disjoint RPS CPUs, each RX queue ONE fixed RPS CPU
  (enp101s0 q: IRQ 1+(q mod 4), RPS 5+(q mod 4); enp180s0 q: IRQ 17+(q mod 4), RPS 21+(q mod 4)); host predicts both
  and refuses an IRQ-CPU / core collision (exit mode). Cost: same-NIC IRQ collisions 1 in 4 starts (now 1 in 8) -> more
  retries; --queue-check exit + supervisor must become the default way to run (conflicts with "the host never exits":
  HemP decides). The rev 2 "split costs 56 %" figure used the lowest IRQ-only examples; real range ~60-75 % over 2 CPUs.
- s30_linkA stall: lane 0 ALSO lost 1,594 packets although its IRQ CPU 6 ran 44-62 % and softnet / socket drops were 0 ->
  inference: InDroppedDma acts NIC-wide (one starved queue drops other queues' frames); per-lane CPU separation on ONE
  NIC does not isolate lanes. Trigger: CPU 20 (sibling of the overloaded CPU 4) 0 -> 100 % non-softirq at 11:42:04.26,
  process unknown; F2b leaves sibling load possible (F4 not proposed: it breaks pinning, rev 2 I11).
- F1 (c) WITHDRAWN as written: a radio stream command is 3 control writes, only RX_CTRL_TIME_LO latches it
  (radio_ctrl_impl.cpp:401-403); on an out-of-step channel the FIRST write throws, so no STOP can reach that radio, and
  UHD already marks it stopped (line 374). Containment of I1 = end the UHD session (exit 6) so the next session
  re-creates the control channels and the host's start-up stops every radio; plus per-register writes each in their own
  try where a partial command is still useful. Outage on exit 6: both lanes, for one host start (to be measured).
- I1 "lane left streaming, t=152-155" DOWNGRADED to UNPROVEN: d1 (0 start failures) shows 21 "lane2 STOP" lines above
  100k pkt/s -- per-tick rate artefact (I7). "Failure came from dev_ticks_after" = SUPPORTED (no sr_write prefix).
- F1 injection test: control and data both connect to UDP 49153 (x300_eth_mgr.cpp:345-346): drop by the control socket's
  LOCAL port / fd, not by source port.
- Supervisor: if a link is down, device3::make with --addr2 fails every time -> needs a single-link fallback after N
  failures, or the healthy link's lane stays dead.
- I5: d2b_linkB had 84 gap events vs 64 InErrors (Queue[6] 34 lane 0, Queue[0] 29 lane 2, Queue[4] 1 idle): 20 gap
  events are not explained by any NIC counter -> "loss = MAC discards" is SUPPORTED, not PROVEN.
- I9 governor: d2 IRQ CPUs 6 / 24 vs d2b 3 / 20 -> confounded comparison: SUPPORTED.
- Tests: ~140 min at 72 MS/s held ONE loss event; a fix cannot be judged on loss counts from a few runs. Use leading
  indicators per IRQ CPU (p99 / >= 90 % softirq, time_squeeze) on forced cases, plus long soaks (>= 2 h per layout),
  with a comparison arm; F3 judged on loss and p99, not on time_squeeze alone; I7's test excludes the post-restart
  socket drain.
- Collateral for any RPS change: host tuning warning (rx_channelize_v6.cpp:654), --tuning text (:557-561),
  run_cores.sh RPS precondition (:39).
- received_rps counts IPIs, not packets (rps_trigger_softirq); 72 MS/s runs: 3 x 30 min + 5 x 10 min (+ d2 282 s).


Status words: PROVEN = shown by a counter / log line / source line cited here; SUPPORTED = data agree, mechanism not
shown; UNPROVEN = hypothesis only. Run files: v6/runs/cores_20261123/runs/<tag>.* ; UHD 3.15 source = UHD-3.15.LTS.
Machine: Xeon Silver 4216 (16 cores, siblings n / n+16), 2 x AQC113 (atlantic), kernel 7.0.0-44, UHD 3.15 (rfnoc3).
Root layout now (dispatcher 90-v6-net): enp101s0 RX queue q -> IRQ CPU 1+q, RPS mask 1ff (0-8); enp180s0 q -> 17+q,
RPS 1fe0000 (17-24). Host threads (verified per thread, busy samples only): lane k UHD receive / rx / work on 10-12 /
13-15, host rest 9 + 25; GUI 0 + 16; monitors 16.
How a CPU's role is read (softnet_stat before / after each run, kernel 7.0): column 0 `processed` = packets whose
protocol work ran on that CPU; column 9 `received_rps` = work handed to it by another CPU. A lane's IRQ CPU that also
did that lane's protocol work shows `processed` ~ lane packets and `received_rps` ~ 0; a CPU doing another CPU's work
shows `received_rps` in the millions. Lanes are matched by packet count (host SUMMARY).
Rev 2 = rev 1 + a second fresh-context review (single model; cross-model skipped by HemP). Record: section R.

## Results at 72 MS/s per lane today (for reference)
| run | length | verdict | PC-side loss | cause of any loss |
|---|---|---|---|---|
| d2_dual7272 | 282 s (stopped) | FAIL | 5,685 NIC drops | CPU governor schedutil (I9) |
| d2b_dual7272perf | 10 min | FAIL | 0 | 2 damaged frames on link B (I5) |
| d2b_linkB7272 | 10 min | FAIL | 0 | 64 damaged frames on link B (I5) |
| d2a_linkA7272, d3, d3b | 10 min each | PASS | 0 | - |
| s30_linkB, s30_dual | 30 min each | PASS | 0 | - |
| s30_linkA | 30 min | FAIL | 25,757 NIC drops | two lanes' work on one CPU (I2) |

## I1 A lost control reply puts a block's control channel permanently out of step -- PROVEN
- s30_dual100 host log lines 565-578, control channel CE_02_Port_50 (Radio_1):
  845.081 "start (auto) failed: ... packet parse error - Expected packet index: 4018 Received index: 4019",
  846.093 "... 4019 / 4020", 847.092 "... 4020 / 4021", 849.040 "terminate called after throwing ... [0/Radio_1]
  sr_write() failed ... 4021 / 4022".
- Never heals (`ctrl_iface.cpp:142-195`): the check pops the expected number, consumes one reply, throws on a mismatch; the
  log shows each later command off by exactly one. 845.081 is where the mismatch was first DETECTED, not where the reply
  was lost: writes are posted and only waited for once the outstanding count reaches its maximum (`ctrl_iface.cpp:137`).
- Where the reply (or the command) was lost: UNPROVEN (enp101s0 dropped 1,444,487 frames in that run; 259,356 UDP
  socket drops system-wide; a command lost towards the X310 gives the same signature). Which link carries CE_02's control:
  not traced (the host can log each control socket's remote address at start).
- The three start failures have no "sr_write() failed" prefix: they came from a READ (Radio_1 get_time_now in
  dev_ticks_after, rx_channelize_v6.cpp:410), which runs AFTER the timed START was sent. Each failed start therefore left
  Radio_1 streaming while the host marked lane 2 stopped: host log t=152-155 "lane2 STOP 622556 / 389640 / 579908 /
  550529 pkt/s". The radio overflowed; UHD's overflow handler, inside recv() in the host's rx_thread
  (`super_recv_packet_handler.hpp:653-664` -> `device3_io_impl.cpp:492-494` -> `rx_stream_terminator.cpp:89-97`),
  wrote START_CONTINUOUS to Radio_1 (the final message has that sr_write prefix); rx_thread has no catch -> abort.
- FIX F1 (host code), needed in any case:
  (a) one classifier for every caught exception: "packet parse error" + "Expected packet index" = CONTROL OUT OF STEP;
      "no response packet" (timeout, nothing popped) is an ordinary failure;
  (b) every catch site uses it (start_group :320, watchdog :949, status reads :1005, control thread :931, halt_lane,
      new catches in rx_thread / work_thread); rx_thread on any exception: mark the lane dead, never continue blindly;
  (c) after a failed start: best-effort STOP to every radio of the group (commands are sent even when the ack check
      throws, `ctrl_iface.cpp:64-65`), so a lane marked stopped is never left streaming;
  (d) CONTROL OUT OF STEP: no more restarts; leave the main loop; best-effort halts each in its own try; join every
      thread; SUMMARY with "CONTROL PATH LOST"; exit code 6. Cost (trade-off, contract): the healthy lane on the other
      radio also stops until the restart; out of step is per control channel, but only a new UHD session clears it;
  (e) shutdown path made exception-safe: today `halt_lane` at exit (:1044) has no try; a throw there leaves run_main
      with joinable threads = "terminate called without an active exception" (the 11-23 signature) -- SUPPORTED;
  (f) a supervisor restarts the host after ANY non-zero exit or signal (5, 6, 1, SIGABRT, SIGSEGV) and checks the next
      start proves PASS (an unclean end can leave clr_bad); run_cores.sh gets a supervised mode.
  Tests: classifier unit test with today's message texts; deterministic fault injection on the REAL control path: an
  LD_PRELOAD wrapper that drops exactly one received control reply (UDP source port of the control socket, not 49153
  data) at a chosen second -> expect: start/command failure classified, exit 6, supervisor restart, start proof PASS;
  plus injection of a throw at shutdown -> no abort.

## I2 Two lanes' kernel receive work on one CPU (only via RPS) -- SUPPORTED (5 runs, measured roles)
- Measured roles and load at 72 MS/s (100 ms samples, softirq %):
  | CPU carried | example | mean | p99 | >= 90 % | time_squeeze | loss |
  |---|---|---|---|---|---|---|
  | lane's IRQ + its own protocol (RPS hash = itself) | s19 CPU 2; s30_linkB CPU 21 | 32 / 30 | 75 / 71 | 0.2 / 0.1 % | 16,482 / 27,141 | 0 / 0 |
  | lane's IRQ only | d2a CPU 6; s30_linkA CPU 6 | 34 / 39 | 60 / 60 | 0 / 0 | 0-11 | 0 |
  | lane's protocol only (RPS target) | d2a CPU 3 | 22 | 33 | 0 | 0 | 0 |
  | lane 2's IRQ + lane 0's protocol | s30_linkA CPU 4 (received_rps 15,458,868) | 69 | 80 | 0.4 % | 4,177 | 25,757 NIC drops |
- So at 72 MS/s keeping a lane's whole receive path on its IRQ CPU costs ~31 % of one CPU; splitting it with RPS costs
  ~34 + 22 = 56 % over two CPUs (IPI overhead); the only loss came from RPS putting a second lane on an IRQ CPU. The
  self case's time_squeezes are the per-pass budget running out (net.core.netdev_budget 300 / 2000 us), not a full CPU.
- At 100 MS/s every layout is short (I4): self case s30_dual100 CPU 5 mean 79 %, >= 90 % in 64.5 % (1.44 M NIC drops);
  split case d1 IRQ CPUs time_squeeze 1,367 / 2,180 and 40,857 + 5,071 NIC drops.
- The 30-min stall (s30_linkA, 11:42:04.38-05.45): in 11:42:04.26-04.77 CPU 4 (the shared CPU) at 100 % softirq for six
  samples while CPU 20 (its hyperthread sibling) was 90-100 % busy (softirq 0: user, system or hardirq, not recorded)
  and CPUs 22, 24, 27-30 became busy at 04.47 (desktop activity is a candidate, not identified; the terminal spawn at
  05.82 came after the loss).
- FIX F2 (root, dispatcher): RPS OFF on both NICs (rps_cpus 0 on every queue). Each lane's receive work stays on its
  queue's IRQ CPU; two lanes can share a CPU only when their flows hash to the same queue (one NIC) or to the same queue
  number on the two NICs (sibling threads of one core) -- the host predicts both exactly (Toeplitz + MSI-X vector) and
  already refuses them with --queue-check exit. Also frees CPU 0 (the GUI CPU) from RPS. Evidence for: the two runs in
  that configuration by chance (S19 10 min, s30_linkB 30 min) lost nothing; against: only 40 minutes of data.
  Rejected: F2a (exclude own IRQ CPU from the RPS mask) -- does not prevent the lossy cross case; F2b (4 IRQ + 4 RPS
  CPUs per NIC) -- doubles same-queue collisions and keeps the costlier split path.
- FIX F3 (root, sysctl): net.core.netdev_budget 300 -> 600, netdev_budget_usecs 2000 -> 4000 (fewer time_squeezes in the
  self case). Test with and without.
- Tests (USRP): one variable at a time, the case FORCED (the runner restarts until the host's predicted IRQ CPUs are
  distinct; with RPS off the role is then known), each repeated: link A alone 72 + 72 30 min x 2, link B alone x 2, two
  links 72 + 72 x 1; record per-CPU mean / p99 / >= 90 % softirq, time_squeeze, NIC drops. Then F3 on top, same runs.

## I3 (merged into I2) The s30_linkA stall is the I2 cross case; see I2.

## I4 100 MS/s per lane is beyond one UHD receive thread on this CPU -- PROVEN for the deaths checked
- D1 had 193 deaths (189 eob_seen + fifo_full_seen + gate_closed, 4 fifo_full_seen only); the first 29 (27 with thread
  data) each followed that lane's socket at 152.5-157.4 MB and its UHD receive thread at 102-104 ms CPU per 100 ms.
  576k packets / s per lane. At 72 MS/s (415k packets / s): 0 deaths in 3 x 30 min + 6 x 10 min.
- FIX: not a PC setting (fewer packets per second from the FPGA, a faster UHD receive path, or a faster core). Proven
  sustainable today: 72 MS/s (80 not run today; 11-23 S2 / S7 clean over 20 onsets only). Proposal: host warning when a
  lane's all-open packet rate exceeds ~500k packets / s.

## I5 Link B damaged frames (66 total) -- cause UNPROVEN, consequence PROVEN
- 2 in d2b_dual7272perf (lane 2 gaps at t=509 / 517) and 64 in d2b_linkB7272 (first gap 09:59:53, all 84 gap events between
  09:59:54 and 10:01:07): both runs FAILED on them; data were lost (frames discarded by the NIC on a MAC check).
- None since 10:01:07: 0 in 1.33 G (D1, D3, D3b) + 2.34 G frames (s30_linkB 1,504,350,515 + s30_dual 754,335,189 +
  s30_dual100 85,753,091); enp101s0 0 all day; HackRF on / off made no difference.
- FIX: none in software; watched in every run; cable / module swap test if they recur.

## I6 Control of all blocks spread over both links -- PROVEN from source, consequence UNTESTED
- device3_impl.cpp:114-147 + x300_eth_mgr.cpp:212-230 (CTRL / ASYNC alternate links). ctrl_iface serialises its own
  commands (`ctrl_iface.cpp:63`); UHD's overflow handler sends untimed START_CONTINUOUS from rx_thread during the host's
  halt / restart -- harm UNPROVEN, but I1 shows it is how a stopped-looking lane gets restarted behind the host's back.
- FIX: F1; test D5 (link B taken down mid-run).

## I7 Host measurement bug: per-second rates are per tick, not per measured time -- PROVEN
- The report loop counts 10 sleeps of 0.1 s plus blocking work (start_group); the "per second" deltas are divided by an
  assumed 1 s. s30_linkA t=173 / 174 covered 1.054 / 1.069 s and printed "link 102 % / 103 %"; s30_dual100 printed lane 0
  798k packets / s and "open % 139" (above the 576k all-open maximum).
- FIX (host): divide by measured elapsed time (steady clock) in the S line and the printed line. Test: offline unit test
  of the rate helper; any hardware run: no value above the all-open maximum.

## I8 Restart backoff shared by all lanes -- PROVEN (code + log)
- C.auto_times is one history for every lane: lane 0's death at 791.917 waited in a "backoff 2.00 s" built by lane 2's
  restarts. FIX: per-lane (MON) / per-group history. Test: unit test of the backoff with two independent lanes.

## I9 CPU governor reset by the reboot (fixed today) -- PROVEN
- d2_dual7272 (schedutil): IRQ CPUs 6 / 24 mean softirq 60 / 67 %, 5,685 NIC drops; the same layout under performance
  (d2b_dual7272perf): 41-44 %, 0 drops. Fixed by v6-cpu-performance.service + runner / host checks; reboot not yet seen.

## I10 4 lanes / 2945 -- PROVEN limits, no change proposed now
- FPGA: lanes 2r / 2r+1 share one radio crossbar port (2 x 800 > 1,500 MB/s, block 9 finding 4); lane ceiling 107.14 MS/s
  (v6_plan.hpp:13), 130 MS/s refused. CPU layout for 4 lanes needs its own design and test.

## I11 Smaller items
- Reboot persistence of the dispatcher and the governor unit not yet seen.
- onsets.py "NIC queues" line reads only the first NIC; flow_summary "other frames" is meaningless after a host crash.
- My slips today: pkill -f matched my own shell; rev 0 misread the t=174 log line and blamed a terminal spawn; rev 1
  called s30_linkA a self-collision (it was the cross case, shown by received_rps) and claimed zero loss in 6 x 10 min.
- Not proposed: F4 (moving desktop processes off the NIC CPUs with systemd AllowedCPUs) -- a host started from such a
  session fails the pinning CPU check (rx_channelize_v6.cpp:832-833) and the desktop load would pile onto CPUs 0 / 16;
  only reconsider if I2's fix plus a forced test still shows loss.

## R Review record
| cycle / finding | class | action |
|---|---|---|
| 1-B1 I3 timeline wrong | valid | re-derived; terminal cause retracted |
| 1-B2 F1 misses the start path | valid | F1 (b) every catch site |
| 1-S1 causation, d1, budget | valid | labels, d1, F3 |
| 1-S2 mod 4 doubles collisions | valid | F2b rejected |
| 1-S3 other loss paths | valid | UNPROVEN, candidates |
| 1-S4..S7 | valid | F1 (b), (d), (e), injection test |
| 1-M4 rest threads on lane CPUs | noise | per-thread busy samples: all on assigned CPUs |
| 2-B1 s30_linkA was the CROSS case | valid (re-derived: CPU 4 received_rps 15,458,868, processed = lane 0's count) | I2 rewritten; F2a rejected; F2 = RPS off |
| 2-B2 failed 72 MS/s runs omitted | valid | results table added |
| 2-S1 wire errors lost data | valid | I5 consequence PROVEN |
| 2-S2 detection != loss point; lane left streaming | valid (log t=152-155) | I1 + F1 (c) |
| 2-S3 exit 6 scope, supervisor scope, shutdown throw, shared backoff | valid | F1 (d)-(f), I8 |
| 2-S4 tests cannot decide | valid | forced cases + repeats; LD_PRELOAD reply drop |
| 2-S5 F4 breaks pinning | valid | F4 not proposed |
| 2-M1 desktop candidate | valid | kept as candidate in I2 |
| 2-M2 control link traceable | valid | host logs control sockets (F1 tests) |
| 2-M3 per-tick rates | valid | I7 |

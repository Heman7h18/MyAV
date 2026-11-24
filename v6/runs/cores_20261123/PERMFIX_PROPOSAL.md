# v6 receive path: permanent fix, proposal rev 2 (2026-11-24) -- NOTHING IMPLEMENTED
rev 1 = scratchpad doubt_permfix.md; one fresh-context adversarial review (single model, cross-model skipped by HemP):
2 blockers + 9 should-fix + 7 minor, all folded in below. Goal: a plain `rx_channelize_v6` start behaves like the
runner's zero-drop configuration (S15 / S16: 72 + 72 at >= 9.7 Gb/s, 0 drops), or says loudly why it cannot.

## What the zero-drop runs had (the four ingredients)
1. UHD hand-off depth `num_recv_frames=256` (+ recv_buff_size 100e6)  -> host default (H1)
2. Thread pinning of UHD's receive thread + host rx / work threads    -> host (H3)
3. The two lanes on two different NIC RSS queues                       -> host check (H4); collisions 4 of 6 starts
4. Each lane queue's protocol work (RPS) on its own fixed CPU          -> ROOT, cannot be per-run in the host:
   needs a permanent RPS map that is good for ANY pair of queues (R1, to be chosen by hardware test T1)

## Root part (HemP; tested first)
R1 Permanent RPS map, candidates (test both with the brutal 72 + 72, no per-run RPS):
   (a) RPS off on every queue: each lane's protocol work stays on its queue's interrupt CPU (q+1); S11 showed one CPU
       doing interrupt + protocol for a 70 MS/s lane at up to 100 % (2,494 time_squeeze) with 0 drops -- tight;
   (b) per-queue map rx-q -> CPU q+17 (the hyperthread sibling of the interrupt CPU q+1): deterministic, never a lane
       core, never CPU 0 / the GUI; costs the sibling penalty (offline: -16 %).
   Made permanent by a udev rule on enp101s0 (+ restored by tune_cores.sh restore during tests).
R2 Persistent tuning: rmem_max 134217728 + netdev_max_backlog 250000 in the EXISTING /etc/sysctl.d/99-uhd-x310.conf
   (today 32 MB after a reboot); NIC ring 8184 via NetworkManager profile usrp10g (ethtool.ring-rx).

## Host part (rx_channelize_v6.cpp, after R1 is chosen; all new options refused in parse_opts with exit 2)
H1 Defaults: add `num_recv_frames=256` and `recv_buff_size=100000000` to the device args unless given; `--uhd-defaults`
   switches both off. Warn when rmem_max < 100 MB (kernel caps the socket). Recommend `recv_buff_fullness` (review S5:
   the flow-control window is 0.8 x the DOUBLED socket size = ~160 MB of packet bytes, larger than what the socket
   holds in kernel memory) -- test value in T2, not a blind default.
   Drain at halt until the lane's socket is empty (FIONREAD), capped at 2 s (today a fixed 200 ms can leave old
   packets that get the new run id: review S6).
H2 Runtime link budget: `bw <v> [lane]` computes the worst case with every lane's CURRENT plan (L.plan.bw_actual, not
   o.bw), N x v when no lane is given, BEFORE halting anything; refuses when the result exceeds max(--link-pct cap,
   the load accepted at start) or 100 % of a link in any case; with --addr2 per link (lanes alternate links in
   creation order, eth_manager.cpp:213-231). `bw v l` for a lane not in --lanes: ERR (today "OK", nothing done).
H3 Pinning `--pin auto|on|off`, default auto:
   - pin the main thread first (so ctl / meta / ZMQ threads inherit "rest" CPUs) before any start;
   - each lane's UHD receive thread = the one new "zero_copy_recv" in /proc/self/task across its get_rx_stream;
     host rx / work threads by std::thread::native_handle;
   - auto = only when: >= 32 CPUs with siblings n+16, the NIC interface of --addr found from the socket's local
     address, its interrupts found and none on a hot CPU / sibling, RPS masks off the hot CPUs; otherwise warn + skip;
     sched_setaffinity failures (cpusets) only warn; > 2 lanes: skip with a warning (layout has 2 lanes of cores);
   - print the GUI hint `taskset -c 0,16 ...` and warn when another busy process runs on the hot CPUs.
H4 Queue check (2 lanes per link): each lane's data socket = the one new UDP fd in /proc/self/fd across its
   get_rx_stream; addresses by getsockname / getpeername; RSS key + table by the SIOCETHTOOL ETHTOOL_GRSSH ioctl (no
   ethtool binary); Toeplitz (self-test: Microsoft vector 0x51ccc178); `--queue-check warn|exit` (default warn);
   exit = code 5 before the first start. Open: why 4 of 6 starts collided (1 in 8 expected) -> log the ports of
   every start to find out; an in-process streamer re-creation instead of exit is NOT proposed until tested.
H5 Start-up warnings for what the runner enforced: rmem_max, netdev_max_backlog, NIC ring, RPS mask (all readable
   without root). `--tuning` text corrected (enp101s0, RPS per R1, not fff). DESIGN.md corrected (recv_buff_size).
H6 Tests: offline gate cases for every refusal, H2 arithmetic (incl. 80 + 72 refused, --addr2 per link), H4 Toeplitz
   + fd discovery against a fake process; build; existing gate must stay green.

## Hardware tests (in order)
T1 R1 (a) vs (b): brutal 72 + 72, 10 min each, runner without per-run RPS (new runner mode), pinned, queues checked.
T2 recv_buff_fullness variants only if T1 shows a full socket.
T3 After H1-H6: plain host command line 72 + 72 brutal (no runner pinning / steering), 10 min, twice.

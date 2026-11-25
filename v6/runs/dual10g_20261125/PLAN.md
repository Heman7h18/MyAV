# Dual 10 GbE for the v6 host -- plan rev 1 (2026-11-25), HemP: "full autopilot"

## Rev 1 = rev 0 + one fresh-context adversarial review (single model; cross-model skipped, HemP's standing choice)
| finding | class | action |
|---|---|---|
| B1 make_permanent.sh still wrote ring-rx into the profile (= the flap), one NIC only, no loop guard | actionable | rewritten: dispatcher `90-v6-net` for both NICs (file beside make_permanent.sh, DRY=1 dry run), ring at most once per boot per NIC (stamp in /run), IRQ + RPS at every up, every action logged (`journalctl -t v6-net`); apply removes ring-rx from both profiles, the udev rule and the old dispatcher |
| S1 UHD also spreads CONTROL paths over both links (_next_src_addr) | valid | stated here; the watchdog no longer swallows control-read errors silently (`lane N: control read failed`, S line / summary FAIL); test D5 = link B taken down mid-run |
| S2 link per lane assumed | partly done | host takes the real link from each socket's peer address and says it if it differs from k % 2 (`lane N: data on link A/B = addr via NIC`); per-NIC Gb/s in live_flow from the NIC's own rx_bytes; memory note corrected (192.168.30.1 must never be on enp101s0) |
| S3 the two NICs share cores 1-8 (IRQ 1+q / 17+q, RPS 0-8 / 17-24) | trade-off | 16 cores leave no disjoint set with the tested single-link layout kept; host: two lanes' IRQs on ONE core = refused with --queue-check exit (warning otherwise); RPS overlap is not predictable (11-24) -> watched via time_squeeze |
| S4 vector mapping | contract misread / done | the host uses the MSI-X index printed in /proc/interrupts (`MSIX-<pci> q-edge`), not the order; each NIC has 10 MSI vectors, 9 named (8 RX + 1 service); D0 proof from per-IRQ count changes (flow_summary prints them) |
| S5 single-NIC tools | actionable | run_cores.sh ADDR / ADDR2, per-NIC preconditions + snapshots + /proc/interrupts; live_flow / flow_summary summed + per NIC; onsets.py per-link load; dual refuses PIN=1 / STEER (single-NIC tools, the host pins itself); live_view.py is not used by the runner |
| S6 D1 cannot isolate a fault, no load floor | actionable | order changed (below): 72 + 72 dual first, single-link controls; PASS needs measured per-link load |
| S7 98 % per link IS testable one link at a time | actionable | D2b / D2a = 72 + 72 on link B alone and link A alone; swapped address order tested (D0b) |
| M1 RPS 1ff includes CPU 0 (GUI), service IRQ on CPU 9 | noted | as tested 11-24, unchanged |
| M2 pinning with link B down | noise | the pinning check looks only at the lanes' own interfaces |
| M3 D0 InPackets criterion | actionable | D0 = link per lane from the sockets + per-IRQ counts |
| M4 smp_affinity on atlantic untested | actionable | dispatcher logs the effective affinity; host queue check prints the effective CPU per lane |
| M5 stale memory | done | updated |

## Test order (rev 1)
D0  1 MS/s both links (DONE 09:19: lane 0 -> link A enp101s0, lane 2 -> link B enp180s0, proof PASS, 0 loss);
D0b swapped --addr / --addr2 (DONE 09:21: lane 0 -> 192.168.30.2 / enp180s0 = the FIRST address: creation order, as the
    UHD source says). After the root apply: D0 again (pinning ON, IRQ CPUs 1+q / 17+q).
D2a 72 + 72 brutal on link A alone (= S19 again after the reboot + new dispatcher: regression), D2b the same on link B alone
    (--addr 192.168.30.2: the enp180s0 layout at 98 %), D2 72 + 72 brutal on two links (each link ~49 %),
D1  100 + 100 brutal on two links (13.6 Gb/s aggregate, each link ~68 %), D5 link B down mid-run (nmcli device
    disconnect enp180s0, then connect): lane 0 on link A must not stay dead.
PASS (D1 / D2): 0 NIC / softnet / socket / ring drops, 0 gaps, 0 deaths, proof PASS, and the load reached: every channel
open >= 90 % of the onset period, each link's host-count mean within 10 % of the all-open figure.

# (rev 0 follows)

## Goal (HemP)
Use both 10 GbE links: the USRP's two SFP+ ports, each to its own AQC113 NIC. Long-term (NI 2945, 4 lanes) one link
carries 2 lanes and the other carries the other 2, each link at ~98 % (72 + 72 MS/s, all channels open, as proven on ONE link
2026-11-24 S18/S19). Bring the PC side (NICs, IRQ / RPS / ring tuning, thread pinning, queue check, test tools) to
dual-link and test it on the hardware we have (NI 2942 = lanes 0 and 2 only).

## Facts (measured / read today)
- NICs: enp101s0 = 0000:65:00.0 (AQC113, MAC ..bf:ee), enp180s0 = 0000:b4:00.0 (AQC113, ..be:62), both NUMA 0,
  8 RX queues + 1 service vector each, 10 Gb/s carrier on both. CPU Xeon Silver 4216: 16 cores / 32 threads,
  thread siblings n and n+16, 1 NUMA node. irqbalance inactive.
- USRP XG image (v6, b3fc398a, probe today: FPGA 36.0, DDC_0..3, pfbquad_0..3): SFP+ port 0 = 192.168.30.2, port 1 =
  192.168.40.2. Both answer ping; uhd_usrp_probe with addr=192.168.40.2,second_addr=192.168.30.2 opens fine.
- NetworkManager (no root needed for nmcli on this PC): usrp10g = enp101s0 192.168.40.1/24 MTU 9000 (the second address
  192.168.30.1 REMOVED from it today); NEW usrp10g-b = enp180s0 192.168.30.1/24 MTU 9000, never-default.
- BUG found + fixed today (mine, make_permanent.sh 11-24): `ethtool.ring-rx 8184` in the usrp10g profile made NM change the
  ring at every activation -> the atlantic driver resets the link (150 ms after NM "config") -> carrier lost -> NM
  activates again 14 s later -> endless flap (09:00-09:02 log). Removed from the profile (link stable since). The 11-24
  udev RPS rule never fired after reboot (queues are created as eth0, renamed 1 s later). Not yet root-applied: the
  dispatcher replacement (rev of make_permanent.sh, sudo timed out).
- UHD 3.15 (x300_eth_mgr.cpp, UHD-3.15.LTS): eth_conns[0] = addr, [1] = second_addr (l.525-527); every new RX data
  transport takes eth_conns[_next_rx_src_addr] and advances it (l.212-230), so streamer k (creation order) -> link k % 2;
  each link has its own crossbar destination (XB_DST_E0 / E1) and SRC_ADDR. Frame size = min of both links (l.431).
  The v6 host creates streamers in --lanes order and already budgets per link as k % 2.
- Per-lane thread load at 72 MS/s pinned (S15, ms per 100 ms, max / mean): UHD receive 86-90 / 69, rx 74-75 / 61,
  work 45-51 / 33 -> ~2 cores per lane. One BW 100 lane (S8): UHD receive up to 102 (at its limit), rx 92, work 72.
- Default IRQ layout after boot: enp101s0 queue q -> CPU 1 + q (irq 85-92), service -> CPU 9; enp180s0 queue q ->
  CPU 10 + q (irq 96-103), service -> CPU 18. enp180s0's interrupts sit ON the lane cores 10-15 today.

## Changes
### R (root, make_permanent.sh apply; one NM dispatcher script for both NICs, runs at every link-up)
R1 ring 8184 on both NICs, set by the dispatcher only when it differs (the driver resets the link once; the next "up"
   event finds 8184 and continues) -- never again in an NM profile.
R2 IRQ affinity (re-applied at every up, the ring reset may re-request the vectors): enp101s0 queue q -> CPU 1 + q
   (= today's kernel default, the tested 11-24 layout); enp180s0 queue q -> CPU 17 + q (siblings of 1-8). Service
   vectors untouched.
R3 RPS: enp101s0 every rx queue 1ff (CPUs 0-8, tested); enp180s0 every rx queue 1fe0000 (CPUs 17-24).
R4 sysctl unchanged (rmem_max 128 MB, backlog 250000: global, survives reboot, verified today). Old udev rule removed.
   Hot lane CPUs 10-15 / 26-31, host "rest" 9 / 25, GUI 0 / 16, monitors 16 stay free of every NIC IRQ / RPS CPU.
### H (host rx_channelize_v6)
H1 per-second line: per-link Gb/s and % when --addr2 ("link 13.60 Gb/s = 68 % (A 6.80 Gb/s 68 %, B 6.80 Gb/s 68 %)";
   the first part keeps its format: live_flow.py parses it) + S line field link=<0|1>.
H2 start-up "host tuning:" for BOTH interfaces (ring, iface found).
H3 queue check -> IRQ-CPU check: lane -> iface (local IP of its socket) -> RSS queue q (Toeplitz) -> q-th MSI vector of
   that NIC (/sys/class/net/<if>/device/msi_irqs, ascending; queue q <-> vector q was confirmed by the 11-24
   per-queue counters) -> effective IRQ CPU. Clash = two lanes on the same IRQ CPU (exit 5 with --queue-check exit) or on
   SMT siblings (warning). Printed per lane: iface, link A/B, queue, IRQ CPU.
H4 pinning unchanged for <= 2 lanes (CPUs 10-12 lane k=0, 13-15 k=1, rest 9 + 25), checks now see both NICs' IRQ /
   RPS CPUs (already loops over the lanes' interfaces). > 2 lanes stays OFF (documented, below).
H5 --tuning text for two NICs. Unit tests for the new pure parts (MSI vector order, per-link sums).
### T (test tools, no root)
T1 run_cores.sh: ADDR2=192.168.30.2 -> host --addr2; NIC list = interfaces of addr / addr2; every snapshot, ring /
   RPS / IRQ precondition and pc_state for each NIC. live_flow.py / flow_summary.py: NIC counters summed over the NICs
   and per NIC; per-link Gb/s from the host line.

## Hardware tests (2942: lanes 0 + 2, lane 0 -> link A enp101s0, lane 2 -> link B enp180s0)
D0 1 MS/s both lanes: start proof PASS, queue / IRQ-CPU line shows lane 0 on enp101s0 and lane 2 on enp180s0, per-NIC
   counters confirm (each NIC's InPackets rises only with its lane).
D1 brutal 100 + 100 (HackRF 18 MHz noise keyed 0.25 / 0.25 s + gain toggled 0 <-> 31.5 dB every 0.25 s), 10 min, host
   defaults (pin auto): aggregate ~13.6 Gb/s -- MORE than one 10 GbE link can carry -- each link ~68 %.
   PASS = 0 NIC / softnet / socket / ring drops, 0 sequence gaps, 0 deaths, start proof PASS.
D2 72 + 72 on two links (same brutal), as the like-for-like comparison with S19 (one link).

## Limits stated now
- ~98 % PER LINK needs 2 lanes on each link = 4 lanes = the 2945. On the 2942 one lane per link is at most BW 100
  = 6.8 Gb/s = 68 %. Not testable here.
- 4 lanes on the FPGA: block 9 finding 4 -- two lanes of one radio (lanes 2r, 2r+1) share that radio's ONE crossbar
  port: 2 x 800 MB/s > 1,500 MB/s -> sustained overflow expected; must be solved in the FPGA (or a lower radio rate)
  before the 2945 4-lane case can work at all, whatever the PC does.
- 4-lane CPU layout (PROPOSAL only, needs the 2945): 16 cores cannot give 4 lanes x 3 exclusive cores + 2 NICs.
  Lane k: UHD receive on its own core, rx + work on the two threads of one core (8 cores for 4 lanes), NIC IRQ / RPS
  on 4 cores, OS / GUI / rest on the remaining ones; needs its own NIC IRQ map and a sibling-sharing test.

# PFB channelizer / frequency scheduler -- resource footprint & SBC sizing

Run 2026-12-08T13:59:09 .. 2026-12-08T18:00:00 (240.8 min, 13935 samples at ~1.0 s).  Machine: Intel(R) Xeon(R) Silver 4216 CPU @ 2.10GHz, 32 hardware threads, 30.5 GiB RAM.  Report made 2026-12-08 18:00:02.

## 1. Answer in four lines
- **CPU, headless backend** (host + core + module backends; GUIs excluded): mean 11.73, p95 15.89, max 20.44 cores of this PC (= 36.7 % / 49.7 % / 63.9 % of 32 threads).
- **CPU, everything of yours incl. GUIs**: mean 12.30, p95 16.51, max 21.02 cores (GUIs alone: mean 0.57).
- **RAM (PSS, backend)**: mean 3252 MiB, peak 4343 MiB -> with 30 % headroom 5.5 GB -> choose >= 8 GB.
- **Network**: busiest data NIC peak 7077 Mb/s (7.08 Gb/s); kernel softirq (NIC) cost mean 1.18 cores, p95 1.33.

## 2. Per program (cores are fractions of ONE core of this CPU; 1.00 = one core fully busy)

| program | kind | mean | p95 | p99 | max | hottest thread p95 | mean PSS MB | peak PSS MB | threads | disk MB/s |
|---|---|---|---|---|---|---|---|---|---|---|
| FPGA host (rx_channelize_v6) | backend | 3.33 | 3.68 | 3.90 | 4.38 | 0.80 | 390 | 399 | 20 | 0.01 |
| Scheduler core (mon_scheduler) | backend | 2.14 | 2.35 | 2.48 | 2.91 | 0.95 | 441 | 577 | 49 | 0.00 |
| Core dashboard (mon_dashboard) | gui | 0.16 | 0.20 | 0.22 | 0.42 | 0.20 | 36 | 38 | 7 | 0.00 |
| Drone module | mixed | 3.25 | 6.92 | 7.90 | 10.97 | 0.94 | 1777 | 2190 | 54 | 0.05 |
| Terrestrial backend | backend | 0.07 | 0.14 | 0.15 | 0.49 | 0.02 | 153 | 155 | 172 | 0.00 |
| Terrestrial UI | gui | 0.23 | 0.29 | 0.35 | 0.55 | 0.28 | 61 | 81 | 17 | 0.00 |
| Air/Maritime backend | backend | 0.03 | 0.15 | 0.38 | 1.48 | 0.03 | 56 | 56 | 113 | 0.00 |
| Air/Maritime UI | gui | 0.06 | 0.08 | 0.10 | 0.18 | 0.08 | 39 | 45 | 13 | 0.00 |
| Cellular/IMSI dashboard | gui | 0.01 | 0.02 | 0.20 | 0.33 | 0.02 | 61 | 74 | 13 | 0.00 |
| Cellular/IMSI backend | backend | 2.70 | 4.12 | 4.37 | 4.91 | 0.58 | 331 | 1328 | 46 | 0.05 |
| GNSS module | mixed | 0.03 | 0.06 | 0.07 | 0.29 | 0.05 | 32 | 34 | 17 | 0.00 |
| DF / AoA | mixed | 0.19 | 0.24 | 0.28 | 0.39 | 0.15 | 72 | 73 | 45 | 0.00 |
| Main UI / ops console / FPGA UI | gui | 0.11 | 0.15 | 0.19 | 0.58 | 0.10 | 100 | 103 | 47 | 0.00 |
| Monitoring tools (this) | tool | 0.04 | 0.12 | 0.17 | 0.62 | 0.12 | 26 | 129 | 2 | 0.00 |
| everything else (kernel, desktop, other apps, IRQ) | - | 0.77 | 1.87 | 2.94 | 12.04 | - | - | - | - | - |
| whole PC busy | - | 13.09 | 17.27 | 18.96 | 28.16 | - | - | - | - | - |

Totals are computed per sample then summarised (the peak of the sum, not the sum of peaks).  PSS = memory shared libraries counted once, the honest figure for sizing.  Kernel work inside softirq/IRQ (NIC receive) is in 'everything else' and listed separately in section 4.

## 3. Hottest threads (a thread cannot be spread over cores: this decides the minimum core speed)

| program | thread | mean | max | samples >= 50 % | samples >= 80 % |
|---|---|---|---|---|---|
| Cellular/IMSI backend | LTESniffer (tid 3122267) | 0.99 | 1.05 | 100.0 % | 100.0 % |
| Cellular/IMSI backend | LTESniffer (tid 2940766) | 0.88 | 1.10 | 87.8 % | 85.4 % |
| Scheduler core (mon_scheduler) | mon_scheduler (tid 2941427) | 0.88 | 0.99 | 100.0 % | 92.4 % |
| Scheduler core (mon_scheduler) | mon_scheduler (tid 3122111) | 0.87 | 0.90 | 100.0 % | 85.7 % |
| Scheduler core (mon_scheduler) | mon_scheduler (tid 2714542) | 0.87 | 1.18 | 100.0 % | 91.3 % |
| Scheduler core (mon_scheduler) | mon_scheduler (tid 3131971) | 0.87 | 1.06 | 100.0 % | 92.9 % |
| Scheduler core (mon_scheduler) | mon_scheduler (tid 2944324) | 0.87 | 1.09 | 99.8 % | 91.7 % |
| Scheduler core (mon_scheduler) | mon_scheduler (tid 3047737) | 0.87 | 1.04 | 100.0 % | 91.2 % |
| Scheduler core (mon_scheduler) | mon_scheduler (tid 3122549) | 0.79 | 1.01 | 91.1 % | 80.9 % |
| FPGA host (rx_channelize_v6) | exe (tid 2714501) | 0.73 | 0.93 | 100.0 % | 6.9 % |
| FPGA host (rx_channelize_v6) | exe (tid 2944273) | 0.73 | 0.93 | 100.0 % | 6.7 % |
| FPGA host (rx_channelize_v6) | rx_channelize_v (tid 3047626) | 0.73 | 0.90 | 100.0 % | 6.4 % |
| FPGA host (rx_channelize_v6) | exe (tid 3131928) | 0.73 | 0.91 | 100.0 % | 5.3 % |
| FPGA host (rx_channelize_v6) | exe (tid 2941376) | 0.72 | 0.90 | 98.6 % | 7.2 % |
| FPGA host (rx_channelize_v6) | rx_channelize_v (tid 3122504) | 0.71 | 0.82 | 100.0 % | 3.7 % |

## 4. Network, kernel, disk

| interface | rx mean Mb/s | rx p95 | rx max | tx mean | tx max | rx pkt/s max | drops+errors |
|---|---|---|---|---|---|---|---|
| enp101s0 | 645.3 | 658.7 | 1303.5 | 0.2 | 1.7 | 108339 | 2 |
| enp180s0 | 3455.1 | 3561.0 | 7077.3 | 0.1 | 3.8 | 584667 | 5 |
| lo | 13390.4 | 15050.2 | 16196.8 | 13390.4 | 16196.8 | 48263 | 0 |

`lo` = local ZeroMQ traffic between host, core and modules: on an SBC it costs memory bandwidth and CPU, not a NIC.  Kernel (system+irq+softirq): mean 4.56 cores, p95 5.03; softirq alone mean 1.18, p95 1.33, max 1.54.  Disk writes of your programs: mean 0.11 MB/s, max 18.21 MB/s.

## 5. By host configuration (phase = rx_channelize_v6 --lanes / --bw / --raw-lanes / --mode)

| configuration | samples | backend mean | p95 | max | host mean | core mean |
|---|---|---|---|---|---|---|
| `lanes=0,2,1,3 bw=20000000,100000000,200000,20000000 raw=0,1,2,3 mode=mon` | 13838 | 11.75 | 15.89 | 20.44 | 3.33 | 2.14 |
| `host-down` | 3 | 1.43 | 1.75 | 1.75 | 0.00 | 0.00 |
| `lanes=0,2,1,3 bw=20000000,100000000,800000,20000000 raw=0,1,2,3 mode=mon` | 78 | 10.68 | 16.99 | 18.38 | 2.98 | 1.83 |
| `lanes=0,2,1,3 bw=20000000,100000000,1000000,20000000 raw=0,2,3 mode=mon` | 16 | 6.28 | 10.70 | 12.94 | 2.14 | 0.98 |

## 6. SBC sizing

Assumptions (change with --sbc-ratio / --headroom): 30 % headroom; **per-core speed of the SBC relative to one core of this PC is an assumption, not a measurement** -- the table shows how the answer moves.  Vectorised FFT/FIR code (AVX2/AVX-512 here, NEON 128-bit on ARM) usually widens the gap.  The only trustworthy number is the same `mon_scheduler` + host run on the candidate board.

| SBC core speed vs this PC | SBC cores for p95 load | SBC cores for max load | hottest thread fits |
|---|---|---|---|
| 0.35 x | 60 | 76 | NO |
| 0.50 x | 42 | 54 | NO |
| 0.70 x | 30 | 38 | NO |
| 1.00 x | 21 | 27 | NO |

- Scheduler core (mon_scheduler) hottest thread p95 = 0.95 of a Xeon core: the SBC core must be >= 1.18 x this PC's core speed (or that work must be split across threads).
- RAM: 8 GB minimum (backend PSS peak 4343 MiB + 30 %); 8 GB if the GUIs/desktop stay on the same board (PSS peak 4648 MiB).
- Network: data peak 7077 Mb/s over the data NICs -> needs 2 x 10 GbE (the X310 has 2 SFP+; one link carries up to ~9.8 Gb/s).
- GUIs (Core dashboard (mon_dashboard), Terrestrial UI, Air/Maritime UI, Cellular/IMSI dashboard, Main UI / ops console / FPGA UI): 0.57 cores mean -- keep them on the operator PC if the SBC is headless; 'mixed' programs (drone, GNSS, DF) contain both and could not be split here, so the backend figure above is an upper bound for them.
- Only the configuration(s) and activity seen in this run are covered: sizing for a busier day needs a run with all modules scanning (see timeline).

## 7. Timeline (starts, stops, configuration changes, marks)

- 2026-12-08T13:59:08  **run**  proc_monitor started, 32 hardware threads
- 2026-12-08T13:59:08  **start**  FPGA host (rx_channelize_v6) running (2 processes)
- 2026-12-08T13:59:08  **start**  Scheduler core (mon_scheduler) running (1 process)
- 2026-12-08T13:59:08  **start**  Core dashboard (mon_dashboard) running (1 process)
- 2026-12-08T13:59:08  **start**  Drone module running (4 processes)
- 2026-12-08T13:59:08  **start**  Terrestrial backend running (3 processes)
- 2026-12-08T13:59:08  **start**  Terrestrial UI running (1 process)
- 2026-12-08T13:59:08  **start**  Air/Maritime backend running (3 processes)
- 2026-12-08T13:59:08  **start**  Air/Maritime UI running (1 process)
- 2026-12-08T13:59:08  **start**  Cellular/IMSI dashboard running (1 process)
- 2026-12-08T13:59:08  **start**  Cellular/IMSI backend running (3 processes)
- 2026-12-08T13:59:08  **start**  GNSS module running (1 process)
- 2026-12-08T13:59:08  **start**  DF / AoA running (4 processes)
- 2026-12-08T13:59:08  **start**  Main UI / ops console / FPGA UI running (3 processes)
- 2026-12-08T13:59:08  **start**  Monitoring tools (this) running (2 processes)
- 2026-12-08T13:59:08  **config**  host: bash ./v6_host_loop.sh /home/avgarde-imsi-2/MyAV/v6/host/rx_channelize_v6 --mainapp --lanes 0,2,1,3 --mode mon --addr 192.168.40.2 --addr2 192.168.30.2 --bw 20000000,100000000,200000,20000000 --thr-db 9 --raw-lanes 0,1,2,3 --log /home/avgarde-imsi-2/MAIN_APP_V6/run_logs/rx_channelize_v6_run.log
- 2026-12-08T15:20:15  **stop**  Core dashboard (mon_dashboard) stopped
- 2026-12-08T15:20:16  **stop**  Scheduler core (mon_scheduler) stopped
- 2026-12-08T15:20:17  **stop**  FPGA host (rx_channelize_v6) stopped
- 2026-12-08T15:20:17  **config**  host: not running
- 2026-12-08T15:20:18  **start**  FPGA host (rx_channelize_v6) running (2 processes)
- 2026-12-08T15:20:18  **config**  host: bash ./v6_host_loop.sh /home/avgarde-imsi-2/MyAV/v6/host/rx_channelize_v6 --mainapp --lanes 0,2,1,3 --mode mon --addr 192.168.40.2 --addr2 192.168.30.2 --bw 20000000,100000000,800000,20000000 --thr-db 9 --raw-lanes 0,1,2,3 --log /home/avgarde-imsi-2/MAIN_APP_V6/run_logs/rx_channelize_v6_run.log
- 2026-12-08T15:20:26  **start**  Scheduler core (mon_scheduler) running (1 process)
- 2026-12-08T15:20:28  **start**  Core dashboard (mon_dashboard) running (1 process)
- 2026-12-08T15:21:38  **stop**  Scheduler core (mon_scheduler) stopped
- 2026-12-08T15:21:38  **stop**  Core dashboard (mon_dashboard) stopped
- 2026-12-08T15:21:39  **stop**  FPGA host (rx_channelize_v6) stopped
- 2026-12-08T15:21:39  **config**  host: not running
- 2026-12-08T15:21:40  **start**  FPGA host (rx_channelize_v6) running (2 processes)
- 2026-12-08T15:21:40  **config**  host: bash ./v6_host_loop.sh /home/avgarde-imsi-2/MyAV/v6/host/rx_channelize_v6 --mainapp --lanes 0,2,1,3 --mode mon --addr 192.168.40.2 --addr2 192.168.30.2 --bw 20000000,100000000,200000,20000000 --thr-db 9 --raw-lanes 0,1,2,3 --log /home/avgarde-imsi-2/MAIN_APP_V6/run_logs/rx_channelize_v6_run.log
- 2026-12-08T15:22:14  **start**  Scheduler core (mon_scheduler) running (1 process)
- 2026-12-08T15:22:16  **start**  Core dashboard (mon_dashboard) running (1 process)
- 2026-12-08T16:16:53  **stop**  Terrestrial UI stopped
- 2026-12-08T16:16:54  **start**  Terrestrial UI running (1 process)
- 2026-12-08T16:21:48  **mark**  host restart: new binary with raw-lane wedge -> exit 7 (lane 1 wedged again 15:58)
- 2026-12-08T16:21:55  **stop**  Scheduler core (mon_scheduler) stopped
- 2026-12-08T16:21:57  **start**  Scheduler core (mon_scheduler) running (1 process)
- 2026-12-08T17:03:40  **stop**  Core dashboard (mon_dashboard) stopped
- 2026-12-08T17:03:41  **stop**  Scheduler core (mon_scheduler) stopped
- 2026-12-08T17:03:42  **config**  host: bash ./v6_host_loop.sh /home/avgarde-imsi-2/MyAV/v6/host/rx_channelize_v6 --mainapp --lanes 0,2,1,3 --mode mon --addr 192.168.40.2 --addr2 192.168.30.2 --bw 20000000,100000000,1000000,20000000 --thr-db 9 --raw-lanes 0,2,3 --log /home/avgarde-imsi-2/MAIN_APP_V6/run_logs/rx_channelize_v6_run.log
- 2026-12-08T17:03:46  **start**  Scheduler core (mon_scheduler) running (1 process)
- 2026-12-08T17:03:47  **start**  Core dashboard (mon_dashboard) running (1 process)
- 2026-12-08T17:03:56  **stop**  Scheduler core (mon_scheduler) stopped
- 2026-12-08T17:03:56  **stop**  Core dashboard (mon_dashboard) stopped
- 2026-12-08T17:03:58  **stop**  FPGA host (rx_channelize_v6) stopped
- 2026-12-08T17:03:58  **config**  host: not running
- 2026-12-08T17:03:59  **start**  FPGA host (rx_channelize_v6) running (2 processes)
- 2026-12-08T17:03:59  **config**  host: bash ./v6_host_loop.sh /home/avgarde-imsi-2/MyAV/v6/host/rx_channelize_v6 --mainapp --lanes 0,2,1,3 --mode mon --addr 192.168.40.2 --addr2 192.168.30.2 --bw 20000000,100000000,200000,20000000 --thr-db 9 --raw-lanes 0,1,2,3 --log /home/avgarde-imsi-2/MAIN_APP_V6/run_logs/rx_channelize_v6_run.log
- 2026-12-08T17:04:02  **start**  Scheduler core (mon_scheduler) running (1 process)
- 2026-12-08T17:04:03  **start**  Core dashboard (mon_dashboard) running (1 process)
- 2026-12-08T17:08:10  **stop**  Scheduler core (mon_scheduler) stopped
- 2026-12-08T17:08:12  **start**  Scheduler core (mon_scheduler) running (1 process)
- 2026-12-08T18:00:00  **run**  proc_monitor stopped after 13935 samples

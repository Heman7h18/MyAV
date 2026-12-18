# System Monitoring & Analysis Report

- **Window:** `2026-12-08 13:48:56` to `2026-12-08 18:00:00` (4.18 h / 15064 s, 14764 samples)
- **Source CSV:** `/home/avgarde-imsi-2/MAIN_APP_V6/run_logs/sys_monitor_20261208_134855.csv`
- **Overall Verdict:** **WARN: Ethernet drops/errors observed (52 drops, 7 errs)**

## 1. Executive Summary
- **CPU (32 cores):** min `3.6%`, avg `42.7%`, p95 `56.4%`, max `85.8%`
- **Memory (30.5 GiB total):** start `14.52 GiB`, avg `14.64 GiB`, p95 `15.51 GiB`, max `16.19 GiB`, end `15.18 GiB` (net `+0.66 GiB`, `+0.16 GiB/h`); max swap `0.13 GiB`
- **Ethernet Drops/Errors (this session):** `52` RX drops, `7` RX errors across all NICs

## 2. GPUs
| GPU | Power State | Utilization | Details |
| --- | --- | --- | --- |
| GPU 1 | D0 | N/A | mgag200 (onboard/display, no hardware load counter) |
| GPU 2 | D0 | N/A | NVIDIA (Failed to initialize NVML: Driver/library version mismatch) |

## 3. Ethernet Connections
| Interface | State | Link (Mbps) | RX Avg (Mbps) | RX p95 (Mbps) | RX Max (Mbps) | TX Avg (Mbps) | Total RX (GB) | Total TX (GB) | Run RX Drops | Run RX Errors |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| eno1 | DOWN | 0 | 0.00 | 0.00 | 0.00 | 0.00 | 0.000 | 0.000 | 0 | 0 |
| eno2 | DOWN | 0 | 0.00 | 0.00 | 0.00 | 0.00 | 0.000 | 0.000 | 0 | 0 |
| eno3 | UP | 100 | 0.03 | 0.13 | 19.92 | 0.05 | 0.060 | 0.098 | 52 | 0 |
| eno4 | DOWN | 0 | 0.00 | 0.00 | 0.00 | 0.00 | 0.000 | 0.000 | 0 | 0 |
| enp101s0 | UP | 10000 | 645.53 | 661.17 | 1323.00 | 0.18 | 1215.663 | 0.332 | 0 | 2 |
| enp180s0 | UP | 10000 | 3455.61 | 3576.46 | 7095.24 | 0.08 | 6507.530 | 0.154 | 0 | 5 |

## 4. Per-Core CPU Breakdown (32 Cores)
| Core | Min % | Avg % | p95 % | Max % | Time >=90% |
| --- | ---: | ---: | ---: | ---: | ---: |
| cpu0 | 0.0 | 39.4 | 74.0 | 100.0 | 1.0% |
| cpu1 | 0.0 | 35.6 | 71.3 | 100.0 | 0.6% |
| cpu2 | 0.0 | 38.7 | 73.0 | 100.0 | 1.0% |
| cpu3 | 0.0 | 39.9 | 73.0 | 100.0 | 1.1% |
| cpu4 | 0.0 | 31.3 | 63.7 | 100.0 | 0.5% |
| cpu5 | 0.0 | 29.5 | 59.0 | 100.0 | 0.2% |
| cpu6 | 0.0 | 29.7 | 60.0 | 100.0 | 0.3% |
| cpu7 | 0.0 | 31.9 | 62.4 | 100.0 | 0.4% |
| cpu8 | 0.0 | 27.3 | 54.5 | 100.0 | 0.2% |
| cpu9 | 0.0 | 27.9 | 55.9 | 100.0 | 0.2% |
| cpu10 | 0.0 | 56.3 | 71.4 | 100.0 | 0.1% |
| cpu11 | 0.0 | 56.6 | 71.7 | 100.0 | 0.2% |
| cpu12 | 0.0 | 56.1 | 71.1 | 100.0 | 0.1% |
| cpu13 | 0.0 | 56.6 | 71.7 | 100.0 | 0.2% |
| cpu14 | 0.0 | 56.8 | 72.0 | 100.0 | 0.2% |
| cpu15 | 0.0 | 57.2 | 72.8 | 100.0 | 0.3% |
| cpu16 | 0.0 | 33.1 | 72.4 | 100.0 | 0.6% |
| cpu17 | 0.0 | 41.2 | 78.6 | 100.0 | 1.9% |
| cpu18 | 0.0 | 41.5 | 78.6 | 100.0 | 1.6% |
| cpu19 | 0.0 | 32.3 | 70.0 | 100.0 | 0.8% |
| cpu20 | 0.0 | 37.7 | 78.0 | 100.0 | 1.8% |
| cpu21 | 0.0 | 38.8 | 75.0 | 100.0 | 1.8% |
| cpu22 | 0.0 | 37.9 | 75.3 | 100.0 | 1.5% |
| cpu23 | 0.0 | 34.5 | 73.3 | 100.0 | 1.2% |
| cpu24 | 0.0 | 37.9 | 76.2 | 100.0 | 1.9% |
| cpu25 | 0.0 | 31.3 | 69.0 | 100.0 | 0.8% |
| cpu26 | 0.0 | 56.3 | 72.0 | 100.0 | 0.3% |
| cpu27 | 0.0 | 56.6 | 71.9 | 100.0 | 0.3% |
| cpu28 | 0.0 | 55.8 | 71.3 | 100.0 | 0.2% |
| cpu29 | 0.0 | 56.5 | 71.9 | 100.0 | 0.3% |
| cpu30 | 0.0 | 56.4 | 71.6 | 100.0 | 0.3% |
| cpu31 | 0.0 | 56.9 | 72.0 | 100.0 | 0.4% |

## 5. Anomalies & Events
- Total flagged events: **53** (showing first 100):
  - `2026-12-08T13:50:08` **NIC DROP**: eno3 +1 RX drops (run total 1)
  - `2026-12-08T13:50:23` **NIC DROP**: eno3 +1 RX drops (run total 2)
  - `2026-12-08T13:50:42` **NIC DROP**: eno3 +1 RX drops (run total 3)
  - `2026-12-08T13:51:10` **NIC DROP**: eno3 +1 RX drops (run total 4)
  - `2026-12-08T13:52:08` **NIC DROP**: eno3 +1 RX drops (run total 5)
  - `2026-12-08T13:58:33` **NIC DROP**: eno3 +1 RX drops (run total 6)
  - `2026-12-08T14:03:54` **NIC DROP**: eno3 +1 RX drops (run total 7)
  - `2026-12-08T14:10:31` **NIC DROP**: eno3 +1 RX drops (run total 8)
  - `2026-12-08T14:13:46` **NIC DROP**: eno3 +1 RX drops (run total 9)
  - `2026-12-08T14:26:54` **NIC DROP**: eno3 +1 RX drops (run total 10)
  - `2026-12-08T14:33:21` **NIC DROP**: eno3 +1 RX drops (run total 11)
  - `2026-12-08T14:33:28` **NIC DROP**: eno3 +1 RX drops (run total 12)
  - `2026-12-08T14:37:16` **NIC DROP**: eno3 +1 RX drops (run total 13)
  - `2026-12-08T14:38:30` **NIC DROP**: eno3 +1 RX drops (run total 14)
  - `2026-12-08T14:47:58` **NIC DROP**: eno3 +1 RX drops (run total 15)
  - `2026-12-08T14:48:11` **NIC DROP**: eno3 +1 RX drops (run total 16)
  - `2026-12-08T14:51:41` **NIC DROP**: eno3 +1 RX drops (run total 17)
  - `2026-12-08T14:52:18` **NIC DROP**: eno3 +1 RX drops (run total 18)
  - `2026-12-08T14:53:15` **NIC DROP**: eno3 +1 RX drops (run total 19)
  - `2026-12-08T14:53:16` **NIC DROP**: eno3 +2 RX drops (run total 21)
  - `2026-12-08T14:54:49` **NIC DROP**: eno3 +1 RX drops (run total 22)
  - `2026-12-08T14:55:20` **NIC DROP**: eno3 +1 RX drops (run total 23)
  - `2026-12-08T14:55:32` **NIC DROP**: eno3 +1 RX drops (run total 24)
  - `2026-12-08T14:57:14` **NIC DROP**: eno3 +1 RX drops (run total 25)
  - `2026-12-08T14:58:00` **NIC DROP**: eno3 +1 RX drops (run total 26)
  - `2026-12-08T15:07:16` **NIC DROP**: eno3 +1 RX drops (run total 27)
  - `2026-12-08T15:07:49` **NIC DROP**: eno3 +1 RX drops (run total 28)
  - `2026-12-08T15:39:05` **NIC DROP**: eno3 +1 RX drops (run total 29)
  - `2026-12-08T15:41:21` **NIC DROP**: eno3 +1 RX drops (run total 30)
  - `2026-12-08T15:41:29` **NIC DROP**: eno3 +1 RX drops (run total 31)
  - `2026-12-08T15:41:37` **NIC DROP**: eno3 +1 RX drops (run total 32)
  - `2026-12-08T15:52:43` **NIC DROP**: eno3 +1 RX drops (run total 33)
  - `2026-12-08T15:53:44` **NIC DROP**: eno3 +1 RX drops (run total 34)
  - `2026-12-08T15:53:45` **NIC DROP**: eno3 +1 RX drops (run total 35)
  - `2026-12-08T16:02:46` **NIC DROP**: eno3 +1 RX drops (run total 36)
  - `2026-12-08T16:09:43` **NIC DROP**: eno3 +1 RX drops (run total 37)
  - `2026-12-08T16:09:53` **NIC DROP**: eno3 +1 RX drops (run total 38)
  - `2026-12-08T16:13:25` **HIGH CPU**: Total CPU 85.8%
  - `2026-12-08T16:13:26` **HIGH CPU**: Total CPU 85.5%
  - `2026-12-08T16:41:27` **NIC DROP**: eno3 +1 RX drops (run total 39)
  - `2026-12-08T16:41:40` **NIC DROP**: eno3 +1 RX drops (run total 40)
  - `2026-12-08T16:44:43` **NIC DROP**: eno3 +1 RX drops (run total 41)
  - `2026-12-08T16:45:43` **NIC DROP**: eno3 +1 RX drops (run total 42)
  - `2026-12-08T16:51:46` **NIC DROP**: eno3 +1 RX drops (run total 43)
  - `2026-12-08T16:52:26` **NIC DROP**: eno3 +1 RX drops (run total 44)
  - `2026-12-08T16:59:04` **NIC DROP**: eno3 +1 RX drops (run total 45)
  - `2026-12-08T17:07:41` **NIC DROP**: eno3 +1 RX drops (run total 46)
  - `2026-12-08T17:08:48` **NIC DROP**: eno3 +1 RX drops (run total 47)
  - `2026-12-08T17:12:06` **NIC DROP**: eno3 +1 RX drops (run total 48)
  - `2026-12-08T17:34:15` **NIC DROP**: eno3 +1 RX drops (run total 49)
  - `2026-12-08T17:53:29` **NIC DROP**: eno3 +1 RX drops (run total 50)
  - `2026-12-08T17:54:54` **NIC DROP**: eno3 +1 RX drops (run total 51)
  - `2026-12-08T17:56:06` **NIC DROP**: eno3 +1 RX drops (run total 52)

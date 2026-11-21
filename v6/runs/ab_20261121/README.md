# 2026-11-21 lane-death tests (one lane, lane 0; B210 noise as the load)

| file | setting | result |
|---|---|---|
| `ab_A100.txt` | BW 100, B210 1.6 MHz noise on the ch0/ch1 boundary (458.606 MHz), 150 s | 17 deaths at 3.42 Gb/s (34 % link) |
| `ab_B80.txt` | BW 80, same noise on the ch0/ch1 boundary (456.106 MHz), 150 s | 1 death, at the B210 switch-on (all 4 channels open) |
| `ab_C65.txt` | BW 65, noise on the ch1/ch2 boundary (470.481 MHz), 150 s | 2 channels open, 0 steady deaths; 1 death at a B210 restart (all 4 open, 340k pkt/s) |
| `ab_D65.txt` | BW 65, same + B210 image in ch3, 160 s | third channel did not stay open; 2 deaths at the switch-on only |
| `fix.txt`, `fix_ctl.txt` | fixed host, BW 100, `--auto-max 2`, manual `start` at t=106 s | restart held 58 s then ran by itself; manual start cleared the hold |

Scripts: `abtest.sh` (host + B210 relaunch loop), `fixtest.sh`. Host started with `--oversubscribe --auto-max 100`
(A-D) so every death restarts and is counted. Root tuning applied (ring 8184, rmem 128 MB, backlog 250000, RPS fff,
governor performance). The host's own run logs are the `rx_v6_20261121_*.log` files in `v6/runs/`.

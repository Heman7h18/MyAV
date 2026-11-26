# v6 on the NI 2945 -- run guide (2026-11-26)

Every command here was checked against the tools on 2026-11-26 (host `v6/host/rx_channelize_v6` md5 ac72fc4c).
Run each block in its own terminal. Use a FRESH terminal for the GUI and the HackRF (no conda env active there).

## 0. Facts you need

| item | value |
|---|---|
| link A | PC `enp101s0` -> USRP SFP+ port 1 = `192.168.40.2` |
| link B | PC `enp180s0` -> USRP SFP+ port 0 = `192.168.30.2` |
| lanes | 0 = Radio_0 port 0 (RF0, antenna RX1), 1 = Radio_0 port 1 (RF0, RX2), 2 = Radio_1 port 0 (RF1, RX1), 3 = Radio_1 port 1 (RF1, RX2) |
| one link only (`--addr` only) | every lane goes over that link |
| two links (`--addr` + `--addr2`) | lanes alternate in `--lanes` order: 1st -> A, 2nd -> B, 3rd -> A, 4th -> B |
| channels of a lane at BW B (MS/s) | ch0 = LO (width B/4), ch1 = LO + B/4, ch2 = LO +- B/2 (the band edge, both ends), ch3 = LO - B/4 |
| at BW 72, LO 446.106 MHz | ch0 437.1-455.1, ch1 455.1-473.1 (centre 464.106), ch2 473.1-482.1 + 410.1-419.1 (centre 482.106), ch3 419.1-437.1 (centre 428.106) MHz |
| link load, all channels open | 72 MS/s lane = 4.89 Gb/s; 72 + 72 on one link = 9.79 Gb/s = 98 % (needs `--oversubscribe`) |
| TwinRX gain | 0..93 dB; noise floor flat up to ~60, so 60 is a good working gain |
| detector | opens a channel >= 6 dB over its learned floor (`--thr-db`, minimum effective 6), keeps it open 350 ms after the signal goes |

## 1. Before every session (terminal 1)

```bash
cd ~/MyAV
ethtool enp180s0 | grep -E "Speed|Link detected"        # want: Speed: 10000Mb/s, Link detected: yes
ping -c3 192.168.30.2                                   # link B answers
bash check_device_free.sh | tail -1                     # want: device free
cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor   # want: performance
```
Check the image (the USRP has fallen back to a stock image before):
```bash
source ~/miniforge3/etc/profile.d/conda.sh && conda activate rfnoc3
uhd_usrp_probe --args "addr=192.168.30.2" 2>&1 | grep -E "FPGA Version|pfbquad|DDC_|TwinRX RX"
conda deactivate
```
Want: `FPGA Version: 36.0`, `0/DDC_0..3`, `0/pfbquad_0..3`, `TwinRX RX0/RX1`. If you see DUC / no pfbquad: re-flash v6 first.

## 2. The 3-minute test: link B only, lanes 0 + 2 at 72 MS/s, all 8 channels filled

### Way A -- by hand (4 terminals)

**Terminal 1, host** (DF: one LO / BW for both lanes, one synchronised start):
```bash
cd ~/MyAV && ./v6/host/rx_channelize_v6 --lanes 0,2 --addr 192.168.30.2 --bw 72e6 --freq 446.106e6 --gain 60 --thr-db 6 --oversubscribe --secs 0
```
Wait for `G start ... proof=PASS` and the `t=  1s | lane0 ...` lines.

**Terminal 2, GUI** (same values as the host):
```bash
cd ~/MyAV && /usr/bin/python3 v6/grc/quad_v6_operator.py --lanes 0,2 --lo-mhz 446.106 --bw-msps 72 --gain-db 60 --thr-db 6
```

**Terminal 3, HackRF** -- 16 MHz noise hopped over the 4 channel centres of the lanes, 60 ms each (all 4 revisited every 240 ms
< 350 ms hang -> every channel stays open), 3 minutes:
```bash
cd ~/MyAV && /usr/bin/python3 v6/runs/cores_20261123/hackrf_burst.py --freq 446.106e6 --bw 16e6 --on 1 --off 0 --vga 20 --hop 0,18e6,36e6,-18e6 --dwell 0.06 --secs 180
```

**Terminal 4, loss counters live** (optional):
```bash
watch -n1 'ethtool -S enp180s0 | grep -E "^ +InPackets:|^ +InDroppedDma:"; nstat -az UdpRcvbufErrors | tail -1'
```

**What PASS looks like** (terminal 1, each second): `mask f open% 100 100 100 100` on lane0 AND lane2, about 413,800 pkt/s per
lane, `link 9.7x Gb/s = 98 %`, and `gap 0 ovf 0 drop 0`; no `*** lane N dead` lines; `InDroppedDma` and `UdpRcvbufErrors`
not rising.

**Stop**: HackRF ends by itself after 180 s. Close the GUI window. In terminal 1 press Ctrl-C ONCE and wait for
`V6 VERDICT: PASS|FAIL` (never twice, never kill: an unclean stop leaves `clr_bad` for the next start). Read the SUMMARY:
per lane `packets`, `seq gaps`, `uhd ovf`, `host_drop`, `restarts`, `dead`. The run log path is printed at the top
(`v6/runs/rx_v6_<date>_<time>_<pid>.log`).

### Way B -- one command with full packet accounting (the runner)

Starts the host (its defaults, MON mode), the GUI, the HackRF hop, live counters, sets gain 60 for 180 s, stops everything,
then prints the whole-step accounting (NIC / softnet / socket / host drops, deaths, per-onset table). Nothing else running.
```bash
cd ~/MyAV && ADDR=192.168.30.2 RPS=1ff HOSTDEF=1 OVERSUB=1 THR=6 HI=60 UP=180 DOWN=1 HACKRF="--freq 446.106e6 --bw 16e6 --on 1 --off 0 --vga 20 --hop 0,18e6,36e6,-18e6 --dwell 0.06" bash v6/runs/cores_20261123/run_try.sh linkB_7272 256 0 0,2 72e6 1
```
Results: `v6/runs/cores_20261123/runs/linkB_7272_try<n>.*` (`.flow.txt` = accounting, `.host.log`, `.onsets_result.txt`).
`try2, try3 ...` = the host refused a start because both lanes' interrupts hashed to one CPU (exit 3); the runner retries.

## 3. Changing parameters

### While the host runs (no restart): `v6/tools/v6ctl.py`, or the GUI controls
```bash
/usr/bin/python3 v6/tools/v6ctl.py status
/usr/bin/python3 v6/tools/v6ctl.py gain 50          # every lane, 0..93 dB
/usr/bin/python3 v6/tools/v6ctl.py thr 9            # detector threshold 0..24 dB (6 is the effective minimum)
/usr/bin/python3 v6/tools/v6ctl.py freq 2.4e9       # LO of every lane (restarts the lanes; DF = one synchronised start)
/usr/bin/python3 v6/tools/v6ctl.py bw 40e6          # BW of every lane (refused if all-open would overload the link)
/usr/bin/python3 v6/tools/v6ctl.py stop             # halt the lanes (host keeps running)
/usr/bin/python3 v6/tools/v6ctl.py start            # start them again
```
MON mode only -- one lane: add the lane number: `gain 40 2`, `freq 446.5e6 0`, `bw 20e6 2`. In DF a lane number is refused.
After a change from the terminal, the GUI's start values differ: the GUI shows an alert (host LO / BW != GUI) -- harmless,
or restart the GUI with the new values.

### At start (host options; give the GUI the SAME values)
| what | host | GUI |
|---|---|---|
| lanes | `--lanes 0,2` (any of 0..3) | `--lanes 0,2` |
| one link | `--addr 192.168.30.2` (B) or `--addr 192.168.40.2` (A) | -- |
| two links | `--addr 192.168.40.2 --addr2 192.168.30.2` | -- |
| BW (MS/s) | `--bw 72e6` (0.1 .. 100 MS/s) | `--bw-msps 72` |
| LO | `--freq 446.106e6` | `--lo-mhz 446.106` |
| gain | `--gain 60` | `--gain-db 60` |
| threshold | `--thr-db 6` | `--thr-db 6` |
| DF (default) | one LO / BW for all lanes, one synchronised start | `--mode df` (default) |
| MON | `--mode mon --freq 446e6,2.4e9 --bw 72e6,20e6` (lists in `--lanes` order); each lane starts / retunes alone | `--mode mon --lo-mhz 446,2400 --bw-msps 72,20` |
| run time | `--secs 180` (0 = until Ctrl-C) | -- |
| above 90 % of a link | `--oversubscribe` | -- |
| antenna | `--antenna auto` (port 0 RX1, port 1 RX2) or `RX1` / `RX2` for all | -- |

Link budget, all channels open: lane wire Gb/s ~= 0.068 x BW (MS/s). Sum per link <= 9.0 Gb/s without `--oversubscribe`
(e.g. 2 x 66 MS/s on one link), up to 9.79 Gb/s (2 x 72) with it. 100 MS/s per lane = 6.8 Gb/s: only ONE such lane per link,
and per the 11-25 tests one PC core per lane is the limit there.

### HackRF -- which channels to fill
Rules: the HackRF makes at most ~18 MHz of noise (`--rate` up to 20e6, `--bw` <= 0.9 x rate). Channel width = BW / 4.
Use `--bw` ~= 0.9 x BW / 4 so the noise stays inside one channel. Channel centres = `--freq` (= LO) plus these `--hop` offsets:
ch0 `0`, ch1 `+BW/4`, ch2 `+BW/2` (half of that noise falls outside the band -- fine), ch3 `-BW/4`.
Hop rule: number of positions x `--dwell` < 0.35 s (the hang), else a channel closes between visits. Keep `--amp 0`
(cabled). Level: gain 60 + `--vga 20` opened every channel on 11-25; a channel stays shut -> raise `--vga` by 5 (max 47).

| want | command (LO 446.106 MHz, BW 72) |
|---|---|
| all 4 channels | `... hackrf_burst.py --freq 446.106e6 --bw 16e6 --on 1 --off 0 --vga 20 --hop 0,18e6,36e6,-18e6 --dwell 0.06 --secs 180` |
| ch1 + ch2 + ch3 | `... --hop 18e6,36e6,-18e6 --dwell 0.08 ...` |
| ch1 + ch2 | `... --hop 18e6,36e6 --dwell 0.1 ...` |
| only ch1 | `... hackrf_burst.py --freq 464.106e6 --bw 16e6 --on 1 --off 0 --vga 20 --secs 180` (no `--hop`) |
| only ch0 | `--freq 446.106e6`, no `--hop` |
| keyed bursts (open / close) | `--on 3 --off 2` (3 s on, 2 s off: the channels close in the gap) |
| keep open but keyed | `--on 0.25 --off 0.25` (gap shorter than the 350 ms hang) |
| other BW, e.g. 20 MS/s | channel width 5 MHz: `--bw 4.5e6 --rate 5e6 --hop 0,5e6,10e6,-5e6 --dwell 0.06` |
| other BW, e.g. 1 MS/s | channel width 250 kHz: `--bw 200e3 --rate 2e6 --hop 0,250e3,500e3,-250e3 --dwell 0.06` |
| other LO | change `--freq` to the new LO (offsets stay the same for the same BW) |

A pure tone in one channel instead of noise (`v5/tools/hackrf_tx.py`; `--offset` MUST be below rate / 2):
```bash
/usr/bin/python3 v5/tools/hackrf_tx.py --freq 464.106e6 --offset 500e3 --rate 4e6 --dev 0 --on 3 --off 2 --vga 0 --amp 0 --secs 180
```

### Brutal: all channels close and reopen at once, again and again
HackRF hop as above (all 4 channels, `--secs 200`), then in terminal 4 toggle the gain 90 times:
```bash
for i in $(seq 90); do /usr/bin/python3 v6/tools/v6ctl.py gain 60; sleep 1; /usr/bin/python3 v6/tools/v6ctl.py gain 0; sleep 1; done
```
(or Way B with `UP=1 DOWN=1` and `90` as the last argument instead of `1`).

## 4. The GUI
- Open it AFTER the host (it only listens; starting it sends nothing). Same `--lanes`, `--mode`, LO, BW, gain, threshold.
- Rows: one per lane (link A / B, run, LO, BW, Gb/s, open % per channel, restarts, gaps, drops, overflows); Links (Gb/s and
  % per link); Start (proof PASS / FAIL, first sample T+0 on the 2945); Alerts; Last command.
- Activity tab: open % bars per lane x channel, 30 s raster, link load. Channel tab: spectrum / waterfall / I/Q of ONE
  lane + channel: pick Viewer lane + channel, tick **View**. View off during throughput tests (it adds host load).
- Controls (LO / BW / gain / threshold / START / STOP) send the same commands as `v6ctl.py`.

## 5. If something goes wrong
| you see | do |
|---|---|
| `*** lane N dead` then a new `G start` | the host restarted the lane by itself (count them: SUMMARY `restarts`) |
| `queue check ... share one interrupt CPU` WARNING | both lanes' interrupts on one CPU: Ctrl-C once, start again (new ports) |
| `G start ... proof=FAIL` | the host retries by itself; note the reason after FAIL |
| `zmq_bind FAILED` / port in use | an old host / GUI is still running: `bash check_device_free.sh` |
| no `t=` lines, `No UHD Devices` | link down or USRP off: section 1 |
| all channels shut with the HackRF on | wrong `--freq` / offsets, or too weak: raise `--vga` 5 dB or the gain |

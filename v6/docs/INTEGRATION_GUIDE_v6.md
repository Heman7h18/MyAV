# v6 Channelizer -- Integration Guide for the Frequency Scheduler and Downstream Teams

Avgardesystems / HemP -- revision 1, 2026-11-26. Source of truth: `v6/host/rx_channelize_v6.cpp`, `v6/host/v6_packet.hpp`,
`v6/host/v6_stream.hpp`, `v6/host/v6_plan.hpp`, `v6/host/DESIGN.md`. Every number below is either read from that code or
measured on hardware (marked HW). Nothing here is a plan unless it says "open" or "proposal".

---

## 1. What you get, in one paragraph

An NI USRP-2945 (X310 family, 2 x TwinRX, 4 receive antennas) runs our FPGA image "v6". Each of the 4 antennas feeds its
own **lane**: radio -> DDC -> resampler -> 1:4 polyphase channelizer -> activity detector + packet gate. Each lane splits
its band (bandwidth BW, 0.1 to 100 MS/s, centred on LO) into **4 channels** and only channels that carry a signal leave the
FPGA. Two 10 GbE cables carry the packets to the host PC, where one program, `rx_channelize_v6`, owns the USRP, checks
every packet, and publishes **16 per-channel IQ streams** (4 lanes x 4 channels) over ZMQ, plus a text metadata stream
and a text control port. Downstream modules subscribe to the IQ streams; the scheduler drives LO / BW / mode / gain /
threshold through the control port.

```
 antenna RX1/RX2 (TwinRX A)  antenna RX1/RX2 (TwinRX B)
        |       |                  |       |
     lane 0  lane 1             lane 2  lane 3        (FPGA, one lane each:
        |       |                  |       |           Radio -> DDC (/N) -> resampler (x r)
        +---+---+                  +---+---+           -> sync gate -> 1:4 PFB -> detector + gate)
            |  link A: SFP+ 1 -> 192.168.40.2 -> PC enp101s0   (lanes 0, 2 when 4 lanes run)
            |  link B: SFP+ 0 -> 192.168.30.2 -> PC enp180s0   (lanes 1, 3)
            v
   rx_channelize_v6 (host PC, Xeon Silver 4216, UHD 3.15)
     |-- ZMQ XPUB  tcp://127.0.0.1:5600..5615   16 IQ streams, port = 5600 + 4 x lane + channel
     |-- ZMQ PUB   tcp://127.0.0.1:5591         metadata text lines (S / T / G / E / N)
     '-- ZMQ REP   tcp://127.0.0.1:5590         control commands (text request -> text reply)
```

**Take data from the host's ZMQ ports, never from the Ethernet UDP packets directly.** The USRP's UDP traffic is UHD's
CHDR transport with flow control: only UHD can keep that stream running, and only one process can own the USRP.
Section 8 documents the wire packet anyway (for record files and for anyone who must debug at packet level).

---

## 2. Hardware and lane map

| item | value |
|---|---|
| USRP | NI USRP-2945, serial 31082D8, FPGA image v6 md5 b3fc398a (`usrp_x310_4x4_v6_xg_20261114.bin`), FPGA compat 36.0 |
| front ends | 2 x TwinRX, 10 MHz .. 6 GHz, gain 0 .. 93 dB, radio rate 100 MS/s |
| links | link A: USRP SFP+ 1 = 192.168.40.2 <-> PC `enp101s0` 192.168.40.1; link B: USRP SFP+ 0 = 192.168.30.2 <-> PC `enp180s0` 192.168.30.1; MTU 9000 (1500 is enough) |
| lane l | `Radio_<l/2>` port `l%2` -> `DDC_l` -> `pfbquad_l`; port 0 = RX1, port 1 = RX2 |
| lane -> link | with `--addr 192.168.40.2 --addr2 192.168.30.2` the k-th lane in `--lanes` order goes on link k % 2. `--lanes 0,1,2,3` -> lanes 0, 2 on link A, lanes 1, 3 on link B |

Lane l = antenna l. The lane number is carried inside every FPGA packet (W0, section 8) and checked by the host.

---

## 3. Channel plan (what frequency each channel covers)

For a lane with centre LO and bandwidth BW (the resampler output rate, = complex sample rate into the channelizer):

| channel | centre frequency | covers |
|---|---|---|
| ch0 | LO | LO - BW/8 .. LO + BW/8 |
| ch1 | LO + BW/4 | LO + BW/8 .. LO + 3 BW/8 |
| ch2 | LO + BW/2 (= LO - BW/2, band edge) | LO + 3 BW/8 .. LO + BW/2 and LO - BW/2 .. LO - 3 BW/8 |
| ch3 | LO - BW/4 | LO - 3 BW/8 .. LO - BW/8 |

- Channel spacing = BW/4. Each channel's output sample rate = **BW/2** complex samples/s (the PFB is 2x oversampled), so a
  channel stream carries a band of width BW/2 around its centre, of which the middle BW/4 is that channel's own band.
- ch2 sits on the band edge: a signal there is near the DDC / resampler roll-off. Prefer ch0, ch1, ch3 for signals that
  matter, and overlap scheduler dwells so every frequency of interest falls in one of those three.
- HW-verified (2026-11-18, both lanes, BW 8 / 24 / 40 / 60): every test tone landed in the predicted channel at the
  predicted offset.
- Example, LO 446.106 MHz, BW 40 MS/s: ch0 446.106, ch1 456.106, ch2 466.106 / 426.106, ch3 436.106 MHz; each channel
  stream 20 MS/s.

---

## 4. Per-channel IQ streams (ZMQ) -- what downstream modules consume

| property | value |
|---|---|
| socket | ZMQ XPUB, one per (lane, channel). Subscribe with a ZMQ SUB socket and subscription prefix "" (empty). |
| port | `--zbase` + 4 x lane + channel, default zbase 5600: lane 0 = 5600..5603, lane 1 = 5604..5607, lane 2 = 5608..5611, lane 3 = 5612..5615 (channel 0..3 in order) |
| bind address | **127.0.0.1 only (today).** Subscribers must run on the host PC. See open item O1. |
| message | one ZMQ frame, no header, no topic: interleaved I, Q |
| format `--zfmt fc32` (default) | little-endian float32 pairs, I then Q, value = int16 / 32768 (full scale = +-1.0) |
| format `--zfmt sc16` | little-endian int16 pairs, I then Q (half the bytes) |
| message size | about 2 ms of samples: BW/2 x 0.002 complex samples, clamped to 256 .. 65,536 (e.g. BW 40 MS/s -> 40,000 samples = 320 kB fc32) |
| sample rate | BW/2 complex samples/s while the lane sends packets (see "gaps" below) |
| cost | the host converts and sends a channel only while it has at least one subscriber; unsubscribed channels cost nothing |
| back-pressure | none: send is non-blocking with a high-water mark of 64 messages; a slow subscriber LOSES messages (ZMQ drops them silently; the host does not report it today). Keep subscribers fast or put a queue in front of slow work. |

**Gating and the time axis (important for any DSP downstream):**
- The FPGA sends a channel only while its detector says it is open. Inside one lane, every packet advances all four
  channels by the same number of frames: a channel that is closed in a packet while another channel of the same lane is
  open is published as **zeros** for those frames. So the four channels of one lane stay frame-aligned with each other.
- When **all four** channels of a lane are closed, the FPGA sends nothing and the host publishes nothing. The gap is
  **invisible**: there is no timestamp and no frame counter in the packet or in the ZMQ message, so the stream simply
  continues later (time is compressed). The same holds after a lost packet (counted `seq_gaps`) or a host drop.
- Consequence: a downstream demodulator sees continuous IQ during activity and must treat a stream as bursts. Use the
  metadata `S` lines (section 5) for open masks and the `T` / `G` lines to know when a lane (re)started. Exact sample time
  per message is not available in this image (open item O2).

Minimal Python subscriber (pyzmq + numpy):
```python
import zmq, numpy as np
ctx = zmq.Context(); s = ctx.socket(zmq.SUB)
s.setsockopt(zmq.RCVHWM, 1000); s.setsockopt_string(zmq.SUBSCRIBE, "")
lane, ch = 0, 1
s.connect(f"tcp://127.0.0.1:{5600 + 4 * lane + ch}")
while True:
    iq = np.frombuffer(s.recv(), dtype=np.complex64)   # fc32: I, Q interleaved = complex64; sample rate BW/2
    ...
```
GNU Radio: `ZMQ SUB Source`, type complex, address `tcp://127.0.0.1:<port>`, pass tags off.

---

## 5. Metadata stream (ZMQ PUB, port 5591 by default)

Text lines, one per ZMQ message, first character = type. Subscribe with prefix "" (all) or e.g. "S" / "T".

**S -- per lane, once per second:**
```
S <lane> t=<s> running=<0|1> pkts_s=<pkt/s> words_s=<IQ words/s> gbps=<wire Gb/s> mask=<hex open channels now>
  open=<ch0 %>,<ch1 %>,<ch2 %>,<ch3 %> rejected=<n> seq_gaps=<n> uhd_ovf=<n> uhd_late=<n> uhd_other=<n> frag=<n>
  host_drop=<n> lo_mismatch=<n> partial=<n> fault=<hex RB_FAULT> frame_count=<FPGA frames> rx_pkts=<n>
  subs=<subscribers ch0..3> rec_fail=<n> lo=<LO Hz> bw=<actual BW S/s> n=<DDC N> step=<resampler step hex>
  restarts=<n> proof_fail=<n> link=<0 A | 1 B> dt=<s> mode=<df|mon>
```
(one line in reality.) `mask` bit c = channel c open in the latest packet; `open` = % of frames in the last second in
which the channel was open; counters are cumulative. Healthy: `running=1`, and `rejected`, `seq_gaps`, `uhd_ovf`,
`host_drop`, `proof_fail` not rising.

**T -- start proof, one per lane per start:**
```
T <lane> why=<reason> T=<start tick> vita_first=<first sample time> t_first=<ce_clk> t_rel=<ce_clk> sync=<hex>
  sync2=<hex> fault=<hex> n=<N> step=<hex> lo_half=<LO/2> gmask=<lanes in the group> bad=<- or the failed checks>
```
`bad=-` = this lane started exactly at tick T with clean flags. The device time is in ticks of the radio's 100 MHz
timekeeper (10 ns) on the 2945.

**G -- group start:** `G start why=<reason> lanes=<hex mask> T=<tick> cmd_slack_ms=<ms> proof=<PASS|FAIL> ...`
In DF mode all lanes are one group (one T for all 4); in MON mode each lane is its own group.

**E -- errors / events:** free text after "E ", e.g. `E <lane> lane dead: ...`, `E start FAIL ...`,
`E start failed, retrying: ...`, `E mode ...`, `E restart held ...`. A dead lane is restarted automatically (section 9).

**N -- notes:** `N <lane> BW ... alias rejection about X dB, passband ripple about Y dB ...`, sent once per lane and
bandwidth when the resampler ratio r is below 0.65 (section 7).

---

## 6. Control port (ZMQ REP, port 5590 by default)

One text request -> one text reply (`OK ...` or `ERR <reason>`). A REQ socket must wait for the reply before the next
request. Commands that restart lanes reply after the restart (typically 0.1 - 0.3 s, up to about 0.4 s with a tap
reload) -- set the REQ receive timeout to at least 2 s. Helper: `python3 v6/tools/v6ctl.py <command ...>`.

| command | effect | limits |
|---|---|---|
| `status` | `OK lane0=run lane1=run ...` | -- |
| `start` / `stop` | start / halt every lane | -- |
| `freq <Hz> [lane]` | set LO; restarts the affected group | 10e6 .. 6e9 Hz; with a lane only in MON mode |
| `bw <S/s> [lane]` | set bandwidth; restarts the affected group | 100e3 .. 100e6 (section 7); refused if every channel open would exceed the link budget; with a lane only in MON |
| `gain <dB> [lane]` | radio gain, no restart | 0 .. 93 dB (TwinRX) |
| `thr <dB>` | detector threshold for every lane, no restart | 0 .. 24 dB above the learned floor (default 9) |
| `mode df [LO BW]` | DF: one LO + one BW for all lanes, one coherent group; halts all lanes, configures, restarts | LO / BW as above |
| `mode mon` | MON: every lane its own LO / BW / group; nothing restarts in the FPGA | -- |

Modes:
- **DF** (direction finding / coherent): all lanes share LO and BW and start on the same device tick T (one group).
  `freq` / `bw` without a lane apply to all; with a lane they are refused.
- **MON** (monitoring / scanning): each lane tunes independently; `freq <Hz> <lane>` restarts only that lane, the others
  keep streaming.

```python
import zmq
c = zmq.Context().socket(zmq.REQ); c.setsockopt(zmq.RCVTIMEO, 3000); c.connect("tcp://127.0.0.1:5590")
c.send_string("mode mon"); print(c.recv_string())
c.send_string("freq 446.106e6 2"); print(c.recv_string())   # lane 2 only
```

---

## 7. Bandwidth, resampler quality, link budget

- BW is any value 100 kS/s .. 100 MS/s. The host picks the largest DDC decimation N (stock Ettus DDC: CIC 1..255 x 2^h)
  with 100 MS/s / N >= BW, then the FPGA resampler scales by r = BW / (100 MS/s / N), r in (1/2, 1]. The achieved BW
  (`bw=` in the S line) equals the request to within the 32-bit step (sub-hertz).
- Resampler filter quality (measured on the bit-exact model, 2026-11-26): r >= 0.65 -> alias rejection about -84 dB,
  passband ripple 0.03 dB. Lower r is accepted but worse: r 0.60 -76 dB / 0.06 dB; 0.55 -59 dB / 0.12 dB;
  0.51 -50 dB / 0.19 dB. The host prints an `N` line when r < 0.65. On the TwinRX (100 MS/s radio) r < 0.65 happens
  only for BW between 50 and 65 MS/s (exclusive; checked over 0.1 .. 100 MS/s in 10 kS/s steps); every other BW,
  e.g. 8, 24, 40, 48, 65, 72, 80, 100 MS/s, is at r >= 0.65. If quality matters, choose BW so that r >= 0.65 (check the S line or the start-up plan line).

**Wire load per lane with all 4 channels open** (packet = 348 IQ words + 86 B overhead):

| BW | packets/s | Gb/s per lane | lanes per 10 GbE link at <= 90 % |
|---|---|---|---|
| 24 MS/s | 138 k | 1.63 | 5+ |
| 40 MS/s | 230 k | 2.72 | 3 |
| 72 MS/s | 414 k | 4.89 | 2 at 98 % (`--oversubscribe` or `--link-pct 99`) |
| 100 MS/s | 575 k | 6.80 | 1 |

The host refuses a start / `bw` / `mode` change whose all-open load exceeds 90 % (`--link-pct`) of a link, unless
`--oversubscribe`. With fewer channels open the traffic is proportionally lower.

**Sustainable rates on this PC (HW):** 4 lanes x 72 MS/s all open, both links at 98 %: 68 minutes with 0 loss
(built-in CPU placement, section 10). 72 - 80 MS/s per lane is the practical ceiling with one CPU core per lane's
UHD receive thread; 100 MS/s on one lane works but is at that core's limit.

---

## 8. The FPGA packet on the wire (reference)

UDP payload from the USRP = one CHDR packet: 8-byte CHDR header (UHD), then 32-bit words, each word = I in bits 31..16,
Q in bits 15..0 (int16 two's complement):

| word | content |
|---|---|
| W0 | 0xA5 in bits 31..24, lane (antenna) number in bits 23..16, bits 15..0 = 0 |
| W1 | LO / 2 in Hz (unsigned 32-bit), latched at the lane's release |
| W2 | the packet's open channel numbers, ascending, in bytes 31..24, 23..16, 15..8, 7..0; 0xFF in every empty slot |
| W3 .. | F frames x k words: frame f holds one sample of each listed channel, in slot order |

- k = number of channels in W2 (1..4); F = min(fcap, floor(349 / k)), fcap default 349 -> F = 87 at k = 4, 349 at k = 1.
- Maximum packet 349 IQ words + 3 = 352 words = 1,408 B + 8 B CHDR = 1,416 B; wire overhead 86 B per packet
  (CHDR 8, UDP 8, IPv4 20, Ethernet 14, FCS 4, preamble 8, inter-frame gap 12).
- Example W2 = 0x0103FFFF -> channels 1 and 3 open, k = 2, words alternate ch1, ch3, ch1, ch3 ...
- No timestamp, no frame counter in the packet (the CHDR has_time bit is 0). A gap where every channel was closed is not
  visible in the packet stream.
- The host rejects (counts, drops) any packet that breaks these rules: `rejected` in the S line.

**Record file** (`--record <dir>` -> `<dir>/lane<l>.v6pk`): 64-byte header "V6PK0001", lane, fcap, LO (double), BW
(double), N, step, start time in Unix ms; then per packet: u32 magic 0x56365050, u32 word count n, u64 host receive time
(ns, monotonic clock), u32 CHDR sequence, u32 flags (bit 0 = sequence gap before this packet, bits 31..8 = start
number), then the n words W0.. as above (little-endian u32).

---

## 9. Timing a scheduler must plan around

| event | time | source |
|---|---|---|
| LO retune (`freq`), command to first new sample (= start tick T) | about 68 ms | HW 2026-11-18 (v6 host, 2942; same code path on the 2945) |
| retune that also changes BW (tap reload, 8,224 register writes) | about 185 - 295 ms | HW 2026-11-18 |
| reply on the control port | about 20 ms after the new start time T | host: proof read at T + 20 ms |
| detector: a channel opens | after its power is above floor + thr for 2 evaluations (EMA over 64 frames) | RTL `v6_chan_activity_det.v` |
| detector: a channel closes | 350 ms (hang) after the signal falls below the threshold | RTL |
| lane death -> automatic restart | 56 ms .. 2 s (backoff), never gives up | HW 2026-11-24 |
| DF start alignment | all lanes start at the same device tick T; first sample of every lane = T | HW: every start since 2026-11-25 on the 2945 |

**Known limits for a 150 ms dwell scheduler (found 2026-11-18, still in this image):**
1. The detector resets at every (re)start and learns its noise floor as the minimum power since then. A signal that is
   already on when a dwell starts becomes its own floor and is **never reported** on that dwell.
2. Detector timing is sample-counted (EMA 64 frames, hang 350 ms): the hang alone exceeds a 150 ms dwell.
3. Retune of about 68 ms (LO) or up to about 0.3 s (LO + BW) uses half or more of a 150 ms dwell.
A proposal exists (`v6/scan/PROPOSAL.md`: host-loaded reference floor, block-based detector, fast `tune` command,
dwell tags in the stream, target 10 - 15 ms retune). Not built. Until then: use MON mode for scanning with dwells of
about 0.5 s or longer, use fixed BWs (no tap reload), and treat the first dwell after a tune as unreliable for
signals that were already present.

---

## 10. Host PC requirements (operations)

All of this is already set up on the lab workstation; repeat it on any other host.
- **One process owns the USRP**: `rx_channelize_v6`. Nothing else may open the device (no `uhd_usrp_probe` while it runs).
- **Network tuning (root, permanent here):** `net.core.rmem_max` 134217728, `netdev_max_backlog` 250000
  (`/etc/sysctl.d/99-uhd-x310.conf`); NIC RX ring 8184, IRQ / RPS placement by the NetworkManager dispatcher
  `/etc/NetworkManager/dispatcher.d/90-v6-net`; CPU governor `performance` (`v6-cpu-performance.service`).
- **CPU placement:** the host keeps its own threads off the CPUs that serve the NICs' interrupts and packet steering
  (and their hyperthread twins): `--net-cpus avoid`, default. Look for the "CPU placement:" line at start-up. Run
  downstream consumers on the remaining CPUs too (on this PC the host leaves 0 and 16 and the CPUs it does not use);
  a busy consumer on a network CPU causes packet loss.
- **NIC queue collision:** two lanes hashed to the same NIC receive queue overload one CPU. The host predicts the queue
  and, by default (`--queue-check retry`), restarts itself (up to 8 tries) until every lane has its own queue.
- **UHD transport:** the host adds `num_recv_frames=256,recv_buff_size=100000000` (UHD's default 2-deep hand-off was the
  root cause of lane deaths at high rates).
- Never run heavy CPU jobs (builds, tests) on the host PC while it streams.

Typical start, 4 lanes, DF, 40 MS/s:
```bash
cd ~/MyAV
./v6/host/rx_channelize_v6 --lanes 0,1,2,3 --addr 192.168.40.2 --addr2 192.168.30.2 --mode df --freq 446.106e6 --bw 40e6 --gain 40 --thr 9
```
It prints the lane plans, the CPU placement, a `T` line per lane and `PASS` for the group start, then one line per
second. End with one Ctrl-C and wait for "V6 VERDICT". Full operator guide: `v6/docs/RUN_GUIDE_2945.md`.

---

## 11. Verified vs not verified

Verified on hardware (2945 unless noted):
- 4-lane coherent start, first sample = T on every lane, every start (dozens, incl. automatic restarts).
- Channel plan, both lanes, BW 8 - 60 (2942, same FPGA image).
- 4 lanes x 72 MS/s all 16 channels open, both links 98 %: 68 min, 0 loss (2026-11-26);
  plain dual link 72 + 72 (one lane per link) 10 min, 0 loss.
- CW on all 4 lanes for 100 s: 0 gaps / overflows / drops.

Also verified on hardware 2026-11-26 (report `v6/runs/TESTS_20261126_REPORT.md`): 4 lanes x 72 MS/s on both links
with the host's built-in CPU placement, **68 min at 2 x 98 %, 0 loss**; the automatic NIC queue retry; the `mode`
command / GUI DF-MON switch (13 switches, every start proof PASS, 0 loss); BW 51 MS/s (r 0.51) starts and streams at
the right rate. Not yet verified: spectral quality of the resampler below r 2/3 (RTL simulation pending), BW 60.

---

## 12. Open items for the integration (decisions needed)

| id | item | proposal |
|---|---|---|
| O1 | ZMQ binds to 127.0.0.1 only: consumers on another machine cannot connect | add `--zbind <ip>` (e.g. a third NIC), small host change; or run consumers on the host PC |
| O2 | No sample time / frame index in the IQ stream; gaps when a lane is fully closed are invisible | FPGA frame counter in the packet (BUILD_PLAN H.11 option a, new image) or a host-side 16-byte header per ZMQ message carrying LO, BW and the host receive time (host only) |
| O3 | Detector unfit for short dwells (section 9) | `v6/scan/PROPOSAL.md` S0 - S5 |
| O4 | One CPU core per lane is the limit near 98 % x 4 links | per-lane core pinning for 4 lanes; fewer NIC queues; larger FPGA packets |
| O5 | Interface contract freeze | agree this document (ports, formats, commands) as version 1; changes only with a version bump |

Contact: HemP (Avgardesystems).

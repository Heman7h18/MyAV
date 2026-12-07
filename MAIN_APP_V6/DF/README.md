# DF — direction finding (separate from MON)

New, standalone DF code. It does **not** touch `MON_final` or `ONLYMON`; it is integrated with the main work later.
Design: `../DF_design/packets_v0.md` (packet spec) and `../DF_design/df_block_diagram.png` (12-step flow).

## Stages

| Stage | What | Hardware | Status |
|---|---|---|---|
| 1 | Packet library: module request, P1, P2, P3, P4, CycleStart (C++ + Python) | none | **done, tested** |
| 2 | Freq Scheduler: TCP ports, requests, **cycles as the AoA module expects them** (scan period → track period, repeat) | none | **done, tested** |
| 3 | DF radio part: P1 → UHD, 4-lane coherent capture, 3 cycles | X310 | **written, builds; not yet run on the radio** — see HARDWARE_TEST.md |
| 4 | AoA link: the AoA team's logic connected through `../AOA/aoa_bridge` (port 5802) | none | **done, tested with simulated known-angle IQ and the test bench**; real angles need the X310 + phase calibration |
| 5 | P4 to modules and Dashboard UI, end to end | all | |

## Stage 1 — packet library

| File | For |
|---|---|
| `include/df_packets.hpp` | C++17 header-only: `encode()`, `decode()`, `Framer` (TCP stream → packets) |
| `python/df_packets.py` | Same format in Python (numpy). Give this file to the AoA team. |
| `tools/df_decode.cpp` | `build/df_decode <file>...` prints every field of a saved packet stream |
| `tests/`, `python/tests/` | Unit tests, fixed sample set, C++ ↔ Python cross-check |

```
make test      # builds, runs C++ tests, Python tests, and the byte-for-byte cross-check
```

What the tests prove:
- every packet type writes and reads back field for field, and re-encodes byte-identically;
- header byte offsets match the spec (magic, version, type, req_id, seq, time_ns, payload_len);
- P4 AZ/EL null (NaN) stays null, and 0° stays a real bearing;
- bad packets are rejected: magic, version, type, short buffer, length mismatch, n_ant vs ant_mask,
  antenna above 4, IQ shorter than n_samples, P3 count larger than the payload, oversized length;
- a newer v0 sender with extra trailing fields still decodes (forward compatibility);
- the TCP framer gives the same packets when the stream arrives one byte at a time or in random chunks;
- C++ and Python produce identical bytes, and each decodes the other's output.

### C++ use
```cpp
#include "df_packets.hpp"
df::P4 p;  p.cf_hz = 2.437e9; p.src = df::SRC_DRONE; p.source_no = 2;
p.ant_mask = 0xF; p.n_ant = 4; p.samp_rate_hz = 6.25e6; p.n_samples = N; p.iq = ...;   // az/el = null
std::vector<uint8_t> bytes = df::encode(p, {req_id, seq, time_ns});

df::Framer f;  f.push(buf, n);                        // whatever recv() returned
while (auto pkt = f.next())
    if (auto* r = std::get_if<df::P4>(&pkt->body)) { /* r->az_deg, r->el_deg */ }
```

### Python use (AoA team)
```python
from df_packets import recv_packet, send_packet, P2, P4, is_null
pkt = recv_packet(sock)                # one whole packet; None when the peer closes
if isinstance(pkt.body, P2):           # pkt.body.iq is complex64, shape (n_ant, n_samples)
    ...
if isinstance(pkt.body, P4):           # az_deg / el_deg are NaN (null) from the scheduler
    p = pkt.body
    p.az_deg, p.el_deg = az, el
    p.iq = p.iq[:, :0]                 # send back without IQ (n_samples = 0)
    send_packet(sock, p, pkt.hdr.req_id, pkt.hdr.seq, pkt.hdr.time_ns)
```

## Stage 2 — Freq Scheduler

| File | For |
|---|---|
| `src/df_scheduler.hpp/.cpp` | The Freq Scheduler: 3 ports, requests, AoA-style cycles, the 12 steps, timeouts |
| `src/df_radio.hpp` | What the scheduler needs from the radio (`tune(P1)`, `capture()`). Stage 3 implements it for the X310 |
| `src/df_config.hpp`, `config/df_scheduler.cfg` | Settings (ports, P1 values, samples, cycles, timeouts) |
| `tests/df_scheduler_test.cpp` | **Test bench only**: scheduler + a test-pattern radio (a formula, not RF) |
| `python/tests/test_scheduler_e2e.py` | Python plays module, AoA and UI over real TCP against the scheduler |

Ports (DF's own; MON's 5301-5304 and the module tools' 5402/5403 are untouched):

| Port | Who connects | Scheduler sends | Scheduler accepts |
|---|---|---|---|
| 5801 | modules | P4 with AZ/EL (no IQ), for their own request | module request |
| 5802 | AoA (one at a time) | CycleStart, P2 (3 frames per frequency), then P4 with AZ/EL = null | P3, P4 with AZ/EL |
| 5803 | sub: Dashboard UI and other listeners | every P4 with AZ/EL (no IQ) | nothing |

How it runs — **cycles, as the AoA module expects them** (`../AOA/original/SCHEDULER_INTEGRATION.md`, rules 1–6):
1. A module request (CF, SRC, velocity) joins the next cycle and stays for `request_cycles` cycles
   (0 = until its module disconnects). Requests for the same CF share one frequency (the AoA keys everything by
   frequency); at most `max_freqs` frequencies per cycle, the rest wait. Cycles run only while an AoA is connected.
2. **CycleStart** → AoA (rule 1: the AoA clears its IDs).
3. **Scan period**: frame 1 of every frequency, then frame 2 of every frequency, then frame 3 — exactly 3 P2 per
   frequency (rule 2), evenly spaced, frames at least `t_revisit_s` apart when set (rule 3). The radio is retuned only
   when the CF changes.
4. After a frequency's frame 3 the AoA sends its P3 (sources S1…Sn); `p3_timeout_s`, then that frequency is not tracked.
5. **Track period** (rule 4): each ID **once**, rank by rank over the frequencies (all S1s first, then S2s…):
   P1 → radio, capture → P4 (null) → AoA → P4 (AZ/EL) back (`p4_timeout_s`, then move on) → every module that asked for
   that CF (with its own req_id) + sub.
6. Next cycle starts fresh (rule 5).

Failure handling (each one is an end-to-end test):
- AoA disconnects → the cycle stops; a fresh cycle starts when an AoA connects again. A request is dropped after
  `max_attempts` stopped cycles in a row.
- Module disconnects → its requests end; its frequency is skipped for the rest of the cycle; the others go on.
- No P3 in time → that frequency is not tracked this cycle. No P4 for an ID in time → that ID is skipped.
- P3 before frame 3, or P3/P4 with the wrong req_id or source → ignored and logged. P3 with no sources → nothing to track.
- Radio error → the cycle stops (counts as a stopped cycle); the next cycle starts fresh. CF the radio cannot tune, or not
  a number → rejected.
- Garbage on a connection → only that connection is closed. A second AoA → refused.
- A client that stops reading → disconnected once its backlog passes `max_out_bytes` (no unbounded memory).

Decided:
- **Velocity** = target velocity in m/s, given by the downstream module in its request (CF, SRC, velocity). The scheduler
  copies it unchanged into every P2 and P4 of that request. A module that does not know it sends null (NaN) and it stays
  null. Infinity is refused. (User, 2026-11-21.)

Decided for now (change when the open points are settled):
- **Priority**: the order AoA gives in P3 (S1 first), duplicates removed. `Scheduler::priority_rule` is the hook.
- Modules and UI get the P4 result **without IQ**.

```
./build/df_scheduler_test --config config/df_scheduler.cfg   # test bench only (test-pattern radio)
```
The real program (scheduler + X310 radio) comes with stage 3.

## Stage 3 — X310 radio (written, waiting for hardware)

| File | For |
|---|---|
| `src/df_x310_radio.hpp/.cpp` | `df::Radio` on the USRP-2945, UHD 3.15 |
| `tools/df_scheduler.cpp` → `build/df_scheduler` | **The real program**: scheduler + X310 |
| `tools/df_radio_check.cpp` → `build/df_radio_check` | Hardware check: levels, clipping, timing, tone SNR, phase vs lane 0 |
| `python/tools/df_send_request.py` | Acts as a module: sends a request (`--velocity` m/s, default null), prints the P4s |
| `python/tools/df_listen.py` | Listens on the AoA or sub port, prints and saves packets (never answers) |
| `HARDWARE_TEST.md` | The tests to run when the radio is connected, in order, with pass criteria |

The radio repeats what was verified on this unit in the guru work: LO exported by board B (lanes 0/1 external,
lane 2 internal + export, lane 3 companion); DDC pinned at 0 Hz and never given a command time; timed, staggered,
two-pass RF tune; `lo_locked` read on lane 2 only, after the commands have run; low-side LO1 fallback for the
5.00–5.14 GHz trap. Each capture is one timed burst on all 4 lanes (first sample on the commanded time,
exact length, or the capture is refused), so nothing streams between captures. Sample rate = the smallest
200 MHz / N that covers P1's BW, at most `max_samp_rate_hz` (6.25 MS/s: 4 lanes on 1 GbE).

Checked without hardware (`make test`): both programs build against UHD 3.15, refuse cleanly in under a second
when no X310 answers, and open no DF port without a radio.

```
./build/df_scheduler --config config/df_scheduler.cfg      # needs the X310
```

### Notes
- IQ layout: antenna by antenna in `ant_mask` order (all of antenna 1, then antenna 2, …), complex float32.
- A corrupt header in a TCP stream raises `PacketError`; close that connection (no safe resync).
- `kMaxPayload` = 256 MiB guards against a corrupt length. One 4-antenna 1 M-sample P2 is 33.6 MB and
  encodes in ~19 ms / decodes in ~11 ms (C++, this PC).
- Phase calibration: offsets change at every power-up; who measures and applies them (scheduler or AoA) is open.
- Open points that do not change the library code: threshold unit, P3 per-source
  frequency, whether P4's return carries IQ, P4 route, CF list for "scan all", ports.

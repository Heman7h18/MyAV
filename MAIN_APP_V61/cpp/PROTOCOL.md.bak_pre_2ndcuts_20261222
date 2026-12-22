# C++ monitoring system — wire protocols

Everything is on 127.0.0.1. Constants live in `src/common/protocol.hpp`.

## 1. Module buffers (scheduler -> modules), one port per lane
Lane = one v6 FPGA lane 0..3 (one 1:4 channelizer; docs/NAMING.md). Ports (unchanged since the CH1..CH4 names): **lane 0 5301,
lane 1 5302, lane 2 5304, lane 3 5303** (`MODULE_BASE_PORT + lane_port_offset(lane)`, protocol.hpp).
One TCP connection per module per lane. The scheduler owns one buffer per lane; every entry is **the IQ of one
look + its centre frequency (CF)**, nothing else. The first `SETTLE_MS` (14 ms) after each retune are not in the entry.
A look longer than 250 ms of settled samples is cut into several entries with the same CF (a 2 s DroneID listen = 8 entries;
a band the UI has locked = a continuous series of entries).

| direction | message | content |
|---|---|---|
| module -> scheduler | `ModuleHello` (32 B) | magic `MODH`, module name |
| scheduler -> module | `StreamHello` (20 B) | magic `MONS`, version (2), **lane 0..3** (version 1 carried "ch" 1..4 here), IQ sample rate of the lane's entries |
| module -> scheduler | `R` (1 B) | **ready to receive** ONE entry (credit) |
| scheduler -> module | `EntryHeader` (16 B) + `n` x complex float32 | **ready to send** (SEND_READY) header, then the IQ |

**Rate of an entry.** `StreamHello` announces one rate (lane 1: 200 kS/s). The IQ of each look is delivered at the rate of its band: every band at the announced rate except
lane 1's **ADS-B look, which is delivered at 2 MS/s** (the lane 1 stream runs at 2 MS/s; the other lane 1 bands are low-passed and decimated to 200 kS/s on the host). The header carries no rate
(IQ + CF only): a module knows a band's rate from its CF (its routing table). An entry is at most 250 ms of settled IQ (ADS-B: up to 500000 samples = 4 MB).

**Hold request (module -> core).** After the hellos a module may send, besides `R`: `H` + `HoldRequest` (12 bytes: CF double, hold_ms uint32) = hold the band of this lane whose CF is nearest
(within 50 kHz) for hold_ms (<= 60000, renewed by repeating it), and `U` = release (only the module that holds the band can release it). The core scans the band continuously (no retune, no settle skip)
so a decoder gets a continuous stream; a request for a CF that is not a band of the lane is refused and logged. The dashboard's lock (PIN) has priority. The status message shows `hold`.

No credit outstanding when an entry is complete -> that entry is dropped for that module and its `drops` counter goes up
(the scheduler never waits: waiting would stall the scan and break the dwell timing). Each module has its own credit,
so a slow module never holds back another one on the same lane. A module that wants to pre-buffer sends several `R`
(up to 1000 credits are kept); a locked band on a short-dwell lane (lane 2 radar: one entry every 160 ms) needs this if the module is not
fast enough to answer one `R` per entry.

## 2. Dashboard feed + control, port 5310
Scheduler -> dashboard: **one JSON object per line** (`\n` terminated), key `"type"`. `"lane"` = the FPGA lane 0..3 (feed version 2;
version 1 had `"ch"` 1..4); every per-lane array of `status` is in lane order [lane 0, lane 1, lane 2, lane 3].

* `hello`   `{"type":"hello","ver":2,"nlanes":4,"samp_rate":20000000,"switch_ms":10}` (first line after connect)
* `plan`    one per lane after `hello`: `{"type":"plan","lane":0,"name":"Lane 0 Drone","port":"A/RX1","gain_min":0,"gain_max":93,"frame_looks":38,"frame_ms":10108,"bands":[{"name":"Sub-GHz ISM 865.5","cf":865500000,"dwell":256,"bw":20000000,"gain":25}, ...]}` (`bands` = the distinct bands of the lane, in plan order)
* `look`     after every look: `{"type":"look","lane":0,"band":"...","cf":2442000000,"idx":3,"frame":12,"peak":-71.2,"floor":null,"active":true,"power_on":true,"nb_active":false,"nb_db":null,"nb_mhz":null,"nb_dbfs":null,"nb_bw_khz":null,"gain":25,"dwell":256,"lo_locked":true,"time":1730000000.123,"span_hz":20000000,"spec":[... 256 floats, dBFS per bin, DC at index 128 ...]}` (numbers that do not exist for a look are `null`; MAIN_APP_V6: `active` = the FPGA's activity detector sent samples of the lane's channel 0 during the look, `peak` = their mean power; the core has no floor or narrowband detector of its own)
* `modules`  once per second per lane: `{"type":"modules","lane":0,"clients":[{"name":"drone","sent":120,"drops":2}]}`
* `status`   once per second: `{"type":"status","uptime":42.1,"overflows":0,"gain":[55,10,25,25],"module_driven":[true,false,false,false],"following_module":[true,false,false,false],"disabled":[false,false,true,false],"off":[false,false,true,false],"pin":["","DMR 446.118528","",""],"hold":["","","",""],"plan_gain":[25,10,25,25],"df_active":false,"thr_db":9,"antennas":"","df_cf":0,"df_rate":0}`

Dashboard -> scheduler: **text lines** (lane = 0..3):

* `GAIN <lane> <dB>`   RX gain override of that lane; `GAIN <lane> AUTO` returns to the plan gain
* `PIN <lane> <band name>`   hold that lane on one band (name exactly as in `plan`), `UNPIN <lane>` returns to the MON plan
* `DISABLE <lane>` / `ENABLE <lane>`   stop / resume scanning that lane (an `--off` lane cannot be enabled: it has no radio stream)
* `THR <dB>`   the v6 FPGA activity detector threshold, every lane (6..24); `ANT <1..7 list | all | none>`   the antenna switch

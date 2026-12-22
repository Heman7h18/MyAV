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

**Cycle done (module -> core, DF plan 2026-12-21).** `C` (1 byte, no payload) = the module has finished one pass over all of its bands (the drone
module on lane 0: one **drone cycle**). The core counts the `C` bytes per lane and shows them in `status` as `module_cycles`; the DF request gate
(df_gate) checks its queue after every 5 drone cycles in automatic mode. Nothing is answered. A core older than this ignores the byte.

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
* `look`     after every look: `{"type":"look","lane":0,"band":"...","cf":2442000000,"idx":3,"frame":12,"peak":-71.2,"floor":null,"active":true,"power_on":true,"nb_active":false,"nb_db":null,"nb_mhz":null,"nb_dbfs":null,"nb_bw_khz":null,"gain":25,"dwell":256,"lo_locked":true,"time":1730000000.123,"span_hz":20000000,"agc":null,"spec":[... 256 floats, dBFS per bin, DC at index 128 ...]}` (`agc`, 2026-12-21: the AGC decision the look ran at, `{"action":"keep","gain":25.0,"lna":"1111","lnas_on":4,"dca_db":5.0,"dca_code":10,"dca_word":"001010","seq":12,"p_dbm":-90.0,"dbfs":-20.0,"clipped":false,"lane_used":1,"pkt":["4C 80 58 84 0C 0F","8C 80 58 84 0C 0A","CC 80 58 84 0C 32"],"rffe_set":true,"rffe_none":false,"show_only":false}`, null without one; 2026-12-22 (the MON dashboard shows the packets): `pkt` = the AGC's three 6-byte packets LNA, DCA, GAIN byte-exact as the core received them (byte 0 = type << 6 | seq, bytes 1-4 = LO / 2 little-endian, byte 5 = LNA bits / DCA code / gain x 2), `dca_word` = the DCA code as 6 bits, `rffe_set` = the radio took the LNA / DCA words, `rffe_none` = the radio has no RFFE control (V6Radio today: no FPGA register path) so the words were NOT written; numbers that do not exist for a look are `null`; MAIN_APP_V6: `active` = the FPGA's activity detector sent samples of the lane's channel 0 during the look, `peak` = their mean power; the core has no floor or narrowband detector of its own)
* `modules`  once per second per lane: `{"type":"modules","lane":0,"clients":[{"name":"drone","sent":120,"drops":2}]}`
* `status`   once per second: `{"type":"status","uptime":42.1,"overflows":0,"gain":[55,10,25,25],"module_driven":[true,false,false,false],"following_module":[true,false,false,false],"disabled":[false,false,true,false],"off":[false,false,true,false],"pin":["","DMR 446.118528","",""],"hold":["","","",""],"plan_gain":[25,10,25,25],"module_cycles":[12,0,0,0],"df_active":false,"thr_db":9,"antennas":"","df_cf":0,"df_rate":0,"agc":{"port":5806,"connected":true,"on":true,"peer":"127.0.0.1:40512","inputs":512,"lookups_asked":33,"decisions":512,"frequencies":34,"applied":480,"rejected":0,"stale":0,"gaps":0,"dropped":0,"lane_action":["","keep","",""],"rffe_set":[false,true,false,false]},"df_agc":null}` (`agc` null when the core runs with `--agc-port 0`; `df_agc`, 2026-12-22: the words the DF antennas run at, null before the first DF, kept after DF ends: `{"cf":2437000000.0,"p1_gain":30.0,"time":1730000000.123,"common":true,"lane_used":1,"rffe_none":false,"lanes":[{"used":true,"gain_set":29.0,"rffe_set":true,"rffe_none":false, ...the look's agc fields...}, x4]}`, a lane with `used` false ran at the P1 gain)

Dashboard -> scheduler: **text lines** (lane = 0..3):

* `GAIN <lane> <dB>`   RX gain override of that lane; `GAIN <lane> AUTO` returns to the plan gain
* `PIN <lane> <band name>`   hold that lane on one band (name exactly as in `plan`), `UNPIN <lane>` returns to the MON plan
* `DISABLE <lane>` / `ENABLE <lane>`   stop / resume scanning that lane (an `--off` lane cannot be enabled: it has no radio stream)
* `THR <dB>`   the v6 FPGA activity detector threshold, every lane (6..24); `ANT <1..7 list | all | none>`   the antenna switch
* `AGC SHOW`   (2026-12-22) the AGC gets every look's / DF capture's IQ and its decisions are calculated and shown (look `agc` + status `agc` / `df_agc` with `"show_only":true`) but NOT applied: plan / P1 gains, no RFFE words to the radio; the AGC is told the RFFE adds 0 dB (none fitted). The core starts in this mode with `--agc-show` (run_all default; `AGC_APPLY=1` = apply). Switching SHOW <-> ON resets the AGC's state (it starts again from its lookup).
* `AGC ON` / `AGC OFF`   (2026-12-21) the AGC's decisions used / not used (OFF: no inputs to the AGC, plan and P1 gains as before);
  `AGC RESET` (all), `AGC RESET <lane>`, `AGC RESET DF`   forget the decisions and tell the AGC to start again from its lookup

## 3. AGC port 5806 (2026-12-21)
The AGC program (`AGC/build/agc_service`, the AGC team's `agc_core`) connects to the core like the AoA connects to the DF
scheduler's port 5802; one AGC at a time, 127.0.0.1, `--agc-port N` (0 = no port). Frames and payloads: `AGC/include/agc_wire.hpp`.

* core -> AGC `INPUT` after every monitoring look (scope MON, the lane) with the look's last <= 347 raw IQ samples as one v6.1 A7
  packet, and after every DF capture four INPUTs (scope DF, lane 0..3) each with that lane's v6.1 A6 packet, plus the 2945
  setting and the RFFE gain that were really in effect. An INPUT without IQ asks for the lookup (every plan band when the AGC
  connects; a DF CF's first tune waits up to 20 ms for its four lookups). A look / capture that ran neither at an AGC decision
  nor with known RFFE words carries no IQ (the AGC guide: a level counts only with the gains it was taken at).
* AGC -> core `DECISION`: the agreed three 6-byte packets LNA, DCA, GAIN (one seq) + a JSON diagnostic. Kept per (lane, LO); used at
  the lane's next look on that LO (a look right after one on the same LO waits up to 20 ms for it). Order: the operator's `GAIN`
  override > the AGC > the plan gain. In DF the decision replaces the P1 gain: `agc_service` answers the four lanes with ONE
  common decision (the strongest antenna's; DF works on one frequency), the same RFFE words and 2945 gain on every lane
  (`--df lane`: each lane its own; then `df_tune` at lane 0's gain and `df_set_gain` for a lane that differs). Order on the
  radio: RFFE words, then the 2945 gain. `ANT` (antennas changed) resets the monitoring AGC (guide rule 5).
* The RFFE words go to the radio through `Radio::set_rffe(lane, lna_bits, dca_code)` (on hardware: an FPGA register, from there to
  the RFFE); V6Radio does not write that register yet (FPGA side, later), so only the 2945 gain is applied and the AGC is told
  the RFFE gain is not known.

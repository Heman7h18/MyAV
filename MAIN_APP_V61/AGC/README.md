# AGC in the main application (2026-12-21)

The RFFE AGC (the AGC team's `agc_core`, copied here unchanged from `agc-cpp.zip`) runs as its own program, **`agc_service`**,
connected to the scheduler the way the AoA is: the core (`mon_scheduler`: monitoring scheduler + DF scheduler inside) listens on
its **AGC port 5806**, the AGC connects as a client. It follows the AGC team's guide (`SCHEDULER_INTEGRATION.md` in the zip).

```
                    INPUT: v6.1 packet with the IQ + the gains in effect (one per lane)         agc_service
 core (MON + DF) ──────────────────────────────────────────────────────────────────────►  agc_core: dBFS from IQ,
   port 5806     ◄──────────────────────────────────────────────────────────────────────  P, T, split
   │             DECISION: LNA, DCA, GAIN packets (agreed 6-byte format) + diagnostic      MON: one AGC per lane
   │                                                                                       DF: one common decision
   ├─ MON lane L: next look on that LO   -> Radio::set_rffe (LNA / DCA words -> FPGA register -> RFFE), then Radio::set_gain (2945)
   └─ DF:         next tune / capture    -> the same RFFE words on the four lanes, df_tune at the common gain
```

| Folder / file | What |
|---|---|
| `agc_core/` | the AGC library, tests (30), examples, tables (`config/gain_compensation.csv`, `config/lookup_table.csv`) - unchanged |
| `include/agc_wire.hpp` | the link: a 16-byte envelope (`AGCW`, type, MON / DF, lane, look number, length) around the agreed packets |
| `agc_service/main.cpp` | the AGC program: one `RffeAgc` per monitoring lane; DF: one common decision for the four lanes (the strongest antenna's); first visit = lookup, no IQ = keep, else `update()` with the gains the core really applied |
| `tests/test_agc_pipeline.py` | offline test: the real core (test radio) + the real AGC; closed loop, DF common gain, a fake AGC for the rules, control lines, a fake core for `--df lane` and a lane's own table (28 checks) |
| `../cpp/src/agclink/` | the core's side: the AGC port, the receiver rules, the decisions per (MON / DF, lane, LO) |

## Build and run

```bash
cmake -S AGC -B AGC/build && cmake --build AGC/build    # agc_core + agc_tests + agc_service
./AGC/build/agc_core/agc_tests                          # the library's 30 tests
cmake --build cpp/build                                 # the core (links agc_core for the packet formats)
python3 AGC/tests/test_agc_pipeline.py                  # the pipeline offline (28 checks)
AGC=1 ./run_all.sh start                                # on the system: starts agc_service after the AoA bridge (default off)
```

`agc_service [--core 127.0.0.1:5806] [--comp FILE] [--comp-is-lane L] [--comp-lane L=FILE] [--lookup FILE] [--save-tables] [--df common|lane] [--policy strongest|total] [--quiet]`

* `--comp` is the measured table, measured on RF1 RX1 = **lane 2** (`--comp-is-lane 2`, the default; host lane map: lane l = Radio_<l/2> port l%2, so RF1 RX1 = Radio_1 port 0 = lane 2 -- 2nd cuts said lane 3, corrected 2026-12-22).
* `--comp-lane L=FILE`: lane L's own compensation table (guide rule 4: one table per receive chain). Without it a file
  `gain_compensation_lane<L>.csv` next to `--comp` is used if it exists, else lane 2's table (logged per lane).
* `--df common` (default): DF works on one frequency, so the four antennas get **one** decision, set by the strongest antenna
  (with lane 2's table): the same LNA / DCA words and 2945 gain on all four, so the AoA phases stay matched.
  `--df lane`: each DF antenna its own decision (the host's `gain <dB> <lane>` in DF mode, not tested on the real host).

## How it follows the guide

| Guide | Here |
|---|---|
| 1, 3: dBFS from the IQ, P, T, split, hold | `agc_core` unchanged |
| 2: first visit = lookup, applied before the capture | the AGC connects: lookups of every plan band at once; a DF CF's first tune waits (<= 20 ms) for its four lookups |
| 2: order: RFFE words, then the 2945 gain, settle, capture | `set_rffe` then `set_gain`; a step to / from an AGC decision is settled like a retune (transient skipped) |
| 2: `pending[f]`, applied at the next dwell on f (or at once if it stays on f) | decisions kept per (MON / DF, lane, LO); a look right after one on the same LO waits up to 20 ms for its answer |
| 3.3, 5: the level counts only with the gains really applied | the core reports the 2945 setting and RFFE gain in effect; a look / capture at gains the AGC cannot know sends no IQ |
| 3.4: v6.1 packet, <= 347 IQ words, the lane picks the AGC, the strongest channel of a lane | MON: A7 packet with the look's last <= 347 raw samples (after the transient), one AGC per lane; DF: one A6 packet per lane, the strongest lane sets the common decision (as the strongest channel does within a lane) |
| 4a: receiver rules (valid packets, LNA / DCA / GAIN order, one seq, LO, stale, gaps) | `AgcLink::on_frame`; rejected / stale / gaps counted in the status |
| rule 4: one AGC (and table) per receive chain | MON: one `RffeAgc` per lane; the measured table is lane 2's; the other lanes' own with `--comp-lane` / `gain_compensation_lane<L>.csv` |
| rule 5: reset when the antennas change | `ANT` resets the monitoring AGC; DF has its own AGC memory (DF switches to the DF antennas), so monitoring's memory survives DF |

Control lines on the feed port (dashboard): `AGC ON`, `AGC OFF` (plan gains, no inputs), `AGC RESET`, `AGC RESET <lane>`, `AGC RESET DF`.
Status line: `"agc":{connected, on, inputs, decisions, applied, rejected, stale, gaps, dropped, lane_action[4], rffe_set[4]}` and
`"df_agc":{cf, p1_gain, time, common, lane_used, rffe_none, lanes[4]}` (the DF antennas' decisions, kept after DF as the last DF);
each look line: `"agc":{action, gain, lna, lnas_on, dca_db, dca_code, dca_word, seq, p_dbm, dbfs, clipped, lane_used, pkt[3], rffe_set, rffe_none}`
(`cpp/PROTOCOL.md`).

**MON dashboard (2026-12-22)**: the LNA / DCA words do not go through the USRP (FPGA) yet, so the dashboard shows the AGC's three
6-byte packets **exactly as sent** (LNA, DCA, GAIN, hex, sending order; not decoded) and whether they were written:
- each lane card: `AGC packets -> FPGA: NOT written (no FPGA register path yet: shown here only)` + the packets of its last look
  (MON: each lane its own band, so its own LO bytes); while DF runs, the packets of that lane's DF antenna (the DF CF on all four);
- the band table: column *AGC packets* (each band's last packets); the DF panel: the four DF antennas' packets (last DF after it);
- the activity log: one line per new decision on a band, with the packets; the top bar: AGC ON / OFF / not connected, decisions;
- hover (tooltip): the decoded meaning and the byte layout, for checking only.

## Still open (the guide's own open points, section 8, and the hardware)

* **RFFE control** (FPGA side, later): the LNA / DCA words go to an FPGA register and from there to the RFFE. `V6Radio::set_rffe`
  does not do that yet (register, bit order of the LNA / DCA lines: guide section 8). Until then only the 2945 gain follows the
  AGC, and the AGC is told the RFFE gain is unknown.
* **Settling time** after an LNA / DCA / 2945 change: not measured (guide section 8); the core's settle time until then.
* **Compensation tables** for lanes 0, 1, 2 (chains): to measure (guide rule 4); until then lane 2's (RF1 RX1) table. The loop
  still settles with it; only P and the ADC level read off by the difference between the chains.
* The run is opt-in (`AGC=1`) on the system until the loop is tested with the RFFE and the FPGA.

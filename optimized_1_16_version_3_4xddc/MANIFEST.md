# Optimized 1:16 PFB Channelizer — VERSION 3  (4 dedicated DDCs)

Frozen: 2026-09-23. **This is the image that solved the 50% dual-stream bug.**

## What this is

Four stock `noc_block_ddc` blocks (one per antenna) + four 1:16 gated
channelizers, no DUC. NUM_CE = 8.

The DSP core is **byte-identical to v1** — the only change is the RFNoC
topology around it.

## Image contents (NUM_CE = 8)

| CE | block | fed by | note |
|---|---|---|---|
| 0 | noc_block_ddc  inst_ddc   | Radio_0:0 | antenna 0 — REAL on the 2942 |
| 1 | noc_block_ddc  inst_ddc2  | Radio_0:1 | antenna 1 — 2945 only, no RF on 2942 |
| 2 | noc_block_ddc  inst_ddc3  | Radio_1:0 | antenna 2 — REAL on the 2942 |
| 3 | noc_block_ddc  inst_ddc4  | Radio_1:1 | antenna 3 — 2945 only, no RF on 2942 |
| 4-7 | noc_block_channelizer x4 | DDC_0..3 ch0 | |

**No parameter overrides anywhere.** `NUM_CHAINS=2` is the module default, so
the shipped `ddc.xml` matches the silicon exactly. Only chain 0 of each block
is used; chain 1 sits idle.

## WHY one DDC block per antenna

`noc_shell` presents ONE 64-bit crossbar port regardless of `NUM_CHAINS`
(`noc_shell.v:33-35`). The X310 radio has no decimation of its own, so every
active channel pushes 200 MS/s x 4 B = **800 MB/s** at that port, against
1,500 MB/s available (bus_clk 187.5 MHz x 64 bit). Two chains in one block =
1,600 MB/s = oversubscribed, and `axi_demux.v:61` then head-of-line blocks one
chain behind the other. One block per antenna removes both.

## Measured, post-route

| resource | used | of device |
|---|---|---|
| Slice LUTs | 166,455 | 65.48% |
| Slice Registers | 246,385 | 48.46% |
| Block RAM Tile | 578 | 72.70% |
| DSP48E1 | 715 | 46.43% |

Timing: **All user specified timing constraints are met.**
`bus_clk` **+0.055 ns** (0 failing of 207,096) · `ce_clk` +0.120 ns · `radio_clk` +0.093 ns.

⚠️ `bus_clk` +0.055 ns is **1.0% of the 5.333 ns period — the tightest margin
in this project's history.** Do not add CEs without freeing routing pressure
first (see RAM_STYLE below).

Per DDC: 22 RAMB36 + 74 DSP (a full 2-chain block — v2's were 11/37).
Per channelizer: 11 RAMB36 + 76 RAMB18 = 49 tiles, 75 DSP.

## VALIDATED ON HARDWARE 2026-09-23

- All 11 blocks enumerate, zero errors. **8 CEs are fine.**
- `chan_regs4`: 4/4 PASS — `NUM_TAPS=512 FFT_MAX=16 PFB_MSB=39 RB_OVERFLOW=0`
- Single stream: 400,109 rec/s, 0 overflow, 0 timeout
- **TWO SIMULTANEOUS STREAMS: 400,109 rec/s EACH, 0 overflow, 0 timeout,
  0 zmq dropped, RB_OVERFLOW=0 on both, 8,002,176 records each over 20 s.**
  Was ~202,000 rec/s each with ~2,700 ovf/s on the shared-DDC image.

## What v2 taught us

v2 was identical except `#(.NUM_CHAINS(1))` on each DDC. It **would not
enumerate** — UHD failed on `CE_03_Port_60` = DDC_0 (the FIRST DDC) at
crossbar port 6, the same port that works in v1. Patching `ddc.xml` to declare
one port stopped UHD probing chain 1 but the endpoint still failed on port 0.
**`NUM_CHAINS=1` is the cause; the CE count was never the problem.**

## Host tool

`build_config/rx_channelize_multi_v3.cpp` carries the antenna map:

    { "0/Radio_0", 0, "0/DDC_0" },   // antenna 0 — REAL on the 2942
    { "0/Radio_0", 1, "0/DDC_1" },   // antenna 1 — 2945 only
    { "0/Radio_1", 0, "0/DDC_2" },   // antenna 2 — REAL on the 2942
    { "0/Radio_1", 1, "0/DDC_3" },   // antenna 3 — 2945 only

Default `--ant 0,2`. For the 2945: `--ant 0,1,2,3` — **no rebuild, no code change.**

## HAZARD — do not pass `--taps` or `--mask`

The core self-configures from bitstream ROM. `M_16_taps.bin` is 65,536 words
but the narrowed staging RAM is 512 with a 9-bit wrapping pointer
(`mem_ctrl_...v:43`, `pfb_2x_..._dp_rom.v:42`), and the file's last 512 words
are all zeros. Arithmetic says the upload should zero the coefficients.
Unresolved — and unnecessary, since every clean run above used neither flag.

## Restore

Flash the **.bin** (never the .bit — correction C9) from the rfnoc3 env,
then power-cycle ONCE. Fallback: `../optimized_1_16_version_1/` (md5 d56b6ab1…).

**One flash, one power cycle, nothing in between.** Three back-to-back flashes
without a reboot left the control path unreachable and cost an evening.

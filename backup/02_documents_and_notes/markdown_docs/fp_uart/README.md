# fp_uart — antenna selection: GNU Radio → X310 front-panel pin 3 → SN74LV8153

Local work (HemP / Avgardesystems), never published.

**Status (2026-10-08):** RTL, host program and GNU Radio 3.8 GUI verified offline (simulation). The
X310 image (`ddc duc` + fp_uart, **no channelizer**) is built and verified:
`bitstream_archive/usrp_x310_antsw_fpuart_20261008.bin` (md5 `280d7a051bfa1dc2641b4bf2d85e61e0`; timing met,
routed-netlist check PASS). **Nothing is flashed** (flashing replaces the v4.5 channelizer image — HemP's
decision). **Flashed by HemP 2026-10-08; bench PASS** (ant 1 -> Y0, ant 2,3 -> Y1+Y2, GUI
combinations), multimeter on the chip.

## What it does
You pick any combination of the 8 antennas in GNU Radio (check boxes; none ticked = none). The FPGA sends the two SN74LV8153 frames as serial data on
**one** front-panel line, **DB-15 pin 3**. The chip turns them into its parallel outputs. Nothing
else on the connector changes.
```
antenna_select.py (GNU Radio 3.8, rfnoc3)  or  antsw_cli.py ant 3
        | ZMQ REQ/REP tcp://127.0.0.1:5570   "ant 2,3"  ->  "OK ant=2,3 byte=06 frames=2"
antsw_host (C++, UHD 3.15, owns the USRP)
        | radio 0 settings 248 CTRL, 250 PAIR, 251 CLEAR; readback 24 (status)
fp_uart_x300 in x300_core.v: UART -> front-panel Data[1] = DB-15 pin 3 (9600 baud, idle high)
        |
SN74LV8153 D (chip pin 5) -> Y0..Y7
```

| select | chip output high | byte | frames on the wire (chip address 0) |
|---|---|---|---|
| ant 1 | Y0 (chip pin 19) | 01 | `11 01` |
| ant 2 | Y1 (18) | 02 | `21 01` |
| ant 3 | Y2 (17) | 04 | `41 01` |
| ant 4 | Y3 (16) | 08 | `81 01` |
| ant 5 | Y4 (15) | 10 | `01 11` |
| ant 6 | Y5 (14) | 20 | `01 21` |
| ant 7 | Y6 (13) | 40 | `01 41` |
| ant 8 | Y7 (12) | 80 | `01 81` |
| none | — (all low) | 00 | `01 01` |

These are the same bytes that worked from CuteCom on the bench. Combinations OR the bits: `ant 2,3` = 06
(Y1 + Y2), `ant all` = FF, `ant 1,8` = 81. Each command replaces the whole byte.

## Wiring
| X310 front panel DB-15 | SN74LV8153 |
|---|---|
| **pin 3** (Data[1]) — serial data | pin 5 (D) |
| pin 14 or 15 — 0 V | pins 10, 11 (GND), bench supply 0 V |
| pin 1 — +3.3 V **clamp reference only, do not power anything from it** | — |
| pin 2 and all others — unchanged (stock) | — |

On the chip, as on the bench: VCC1 (1) = 3.3 V, A0-A2 (2-4) = 0 V (address 0), OUTSEL (6) = 3.3 V,
RESET (7) = 3.3 V (soldered), OE (8) = 0 V, VCC2 (20) = 3.3 V. Ettus: max 5 mA per pin (the D
input draws microamps).

## Run (only after the fp_uart image is on the device — HemP's decision)
```bash
./fp_uart/host/antsw_host                       # terminal 1 (no conda activate needed)
conda activate rfnoc3                           # terminal 2
python3 fp_uart/grc/antenna_select.py           # GUI: 8 check boxes + status line
python3 fp_uart/host/antsw_cli.py ant 2,3       # or one command from a shell
```
`antsw_host` options: `--addr 192.168.10.2 --baud 9600 --chip-addr 0 --ctl-port 5570`. Commands:
`ping`, `status`, `ant <selection>`: `none` (or 0), `all`, or antennas 1..8 as a comma and/or space
separated list in any order (`2,3`, `7 1 4`); malformed lists are refused and change nothing. Each `ant` reply comes after the FPGA reports both frames sent
(readback 24: frames counter +2, not busy). What the chip latched is not read back. Exit 2 bad
arguments, 3 image without fp_uart (readback 24 is not "FPUA") or device problem, 4 port in use.
`antsw_host` owns the USRP: it cannot run next to `rx_channelize_multi` (later integration).

## Registers (radio 0 port 0, db_fe space, all unused in stock)
| addr | name | bits |
|---|---|---|
| 248 | CTRL | [31] enable, [27:24] gap_bits, [19:0] clks_per_bit (9600 baud at 200 MHz = 20833) |
| 249 | RAW | [7:0] one UART byte (not used by the host) |
| 250 | PAIR | [10:8] chip address, [7:0] output byte -> the two frames |
| 251 | CLEAR | clears the sticky flags |
| RB 24 | status | {"FPUA" 0x46505541, [31] overflow, [30] rejected, [29] busy, [28] enable, [21:16] queue, [15:0] frames} |

Host start-up writes only CTRL 0, CTRL enable + baud, CLEAR. No GPIO register is ever written.

## Evidence (offline; Vivado 2018.3 xsim, GNU Radio 3.8.5 in rfnoc3)
```bash
bash fp_uart/sim/run_fp_uart_sims.sh            # UART core: all 256 values, 8 chip models, 11 mutants
bash fp_uart/host/run_antsw_tests.sh            # host + GUI + the X310 integration replayed in xsim
```
`run_antsw_tests.sh` replays every register sequence the real host sends through `fp_uart_x300`,
the stock Ettus `db_control` and front-panel pins, and an LV8153 model on DB-15 pin 3: after every
selection the chip shows exactly the expected Y. It also checks that all other pins behave as
stock, and its negative controls (chip on the wrong pin, wrong byte, broken copies of the
RTL) must fail. Waveforms: `vivado -mode batch -source fp_uart/create_fp_uart_project.tcl`
once, then `vivado -mode gui -source fp_uart/show_waves.tcl`.

## Later (not in this design)
- Merging with the four channelizers: `fp_uart_x300` is in `x300_core.v`, outside the RFNoC block
  list, so a channelizer image built from this tree carries it; `host/antsw.hpp` is pure C++ so
  `rx_channelize_multi` can take `ant` on its own control port.
- **The Xilinx licence expires 2026-10-18.**

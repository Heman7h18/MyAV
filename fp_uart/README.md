# fp_uart — live antenna selection: GNU Radio → X310 front-panel UART → SN74LV8153

Local work (HemP / Avgardesystems), never published.

**Status (2026-10-07):** RTL, host program and GNU Radio 3.8 GUI written and verified offline
(simulation only, see *Evidence*). An X310 image with the UART (`ddc duc` + fp_uart, **no
channelizer**) is built from this tree — see *Image*. **Nothing is flashed**: flashing replaces the
v4.5 channelizer image and is HemP's decision. No hardware test has been run.

## The chain
```
antenna_select.py (GNU Radio 3.8, rfnoc3)    or    antsw_cli.py ant 3
        | ZMQ REQ/REP tcp://127.0.0.1:5570  "ant 3 until=<ms>"  ->  "OK ant=3 byte=04 frames=..."
        | ZMQ PUB     tcp://127.0.0.1:5571  "W sel ..." / "W err ..."  (events, for any listener)
antsw_host (C++, UHD 3.15, owns the USRP)
        | radio 0 port 0 settings bus: 248 CTRL, 250 PAIR, 251 CLEAR, 252 PIN; readback 24, 25
fp_uart_x300 in x300_core.v (radio_clk) -> owns ONE front-panel pin, default Data[3]
        | DB-15 pin 5, LVCMOS33, 9600 baud, two frames per output byte
SN74LV8153 D (chip pin 5) -> Y0..Y7 = antenna 1..8
```
Antenna map (HemP 2026-10-07): antenna n = output Y(n-1), one line high; `none` = all low.

| select | byte | frames on the wire (chip address 0) |
|---|---|---|
| ant 1 .. ant 4 | 01, 02, 04, 08 | `11 01`, `21 01`, `41 01`, `81 01` |
| ant 5 .. ant 8 | 10, 20, 40, 80 | `01 11`, `01 21`, `01 41`, `01 81` |
| none | 00 | `01 01` |

Frame byte = `(nibble << 4) | (address << 1) | 1`, low nibble first — the same bytes that worked
from CuteCom on the bench.

## Wiring (HemP 2026-10-07: data only, no RESET line, no feedback for now)
| X310 front panel DB-15 | FP GPIO | SN74LV8153 pin | notes |
|---|---|---|---|
| pin 5 | Data[3] | 5 D | driven high (UART idle) by the FPGA once radio_clk runs; 0 V before that (see *Open*) |
| pin 14 or 15 | 0 V | 10, 11 | join the bench supply's 0 V here |
| pin 1 (+3.3 V) | — | **do not use** | ESD clamp reference only, not a supply (Ettus manual) |
| — | — | 7 RESET | tie to VCC1 (no RESET line for now) |

As on the bench: VCC1 (1) = 3.3 V, OUTSEL (6) = VCC1, OE (8) = GND, A0-A2 (2-4) = your address
(`--chip-addr`, default 0), VCC2 (20) 3-13.2 V. Ettus: max **5 mA per pin**; the D input draws
microamps. DB-15 numbering: pin 1 +3.3 V, pins 2-13 = Data[0]-Data[11], pins 14-15 = 0 V.
Another pin: `antsw_host --pin N` uses Data[N] = DB-15 pin N+2. The image's default is 3; a pin
chosen at run time stays owned (and high) through radio resets — UHD resets the radio at every
device open — and only an FPGA load returns to Data[3]. A non-default pin is low from power-up
until the first `antsw_host` start, so wire the chip to Data[3] unless there is a reason not to.
Data[3] becomes a permanently driven output in this image (stock: an input with pulldown):
nothing else may drive DB-15 pin 5.

## Run (only after the fp_uart image is on the device — HemP's decision)
```bash
./fp_uart/host/antsw_host                       # terminal 1, no conda activate needed (rpath to rfnoc3)
conda activate rfnoc3                           # terminal 2
python3 fp_uart/grc/antenna_select.py           # GUI: radio buttons none / ant 1..8 + status lines
python3 fp_uart/host/antsw_cli.py ant 3         # or one command from a shell
```
`antsw_host` options: `--addr 192.168.10.2 --pin 3 --baud 9600 --chip-addr 0 --ctl-port 5570
--meta-port 5571 --state ~/.antsw_state --no-resend`. Exit 2 bad arguments, 3 image without fp_uart
(readback 24 is not "FPUA") or device problem, 4 ZMQ port in use. It is a UHD process: it cannot
run next to `rx_channelize_multi` (one owner of the device; that is the later integration).
Commands: `ping`, `status`, `ant <1..8|none>`, `out <hex>` (raw byte, bench only), each with an
optional `until=<unix ms>` deadline (the GUI and CLI send one; a command read late is refused).
Each reply comes after the FPGA reports both frames sent (frames counter +2, not busy, queue 0).
What the chip latched is NOT read back (no feedback line yet).
The last selection is saved in the state file and sent again at every start (the chip's outputs
are unknown after an FPGA load or a power cycle). If the host finds the UART disabled or flagged
(radio reset) it runs the bring-up again before sending.

## Registers (radio 0 port 0, db_fe space; all free in stock)
| addr | name | bits |
|---|---|---|
| 248 | CTRL | [31] enable, [27:24] gap_bits, [19:0] clks_per_bit (min 16). enable=0 flushes the queue |
| 249 | RAW | [7:0] one UART byte (unsafe while an LV8153 listens) |
| 250 | PAIR | [10:8] chip address, [7:0] output byte -> the two frames, one queue entry |
| 251 | CLEAR | any write clears the sticky flags |
| 252 | PIN | [4] own enable, [3:0] pin 0..11 (12..15 = none). Reset value 0x13 = own Data[3] |
| RB 24 | status | {"FPUA" 0x46505541, [31] overflow, [30] rejected, [29] busy, [28] enable, [21:16] queue, [15:0] frames} |
| RB 25 | pin | {"FPUA", 27'd0, own enable, pin} |

`clks_per_bit = round(radio_clk / baud)`, radio_clk = the master clock rate (200 or 184.32 MHz;
the host reads it): 9600 at 200 MHz -> 20833. Host bring-up: CTRL 0, CTRL enable+cpb, CLEAR,
PIN 0x10|pin, check RB 25, check RB 24 enable bit. Nothing else; no stock GPIO register is written.

**Pin ownership** (`rtl/fp_uart_x300.v`): `gpio_out = (stock_out & ~own) | (txd & own)`,
`gpio_ddr = stock_ddr | own`, applied after the stock `fp_gpio_atr`. UHD's init writes zeros to the
stock FP GPIO registers (all pins inputs); that cannot touch the owned pin. The other 11 pins
behave exactly as stock. The pin register is not cleared by radio_rst. A pin move takes effect
2 clocks after the write, even mid-frame, so the writer waits for busy 0 / queue 0 first
(`antsw_host` does). Readback 20 (stock FP GPIO readback) shows the stock value, not the line,
for the owned pin.

## Evidence (offline; Vivado 2018.3 xsim, GNU Radio 3.8.5 in rfnoc3)
```bash
bash fp_uart/sim/run_fp_uart_sims.sh            # UART + chip model: unit (all 256 values), system, 11 mutants
bash fp_uart/host/run_antsw_tests.sh            # host + GUI + the X310 integration replayed in xsim
```
- `run_fp_uart_sims.sh`: 8 LV8153 models on one line, literal expected-byte table, scenarios
  S1-S13; system TB behind the stock `gpio_atr` + `gpio_atr_io`; 11 deliberately broken copies must
  each FAIL for their own reason. OOC xc7k410t at 200 MHz: 133 LUT, 167 FF, WNS +1.201 ns.
- `run_antsw_tests.sh` (results in `host/results/<stamp>/SUMMARY.txt`): unit tests (also ASan/
  UBSan), rejected command lines, ZMQ protocol, state file + resend, emulated radio reset, the real
  GR 3.8 flowgraph (Qt offscreen) driving the host, GRC-editor safety (nothing is sent until the
  GUI runs), and **every host register trace replayed through `fp_uart_x300` + the stock
  `db_control` (after UHD-style zero writes to the FP GPIO registers) + pins + LV8153 model**: the
  chip shows what the host expected after every selection. Negative controls must FAIL.
GUI waveforms of the UART: `vivado -mode batch -source fp_uart/create_fp_uart_project.tcl`, open
`fp_uart/project/fp_uart.xpr`, then `source fp_uart/show_waves.tcl`.

## Open (HemP: "discuss later")
- **Before radio_clk runs, D is not driven.** During FPGA configuration the pin floats (the board
  pulls PUDC_B high: no internal pulls); after configuration the stock PULLDOWN (`x300.xdc:520`)
  holds it at 0 V until the IOB registers are clocked, and radio_clk (LMK04816 -> MMCM) may only
  start at the first UHD device open (`x300.v:388`). So after an FPGA load D sits low until
  `antsw_host` (or any UHD program) opens the device. If the chip was powered with D high (e.g.
  the X310 is reflashed or power-cycled while the chip stays on), that falling edge is a start bit
  with a very long ST0; whether the chip discards it (model assumption A3) or counts half a pair
  is a bench question. A counted half pair shifts every later pair by a nibble, and the resend at
  start does not re-align it. Options: an external pull-up on D strong enough to beat the
  internal pulldown (about 2.2 kΩ to the chip's 3.3 V; 10 kΩ is not enough: Kintex-7 pulldown up
  to ~330 µA, DS182 — check), or a PULLUP instead of PULLDOWN on FrontPanelGpio[3] in the XDC
  (stock constraint, needs a build) plus a weak external pull-up for the configuration window,
  or a RESET line, or a feedback line.
- `--pin N` other than 3: the configuration-window problem above, plus low until the first host
  start after power-up.
- No feedback: a selection is confirmed up to the FPGA pin, not at the chip.
- Model assumptions to check on the bench (`tb/lv8153_model.v`): **A1** frames pair by count (a
  frame for another address still counts), **A2** a frame with a 0 stop bit is discarded, **A3** a
  bit time outside 2-24 kbps is discarded, **A5** RESET clears the pairing (doubtful: the datasheet
  p.4 wires RESET only to the output register), **A6** any idle time inside a pair is accepted.
  CuteCom (9600, Hex, A0-A2 = GND): A6 = send `51`, wait 5 s, `51` -> Y = 0x55; A1 = `F1 F1`, then
  `13`, then `01 01` -> Y = 0x00 means foreign frames are ignored, unchanged 0xFF means they count.

## Image and the later merge with the channelizers
- Built by `uhd_image_builder.py ddc duc -d x310 -t X310_RFNOC_HG` on `fpga-uhd-3.15` with
  exceptions E5 and E8 (CONSTRAINTS.md). fp_uart sits in `x300_core.v`, outside the RFNoC block
  list, so any image built from this tree carries it — including a future one with the four
  channelizers. Merging the host side: `host/antsw.hpp` is pure C++ (no UHD, no ZMQ) so
  `rx_channelize_multi` can include it and accept `ant` on its own control port.
- For the merge: readback is `user_reg_read64` = a write then a read on radio port 0, not atomic;
  serialise it with any other port-0 readback in the same process, and keep no command time set
  on port 0 (the radio's settings bus is timed: a pending command time delays the UART writes).
- **The Xilinx licence expires 2026-10-18.** A combined image (v4.5 channelizers + fp_uart) has to
  be built before then or not at all on this machine.

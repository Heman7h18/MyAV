# fp_uart — X310 front-panel GPIO UART for the SN74LV8153 (simulation phase)

Local work (HemP / Avgardesystems), never published. **Nothing here is in any FPGA image.**
Integration into the X310 build, a build, and a flash are separate decisions for HemP.

## What it does
`rtl/fp_uart_tx.v` is a small UART transmitter on `radio_clk` that will drive one front-panel
GPIO pin of the X310 / NI USRP-2942 (later 2945). Its LV8153 mode turns one register write
`{address, byte}` into the two frames the TI SN74LV8153 needs, as **one** queue entry with **one**
bit timing, so a pair can never be split — not by a flush, not by any CTRL write (a split pair would
shift every later output by a nibble). Out-of-context on xc7k410t at 200 MHz: 133 LUT, 167 FF,
12 LUTRAM, no BRAM/DSP, **WNS +1.201 ns** (`ooc/results_20261007_143024`, internal paths only).

## Run the simulations (Vivado 2018.3 xsim)
```bash
bash fp_uart/sim/run_fp_uart_sims.sh          # full: all 256 values
bash fp_uart/sim/run_fp_uart_sims.sh quick    # 24 values in scenario 1
```
`fp_uart/sim/results/<stamp>/SUMMARY.txt` (with the md5 of every file used). Exit 0 means:
- unit testbench (`tb/tb_fp_uart_tx.v`): real design PASS — 8 LV8153 models (addresses 0-7) on
  one line, exact bit-window monitor, literal expected-byte table (`tb/exp_lv8153.vh`), status
  checked at every step, scenarios S1-S13 (see the file);
- system testbench (`tb/tb_fp_gpio_system.v`): the UART behind the **stock** Ettus `gpio_atr` +
  `gpio_atr_io` (configured exactly like `db_control.v:76`) with pin pulldowns: PASS;
- 11 mutants (deliberately broken copies, `MUTANT=1..11`): **each must FAIL, for its own reason**;
- information only: the real design with model assumptions A5 + A8 off (see below) — the
  scenarios that rest on them then fail (first S11: RAW bytes sent while the chips were held in
  RESET leave the pairing shifted; then S13), which shows exactly which tests rest on A5/A8.
GUI: `vivado -mode batch -source fp_uart/create_fp_uart_project.tcl`, then open
`fp_uart/project/fp_uart.xpr` (simulation top: the system testbench).

## Registers (proposed base 248 in radio 0's db_fe settings space — free, see below)
| addr | name | bits |
|---|---|---|
| 248 | CTRL | [31] enable, [27:24] gap_bits, [19:0] clks_per_bit (min 16). enable=0 flushes the queue; the entry on the wire completes with its own timing |
| 249 | RAW | [7:0] one UART byte. **Unsafe while an LV8153 listens** (the chip may take any byte as a frame) |
| 250 | PAIR | [10:8] LV8153 address A2..A0, [7:0] output byte -> frames `{lo nibble, A, 1}`, `{hi nibble, A, 1}` |
| 251 | CLEAR | any write clears the sticky flags |
| status | — | [31] overflow, [30] rejected, [29] busy, [28] enable, [27:22] 0, [21:16] queue entries (0-32), [15:0] frames sent (counted at the end of each frame, after its gap) |

`clks_per_bit = round(radio_clk / baud)`: at 200 MHz, 9600 → 20833, 19200 → 10417, 2400 → 83333.
radio_clk equals the master clock rate (200 or 184.32 MHz): compute it from the real rate.
Timing and gap are latched when an entry starts; a CTRL write decoded on that very clock applies
from the next entry. The settings inputs are registered: status shows a write 2 clocks later.
The queue holds 32 entries (+1 on the wire). There is no readback yet, so the host must pace by
time: after a burst of up to 32 pairs, wait 32 × 2.08 ms (at 9600) before the next burst.

## Wiring (proposed)
| X310 FP GPIO | SN74LV8153 pin | how it is driven |
|---|---|---|
| GPIO 0 | 5 D | the UART (fabric control) |
| GPIO 1 | 7 RESET | software GPIO (IDLE register) |
| GND | 10, 11 | — |

Plus, as on the bench: VCC1 (pin 1) = **3.3 V** (the X310 pins are LVCMOS33; at VCC1 = 5 V the
chip may need up to 3.5 V for a 1), OUTSEL (6) = VCC1, OE (8) = GND, A0-A2 (2-4) = your address,
VCC2 (20) 3-13.2 V. **The DB15 connector pin numbers for GPIO 0/1 and GND must be checked in the
Ettus X310 manual before wiring** — not verified here.

## Host bring-up sequence (simulated in `tb_fp_gpio_system.v`)
After FPGA load, after any radio reset, and after anything that rewrites the FP GPIO DDR (UHD
init may), both pins are LOW: the chip's RESET is held low.
1. CTRL: enable, clks_per_bit (UART idle-high, not yet on the pin)
2. FP ATR_DISABLE (189) = 0b11 — **required**: without it, while the radio streams the ATR
   switches pin 1 to the RX register value (0) and resets the chip (test T6 shows it)
3. FP IDLE (184) = 0b01 (pin 0 high, pin 1 low)
4. FP DDR (188) = 0b11
5. FP FABRIC_CTRL (190) = 0b01 (pin 0 now from the UART)
6. FP IDLE (184) = 0b11 (release the chip's RESET)
7. send the current output value again (the chip's outputs were cleared by its RESET)

**Caveat:** that this sequence also *re-aligns the chip's frame pairing* rests on model assumptions
A5 + A8 (RESET clears the pairing and stops the receiver). The datasheet's logic diagram (p.4)
wires RESET only to the output register, so A5 is doubtful. Steps 1-6 are certainly needed; whether
they are sufficient after a cut frame is decided by bench test 1 below.

## Model assumptions (`tb/lv8153_model.v`) and how to check them on the bench
Facts from SCLS555: frame format, ST0→ST1 timing, nibble order, address match, Y changes at the
D7 centre, RESET → Y = L, 2-24 kbps. Assumptions: **A1** frames pair by count (a frame for another
address still counts), **A2** a frame with a 0 stop bit is discarded, **A3** a bit time outside
2-24 kbps is discarded, **A4** SOUT pulses on every accepted pair, **A5** RESET clears the pairing
(doubtful), **A6** any idle time between the two frames of a pair is accepted, **A7** the two frames
may use different rates (no longer used: the design keeps one rate per pair), **A8** the receiver
is stopped while RESET is low. No timeout is modelled.
Bench tests with the CP2102 + CuteCom (9600, Hex mode, A0-A2 = GND, push-pull):
1. **A5:** send `F1 F1` (all high), then the lone byte `11`, then pulse RESET low/high, then `21 01`.
   Y = 0x02 (only Y1) → A5 holds. Y = 0x21 (Y0 and Y5) → RESET does NOT clear the pairing.
2. **A6 / no timeout:** send `51`, wait 5 s, send `51` (two separate sends). Y = 0x55 → a long gap
   inside a pair is accepted.
3. **A1:** send `F1 F1`, then the lone byte `13` (a frame for address 1), then `01 01`.
   Y = 0x00 → foreign frames are ignored. Y unchanged (0xFF) → they count (`01` was paired with
   `13` and dropped for the address mismatch). Then send `01` once more: Y = 0x00 → that mismatch
   completed the pair (what the model assumes); Y still 0xFF → it did not. Pulse RESET afterwards.

## Integration (NOT done — needs HemP's decision, a CONSTRAINTS exception, a build)
- Instantiate for radio 0 only (x300_db_fe_core is generated 4 times, `x300_core.v:740`); connect
  `txd` to `fp_gpio_fab[0]` (today unconnected, `x300_core.v:749`), tie [31:1] to 0. The UART must
  share `radio_rst` with `gpio_atr` (as simulated).
- Free db_fe addresses: 161-167, 171-175, 182-183, 191, 199-223, 229-231, 238-255.
- A status readback needs a mux next to `db_control` (unknown RB returns 0BADC0DE) keeping
  `rb_stb = spi_readback_stb_hold`.
- Stock Ettus files would be edited (x300_core / x300_db_fe_core): needs a new exception (E5 was
  one parameter). A change there forces full re-synthesis (build 2 was incremental).
- **The Xilinx licence expires 2026-10-18.** After that no 410T build is possible.

# USRP AUX I/O Communication & Antenna Switch Master Guide

**Document Purpose:** Complete technical specification and architectural handover detailing how to control an external RF antenna switch (SN74LV8153 serial-to-parallel expander) using the NI USRP-2942 / USRP-2945 front-panel AUX I/O port. Prepared for engineering continuity and AI assistant ingestion.

---

## 1. Executive Summary & Project Objective

* **Primary Objective:** Transmit control data from a Software Defined Radio (SDR) across its front-panel digital I/O port to an external custom RF switch board to select antennas in an antenna stack (supporting 2, 4, and up to 7 antennas).
* **Hardware In Use:** 
  * **SDR:** National Instruments NI USRP-2942 (Ettus USRP X310 chassis with Xilinx Kintex-7 XC7K410T FPGA).
  * **Future SDR:** NI USRP-2945 (same X310 chassis, 4-channel TwinRX daughterboards).
  * **Serial-to-Parallel Converter IC:** Texas Instruments SN74LV8153 (20-pin serial-to-parallel data expander).
  * **Bench Prototyping Interface:** Silicon Labs CP2102 USB-to-UART bridge connected to an Ubuntu Linux host running CuteCom.
  * **Production Target:** Autonomous hardware UART transmitter core embedded in the Kintex-7 FPGA fabric, driving the physical AUX I/O DB-15 connector directly without real-time host CPU intervention.
* **Current Status:** 
  * Bench testing verified on physical hardware with multimeter at 9600 baud.
  * Verilog RTL core (`fp_uart_tx.v`) fully designed, simulated, and validated with timing closure in Vivado 2018.3 under git commit `91d90c9`.

---

## 2. USRP Hardware Architecture: 2942 vs. 2945

### 2.1 Hardware Equivalence
Both the **NI USRP-2942** and the **NI USRP-2945** share identical digital hardware:
* **Motherboard:** Ettus Research USRP X310 motherboard.
* **FPGA:** Xilinx Kintex-7 (`XC7K410T-FFG900-2`).
* **Front Panel AUX I/O:** Exact same physical DB-15 female connector wired to the exact same Kintex-7 FPGA I/O bank.
* **Differences:** Only the daughterboard slots vary:
  * USRP-2942 houses CBX-120 / UBX daughterboards (2 RF TX/RX paths).
  * USRP-2945 houses two TwinRX daughterboards (4 RF RX paths).
* **Conclusion:** Any RTL core or GPIO mapping developed for the 2942 AUX I/O port operates 100% identically on the 2945 with zero Verilog modifications.

### 2.2 Physical Connector & Electrical Limits (DB-15)
The front-panel AUX I/O connector is a standard 2-row female DB-15 (DA-15) connector (8 pins top row, 7 pins bottom row; not to be confused with 3-row VGA HD-15).

```text
      Pin 1   Pin 2   Pin 3   Pin 4   Pin 5   Pin 6   Pin 7   Pin 8
    ┌───────────────────────────────────────────────────────────────┐
     \  ( 1 )   ( 2 )   ( 3 )   ( 4 )   ( 5 )   ( 6 )   ( 7 )   ( 8 ) /
      \   ( 9 )   ( 10 )  ( 11 )  ( 12 )  ( 13 )  ( 14 )  ( 15 )    /
       └───────────────────────────────────────────────────────────┘
          Pin 9   Pin 10  Pin 11  Pin 12  Pin 13  Pin 14  Pin 15
```

#### Electrical Constraints:
* **Logic Standard:** LVCMOS 3.3V (Logic HIGH: 2.4V to 3.3V, Logic LOW: 0.0V to 0.4V).
* **Maximum Drive Current:** **5 mA maximum per pin**. Under no circumstances drive direct loads (like LEDs or relays) without a buffer/transistor.
* **Absolute Max Voltage:** 0.0V minimum, 3.6V maximum. **Never apply 5V TTL signals.**
* **Pin 1 (+3.3V):** Exists strictly for internal ESD clamping diode reference. **Do not draw power from Pin 1.**
* **Common Ground:** Pin 14 or Pin 15 must be tied directly to external circuit Ground.

#### Pin Mapping Reference:
| DB-15 Pin | Signal Name | FPGA Bank / Bit | Direction | System Role |
| :---: | :---: | :---: | :---: | :--- |
| **Pin 1** | +3.3V Clamp | — | Power (Ref) | ESD clamping rail (do not draw load) |
| **Pin 2** | Data[0] | `FP0`, bit 0 | Output | **UART TXD** (Serial data to SN74LV8153 Pin 5) |
| **Pin 3** | Data[1] | `FP0`, bit 1 | Output | **RESET_N** (Reset control to SN74LV8153 Pin 7) |
| **Pins 4–13**| Data[2..11]| `FP0`, bits 2..11| In/Out | Spare GPIO lines |
| **Pin 14** | GND | — | Ground | Digital Ground (0V) |
| **Pin 15** | GND | — | Ground | Digital Ground (0V) |

---

## 3. Target Receiver IC: Texas Instruments SN74LV8153

### 3.1 Overview
The **SN74LV8153** is an 8-bit serial-to-parallel data expander / peripheral driver with automatic baud rate detection up to 24 kbps. It receives standard UART serial frames and drives 8 parallel output pins (Y0 through Y7).

### 3.2 20-Pin Pinout & Master Voltage Table
Running with bench power supply at +3.3V, Push-Pull mode, address 000:

| Pin # | Pin Name | Physical Connection | Allowed Voltage | Function & Significance |
| :---: | :---: | :---: | :---: | :--- |
| **1** | **VCC1** | **+3.3 V (Bench +)** | 3.0 V to 5.5 V | Powers internal logic. Keep at 3.3V to match 3.3V FPGA logic. |
| **2** | **A0** | **0 V (GND)** | 0 V or VCC1 | Address bit 0. Grounding sets address to 0. |
| **3** | **A1** | **0 V (GND)** | 0 V or VCC1 | Address bit 1. Grounding sets address to 0. |
| **4** | **A2** | **0 V (GND)** | 0 V or VCC1 | Address bit 2. Grounding sets address to 0. |
| **5** | **D** | **Serial Data IN** | 0 V to 5.5 V | Connect to CP2102 TXD (or USRP Pin 2). Idles at 3.3V. |
| **6** | **OUTSEL**| **+3.3 V** | 0 V or VCC1 | **Crucial:** 3.3V selects **Push-Pull** mode. (0V selects Open-Collector). |
| **7** | **RESET** | **+3.3 V (or USRP Pin 3)**| 0 V or VCC1 | Active-low reset. Must be HIGH to operate. (0V clears all outputs to 0V). |
| **8** | **OE** | **0 V (GND)** | 0 V or VCC1 | Output Enable (active-low). Grounding enables parallel outputs Y0–Y7. |
| **9** | **SOUT** | **Open or CP2102 RXD** | Output | Serial acknowledge pulse. Pulses LOW for 1 bit-time when frame is received. |
| **10**| **GND** | **0 V (Bench -)** | 0 V | Digital Ground. |
| **11**| **GND** | **0 V (Bench -)** | 0 V | Digital Ground. (Tie both Pin 10 and 11 to Ground). |
| **12**| **Y7** | Output (MSB) | 0 V to VCC2 | Parallel bit 7 (Antenna 7 select line). |
| **13**| **Y6** | Output | 0 V to VCC2 | Parallel bit 6 (Antenna 6 select line). |
| **14**| **Y5** | Output | 0 V to VCC2 | Parallel bit 5 (Antenna 5 select line). |
| **15**| **Y4** | Output | 0 V to VCC2 | Parallel bit 4 (Antenna 4 select line). |
| **16**| **Y3** | Output | 0 V to VCC2 | Parallel bit 3 (Antenna 3 select line). |
| **17**| **Y2** | Output | 0 V to VCC2 | Parallel bit 2 (Antenna 2 select line). |
| **18**| **Y1** | Output | 0 V to VCC2 | Parallel bit 1 (Antenna 1 select line). |
| **19**| **Y0** | Output (LSB) | 0 V to VCC2 | Parallel bit 0 (Antenna 0 select line). |
| **20**| **VCC2** | **+3.3 V (Bench +)** | 3.0 V to 13.2 V| Output buffer supply rail. Tied to Pin 1 so HIGH output = 3.3V. |
| **–** | **CP2102 GND**| **0 V (Bench -)** | 0 V | **Mandatory common ground wire.** |

### 3.3 The Pin 6 (OUTSEL) Trap & Discovery
* **The Symptom:** When testing initially, outputs read an ambiguous ~0.6V on the multimeter regardless of byte sent.
* **The Root Cause:** Pin 6 was floating or grounded. At 0V, the chip enters **Open-Collector mode**. In open-collector mode, internal transistors only pull pins to 0V; they cannot drive high without external pull-up resistors. Unconnected pins floated at ~0.6V.
* **The Solution:** Wiring Pin 6 directly to +3.3V places the drivers into **Push-Pull mode**, driving solid 3.3V HIGH and 0.0V LOW.

---

## 4. Communication Protocol & Two-Frame Framing

### 4.1 Two-Frame Architecture
The SN74LV8153 controls 8 output lines, but each serial frame carries only 4 data bits:
* **Frame 1 (Low Half):** Transmits data for pins **Y0, Y1, Y2, Y3**.
* **Frame 2 (High Half):** Transmits data for pins **Y4, Y5, Y6, Y7**.
* The chip updates all 8 parallel outputs simultaneously only after receiving both consecutive frames with matching address bits.

### 4.2 UART Bit Serialization
Each UART byte transmitted over the wire (8-N-1, LSB first) is structured as:
* Start bit: `0` (Standard UART Start Bit = ST0)
* Bit 0: `1` (Fixed internal sync bit = ST1; mandatory for auto-baud rate detector)
* Bits 1..3: Address bits `[A0, A1, A2]` (For chip address 0, these are `000`)
* Bits 4..7: 4 data bits `[D0, D1, D2, D3]` (or `[D4, D5, D6, D7]`)
* Stop bit: `1` (Standard UART Stop Bit)

### 4.3 Command Construction Formula
For a chip configured at Address 0 (`A0=A1=A2=0`), the lower nibble of every transmitted byte is **always `1`** (binary `0001` = Address `000` + Sync `1`).

```text
  Command Syntax:  <Low_Nibble_Digit>1   <High_Nibble_Digit>1
```

### 4.4 Antenna Selection Cheat Sheet
| Target Action | Active Pin | Physical Pin | Hex Bytes to Send | Expected Multimeter Reading |
| :--- | :---: | :---: | :---: | :--- |
| **Turn ALL Antennas OFF** | None | — | **`01 01`** | All pins Y0..Y7 read 0.00 V |
| **Select Antenna 0** | **Y0** | Pin 19 | **`11 01`** | Pin 19 = 3.3V, all others = 0.00 V |
| **Select Antenna 1** | **Y1** | Pin 18 | **`21 01`** | Pin 18 = 3.3V, all others = 0.00 V |
| **Select Antenna 2** | **Y2** | Pin 17 | **`41 01`** | Pin 17 = 3.3V, all others = 0.00 V |
| **Select Antenna 3** | **Y3** | Pin 16 | **`81 01`** | Pin 16 = 3.3V, all others = 0.00 V |
| **Select Antenna 4** | **Y4** | Pin 15 | **`01 11`** | Pin 15 = 3.3V, all others = 0.00 V |
| **Select Antenna 5** | **Y5** | Pin 14 | **`01 21`** | Pin 14 = 3.3V, all others = 0.00 V |
| **Select Antenna 6** | **Y6** | Pin 13 | **`01 41`** | Pin 13 = 3.3V, all others = 0.00 V |
| **Select Antenna 7** | **Y7** | Pin 12 | **`01 81`** | Pin 12 = 3.3V, all others = 0.00 V |
| **Test Pattern (Alternating)**| Y0,Y2,Y4,Y6 | 19,17,15,13 | **`51 51`** | Pins 19, 17, 15, 13 = 3.3V |
| **Turn ALL Antennas ON** | Y0..Y7 | Pins 19..12 | **`F1 F1`** | All 8 pins read 3.3V |

---

## 5. Bench Diagnostic Setup: CuteCom vs. Alternatives

### 5.1 Why Docklight Fails on Linux
* Docklight is a 32-bit Windows binary built in Visual Basic 6 (1998–2000).
* It requires deprecated Microsoft runtime engines (`MSVBVM60.DLL`) and custom ActiveX controls (`DocklightEditSequence_v2_3.ocx`).
* Under Wine on Linux, these DLLs are missing, and Wine's serial translation introduces 50–200 ms of packet buffering latency, corrupting precise timestamping.

### 5.2 CuteCom Native Configuration
On Ubuntu, CuteCom communicates directly with the Linux kernel serial subsystem (`/dev/ttyUSB0`) with zero emulation lag.

* **Package:** `cutecom` (Version 0.30)
* **Port:** `/dev/ttyUSB0` (Silicon Labs CP2102 USB to UART Bridge)
* **Permissions:** User must belong to the `dialout` group (`sudo usermod -a -G dialout $USER`).
* **Settings:**
  * Baud rate: `9600`
  * Data bits: `8`
  * Parity: `None`
  * Stop bits: `1`
  * Flow control: `None`
  * Open mode: `Read/Write`
* **Input Box Dropdown:** Set to **`Hex`** (this sends raw hex bytes without appending carriage return or line feed).
* **Display Output:** Check **`Hex output`** and **`Show Timestamp`**.

---

## 6. FPGA Implementation: Verilog RTL Core (`MyAV/fp_uart/`)

### 6.1 Repository Structure & Git Commit
All FPGA files are committed under git commit **`91d90c9`** in the repository root at `/home/avgarde/MyAV/fp_uart/`:

```text
MyAV/fp_uart/
├── rtl/
│   └── fp_uart_tx.v                 # Synthesizable UART transmitter core
├── sim/
│   ├── lv8153_model.v               # Datasheet-accurate TI chip simulation model
│   ├── tb_fp_uart_tx.v              # Unit testbench (256-value sweep & 11 mutants)
│   └── run_fp_uart_sims.sh          # Batch simulation runner script
├── project/
│   └── fp_uart.xpr                  # Standalone Vivado 2018.3 project
├── show_waves.tcl                   # Automated GUI waveform setup script
└── README.md                        # Register map and bring-up documentation
```

### 6.2 The RTL Architecture (`fp_uart_tx.v`)
* **Clock Divider:**
  * Driven by USRP internal bus clock (`bus_clk` = 166.67 MHz or 200 MHz).
  * Counter counts 20,833 cycles per bit to achieve 9600 baud (104.17 microseconds per bit).
* **Automatic Nibble Splitter:**
  * Accepts single 8-bit register write `{address[2:0], data[7:0]}`.
  * Hardware automatically constructs Frame 1 (`[data[3:0], address, 1'b1]`) and Frame 2 (`[data[7:4], address, 1'b1]`).
* **Atomic Pair Latching (Bug Fix B1):**
  * Both frames are locked together atomically. Disabling the UART or writing new control values during Frame 1 transmission cannot split the pair or alter Frame 2's baud timing.
* **32-Bit Status Word:**
  * Bit 29: `busy` flag.
  * Bit 28: `overflow` flag.
  * Bits [23:16]: Queue count.
* **Synthesis Results (Kintex-7 alone):**
  * LUT utilization: 133 LUTs.
  * Flip-Flops: 167 FFs.
  * Block RAM: 0 BRAM (12 LUT-RAMs).
  * Worst Negative Slack (WNS): **+1.201 ns margin at 200 MHz** (clean timing closure).

### 6.3 Behavioral Model (`lv8153_model.v`)
* Models the internal auto-baud rate estimator by timing the interval between Start Bit 0 and Start Bit 1.
* Checks 3-bit address matching against physical pins A0–A2.
* Latches lower 4 bits on Frame 1, upper 4 bits on Frame 2, and drives parallel outputs `Y[7:0]`.
* Pulses acknowledge signal `SOUT` low for 1 bit period.

### 6.4 Verification & Adversarial Mutation Testing
* **Exhaustive Sweep:** Verified across all 256 byte values (`0x00` through `0xFF`) and all 8 addresses (0–7) from 2400 to 19200 baud.
* **11 Adversarial Mutants:**
  * 11 intentionally broken variants of the RTL (reversed bit order, missing start bit, split frame pair, unlatched timing, dropped stop bit) were tested against the testbench.
  * **Result:** All 11 mutants were detected and rejected with distinct error flags.

---

## 7. Three Critical Hardware Hazards Identified and Fixed

### Hazard 1: Status Register Alignment
* **Issue:** Status word concatenation was initially 28 bits wide, placing `busy` at bit 25 instead of bit 29.
* **Impact:** Software checking bit 29 would believe the transmitter was idle when still shifting, resulting in overwritten FIFO registers.
* **Resolution:** Aligned status register bus to full 32 bits with `busy` at bit 29.

### Hazard 2: The "Split-Pair" Disaster
* **Issue:** If software disabled the UART mid-transmission, Frame 2 would inherit default timing parameters, splitting the two frames across different baud rates.
* **Impact:** The SN74LV8153 pairs frames strictly by alternating count (1, 2, 1, 2...). Splitting one pair permanently swaps lower and upper halves for all subsequent commands.
* **Resolution:** Atomic latching locks both frame parameters upon initiation.

### Hazard 3: Stock Ettus ATR Radio Streaming Conflict
* **Issue:** In the stock Ettus X310 FPGA architecture, front-panel GPIO pins are wired to the Automatic Transmit/Receive (ATR) engine. When radio RX streaming begins (`run_rx = 1`), stock logic toggles Pin 1 automatically.
* **Impact:** Because Pin 1 is wired to the SN74LV8153's RESET pin, receiving walkie-talkie RF packets would have forced the chip into reset mid-stream.
* **Resolution:** Startup sequence enforces `atr_disable` on pins 0 and 1, ensuring the radio streaming engine cannot override antenna switch pins.

---

## 8. Vivado 2018.3 Waveform Landmark Guide

When opening `show_waves.tcl` in Vivado, the waveform displays five labeled groups:

```text
  Group 1: HOST WRITES           (radio_rst, set_stb, set_addr, set_data, run_rx)
  Group 2: UART fp_uart_tx       (enable, txd, busy, second_pending, qcnt, bits_left)
  Group 3: STOCK Ettus GPIO      (in_idle, ddr_reg, atr_disable, fabric_ctrl)
  Group 4: FRONT-PANEL PINS      (pins[0] = Serial Data D, pins[1] = RESET_N)
  Group 5: SN74LV8153 Model      (y, sout, half, n_lat, n_frames)
```

### Key Landmarks Across Timeline:
* **0.00 – 0.02 ms:** Bring-up sequence; `pins[1]` holds chip in reset, then releases to HIGH.
* **0.02 – 2.20 ms (Value 0x5A):**
  * `txd` transmits Frame 1 (`0xA1`) in 1.04 ms (Start bit `0`, 8 data bits, Stop bit `1`).
  * `txd` transmits Frame 2 (`0x51`) immediately after.
  * Simulated model signal `half` flips HIGH after Frame 1; at the center of the final data bit of Frame 2, `y` changes from `00` to `5a` and `sout` pulses LOW.
* **2.20 – 4.40 ms (Value 0xC3):** Transmitted while `run_rx = 1` (simulated RF streaming). Verifies pins do not reset during active streaming.
* **4.40 ms:** Demonstrates simulated ATR hazard suppression.
* **7.00 ms:** Mid-frame reset recovery validation.

---

## 9. Next Steps & Open Integration Decisions

1. **Physical Breadboard RESET Behavior Test (2 Minutes):**
   * Before flashing, verify if the physical chip resets its internal frame counter upon a RESET pulse:
     1. In CuteCom, send `F1 F1` (all outputs turn ON).
     2. Send single byte `11` (half command).
     3. Tap Pin 7 (RESET) briefly to GND, then back to 3.3V.
     4. Send `21 01`.
     5. If only Pin Y1 is HIGH, the chip resets its frame counter.
2. **Physical DB-15 Pinout Verification:**
   * Double check with the Ettus X310 manual that physical DB-15 pins match:
     * Pin 2 = Data[0] (TXD)
     * Pin 3 = Data[1] (RESET_N)
     * Pin 14/15 = Ground
3. **Full FPGA Bitstream Compilation:**
   * Embedding into production `x300.bit` requires modifying top-level wrappers `x300_core.v` and `x300_db_fe_core.v`.
   * **License Window Notice:** The current Xilinx Vivado license expires on **October 18, 2026** (11 days remaining). Synthesis runs must be conducted prior to this date.
4. **USRP-2945 Migration:**
   * Once validated on the 2942, this entire RTL design and register mapping transfers directly to the 2945 with zero modifications.

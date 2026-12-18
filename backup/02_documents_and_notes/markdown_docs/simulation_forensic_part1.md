# PFB Channelizer Simulation Forensic Walkthrough — Part 1 of N

## Testbench Architecture, Signal Names, File I/O & Timing

---

## 1. Testbench Module & Timescale

```verilog
`timescale 1ns/1ps
module chan_top_2x_2048M_16iw_16ow_32tps_tb();
```

- **`timescale 1ns/1ps`**: All `#delay` values in the testbench are in **nanoseconds**. Simulation resolution is **1 picosecond**.
- **Module name**: `chan_top_2x_2048M_16iw_16ow_32tps_tb` — no ports, it is a self-contained testbench.

---

## 2. Clock Generation

```verilog
reg clk = 1'b0;
always #2.5 clk <= ~clk;
```

- The clock **toggles every 2.5 ns**, making the **full period = 5.0 ns** (200 MHz).
- Rising edges occur at: 2.5 ns, 7.5 ns, 12.5 ns, 17.5 ns, ...
- **1 clock cycle = 5.0 ns**. This is the fundamental unit for all latency math.

---

## 3. Reset Sequencing

```verilog
initial begin
  #10
  sync_reset = 1'b1;
  #100
  sync_reset = 1'b0;
end
```

| Time | `sync_reset` | What Happens |
|:---:|:---:|:---|
| 0 ns | 0 | Initial state (clk running, no reset yet) |
| 10 ns | **1** | Reset asserted. All registers inside DUT are cleared. |
| 110 ns | **0** | Reset de-asserted. DUT starts operating. |

> [!IMPORTANT]
> Additionally, the DUT itself has an **internal reset extender** (`reset_cnt`, Lines 247-283 of `chan_top_2x`). When `sync_reset` goes low, the DUT holds `reset_int = 1` for **8 more cycles** (40 ns) via `RESET_HIGH_CNT = 5'b01000`. So the DUT's internal blocks don't truly start until ~150 ns.

---

## 4. The Three Binary Files

```verilog
localparam stimulus   = "/home/avgarde/MyAV/sig_tones_2048.bin";
localparam mask_file  = "/home/avgarde/MyAV/M_2048_mask.bin";
localparam output_file = "/home/avgarde/MyAV/chan_results.bin";
```

| File | Size | Purpose | Format |
|:---|:---:|:---|:---|
| `sig_tones_2048.bin` | **4,194,304 bytes** (4 MB) | Input IQ samples to the channelizer | 32-bit words (16-bit I + 16-bit Q packed), little-endian |
| `M_2048_mask.bin` | **256 bytes** | Channel selection bitmask (which channels to keep) | 64 words x 4 bytes = 256 bytes. 64 x 32-bit words = 2048 bits total. |
| `chan_results.bin` | (created) | Captured output from the channelizer | 64-bit words (see `store_vec` below) |

### How many input samples?
- File size = 4,194,304 bytes
- Each sample = 4 bytes (32 bits: I[31:16] + Q[15:0])
- **Total input samples = 4,194,304 / 4 = 1,048,576 samples**

### How many mask words?
- File size = 256 bytes
- Each word = 4 bytes
- **Total mask words = 256 / 4 = 64 words** (64 x 32 bits = 2048 bits, one bit per channel)

---

## 5. The 33 Waveform Signals in `.wcfg` — Every Name Explained

The `.wcfg` file contains **33 signals** (`WVObjectSize size="33"`). Here is every single one:

### Group A: File Descriptors (Simulation Infrastructure)

| # | Signal Name | Width | Meaning |
|:---:|:---|:---:|:---|
| 1 | `input_descr[31:0]` | 32 | File descriptor integer returned by `$fopen(stimulus, "rb")`. This is Verilog's internal handle to the input binary file. Not hardware — purely simulation bookkeeping. |
| 2 | `mask_descr[31:0]` | 32 | File descriptor for `M_2048_mask.bin`. Same concept. |
| 3 | `output_descr[31:0]` | 32 | File descriptor for `chan_results.bin` (write mode). |

### Group B: Clock & Control

| # | Signal Name | Width | Meaning |
|:---:|:---|:---:|:---|
| 4 | `clk` | 1 | 200 MHz system clock (5 ns period). |
| 5 | `sync_reset` | 1 | Testbench-level synchronous reset. High from 10-110 ns. |
| 6 | `data_enable` | 1 | Gates input data flow. Stays **low until 90,000 ns** (90 us), then goes high forever. This 90 us delay allows the channel mask to be fully loaded before any input samples enter the pipeline. |

### Group C: Input AXI-Stream (Testbench -> DUT)

| # | Signal Name | Width | Meaning |
|:---:|:---|:---:|:---|
| 7 | `s_axis_tdata[31:0]` | 32 | **Input IQ sample data**. Bits [31:16] = Real (I), Bits [15:0] = Imaginary (Q). Read from `sig_tones_2048.bin` by `u_data_reader`. |
| 8 | `s_axis_tvalid` | 1 | **Input valid flag**. HIGH = a valid sample is present on `s_axis_tdata`. LOW = no valid data. Driven by `u_data_reader`. Goes high only after `data_enable = 1` (i.e., after 90 us). |
| 9 | `s_axis_tready` | 1 | **Input backpressure**. Driven by the DUT (`u_input_buffer`). HIGH = DUT can accept a sample. LOW = DUT is busy (e.g., during the double-read stall window). When LOW, `u_data_reader` holds `s_axis_tdata` frozen. |
| 10 | `s_axis_reload_tready` | 1 | Coefficient reload port ready signal. In this testbench, the reload port is **tied off** (`s_axis_reload_tvalid = 1'b0`), so this signal is irrelevant — the DUT uses pre-loaded ROM coefficients. |

### Group D: Channel Mask AXI-Stream (Testbench -> DUT)

| # | Signal Name | Width | Meaning |
|:---:|:---|:---:|:---|
| 11 | `s_axis_select_tdata[31:0]` | 32 | **Channel mask word**. Each 32-bit word fills 32 bits of the 2048-bit `select_reg` inside `downselect_2048`. Read from `M_2048_mask.bin` by `u_mask_reader`. |
| 12 | `s_axis_select_tvalid` | 1 | **Mask valid flag**. HIGH = a valid mask word is on the bus. Driven by `u_mask_reader`. Starts streaming immediately after reset (because `enable_i = 1'b1` always). |
| 13 | `s_axis_select_tready` | 1 | **Mask backpressure**. Driven by `u_downselect` inside the DUT. HIGH = downselect block can accept mask data. |
| 14 | `s_axis_select_tlast` | 1 | **Mask end-of-frame**. Asserts HIGH on the **64th word** (the last mask word). This is critical — when `tlast` fires, the downselect block sets `load_done = 1`, which **unblocks the entire output pipeline**. Without this, no data ever exits the channelizer. |

### Group E: Output AXI-Stream (DUT -> Testbench)

| # | Signal Name | Width | Meaning |
|:---:|:---|:---:|:---|
| 15 | `m_axis_tdata[31:0]` | 32 | **Output channelized IQ sample**. Bits [31:16] = Real (I), Bits [15:0] = Imaginary (Q). This is the filtered, FFT'd, exponent-normalized, and down-selected output for one channel. |
| 16 | `m_axis_tuser[23:0]` | 24 | **Output metadata tag**. Bits [10:0] = Channel Index (0..15). Bits [20:16] = Block Exponent from FFT. Tells you **which channel** this sample belongs to. |
| 17 | `m_axis_tlast` | 1 | **Output packet boundary**. Asserts HIGH on the **last sample of a packet** (when the internal sample counter reaches `payload_length - 1 = 999`). Every 1000th output sample triggers `tlast = 1`. |
| 18 | `m_axis_tvalid` | 1 | **Output valid flag**. HIGH = a valid channelized sample is being output. This is THE signal you watch to determine system latency — the time from when `s_axis_tvalid` first goes high to when `m_axis_tvalid` first goes high is the total pipeline delay. |
| 19 | `m_axis_tready` | 1 | **Output backpressure from testbench**. Driven by `u_writer` based on `flow_ctrl`. When LOW, the DUT must hold its output data. |

### Group F: Output Capture Infrastructure

| # | Signal Name | Width | Meaning |
|:---:|:---|:---:|:---|
| 20 | `store_vec[63:0]` | 64 | **Packed output word** written to `chan_results.bin`. Format: `{7'd0, m_axis_tlast, m_axis_tuser[23:0], m_axis_tdata[31:0]}`. Bit 56 = `tlast`, Bits [55:32] = `tuser`, Bits [31:0] = `tdata`. |
| 21 | `word_cnt[63:0]` | 64 | **Mask reader word count**. Tracks how many 32-bit mask words `u_mask_reader` has output so far. When this reaches 64, the mask is fully loaded. |
| 22 | `eob_tag` | 1 | **End-of-Burst tag**. Propagated through the pipeline from the downselect block. Used by RFNoC to mark burst boundaries. |

### Group G: DUT Constants (Read-Only Hardware Parameters)

| # | Signal Name | Width | Value | Meaning |
|:---:|:---|:---:|:---:|:---|
| 23 | `FFT_MAX[31:0]` | 32 | 2048 | Maximum supported FFT size. |
| 24 | `NUM_TAPS[31:0]` | 32 | 65536 | Total filter taps = 2048 channels x 32 taps/channel. |
| 25 | `PFB_MSB[31:0]` | 32 | 39 | MSB index of the DSP48E1 accumulator output (48-bit accumulator, using bits [39:24] for 16-bit output). |
| 26 | `FIL_K[31:0]` | 32 | 179626102 | Filter design constant K (Q24 fixed-point format: unsigned(32,24)). |
| 27 | `FIL_OFFSET[31:0]` | 32 | 8357151 | Filter design offset (Q24 fixed-point format). |

### Group H: Testbench Control & Configuration

| # | Signal Name | Width | Meaning |
|:---:|:---|:---:|:---|
| 28 | `flow_ctrl` | 1 | **Output throttle signal**. Toggles: LOW for 50 ns, then HIGH for 100 ns, repeating forever. Controls `m_axis_tready` via `u_writer`, simulating real-world downstream backpressure. |
| 29 | `FFT_SIZE[4:0]` | 5 | Testbench parameter = 16. Passed to `u_dut.fft_size = 12'd16`. |
| 30 | `stimulus[295:0]` | 296 | The file path string `/home/avgarde/MyAV/sig_tones_2048.bin` stored as a Verilog string register. 37 characters x 8 bits = 296 bits. |
| 31 | `mask_file[271:0]` | 272 | The file path string `/home/avgarde/MyAV/M_2048_mask.bin`. 34 characters x 8 bits = 272 bits. |
| 32 | `output_file[279:0]` | 280 | The file path string `/home/avgarde/MyAV/chan_results.bin`. 35 characters x 8 bits = 280 bits. |
| 33 | `FFT_SIZE_WIDTH[31:0]` | 32 | = `clog2(16) + 1 = 5`. Width of the FFT size parameter. |

---

## 6. How Input Samples Are Read (`u_data_reader` / `grc_word_reader`)

### Architecture

```
sig_tones_2048.bin (4 MB)
        |
        v
  grc_word_reader (FRAME_SIZE=1024, NUM_BYTES=4)
        |
        v
  s_axis_tvalid + s_axis_tdata[31:0] ---> DUT input
```

### Step-by-Step Mechanics

1. **At simulation start** (`initial` block, Line 126-130 of `grc_word_reader.sv`):
   - `tsk_file_params()` reads the file length: `file_len = 4,194,304 bytes`.
   - `tsk_read_data(0)` reads the **first 1024 words** (4096 bytes) from byte offset 0 into the internal `memory[0..1023]` array.

2. **Clock-by-clock streaming** (Line 156-205):
   - On each rising clock edge where `enable_d == 1 && ready_data == 1`:
     - `next_word = memory[index]` — fetches the next 32-bit sample from the internal buffer.
     - `next_valid = 1` — asserts `s_axis_tvalid`.
     - `next_index = index + 1` — advances the read pointer.
   - **`ready_data`** = `(valid_s == 0) || (valid_s == 1 && ready_i == 1)` — this implements AXI4-Stream handshaking. Data only advances when the DUT asserts `s_axis_tready`.

3. **Frame boundary refill** (Line 178-191):
   - When `index == num_reads - 1` (i.e., all 1024 words exhausted):
     - Records current file position via `$ftell(fd)`.
     - Sets `next_read_new = 1` to trigger `tsk_read_data(curr_position)` on the next cycle.
     - Resets `index = 0`.
     - If EOF is reached (`offset + 1 > file_len`), sets `buffer_end = 1` and stops.

4. **`data_enable` gating** (Testbench Line 99-102):
   ```verilog
   initial begin
       #90000  // wait 90 us
       data_enable = 1'b1;
   end
   ```
   - The reader's `enable_i` is connected to `data_enable`.
   - For the first **90,000 ns (90 us = 18,000 clock cycles)**, `enable_d = 0`, so `s_axis_tvalid = 0` and no input data enters the DUT.
   - This 90 us window exists to allow the mask reader to fully load the 64-word channel bitmask.

### Input Data Math
- Total samples = 4,194,304 / 4 = **1,048,576 IQ samples**.
- At 200 MHz (minus stall cycles), streaming all samples takes roughly **1,048,576 x 5 ns = 5.24 ms** of simulation time.
- The `grc_word_reader` refills its 1024-word buffer **1,048,576 / 1024 = 1024 times** during the simulation.

---

## 7. How the Channel Mask Is Loaded (`u_mask_reader`)

```verilog
grc_word_reader #(.NUM_BYTES(4), .FRAME_SIZE(64))
u_mask_reader ( .enable_i(1'b1), ... );
```

- **`enable_i = 1'b1`** (always enabled) — mask loading starts **immediately after reset**, not gated by `data_enable`.
- **`FRAME_SIZE = 64`** — reads all 64 words (256 bytes) in one frame.
- **`buffer_end_o = s_axis_select_tlast`** — asserts HIGH after the 64th word, telling the DUT's `downselect_2048` that the mask is complete.

### Timeline
- Reset de-asserts at ~110 ns.
- `u_mask_reader` starts streaming at ~115 ns (next clock edge after reset).
- 64 words at 1 word/cycle = **64 cycles = 320 ns**.
- `s_axis_select_tlast` fires at ~435 ns.
- Inside `downselect_2048`, `load_done = 1` latches on the next clock edge.

> [!IMPORTANT]
> If `s_axis_select_tlast` never fires (e.g., wrong `FRAME_SIZE`), `load_done` stays 0 and the **entire output pipeline is blocked forever**. This was the exact bug we fixed earlier when `FRAME_SIZE` was 1024 instead of 64.

---

## 8. How Output Is Captured (`u_writer` / `grc_word_writer`)

```verilog
assign store_vec = {7'd0, m_axis_tlast, m_axis_tuser, m_axis_tdata};

grc_word_writer #(.LISTEN_ONLY(0), .ARRAY_LENGTH(1024), .NUM_BYTES(8))
u_writer ( .valid(m_axis_tvalid), .word(store_vec), .rdy_i(flow_ctrl), .rdy_o(m_axis_tready) );
```

### `store_vec[63:0]` Bit Packing

| Bits | Width | Signal | Description |
|:---:|:---:|:---|:---|
| [63:57] | 7 | `7'd0` | Zero padding |
| [56] | 1 | `m_axis_tlast` | Packet boundary flag |
| [55:32] | 24 | `m_axis_tuser` | Channel index + block exponent |
| [31:0] | 32 | `m_axis_tdata` | Output IQ sample (I[31:16], Q[15:0]) |

### Flow Control (`flow_ctrl`) — Simulating Downstream Backpressure

```verilog
initial begin
    forever begin
        #50  flow_ctrl = 1'b1;
        #100 flow_ctrl = 1'b0;
    end
end
```

- `flow_ctrl` cycles: **LOW for 50 ns (10 cycles), then HIGH for 100 ns (20 cycles)**, repeating.
- Since `LISTEN_ONLY = 0`, `take_data = valid & rdy_i`, and `rdy_o = rdy_i`.
- So `m_axis_tready = flow_ctrl`.
- **Effect**: The DUT output is throttled — it can only push data during the HIGH windows. This simulates real-world RFNoC / 10GbE backpressure where the host CPU or network isn't always ready.

### Writer Buffer Flush
- `ARRAY_LENGTH = 1024` — collects 1024 x 64-bit words before flushing to disk.
- Each flush writes `1024 x 8 = 8192 bytes` to `chan_results.bin`.

---

## 9. Complete Simulation Timeline (What Happens When)

| Time (ns) | Clock Cycle | Event |
|:---:|:---:|:---|
| 0 | 0 | Simulation starts. `clk = 0`, `sync_reset = 0`, `data_enable = 0`. |
| 2.5 | 0.5 | First rising clock edge. |
| 5 | 1 | `grc_word_reader` initial blocks execute: read file lengths, load first 1024 input words and all 64 mask words into memory arrays. |
| 10 | 2 | `sync_reset = 1` (testbench asserts reset). |
| 110 | 22 | `sync_reset = 0` (testbench releases reset). |
| ~150 | ~30 | DUT's internal `reset_int` finally drops to 0 (after 8-cycle extension). DUT blocks begin operating. FFT config word is sent. |
| ~155 | ~31 | `u_mask_reader` starts streaming mask words (`s_axis_select_tvalid = 1`). |
| ~475 | ~95 | All 64 mask words loaded. `s_axis_select_tlast = 1`. `load_done = 1` inside `downselect_2048`. |
| 90,000 | 18,000 | **`data_enable = 1`**. `u_data_reader` starts streaming input samples. `s_axis_tvalid` goes HIGH for the first time. |
| 90,000 + pipeline_latency | 18,000 + N | **`m_axis_tvalid` goes HIGH for the first time**. First channelized output sample appears. **The exact value of N is the total pipeline latency we need to measure from the waveform.** |

---

## End of Part 1

> [!NOTE]
> **Part 2** will cover the internal pipeline signal flow (how data moves through `buffer_tvalid` -> `pfb_tvalid` -> `circ_tvalid` -> `fft_tvalid` -> `shift_tvalid` -> `down_sel_tvalid` -> `m_axis_tvalid`), the exact latency math for each block derived from register counting in the RTL, and verification against waveform timestamps.

Please share the exact cycle timestamps you see in your `.wcfg` waveform for when each `*_tvalid` signal first goes HIGH, and I will reconcile the math in Part 2.

// tb_fp_gpio_system -- fp_uart_tx inside the REAL X310 front-panel GPIO path, simulated.
// Local work, never published. Stock Ettus RTL is compiled read-only from fpga-uhd-3.15:
//   gpio_atr (exactly as db_control.v:76 instantiates fp_gpio_atr: BASE 184, WIDTH 32,
//   FAB_CTRL_EN 1, DEFAULT_DDR all outputs, DEFAULT_IDLE 0), gpio_atr_io (12 pins, IOB regs),
//   setting_reg; plus PULLDOWN on every pin (x300.xdc:520).
// The recovery steps (T8-T11) are valid ONLY IF lv8153 model assumption A5 holds (RESET clears
// the chip's frame pairing) -- to be confirmed on the real chip.
// Wiring under test (HemP 2026-10-07): UART txd -> fp_gpio_fab[TX_BIT = 1] = FP GPIO Data[1] =
//   DB-15 pin 3 -> LV8153 D; FP GPIO Data[RST_BIT = 3] = DB-15 pin 5 -> LV8153 RESET (software
//   GPIO); DB-15 pins 14/15 = 0 V (Ettus X3x0 manual). The point: show in waveforms what the chip sees after
//   FPGA/radio reset, after a UHD-style DDR write, and while the radio streams (ATR), and prove
//   the documented host bring-up sequence recovers every time.
`timescale 1ns/1ps
module tb_fp_gpio_system #(
    parameter TX_BIT  = 1,                    // FP GPIO Data[1], DB-15 pin 3
    parameter RST_BIT = 3                     // FP GPIO Data[3], DB-15 pin 5
);
localparam [31:0] M_TX = 32'd1 << TX_BIT, M_RST = 32'd1 << RST_BIT, M_BOTH = M_TX | M_RST;

localparam [7:0] SR_FP = 8'd184;              // db_control SR_FP_GPIO = SR_BASE 160 + 24
localparam [7:0] FP_IDLE = SR_FP + 0, FP_RX = SR_FP + 1, FP_DDR = SR_FP + 4,
                 FP_ATR_DIS = SR_FP + 5, FP_FAB = SR_FP + 6;
localparam [7:0] U_CTRL = 8'd248, U_PAIR = 8'd250;
localparam integer CPB = 20833;               // 9600 baud at 200 MHz

reg clk = 1'b0;
always #2.5 clk = ~clk;
reg        radio_rst = 1'b1;
reg        set_stb = 1'b0;
reg [7:0]  set_addr = 8'd0;
reg [31:0] set_data = 32'd0;
reg        run_rx = 1'b0, run_tx = 1'b0;

wire        txd;
wire [31:0] fp_out, fp_ddr, fp_in;
wire [11:0] pins;

fp_uart_tx #(.SR_BASE(U_CTRL)) uart (
    .clk(clk), .rst(radio_rst), .set_stb(set_stb), .set_addr(set_addr), .set_data(set_data),
    .txd(txd), .status());

gpio_atr #(.BASE(SR_FP), .WIDTH(32), .FAB_CTRL_EN(1), .DEFAULT_DDR(32'hFFFF_FFFF), .DEFAULT_IDLE(32'd0)) fp_gpio_atr (
    .clk(clk), .reset(radio_rst),
    .set_stb(set_stb), .set_addr(set_addr), .set_data(set_data),
    .rx(run_rx), .tx(run_tx),
    .gpio_in(fp_in), .gpio_out(fp_out), .gpio_ddr(fp_ddr),
    .gpio_out_fab({31'd0, txd} << TX_BIT), .gpio_sw_rb());

gpio_atr_io #(.WIDTH(12)) fp_io (
    .clk(clk), .gpio_ddr(fp_ddr[11:0]), .gpio_out(fp_out[11:0]), .gpio_in(fp_in[11:0]), .gpio_pins(pins));
assign fp_in[31:12] = 20'd0;

genvar gi;
generate for (gi = 0; gi < 12; gi = gi + 1) begin : g_pd
    pulldown pd (pins[gi]);
end endgenerate

wire [7:0] y;
lv8153_model #(.ADDR(3'd0)) chip (.d(pins[TX_BIT]), .resetn(pins[RST_BIT]), .y(y), .sout());
wire [1:0] pr = {pins[RST_BIT], pins[TX_BIT]};   // {chip RESET, chip D} as checked below

// ------------------------------------------------------------------ helpers
integer errors = 0;
// the other 10 pins must stay low (pulled down / never driven) through the whole run
always @(pins) if (radio_rst === 1'b0 && (pins & ~M_BOTH[11:0]) !== 12'd0) begin
    $display("[%0t] ERROR: a pin other than %0d/%0d moved: %b", $time, TX_BIT, RST_BIT, pins); errors = errors + 1;
end
reg [7:0] exph [0:255];
integer   exph_n = 0;
reg [7:0] yexp = 8'h00;

task sr; input [7:0] ad; input [31:0] dt; begin
    @(negedge clk); set_stb = 1'b1; set_addr = ad; set_data = dt;
    @(negedge clk); set_stb = 1'b0;          // like cmd_pkt_proc: address/data stay on the bus
end endtask

task check; input [8*48-1:0] tag; input [1:0] pin_exp; integer j; begin
    if (pr !== pin_exp) begin
        $display("[%0t] ERROR: %0s: {RESET,D} = %b, expected %b", $time, tag, pr, pin_exp); errors = errors + 1;
    end
    if (y !== yexp) begin
        $display("[%0t] ERROR: %0s: Y = %02h, expected %02h", $time, tag, y, yexp); errors = errors + 1;
    end
    if (chip.n_lat != exph_n) begin
        $display("[%0t] ERROR: %0s: chip latched %0d values, expected %0d", $time, tag, chip.n_lat, exph_n); errors = errors + 1;
    end
    for (j = 0; j < exph_n && j < chip.n_lat; j = j + 1)
        if (chip.hist[j] !== exph[j]) begin
            $display("[%0t] ERROR: %0s: value #%0d is %02h, expected %02h", $time, tag, j, chip.hist[j], exph[j]); errors = errors + 1;
        end
    $display("[%0t]   %0s: {RESET,D}=%b Y=%02h latched=%0d frames=%0d ferr=%0d rate_err=%0d", $time, tag,
             pr, y, chip.n_lat, chip.n_frames, chip.n_ferr, chip.n_rate);
end endtask

// The documented host bring-up sequence (every time the radio was reset or UHD touched the GPIO).
task bringup; begin
    sr(U_CTRL, {1'b1, 11'd0, CPB[19:0]});    // 1 UART on, 9600 (line idle-high, not yet on the pin)
    sr(FP_ATR_DIS, M_BOTH);                   // 2 the two pins ignore the radio's RX/TX state (ATR)
    sr(FP_IDLE, M_TX);                        // 3 D pin high, RESET pin low
    sr(FP_DDR, M_BOTH);                       // 4 both pins outputs
    sr(FP_FAB, M_TX);                         // 5 D pin driven by the UART (idle high)
    repeat (100) @(posedge clk);
    sr(FP_IDLE, M_BOTH);                      // 6 release the chip's RESET
    repeat (2000) @(posedge clk);
end endtask

task send; input [7:0] v; begin
    exph[exph_n] = v; exph_n = exph_n + 1; yexp = v;
    sr(U_PAIR, {21'd0, 3'd0, v});
end endtask

task wait_pair; begin repeat (21 * CPB) @(posedge clk); end endtask

initial begin
    $display("tb_fp_gpio_system: fp_uart_tx -> stock gpio_atr/gpio_atr_io -> pins (pulldown) -> LV8153 model, D = FP GPIO %0d, RESET = FP GPIO %0d", TX_BIT, RST_BIT);
    repeat (20) @(posedge clk);
    radio_rst = 1'b0;
    repeat (1000) @(posedge clk);
    // after reset: DDR = all outputs, IDLE = 0 -> both pins driven LOW, chip held in RESET
    check("T1 after radio reset", 2'b00);

    // a UHD-style init writes DDR = 0: pins float -> pulldown -> still low, chip still in RESET
    sr(FP_DDR, 32'h0);
    repeat (1000) @(posedge clk);
    check("T2 after DDR = 0 (pulldown)", 2'b00);

    bringup;
    check("T3 after bring-up", 2'b11);
    send(8'h5A); wait_pair;
    check("T4 0x5A", 2'b11);

    // the radio starts streaming (ATR state RX): with ATR disabled on pins 0,1 nothing changes
    run_rx = 1'b1;
    send(8'hC3); wait_pair;
    check("T5 0xC3 while streaming (ATR disabled)", 2'b11);

    // HAZARD demonstration: ATR NOT disabled while streaming -> pin 1 takes the RX register
    // value (0) -> the chip is held in RESET and Y clears. This is why step 2 exists.
    sr(FP_ATR_DIS, 32'h0);
    repeat (1000) @(posedge clk);
    yexp = 8'h00;
    check("T6 hazard: ATR enabled + streaming", 2'b01);
    run_rx = 1'b0;
    bringup;
    send(8'h3C); wait_pair;
    check("T7 recovered", 2'b11);

    // radio reset in the middle of frame 1: pins drop low (defaults), chip in RESET, Y = 0
    sr(U_PAIR, {21'd0, 3'd0, 8'h81});         // will be cut: not expected
    repeat (4 * CPB) @(posedge clk);
    radio_rst = 1'b1;
    repeat (20) @(posedge clk);
    radio_rst = 1'b0;
    repeat (1000) @(posedge clk);
    yexp = 8'h00;
    check("T8 radio reset mid-frame", 2'b00);
    bringup;
    send(8'h7E); wait_pair;
    check("T9 recovered", 2'b11);

    // UHD-style DDR = 0 write in the middle of operation: pins float low, chip in RESET
    sr(FP_DDR, 32'h0);
    repeat (1000) @(posedge clk);
    yexp = 8'h00;
    check("T10 DDR = 0 mid-operation", 2'b00);
    bringup;
    send(8'hE7); send(8'h18); wait_pair; wait_pair;
    check("T11 recovered, two values", 2'b11);

    $display("--------------------------------------------------------------------");
    if (errors == 0) $display("SYSTEM VERDICT: PASS");
    else             $display("SYSTEM VERDICT: FAIL (%0d errors)", errors);
    $finish;
end

endmodule

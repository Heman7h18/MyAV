// tb_fp_uart_x300 -- the X310 integration of fp_uart, replaying a HOST register trace.
// Local work, never published.
//
// DUT = what the image will contain on radio 0, wired as in the edited x300_core.v: fp_uart_x300
// (UART, pin ownership after the stock GPIO, readback mux) next to the STOCK Ettus db_control
// (unmodified, compiled read-only from fpga-uhd-3.15, configured exactly as x300_db_fe_core
// instantiates it), the stock gpio_atr_io (12 front-panel pins) with the pins' PULLDOWN
// (x300.xdc:520), and one SN74LV8153 model on pin TX_BIT. The chip's RESET is tied high
// (HemP 2026-10-07: no RESET pin for now).
// Start state: after radio reset AND after UHD-style init writes to the stock FP GPIO registers
// (IDLE/RX/TX/FDX/DDR/ATR_DISABLE = 0: every pin an input). The owned data pin must stay high
// (UART idle) through all of that: the chip must see no frame error and no rate error at all.
//
// Input: a trace written by antsw_host --sim (the real host program, no device), one line each:
//   W <addr> <data>   settings write on radio 0 port 0 (hex), exactly what the host sends
//   X <byte>          the host just finished a selection: the chip must now show <byte>
//   A <0|1>           radio streaming state (ATR run_rx) from here on
//   # ...             comment
//   R                 radio reset pulse (radio_rst): UART and pin register back to defaults
// Every X waits for the UART to finish, using the READBACK through the mux (RB 24: marker
// "FPUA", busy bit 29, queue [21:16]) the way the host does, then checks the chip's Y.
// Exit: "X300 VERDICT: PASS" only if every X matched, the readback marker was right, no pin
// other than TX_BIT ever moved, and at least one X was checked. Exception: the image's default
// data pin (3) is driven high from power-up until the host's first pin-register write (SR 252) has
// taken effect, so pin 3 may be high in that window even when TX_BIT is another pin.
// Also checked, every clock: on every pin the TB's own model of the pin register does not give
// to the UART, out and ddr == the stock db_control's (bit for bit); on the owned pin ddr = 1 and
// out = the UART. Before the trace a stock-GPIO exercise (all ATR registers, FABRIC, ATR on and
// off, run_rx toggles, pin 3 included) must leave the owned pin high. Readback 25 == the model,
// readback 16-20, 23, 26, 200 == db_control's (pass-through).
// The chip powers up once the FPGA pins have defined values (on the board D is 0 V before the
// FPGA drives it), so the simulator's time-zero X is not mistaken for a start bit. MUTANT is passed to fp_uart_x300 (negative controls).
`timescale 1ns/1ps
module tb_fp_uart_x300 #(
    parameter TX_BIT = 3,
    parameter TRACE  = "trace.txt",
    parameter MUTANT = 0
);

reg clk = 1'b0;
always #2.5 clk = ~clk;                       // radio_clk 200 MHz
reg        rst = 1'b1;
reg        set_stb = 1'b0;
reg [7:0]  set_addr = 8'd0;
reg [31:0] set_data = 32'd0;
reg [7:0]  rb_addr = 8'd0;
reg        run_rx = 1'b0;

wire        db_rb_stb;
wire [63:0] db_rb_data, rb_data;
wire [31:0] st_out, st_ddr, fp_out, fp_ddr, fp_in;
wire [11:0] pins;

fp_uart_x300 #(.SR_BASE(8'd248), .SR_PIN(8'd252), .RB_ADDR(8'd24), .DEFAULT_PIN(4'd3), .DEFAULT_OWN(1), .MUTANT(MUTANT)) dut (
    .clk(clk), .rst(rst), .set_stb(set_stb), .set_addr(set_addr), .set_data(set_data),
    .rb_addr(rb_addr), .rb_data_in(db_rb_data), .rb_data_out(rb_data),
    .gpio_out_in(st_out), .gpio_ddr_in(st_ddr), .gpio_out(fp_out), .gpio_ddr(fp_ddr));

// stock db_control as x300_db_fe_core instantiates it (SR_BASE 160, RB_BASE 16)
db_control #(.USE_SPI_CLK(0), .SR_BASE(160), .RB_BASE(16)) db (
    .clk(clk), .reset(rst),
    .set_stb(set_stb), .set_addr(set_addr), .set_data(set_data),
    .rb_stb(db_rb_stb), .rb_addr(rb_addr), .rb_data(db_rb_data),
    .run_rx(run_rx), .run_tx(1'b0),
    .misc_ins(32'd0), .misc_outs(),
    .fp_gpio_in(fp_in), .fp_gpio_out(st_out), .fp_gpio_ddr(st_ddr), .fp_gpio_fab(32'd0),
    .db_gpio_in(32'd0), .db_gpio_out(), .db_gpio_ddr(), .db_gpio_fab(32'd0),
    .leds(),
    .spi_clk(clk), .spi_rst(rst), .sen(), .sclk(), .mosi(), .miso(1'b0));

gpio_atr_io #(.WIDTH(12)) fp_io (
    .clk(clk), .gpio_ddr(fp_ddr[11:0]), .gpio_out(fp_out[11:0]), .gpio_in(fp_in[11:0]), .gpio_pins(pins));
assign fp_in[31:12] = 20'd0;
genvar gi;
generate for (gi = 0; gi < 12; gi = gi + 1) begin : g_pd
    pulldown pd (pins[gi]);
end endgenerate

localparam       DEF_PIN = 3;                // fp_uart_x300 DEFAULT_PIN, as in x300_core.v
// the chip powers up (resetn = cfg: the model listens only from then on) once every FPGA pin has
// a defined value, so the simulator's time-zero X -> 0/1 is not mistaken for a start bit. During
// the stock-GPIO exercise the chip's line is held at 0 V when the chip is on a pin the UART does
// not own yet (that pin is stock-driven then; it is 0 V before and after the exercise).
reg cfg = 1'b0, exer = 1'b0;
wire chip_d = (exer && TX_BIT != DEF_PIN) ? 1'b0 : pins[TX_BIT];
wire [7:0] y;
lv8153_model #(.ADDR(3'd0), .RESET_CLEARS_PAIR(1)) chip (.d(chip_d), .resetn(cfg), .y(y), .sout());

// ------------------------------------------------------------------ checks
integer errors = 0, nx = 0, nw = 0, nlat0 = 0, n_eq = 0, n_hold = 0;
localparam [11:0] M_TX  = 12'd1 << TX_BIT;
localparam [11:0] M_DEF = 12'd1 << DEF_PIN;
// default pin allowed until 8 clocks after the first pin-register write (register -> own -> IOB =
// 2 clocks). The pin register is NOT cleared by radio_rst, so a reset does not re-arm this.
reg dflt_ok = 1'b1;
integer dflt_cnt = 0;
always @(posedge clk)
    if (set_stb && set_addr == 8'd252) dflt_cnt <= 8;
    else if (dflt_cnt > 0) begin dflt_cnt <= dflt_cnt - 1; if (dflt_cnt == 1) dflt_ok <= 1'b0; end
always @(pins or rst or dflt_ok or exer)
    if (rst === 1'b0 && !exer && (pins & ~(M_TX | (dflt_ok ? M_DEF : 12'd0))) !== 12'd0) begin
        $display("[%0t] ERROR: a pin other than %0d moved: %b", $time, TX_BIT, pins); errors = errors + 1;
    end

// the TB's own model of the pin register (power-up value, writes to 252, never cleared by rst)
reg        exp_en = 1'b1;
reg  [3:0] exp_pin = DEF_PIN;
integer    settle = 0;
always @(posedge clk)
    if (set_stb && set_addr == 8'd252) begin exp_en <= set_data[4]; exp_pin <= set_data[3:0]; settle <= 4; end
    else if (settle > 0) settle <= settle - 1;
wire [31:0] exp_own = (exp_en && exp_pin < 4'd12) ? (32'd1 << exp_pin) : 32'd0;
always @(posedge clk) if (cfg && settle == 0) begin
    if ((((fp_out ^ st_out) | (fp_ddr ^ st_ddr)) & ~exp_own) !== 32'd0 ||
        (fp_ddr & exp_own) !== exp_own || (fp_out & exp_own) !== ({32{dut.txd}} & exp_own)) begin
        if (n_eq < 5) $display("[%0t] ERROR: pin path differs from stock+UART: own %h out %h (stock %h) ddr %h (stock %h) txd %b",
                               $time, exp_own, fp_out, st_out, fp_ddr, st_ddr, dut.txd);
        n_eq = n_eq + 1;
    end
end
// the owned pin must stay high whenever the UART is idle-high through the stock-GPIO exercise
always @(posedge clk) if (exer && settle == 0 && exp_own[DEF_PIN] && pins[DEF_PIN] !== 1'b1) begin
    if (n_hold < 5) $display("[%0t] ERROR: owned pin %0d not high during the stock-GPIO exercise", $time, DEF_PIN);
    n_hold = n_hold + 1;
end

task sr; input [7:0] ad; input [31:0] dt; begin
    @(negedge clk); set_stb = 1'b1; set_addr = ad; set_data = dt;
    @(negedge clk); set_stb = 1'b0;          // like cmd_pkt_proc: address/data stay on the bus
    nw = nw + 1;
end endtask

// readback like the radio core: address, then wait for db_control's strobe (radio hold-off)
reg [63:0] rbv, rbv_db;
task rb; input [7:0] ad; begin
    @(negedge clk); rb_addr = ad;
    @(posedge clk); while (db_rb_stb !== 1'b1) @(posedge clk);
    @(posedge clk); rbv = rb_data; rbv_db = db_rb_data;
end endtask

task expect_y; input [7:0] want; integer guard; begin
    guard = 0;
    rb(8'd24);
    if (rbv[63:32] !== 32'h46505541) begin
        $display("[%0t] ERROR: readback 24 marker %08h, expected 46505541 (FPUA)", $time, rbv[63:32]); errors = errors + 1;
    end
    while ((rbv[29] || rbv[21:16] != 0) && guard < 20000000) begin   // 100 ms: a pair at 2000 baud is 10 ms
        repeat (1000) @(posedge clk); guard = guard + 1000; rb(8'd24);
    end
    repeat (200) @(posedge clk);
    nx = nx + 1;
    if (y !== want || chip.n_lat != nlat0 + 1) begin
        $display("[%0t] ERROR: X #%0d: chip Y = %02h (latched %0d new values), expected %02h", $time, nx, y,
                 chip.n_lat - nlat0, want); errors = errors + 1;
    end else
        $display("[%0t]   X #%0d: Y = %02h as the host expected (frames sent %0d)", $time, nx, y, rbv[15:0]);
    nlat0 = chip.n_lat;
    check_rb25;
end endtask

task check_rb25; begin
    rb(8'd25);
    if (rbv !== {32'h46505541, 27'd0, exp_en, exp_pin}) begin
        $display("[%0t] ERROR: readback 25 = %016h, expected %08h_%08h", $time, rbv, 32'h46505541, {27'd0, exp_en, exp_pin});
        errors = errors + 1;
    end
end endtask

task check_passthrough; input [7:0] ad; begin
    rb(ad);
    if (rbv !== rbv_db) begin
        $display("[%0t] ERROR: readback %0d = %016h, db_control gives %016h (must pass through)", $time, ad, rbv, rbv_db);
        errors = errors + 1;
    end
end endtask

// ------------------------------------------------------------------ trace replay
integer fd, r;
reg [8*8-1:0] kind;
reg [31:0] a, d;
reg [8*256-1:0] line;
initial begin
    $display("tb_fp_uart_x300: data pin FP GPIO %0d (DB-15 pin %0d), trace %0s", TX_BIT, TX_BIT + 2, TRACE);
    repeat (5) @(posedge clk);
    cfg = 1'b1;                               // every pin now has a defined value
    repeat (15) @(posedge clk);
    rst = 1'b0;
    repeat (2000) @(posedge clk);
    // stock-GPIO exercise (bit DEF_PIN included in every register): pins follow the stock logic,
    // the owned pin stays high
    exer = 1'b1;
    sr(8'd184, 32'hFFF); sr(8'd185, 32'h000); sr(8'd186, 32'hAAA); sr(8'd187, 32'h555);
    sr(8'd188, 32'hFFF); sr(8'd189, 32'h000);                     // IDLE/RX/TX/FDX, all outputs, ATR on
    repeat (50) @(posedge clk); run_rx = 1'b1; repeat (50) @(posedge clk); run_rx = 1'b0;
    repeat (50) @(posedge clk);
    sr(8'd190, 32'h0FF); repeat (50) @(posedge clk);              // FABRIC on 8 pins (fab = 0)
    sr(8'd190, 32'h000); sr(8'd189, 32'hFFF);                     // ATR off: classic GPIO
    sr(8'd184, 32'h000); repeat (50) @(posedge clk); sr(8'd184, 32'h5A5);
    run_rx = 1'b1; repeat (50) @(posedge clk); run_rx = 1'b0;
    sr(8'd188, 32'h0F0); repeat (50) @(posedge clk);
    // UHD-style init of the stock FP GPIO (gpio_atr_3000 writes its zeroed shadows): all inputs
    sr(8'd184, 32'd0); sr(8'd185, 32'd0); sr(8'd186, 32'd0); sr(8'd187, 32'd0);
    sr(8'd188, 32'd0); sr(8'd189, 32'd0);
    repeat (20) @(posedge clk);
    exer = 1'b0;
    check_rb25;
    check_passthrough(8'd16); check_passthrough(8'd17); check_passthrough(8'd18); check_passthrough(8'd19);
    check_passthrough(8'd20); check_passthrough(8'd23); check_passthrough(8'd26); check_passthrough(8'd200);
    nw = 0;
    repeat (200000) @(posedge clk);           // 1 ms (the real device open takes seconds)
    if (pins[DEF_PIN] !== 1'b1) begin
        $display("[%0t] ERROR: default data pin %0d is %b before the host starts (must be driven high)", $time, DEF_PIN, pins[DEF_PIN]);
        errors = errors + 1;
    end
    fd = $fopen(TRACE, "r");
    if (fd == 0) begin $display("ERROR: cannot open trace %0s", TRACE); $display("X300 VERDICT: FAIL"); $finish; end
    while (!$feof(fd)) begin
        r = $fgets(line, fd);
        if (r > 0) begin
            kind = 0; a = 0; d = 0;
            r = $sscanf(line, "%s %h %h", kind, a, d);
            if (r >= 1) begin
                if (kind == "W" && r == 3)       sr(a[7:0], d);
                else if (kind == "X" && r >= 2)  expect_y(a[7:0]);
                else if (kind == "A" && r >= 2)  begin run_rx = a[0]; repeat (10) @(posedge clk); end
                else if (kind == "R")            begin @(negedge clk); rst = 1'b1; repeat (20) @(negedge clk); rst = 1'b0; repeat (100) @(posedge clk); end
                else if (kind[7:0] == "#")       ;
                else if (r > 0 && kind != 0) begin
                    $display("ERROR: bad trace line: %0s", line); errors = errors + 1;
                end
            end
        end
    end
    $fclose(fd);
    repeat (1000) @(posedge clk);
    $display("--------------------------------------------------------------------");
    $display("settings writes %0d, selections checked %0d, chip: latched %0d, frames %0d, frame errors %0d, rate errors %0d",
             nw, nx, chip.n_lat, chip.n_frames, chip.n_ferr, chip.n_rate);
    if (n_eq != 0 || n_hold != 0) begin
        $display("ERROR: pin path differed from stock+UART on %0d clocks; owned pin low on %0d clocks of the exercise", n_eq, n_hold);
        errors = errors + 1;
    end
    if (chip.n_ferr != 0 || chip.n_rate != 0) begin
        $display("ERROR: the chip saw %0d frame errors and %0d rate errors (the data line must never glitch)",
                 chip.n_ferr, chip.n_rate); errors = errors + 1;
    end
    if (errors == 0 && nx > 0) $display("X300 VERDICT: PASS");
    else                       $display("X300 VERDICT: FAIL (%0d errors, %0d selections checked)", errors, nx);
    $finish;
end

endmodule

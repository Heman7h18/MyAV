// tb_fp_uart_tx -- self-checking testbench for fp_uart_tx driving eight SN74LV8153 models
// (addresses 0..7) that all listen on the same line. Local work, never published.
//
// Independent checks:
//  1. LINE MONITOR (exact): every frame's 10 bit windows must be exactly clks_per_bit clocks,
//     the line constant inside each window, start = 0, stop = 1, and each byte must equal the
//     next entry of the expected list, built from a literal table (exp_lv8153.vh), not from
//     the RTL's expression. Frame start spacing is checked exactly where frames are queued.
//     At every check the monitor must be idle (no frame half-received).
//  2. CHIP MODELS: every value each model latched (its history) must equal what was sent to
//     its address, in order, and nothing else; final Y of all 8 must match.
//  3. STATUS: overflow / rejected sticky flags, enable bit, reserved bits, frames-sent counter,
//     queue count and busy, checked against what the testbench expects at every check.
// Two scenarios (S6 push-on-pop, S7c flush-on-frame-end) time a strobe to an exact clock edge
// using DUT internals as the TRIGGER only; each asserts that the edge was really hit, and the
// outcome is judged by the independent checks above.
// The settings bus behaves like Ettus cmd_pkt_proc: set_addr / set_data are HELD after the
// strobe drops, so a register that ignores set_stb is caught.
// Parameters: MUTANT (passed to the DUT; any value != 0 must make this testbench FAIL),
//             QUICK (1 = scenario 1 sends 24 values instead of all 256), STOP_ON_ERR,
//             MODEL_A5 (lv8153 assumption A5: RESET clears the frame pairing; see the model).
// Scenarios S13 (and the system testbench's recovery steps) are valid ONLY IF A5 holds.
`timescale 1ns/1ps
module tb_fp_uart_tx #(
    parameter MUTANT      = 0,
    parameter QUICK       = 0,
    parameter STOP_ON_ERR = 0,
    parameter MODEL_A5    = 1
);

`include "exp_lv8153.vh"

localparam [7:0] SRB = 8'd248;
localparam [7:0] A_CTRL = SRB, A_RAW = SRB + 1, A_PAIR = SRB + 2, A_CLEAR = SRB + 3;
localparam integer CPB_19200 = 10417, CPB_9600 = 20833, CPB_2400 = 83333;

reg clk = 1'b0;
always #2.5 clk = ~clk;                       // 200 MHz radio_clk

reg        rst = 1'b1;
reg        set_stb = 1'b0;
reg [7:0]  set_addr = 8'd0;
reg [31:0] set_data = 32'd0;
reg        chip_rstn = 1'b0;
wire       txd;
wire [31:0] status;

fp_uart_tx #(.SR_BASE(SRB), .MUTANT(MUTANT)) dut (
    .clk(clk), .rst(rst), .set_stb(set_stb), .set_addr(set_addr), .set_data(set_data),
    .txd(txd), .status(status));

wire [7:0] ym [0:7];
genvar gi;
generate for (gi = 0; gi < 8; gi = gi + 1) begin : g_chip
    lv8153_model #(.ADDR(gi), .RESET_CLEARS_PAIR(MODEL_A5)) u (.d(txd), .resetn(chip_rstn), .y(ym[gi]), .sout());
end endgenerate

// ------------------------------------------------------------------ bookkeeping
integer errors = 0;
integer cyc = 0;
always @(posedge clk) cyc <= cyc + 1;

task err_out; begin
    errors = errors + 1;
    if (STOP_ON_ERR) begin $display("TB VERDICT: FAIL (stopped at first error)"); $finish; end
end endtask
task fail; input [8*96-1:0] msg; begin
    $display("[%0t] ERROR: %0s", $time, msg); err_out;
end endtask

// watchdog: a wedged DUT must FAIL, not hang the run
initial begin
    #(4.0e9);
    $display("[%0t] ERROR: watchdog: the testbench did not finish in 4 s of simulated time", $time);
    $display("TB VERDICT: FAIL (watchdog)"); $finish;
end

// expected frame list (line) and expected latch histories (per address)
reg  [7:0] expf [0:4095];
integer    exp_n = 0;
reg  [7:0] exph [0:8*1024-1];
integer    exph_n [0:7];
reg  [7:0] yexp [0:7];
reg        exp_ovf = 1'b0, exp_rej = 1'b0, exp_en = 1'b0;
integer    fs_base = 0;                       // frames sent before the last DUT reset
integer i, a;
initial for (i = 0; i < 8; i = i + 1) begin exph_n[i] = 0; yexp[i] = 8'h00; end

// ------------------------------------------------------------------ exact line monitor
reg        mbusy = 1'b0;
integer    mc = 0, mcpb = CPB_19200, mon_cpb = CPB_19200;
reg  [9:0] mv;
integer    nrx = 0, nst = 0, win_err = 0;
integer    fs [0:4095];                       // frame start cycle
reg        mon_abort = 1'b0;
integer    mk;

always @(posedge clk) begin : mon
    if (mon_abort) begin
        mbusy = 1'b0; nst = nrx;
    end else if (!mbusy) begin
        if (txd === 1'b0) begin                     // start bit (sample = value before this edge)
            mbusy = 1'b1; mc = 1; mcpb = mon_cpb; mv[0] = 1'b0;
            fs[nst] = cyc; nst = nst + 1;
        end else if (txd !== 1'b1) begin
            $display("[%0t] ERROR: line is %b while idle", $time, txd); err_out;
        end
    end else begin
        if (mc % mcpb == 0) begin
            mk = mc / mcpb;
            if (mk == 10) begin
                if (mv[9] !== 1'b1) fail("stop bit is not 1");
                if (nrx >= exp_n) begin
                    $display("[%0t] ERROR: extra frame %02h (expected only %0d frames)", $time, mv[8:1], exp_n); err_out;
                end else if (mv[8:1] !== expf[nrx]) begin
                    $display("[%0t] ERROR: frame %0d is %02h, expected %02h", $time, nrx, mv[8:1], expf[nrx]); err_out;
                end
                nrx = nrx + 1;
                if (txd === 1'b0) begin             // the next frame starts on this very clock
                    mc = 1; mcpb = mon_cpb; mv[0] = 1'b0; fs[nst] = cyc; nst = nst + 1;
                end else
                    mbusy = 1'b0;
            end else begin
                mv[mk] = txd; mc = mc + 1;
            end
        end else begin
            if (txd !== mv[mc / mcpb]) begin
                win_err = win_err + 1;
                $display("[%0t] ERROR: line changed inside bit %0d of frame %0d (clock %0d of %0d)",
                         $time, mc / mcpb, nst - 1, mc % mcpb, mcpb);
                mv[mc / mcpb] = txd;               // report each edge once
                err_out;
            end
            mc = mc + 1;
        end
    end
end

// ------------------------------------------------------------------ helpers
// one register write; like cmd_pkt_proc, address and data stay on the bus afterwards
task sr; input [7:0] ad; input [31:0] dt; begin
    @(negedge clk); set_stb = 1'b1; set_addr = ad; set_data = dt;
    @(negedge clk); set_stb = 1'b0;
end endtask

task ctrl; input en; input [3:0] gap; input integer cpb; begin
    sr(A_CTRL, {en, 3'b000, gap, 4'h0, cpb[19:0]});
    exp_en = en;
end endtask

// queue the expectation of one pair, without writing the DUT
task expect_pair; input [2:0] ad; input [7:0] v; begin
    expf[exp_n] = exp_frame(ad, v[3:0]); expf[exp_n + 1] = exp_frame(ad, v[7:4]); exp_n = exp_n + 2;
    exph[ad * 1024 + exph_n[ad]] = v; exph_n[ad] = exph_n[ad] + 1; yexp[ad] = v;
end endtask

task pair; input [2:0] ad; input [7:0] v; begin
    while (status[21:16] >= 6'd30) @(posedge clk);
    expect_pair(ad, v);
    sr(A_PAIR, {21'd0, ad, v});
end endtask

task wait_quiet; begin
    repeat (3) @(posedge clk);                   // the registered settings bus: 1 clock of latency
    while (status[29] || status[21:16] != 0) @(posedge clk);
    repeat (50) @(posedge clk);
end endtask

task check_status; input [8*40-1:0] tag; begin
    if (status[31] !== exp_ovf || status[30] !== exp_rej || status[28] !== exp_en || status[27:22] !== 6'd0) begin
        $display("[%0t] ERROR: %0s: status flags ovf=%b rej=%b en=%b rsvd=%h, expected ovf=%b rej=%b en=%b rsvd=0",
                 $time, tag, status[31], status[30], status[28], status[27:22], exp_ovf, exp_rej, exp_en); err_out;
    end
end endtask

task check_models; input [8*40-1:0] tag; integer x, j, m;
    reg [7:0] hv; begin
    for (x = 0; x < 8; x = x + 1) begin
        case (x)
            0: m = g_chip[0].u.n_lat; 1: m = g_chip[1].u.n_lat; 2: m = g_chip[2].u.n_lat; 3: m = g_chip[3].u.n_lat;
            4: m = g_chip[4].u.n_lat; 5: m = g_chip[5].u.n_lat; 6: m = g_chip[6].u.n_lat; default: m = g_chip[7].u.n_lat;
        endcase
        if (m != exph_n[x]) begin
            $display("[%0t] ERROR: %0s: chip %0d latched %0d values, expected %0d", $time, tag, x, m, exph_n[x]); err_out;
        end
        for (j = 0; j < m && j < exph_n[x]; j = j + 1) begin
            case (x)
                0: hv = g_chip[0].u.hist[j]; 1: hv = g_chip[1].u.hist[j]; 2: hv = g_chip[2].u.hist[j]; 3: hv = g_chip[3].u.hist[j];
                4: hv = g_chip[4].u.hist[j]; 5: hv = g_chip[5].u.hist[j]; 6: hv = g_chip[6].u.hist[j]; default: hv = g_chip[7].u.hist[j];
            endcase
            if (hv !== exph[x * 1024 + j]) begin
                $display("[%0t] ERROR: %0s: chip %0d value #%0d is %02h, expected %02h", $time, tag, x, j, hv, exph[x * 1024 + j]); err_out;
            end
        end
        if (ym[x] !== yexp[x]) begin
            $display("[%0t] ERROR: %0s: chip %0d Y = %02h, expected %02h", $time, tag, x, ym[x], yexp[x]); err_out;
        end
    end
    if (nrx != exp_n) begin
        $display("[%0t] ERROR: %0s: %0d frames on the line, expected %0d", $time, tag, nrx, exp_n); err_out;
    end
    if (status[29] !== 1'b0 || status[21:16] !== 6'd0) begin
        $display("[%0t] ERROR: %0s: DUT not idle at check time (busy=%b queue=%0d)", $time, tag, status[29], status[21:16]); err_out;
    end
    if (mbusy || nst != nrx) begin
        $display("[%0t] ERROR: %0s: a frame is still being received at check time", $time, tag); err_out;
    end
    if (status[15:0] !== ((nrx - fs_base) & 16'hFFFF)) begin
        $display("[%0t] ERROR: %0s: DUT frames_sent = %0d, the line carried %0d", $time, tag, status[15:0], nrx - fs_base); err_out;
    end
    check_status(tag);
    $display("[%0t]   %0s: checked (frames %0d, errors so far %0d)", $time, tag, nrx, errors);
end endtask

// frames f0..f1 (monitor indices) must start exactly 'sp' clocks apart
task check_spacing; input integer f0, f1, sp; input [8*40-1:0] tag; integer j; begin
    if (f1 <= f0) begin $display("[%0t] ERROR: %0s: no frames to check", $time, tag); err_out; end
    for (j = f0 + 1; j <= f1; j = j + 1)
        if (fs[j] - fs[j - 1] != sp) begin
            $display("[%0t] ERROR: %0s: frame %0d starts %0d clocks after frame %0d, expected %0d",
                     $time, tag, j, fs[j] - fs[j - 1], j - 1, sp); err_out;
        end
end endtask

task chips_reset_expect; integer x; begin for (x = 0; x < 8; x = x + 1) yexp[x] = 8'h00; end endtask

// ------------------------------------------------------------------ scenarios
integer f0, nv, v, k2, n;
reg [7:0] vals [0:15];
reg       hit;
initial begin
    $display("tb_fp_uart_tx: MUTANT=%0d QUICK=%0d MODEL_A5=%0d", MUTANT, QUICK, MODEL_A5);
    repeat (20) @(posedge clk);
    rst = 1'b0;
    repeat (5) @(posedge clk);
    if (txd !== 1'b1) fail("txd is not idle-high after reset");
    chip_rstn = 1'b1;
    repeat (5) @(posedge clk);
    check_status("S0 after reset");

    // ---- S1: 19200 baud, address 0, all 256 values (QUICK: 24), one continuous burst
    $display("S1: 19200 baud, address 0, %0s, back to back", QUICK ? "24 values" : "all 256 values");
    mon_cpb = CPB_19200;
    ctrl(1'b1, 4'd0, CPB_19200);
    f0 = nrx;
    nv = QUICK ? 24 : 256;
    for (v = 0; v < nv; v = v + 1)
        pair(3'd0, QUICK ? (v * 8'd37 + 8'h5A) : v[7:0]);
    wait_quiet;
    check_spacing(f0, nrx - 1, 10 * CPB_19200, "S1 spacing");
    check_models("S1");

    // ---- S2: 9600 baud, addresses 1, 4, 6: walking ones + 00 FF 55 AA
    $display("S2: 9600 baud, addresses 1, 4, 6 (walking ones, 00, FF, 55, AA)");
    mon_cpb = CPB_9600;
    ctrl(1'b1, 4'd0, CPB_9600);
    f0 = nrx;
    for (a = 0; a < 3; a = a + 1) begin
        for (k2 = 0; k2 < 8; k2 = k2 + 1) pair(a == 0 ? 3'd1 : a == 1 ? 3'd4 : 3'd6, 8'd1 << k2);
        pair(a == 0 ? 3'd1 : a == 1 ? 3'd4 : 3'd6, 8'h00);
        pair(a == 0 ? 3'd1 : a == 1 ? 3'd4 : 3'd6, 8'hFF);
        pair(a == 0 ? 3'd1 : a == 1 ? 3'd4 : 3'd6, 8'h55);
        pair(a == 0 ? 3'd1 : a == 1 ? 3'd4 : 3'd6, 8'hAA);
    end
    wait_quiet;
    check_spacing(f0, nrx - 1, 10 * CPB_9600, "S2 spacing");
    check_models("S2");

    // ---- S3: 2400 baud, address 7
    $display("S3: 2400 baud, address 7");
    mon_cpb = CPB_2400;
    ctrl(1'b1, 4'd0, CPB_2400);
    f0 = nrx;
    pair(3'd7, 8'h00); pair(3'd7, 8'hA5); pair(3'd7, 8'h5A); pair(3'd7, 8'hFF);
    wait_quiet;
    check_spacing(f0, nrx - 1, 10 * CPB_2400, "S3 spacing");
    check_models("S3");

    // ---- S4: gap of 2 idle bit times after every frame, 9600, address 2 (model assumption A6)
    $display("S4: gap_bits = 2, 9600 baud, address 2");
    mon_cpb = CPB_9600;
    ctrl(1'b1, 4'd2, CPB_9600);
    f0 = nrx;
    pair(3'd2, 8'h3C); pair(3'd2, 8'hC3); pair(3'd2, 8'h81);
    wait_quiet;
    check_spacing(f0, nrx - 1, 12 * CPB_9600, "S4 spacing");
    check_models("S4");

    // ---- S5: PAIR writes on four consecutive clock cycles, 19200, address 3
    $display("S5: four PAIR strobes on consecutive cycles");
    mon_cpb = CPB_19200;
    ctrl(1'b1, 4'd0, CPB_19200);
    f0 = nrx;
    expect_pair(3'd3, 8'h11); expect_pair(3'd3, 8'h22); expect_pair(3'd3, 8'h33); expect_pair(3'd3, 8'h44);
    @(negedge clk); set_stb = 1'b1; set_addr = A_PAIR; set_data = {21'd0, 3'd3, 8'h11};
    @(negedge clk); set_data = {21'd0, 3'd3, 8'h22};
    @(negedge clk); set_data = {21'd0, 3'd3, 8'h33};
    @(negedge clk); set_data = {21'd0, 3'd3, 8'h44};
    @(negedge clk); set_stb = 1'b0;
    wait_quiet;
    check_spacing(f0, nrx - 1, 10 * CPB_19200, "S5 spacing");
    check_models("S5");

    // ---- S6: overflow boundary. 33 back-to-back pushes fit (1 on the wire + 32 queued): no flag.
    //      The 34th overflows: flag set, entry dropped, flag stays set after the queue drains.
    $display("S6: queue boundary (33 fit, the 34th overflows; the flag is sticky; CLEAR clears it)");
    for (v = 0; v < 33; v = v + 1) expect_pair(3'd5, v[7:0] + 8'h40);
    f0 = nrx;
    @(negedge clk); set_stb = 1'b1; set_addr = A_PAIR;
    for (v = 0; v < 33; v = v + 1) begin
        set_data = {21'd0, 3'd5, v[7:0] + 8'h40};
        @(negedge clk);
    end
    set_stb = 1'b0;
    repeat (4) @(posedge clk);
    if (status[21:16] !== 6'd32) fail("queue is not exactly full (32) after 33 pushes");
    check_status("S6 33 pushes: no overflow");
    sr(A_PAIR, {21'd0, 3'd5, 8'hEE});            // 34th: must overflow, must NOT be sent
    repeat (4) @(posedge clk);
    exp_ovf = 1'b1;
    check_status("S6 34th push: overflow");
    sr(A_CLEAR, 32'h0); exp_ovf = 1'b0;          // clear, so the push-on-pop check below can fire
    repeat (4) @(posedge clk);
    check_status("S6 CLEAR");
    // push into the FULL queue on the very clock an entry leaves: must be accepted (no overflow)
    hit = 1'b0;
    for (n = 0; n < 40 * CPB_19200 && !hit; n = n + 1) begin
        @(negedge clk);
        // the push is decoded one clock after the strobe is sampled: present it one clock before
        // the clock edge on which the entry on the wire ends (cnt reaches its last count)
        if (dut.busy && !dut.second_pending && !dut.in_gap && dut.bits_left == 4'd1 && dut.gap_l == 4'd0 &&
            dut.cnt == dut.cpb_l - 20'd1 && dut.qcnt == 6'd32) begin
            set_stb = 1'b1; set_addr = A_PAIR; set_data = {21'd0, 3'd5, 8'hD7};
            @(negedge clk); set_stb = 1'b0;
            if (!(dut.pop && dut.push_req)) fail("S6 setup: the push did not coincide with a pop");
            hit = 1'b1;
        end
    end
    if (!hit) fail("S6 setup: never found the clock where a full queue pops");
    expect_pair(3'd5, 8'hD7);
    repeat (4) @(posedge clk);
    check_status("S6 push on pop: accepted, no overflow");
    if (status[21:16] !== 6'd32) fail("S6: queue not full again after the push on pop");
    sr(A_PAIR, {21'd0, 3'd5, 8'hEF});            // full again: overflows, dropped
    repeat (4) @(posedge clk);
    exp_ovf = 1'b1;
    check_status("S6 overflow again");
    wait_quiet;
    check_spacing(f0, nrx - 1, 10 * CPB_19200, "S6 spacing (full queue drains with no idle)");
    check_models("S6 drained (flag must still be set)");
    sr(A_CLEAR, 32'h0);
    exp_ovf = 1'b0;
    repeat (4) @(posedge clk);
    check_status("S6 after CLEAR");

    // ---- S7: flush (enable = 0) during the FIRST frame of a pair: the pair must still complete
    $display("S7: flush during frame 1 of a pair, 9600, address 0");
    mon_cpb = CPB_9600;
    ctrl(1'b1, 4'd0, CPB_9600);
    expect_pair(3'd0, 8'h3C);
    sr(A_PAIR, {21'd0, 3'd0, 8'h3C});
    sr(A_PAIR, {21'd0, 3'd0, 8'h11});            // queued: must be flushed (not expected)
    sr(A_PAIR, {21'd0, 3'd0, 8'h22});
    repeat (5 * CPB_9600) @(posedge clk);         // middle of frame 1
    ctrl(1'b0, 4'd0, CPB_9600);                   // flush
    wait_quiet;
    check_models("S7 flush");
    ctrl(1'b1, 4'd0, CPB_9600);
    pair(3'd0, 8'h96);
    wait_quiet;
    check_models("S7 after");

    // ---- S7b: flush with CTRL = 0 (enable 0 AND clks_per_bit 0) during frame 1: frame 2 must
    //      still go out at the pair's own rate (timing is latched per entry)
    $display("S7b: CTRL = 0 during frame 1 of a pair");
    expect_pair(3'd0, 8'h5C);
    sr(A_PAIR, {21'd0, 3'd0, 8'h5C});
    sr(A_PAIR, {21'd0, 3'd0, 8'h33});            // queued: flushed
    f0 = nrx;
    repeat (5 * CPB_9600) @(posedge clk);
    sr(A_CTRL, 32'h0); exp_en = 1'b0;
    wait_quiet;
    check_spacing(f0, f0 + 1, 10 * CPB_9600, "S7b frame 2 at the pair's rate");
    check_models("S7b");

    // ---- S7c: flush decoded on the very clock where frame 1 ends (where frame 2 starts)
    $display("S7c: flush on the clock where frame 1 of a pair ends");
    ctrl(1'b1, 4'd0, CPB_9600);
    expect_pair(3'd0, 8'hA6);
    sr(A_PAIR, {21'd0, 3'd0, 8'hA6});
    sr(A_PAIR, {21'd0, 3'd0, 8'h44});            // queued: flushed
    hit = 1'b0;
    for (n = 0; n < 12 * CPB_9600 && !hit; n = n + 1) begin
        @(negedge clk);
        if (dut.busy && dut.second_pending && !dut.in_gap && dut.bits_left == 4'd1 && dut.gap_l == 4'd0 &&
            dut.cnt == dut.cpb_l - 20'd1) begin
            set_stb = 1'b1; set_addr = A_CTRL; set_data = {1'b0, 11'd0, 20'd20833};
            @(negedge clk); set_stb = 1'b0;
            if (!(dut.flush && dut.frame_end && dut.second_pending)) fail("S7c setup: flush did not coincide with frame 1's end");
            hit = 1'b1;
        end
    end
    if (!hit) fail("S7c setup: never found the end of frame 1");
    exp_en = 1'b0;
    wait_quiet;
    check_models("S7c");

    // ---- S8: pushes while disabled are rejected (sticky), nothing is sent; CLEAR clears it
    $display("S8: pushes while disabled (RAW alone, then PAIR alone)");
    ctrl(1'b0, 4'd0, CPB_9600);
    sr(A_RAW, 32'h0000_0055);
    repeat (4) @(posedge clk);
    exp_rej = 1'b1;
    check_status("S8 RAW while disabled");
    sr(A_CLEAR, 32'h0); exp_rej = 1'b0;
    repeat (4) @(posedge clk);
    check_status("S8 CLEAR");
    sr(A_PAIR, {21'd0, 3'd0, 8'h77});
    repeat (4) @(posedge clk);
    exp_rej = 1'b1;
    check_status("S8 PAIR while disabled");
    repeat (3 * 10 * CPB_9600) @(posedge clk);
    check_models("S8 nothing sent");
    sr(A_CLEAR, 32'h0); exp_rej = 1'b0;
    ctrl(1'b1, 4'd0, CPB_9600);

    // ---- S9: CTRL rewritten during frame 1: clks_per_bit AND gap_bits change. The entry on the
    //      wire (both frames) keeps 9600 / no gap; the NEXT entry uses 19200 with a 3-bit gap.
    $display("S9: clks_per_bit and gap_bits changed during frame 1 of a pair");
    mon_cpb = CPB_9600;
    expect_pair(3'd1, 8'hC3);
    expect_pair(3'd1, 8'h69);
    sr(A_PAIR, {21'd0, 3'd1, 8'hC3});
    sr(A_PAIR, {21'd0, 3'd1, 8'h69});
    f0 = nrx;
    repeat (4 * CPB_9600) @(posedge clk);
    ctrl(1'b1, 4'd3, CPB_19200);
    wait (nst >= f0 + 2);                         // frame 2 has started (still 9600)
    mon_cpb = CPB_19200;                          // frames 3, 4: the next entry
    wait_quiet;
    check_spacing(f0, f0 + 2, 10 * CPB_9600, "S9 entry 1, both frames: old rate, no gap");
    check_spacing(f0 + 2, f0 + 3, 13 * CPB_19200, "S9 entry 2: new rate + gap 3");
    check_models("S9");
    ctrl(1'b1, 4'd0, CPB_19200);

    // ---- S10: junk in unused data bits, and strobes to every other address
    $display("S10: junk upper bits + strobes to all foreign addresses");
    mon_cpb = CPB_19200;
    expect_pair(3'd6, 8'h5A);
    sr(A_PAIR, {21'h1F_FFFF, 3'd6, 8'h5A});
    wait_quiet;
    for (v = 0; v < 256; v = v + 1)
        if (v < SRB || v > SRB + 3) begin
            @(negedge clk); set_stb = 1'b1; set_addr = v[7:0]; set_data = 32'h0000_0101 * v;
        end
    @(negedge clk); set_stb = 1'b0;
    repeat (2 * 10 * CPB_19200) @(posedge clk);
    check_models("S10 foreign strobes");
    pair(3'd6, 8'hA5);                            // configuration must be intact (19200, enabled)
    wait_quiet;
    check_models("S10 after");

    // ---- S11: RAW bytes (chips held in RESET: RAW is not safe while they listen)
    $display("S11: RAW bytes with junk upper bits, chips held in reset");
    chip_rstn = 1'b0; chips_reset_expect;
    vals[0] = 8'h00; vals[1] = 8'hFF; vals[2] = 8'h55; vals[3] = 8'hA3;
    for (v = 0; v < 4; v = v + 1) begin
        expf[exp_n] = vals[v]; exp_n = exp_n + 1;
        sr(A_RAW, {24'hABCDEF, vals[v]});
    end
    wait_quiet;
    check_models("S11 raw");
    chip_rstn = 1'b1;
    repeat (20) @(posedge clk);
    pair(3'd0, 8'h81);
    wait_quiet;
    check_models("S11 after");

    // ---- S12: clks_per_bit boundaries 0, 15 -> 16; 16; 17; reserved CTRL bits full of junk
    $display("S12: clks_per_bit 0, 15, 16, 17 (min 16), junk in reserved CTRL bits");
    chip_rstn = 1'b0; chips_reset_expect;
    vals[0] = 8'h96; vals[1] = 8'h3B; vals[2] = 8'hC4; vals[3] = 8'h0F;
    for (v = 0; v < 4; v = v + 1) begin
        mon_cpb = (v == 3) ? 17 : 16;
        sr(A_CTRL, {1'b1, 3'b111, 4'd0, 4'hF, (v == 0) ? 20'd0 : (v == 1) ? 20'd15 : (v == 2) ? 20'd16 : 20'd17});
        expf[exp_n] = vals[v]; exp_n = exp_n + 1;
        sr(A_RAW, {24'h0, vals[v]});
        wait_quiet;
    end
    exp_en = 1'b1;
    check_models("S12");

    // ---- S13: DUT reset in the middle of frame 1, then the documented recovery.
    //      VALID ONLY IF MODEL ASSUMPTION A5 HOLDS (the chip's RESET clears its frame pairing).
    $display("S13: radio reset mid-frame, then recovery (pulse chip RESET, re-enable, resend) [relies on A5]");
    chip_rstn = 1'b1;
    mon_cpb = CPB_9600;
    ctrl(1'b0, 4'd0, CPB_9600);
    sr(A_RAW, 32'h11); exp_rej = 1'b1;            // a sticky flag that the reset must clear
    ctrl(1'b1, 4'd0, CPB_9600);
    sr(A_PAIR, {21'd0, 3'd0, 8'hE7});             // NOT expected: it will be cut
    sr(A_PAIR, {21'd0, 3'd0, 8'h99});             // queued: the reset must drop them
    sr(A_PAIR, {21'd0, 3'd0, 8'h98});
    repeat (3 * CPB_9600 + 77) @(posedge clk);
    @(negedge clk); rst = 1'b1; mon_abort = 1'b1;
    @(negedge clk); rst = 1'b0; mon_abort = 1'b0;
    if (txd !== 1'b1) fail("txd not idle-high right after reset");
    fs_base = nrx; exp_en = 1'b0; exp_rej = 1'b0;
    repeat (4) @(posedge clk);
    check_status("S13 right after reset");
    if (status[21:16] !== 6'd0 || status[29] !== 1'b0) fail("S13: reset did not empty the queue / stop the transmitter");
    repeat (12 * CPB_9600) @(posedge clk);        // the cut frame plays out in the chips (no timeout exists)
    chip_rstn = 1'b0; chips_reset_expect;         // recovery step 1: pulse the chips' RESET
    repeat (20) @(posedge clk);
    chip_rstn = 1'b1;
    repeat (20) @(posedge clk);
    ctrl(1'b1, 4'd0, CPB_9600);                   // step 2: CTRL again (reset cleared it)
    pair(3'd0, 8'h7E);                            // step 3: resend the wanted value
    pair(3'd4, 8'h24);
    wait_quiet;
    check_models("S13");

    // ---- final: the line must stay idle, nothing late may appear
    repeat (30 * CPB_9600) @(posedge clk);
    check_models("final (after a long idle tail)");
    $display("--------------------------------------------------------------------");
    $display("frames on the line %0d (expected %0d), bit-window errors %0d", nrx, exp_n, win_err);
    for (a = 0; a < 8; a = a + 1) $display("chip %0d: latched %0d values, Y = %02h", a, exph_n[a], ym[a]);
    if (errors == 0) $display("TB VERDICT: PASS (MUTANT=%0d MODEL_A5=%0d)", MUTANT, MODEL_A5);
    else             $display("TB VERDICT: FAIL (MUTANT=%0d MODEL_A5=%0d, %0d errors)", MUTANT, MODEL_A5, errors);
    $finish;
end

endmodule

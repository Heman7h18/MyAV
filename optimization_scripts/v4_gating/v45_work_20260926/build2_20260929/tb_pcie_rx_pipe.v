// tb_pcie_rx_pipe -- exception E5 check (2026-09-29). Local only.
//
// rx_slice = one iteration of x300_pcie_int.v's rx_dma_stuff_generator loop (lines 346-370),
// copied with the [j] bus slicing removed and the FIFO's PIPELINE made a parameter:
//   cvita_chunker -> data_swapper_64 -> pcie_lossy_samp_gate -> axi_fifo_2clk (WIDTH 64, SIZE 5
//   -> the real fifo_short_2clk IP simulation model), bus_clk in, ioport2_clk out.
// u_a = PIPELINE("NONE") (stock), u_b = PIPELINE("IN") (E5). Each has its OWN source and sink:
// both sources walk the same word list, but with independent random gaps, and the sinks apply
// independent random back-pressure, so the two DUTs see different timing on purpose.
// Frame size / lane swap / enable change only at idle points (both slices drained), each phase
// starts with a 4-cycle clear, as a driver would do.
// Output: <DIR>/a.txt, <DIR>/b.txt  ("<phase> <word>" per accepted output word),
//         <DIR>/ev.txt  (per-phase counts + final summary line "S ...").
// Runtime: +DIR=<dir> +IOP=<ioport2 period ns> +SEED=<n>
`timescale 1ns/1ps

module rx_slice #(parameter PIPE = "NONE") (
    input  wire        bus_clk, bus_rst, clear,
    input  wire [15:0] frame_size,
    input  wire [2:0]  swap,
    input  wire        enabled,
    input  wire [63:0] i_tdata, input wire i_tlast, input wire i_tvalid, output wire i_tready,
    input  wire        ioport2_clk,
    output wire [63:0] o_tdata, output wire o_tvalid, input wire o_tready,
    output wire        error, output wire busy
);
    wire [63:0] tdata_pad, tdata_swap, tdata_out;
    wire        tlast_pad, tvalid_pad, tready_pad, tvalid_out, tready_out;

    cvita_chunker rx_dma_chunker (
        .clk(bus_clk), .reset(bus_rst), .clear(clear), .frame_size(frame_size),
        .i_tdata(i_tdata), .i_tlast(i_tlast), .i_tvalid(i_tvalid), .i_tready(i_tready),
        .o_tdata(tdata_pad), .o_tlast(tlast_pad), .o_tvalid(tvalid_pad), .o_tready(tready_pad),
        .error(error)
    );
    data_swapper_64 rx_data_swapper (
        .clk(1'b0),
        .swap_lanes(swap), .i_tdata(tdata_pad), .o_tdata(tdata_swap),
        .i_tvalid(1'b1), .i_tlast(1'b1), .o_tready(1'b1),
        .i_tready(), .o_tvalid(), .o_tlast()
    );
    pcie_lossy_samp_gate rx_samp_gate (
        .i_tdata(tdata_swap), .i_tvalid(tvalid_pad), .i_tready(tready_pad),
        .o_tdata(tdata_out), .o_tvalid(tvalid_out), .o_tready(tready_out),
        .drop(~enabled), .dropping(busy)
    );
    axi_fifo_2clk #(.WIDTH(64), .SIZE(5), .PIPELINE(PIPE)) rx_dma_clock_crossing_fifo (
        .reset(bus_rst),
        .i_aclk(bus_clk), .i_tdata(tdata_out), .i_tvalid(tvalid_out), .i_tready(tready_out),
        .o_aclk(ioport2_clk), .o_tdata(o_tdata), .o_tvalid(o_tvalid), .o_tready(o_tready)
    );
endmodule

module tb_pcie_rx_pipe #(
    parameter WORDS = "words.hex",
    parameter CFG   = "cfg.hex",
    parameter NPH   = 8
)();
    reg  [64:0] mem [0:65535];
    reg  [31:0] cfg [0:8*NPH-1];
    initial begin $readmemh(WORDS, mem); $readmemh(CFG, cfg); end

    string dir = ".";
    real   IOP = 8.0;
    integer SEED = 1;
    integer fa, fb, fe;
    initial begin
        if (!$value$plusargs("DIR=%s", dir)) dir = ".";
        if (!$value$plusargs("IOP=%f", IOP)) IOP = 8.0;
        if (!$value$plusargs("SEED=%d", SEED)) SEED = 1;
        fa = $fopen({dir, "/a.txt"}, "w"); fb = $fopen({dir, "/b.txt"}, "w"); fe = $fopen({dir, "/ev.txt"}, "w");
    end

    // bus_clk 187.5 MHz; ioport2_clk from +IOP, started at an odd offset (asynchronous)
    reg bus_clk = 1'b0, iop_clk = 1'b0;
    always #2.6665 bus_clk = ~bus_clk;
    initial begin #1.37; forever #(IOP / 2.0) iop_clk = ~iop_clk; end

    reg  [15:0] bus_rst_cnt = 16'd60;
    wire        bus_rst = (bus_rst_cnt != 0);
    always @(posedge bus_clk) if (bus_rst_cnt != 0) bus_rst_cnt <= bus_rst_cnt - 1;

    // shared configuration (changed only at idle points by the sequencer)
    reg  [15:0] fs = 16'd16; reg [2:0] swap = 3'd0; reg en = 1'b1; reg clr = 1'b0;
    reg  [8:0]  pin = 9'd256; reg [9:0] pa = 10'd256, pb = 10'd256;
    reg  [31:0] lim = 0;
    integer     cur_ph = -1;

    // 32-bit Galois LFSRs, one per source / sink
    function [31:0] nxt(input [31:0] s); nxt = {1'b0, s[31:1]} ^ (s[0] ? 32'hA3000000 : 32'h0); endfunction
    reg [31:0] lsa, lsb, lka, lkb;
    initial begin lsa = 32'h1234567 ^ SEED; lsb = 32'h7654321 ^ (SEED << 3); lka = 32'hBEEF01 ^ (SEED << 7); lkb = 32'hC0FFEE ^ (SEED << 11); end

    // ---- sources (bus_clk): walk mem[] up to lim, AXI-legal (valid held until accepted)
    `define SRC(P, LS) \
    reg [31:0] P``_i = 0; reg P``_v = 1'b0; wire P``_rdy; \
    wire [63:0] P``_d = mem[P``_i][63:0]; wire P``_l = mem[P``_i][64]; \
    always @(posedge bus_clk) begin \
        LS <= nxt(LS); \
        if (bus_rst) begin P``_v <= 1'b0; end \
        else if (P``_v && P``_rdy) begin P``_i <= P``_i + 1; P``_v <= (P``_i + 1 < lim) && ({1'b0, LS[7:0]} < pin); end \
        else if (!P``_v) P``_v <= (P``_i < lim) && ({1'b0, LS[7:0]} < pin); \
    end
    `SRC(sa, lsa)
    `SRC(sb, lsb)

    // ---- sinks (ioport2_clk)
    reg ka = 1'b0, kb = 1'b0; reg [7:0] burst = 0;
    always @(posedge iop_clk) begin
        lka <= nxt(lka); lkb <= nxt(lkb); burst <= (burst == 8'd191) ? 8'd0 : burst + 1;
        ka <= (pa == 10'd999) ? (burst < 8'd128) : ({2'b0, lka[7:0]} < pa);
        kb <= ({2'b0, lkb[7:0]} < pb);
    end

    // ---- DUTs
    wire [63:0] a_d, b_d; wire a_v, b_v, a_err, b_err, a_busy, b_busy;
    rx_slice #(.PIPE("NONE")) u_a (
        .bus_clk(bus_clk), .bus_rst(bus_rst), .clear(clr), .frame_size(fs), .swap(swap), .enabled(en),
        .i_tdata(sa_d), .i_tlast(sa_l), .i_tvalid(sa_v), .i_tready(sa_rdy),
        .ioport2_clk(iop_clk), .o_tdata(a_d), .o_tvalid(a_v), .o_tready(ka), .error(a_err), .busy(a_busy));
    rx_slice #(.PIPE("IN")) u_b (
        .bus_clk(bus_clk), .bus_rst(bus_rst), .clear(clr), .frame_size(fs), .swap(swap), .enabled(en),
        .i_tdata(sb_d), .i_tlast(sb_l), .i_tvalid(sb_v), .i_tready(sb_rdy),
        .ioport2_clk(iop_clk), .o_tdata(b_d), .o_tvalid(b_v), .o_tready(kb), .error(b_err), .busy(b_busy));

    // ---- monitors
    integer na = 0, nb = 0, ina = 0, inb = 0, a_full = 0, b_stall = 0, b_fifo_full = 0, b_err_cyc = 0, a_err_cyc = 0;
    always @(posedge iop_clk) begin
        if (a_v && ka) begin $fwrite(fa, "%0d %h\n", cur_ph, a_d); na = na + 1; end
        if (b_v && kb) begin $fwrite(fb, "%0d %h\n", cur_ph, b_d); nb = nb + 1; end
    end
    always @(posedge bus_clk) if (!bus_rst) begin
        if (sa_v && sa_rdy) ina = ina + 1;
        if (sb_v && sb_rdy) inb = inb + 1;
        if (u_a.tvalid_out && !u_a.tready_out) a_full = a_full + 1;          // stock: FIFO full stalls the gate
        if (u_b.tvalid_out && !u_b.tready_out) b_stall = b_stall + 1;        // E5: both skid entries full
        if (u_b.rx_dma_clock_crossing_fifo.i_pipe_tvalid && !u_b.rx_dma_clock_crossing_fifo.i_pipe_tready)
            b_fifo_full = b_fifo_full + 1;                                   // E5: register waiting on a full FIFO
        if (a_err) a_err_cyc = a_err_cyc + 1;
        if (b_err) b_err_cyc = b_err_cyc + 1;
    end

    // ---- sequencer
    integer p, quiet, t0;
    wire idle = !sa_v && !sb_v && !a_v && !b_v &&
                (u_a.rx_dma_chunker.state == 2'd0 || u_a.rx_dma_chunker.state == 2'd3) &&
                (u_b.rx_dma_chunker.state == 2'd0 || u_b.rx_dma_chunker.state == 2'd3);
    initial begin
        wait (!bus_rst); repeat (300) @(posedge bus_clk);
        for (p = 0; p < NPH; p = p + 1) begin
            @(posedge bus_clk);
            fs <= cfg[8*p][15:0]; swap <= cfg[8*p+1][2:0]; en <= cfg[8*p+2][0];
            pin <= cfg[8*p+3][8:0]; pa <= cfg[8*p+4][9:0]; pb <= cfg[8*p+5][9:0];
            clr <= 1'b1; repeat (4) @(posedge bus_clk); clr <= 1'b0; repeat (4) @(posedge bus_clk);
            cur_ph = p; t0 = $time;
            lim <= cfg[8*p+7];
            wait (sa_i == cfg[8*p+7] && sb_i == cfg[8*p+7] && !sa_v && !sb_v);
            quiet = 0;
            while (quiet < 3000) begin @(posedge bus_clk); if (idle) quiet = quiet + 1; else quiet = 0; end
            $fwrite(fe, "P %0d fs=%0d swap=%0d en=%0d in_a=%0d in_b=%0d out_a=%0d out_b=%0d a_full=%0d b_stall=%0d b_fifo_full=%0d err_a=%0d err_b=%0d t=%0d..%0d\n",
                    p, fs, swap, en, ina, inb, na, nb, a_full, b_stall, b_fifo_full, a_err_cyc, b_err_cyc, t0, $time);
        end
        $fwrite(fe, "S seed=%0d iop=%0.3f in_a=%0d in_b=%0d out_a=%0d out_b=%0d a_full=%0d b_stall=%0d b_fifo_full=%0d t=%0d\n",
                SEED, IOP, ina, inb, na, nb, a_full, b_stall, b_fifo_full, $time);
        $display("TB_PCIE_RX_PIPE DONE out_a=%0d out_b=%0d", na, nb);
        $fclose(fa); $fclose(fb); $fclose(fe); $finish;
    end
    // watchdog: 200 ms of sim time without finishing = deadlock/timeout (FAIL)
    initial begin #200000000; $display("TB_PCIE_RX_PIPE TIMEOUT phase %0d", cur_ph); $fwrite(fe, "T %0d\n", cur_ph); $fclose(fe); $finish; end
endmodule

`timescale 1ns/1ps
// v6 block 2 -- PFB-only bench (review 2026-11-10 #3). In the full chain input_buffer releases whole frames and
// circ_buffer never stalls the PFB, so every input gap fell on a frame boundary. Here the PFB alone is driven with
// the beat sequence that input_buffer produced in a recorded run (<file>.buf from tb_pfb_stages: tdata tlast phase),
// with valid gaps at ANY position (also inside a frame) and random m_axis_tready (the PFB FIFO fills and its
// s_axis_tready drops mid-frame). Every accepted output beat is written as "<tdata> <tlast> <phase>", the same
// format as the .pfb file of the recorded run, so the two must be identical.
//   +IN=<recorded .buf file> +NB=<beats> +OUT=<file> +RG=<valid gap: offer with probability 1/(RG+1)>
//   +RR=<ready: low with probability RR/(RR+4)> +SEED=<n>
//   define V6_PFB -> v6_pfb_2x, V6_PFB_D7 -> the d7 mutant (module v6_pfb_2x too), none -> theseus original
module tb_pfb_only #(parameter M = 4);

reg clk = 1'b0;
always #2.333 clk = ~clk;
reg sync_reset = 1'b1;

reg [31:0] in_data  [0:262143];
reg        in_last  [0:262143];
reg [3:0]  in_phase [0:262143];
reg [1023:0] in_f, out_f;
integer nb, rg, rr, seed, fo, fi, k, r;
reg [31:0] t; integer tl, ph;
initial begin
    if (!$value$plusargs("IN=%s", in_f))   begin $display("PFBONLY ERROR no +IN");  $finish; end
    if (!$value$plusargs("OUT=%s", out_f)) begin $display("PFBONLY ERROR no +OUT"); $finish; end
    if (!$value$plusargs("NB=%d", nb))   nb = 16000;
    if (!$value$plusargs("RG=%d", rg))   rg = 0;
    if (!$value$plusargs("RR=%d", rr))   rr = 0;
    if (!$value$plusargs("SEED=%d", seed)) seed = 5;
    fi = $fopen(in_f, "r");
    for (k = 0; k < nb; k = k + 1) begin
        r = $fscanf(fi, "%h %d %d\n", t, tl, ph);
        in_data[k] = t; in_last[k] = tl[0]; in_phase[k] = ph[3:0];
    end
    $fclose(fi);
    fo = $fopen(out_f, "w");
    $display("PFBONLY ARGS M=%0d nb=%0d rg=%0d rr=%0d seed=%0d", M, nb, rg, rr, seed);
end

reg         s_valid = 1'b0;
reg  [31:0] s_data = 32'd0;
reg         s_last = 1'b0;
reg  [3:0]  s_phase = 4'd0;
wire        s_ready;
wire        m_valid, m_last;
wire [31:0] m_data;
wire [3:0]  m_phase;
reg         m_ready = 1'b0;
wire [4:0]  fft_size = M;

`ifdef V6_PFB
v6_pfb_2x u_pfb (
`else
pfb_2x_2048Mmax_16iw_16ow_32tps u_pfb (
`endif
    .clk(clk), .sync_reset(sync_reset),
    .s_axis_tvalid(s_valid), .s_axis_tdata(s_data), .s_axis_tlast(s_last), .s_axis_tready(s_ready),
    .num_phases(fft_size), .phase(s_phase), .phase_out(m_phase),
    .s_axis_reload_tvalid(1'b0), .s_axis_reload_tdata(32'd0), .s_axis_reload_tlast(1'b0), .s_axis_reload_tready(),
    .m_axis_tvalid(m_valid), .m_axis_tdata(m_data), .m_axis_tlast(m_last), .m_axis_tready(m_ready));

integer sent = 0, got = 0, cyc = 0, mid_gaps = 0, stalled = 0;
reg started = 1'b0;
reg want, gap_open = 1'b0;
always @(posedge clk) begin
    cyc <= cyc + 1;
    if (!sync_reset) m_ready <= (rr == 0) ? 1'b1 : (($unsigned($random(seed)) % (rr + 4)) >= rr);
    if (started) begin
        if (s_valid && !s_ready) stalled = stalled + 1;
        if (s_valid && s_ready) sent = sent + 1;
        if (!(s_valid && !s_ready)) begin
            want = (rg == 0) || (($unsigned($random(seed)) % (rg + 1)) == 0);
            if (sent < nb && want) begin
                if (gap_open && (sent % M) != 0) mid_gaps = mid_gaps + 1;   // a gap ended inside a frame
                gap_open = 1'b0;
                s_valid <= 1'b1; s_data <= in_data[sent]; s_last <= in_last[sent]; s_phase <= in_phase[sent];
            end else begin
                s_valid <= 1'b0;
                if (sent < nb) gap_open = 1'b1;
            end
        end
    end
    if (!sync_reset && m_valid && m_ready) begin
        $fwrite(fo, "%08x %0d %0d\n", m_data, m_last, m_phase);
        got = got + 1;
    end
end

initial begin
    repeat (40) @(posedge clk);
    sync_reset <= 1'b0;
    repeat (1500) @(posedge clk);               // mem_ctrl loads the taps first (as in tb_s2_pfb)
    started <= 1'b1;
    wait (sent >= nb);
    repeat (4000) @(posedge clk);
    $display("PFBONLY SUMMARY M=%0d in=%0d out=%0d gaps_inside_frames=%0d input_refused=%0d cycles=%0d", M, sent, got, mid_gaps, stalled, cyc);
    $fclose(fo);
    $finish;
end
initial begin #80000000; $display("PFBONLY ERROR timeout"); $finish; end
endmodule

// v6 block 2 DIAGNOSTIC copy of v6/sim/s2_pfb4/tb_s2_pfb.v (same DUT wiring, same driver).
// Added: every accepted beat at THREE points -> <OUT>.buf (input_buffer -> pfb), <OUT>.pfb (pfb -> circ),
// <OUT> (circ out, as before), and a histogram of the clocks between beats taken by the PFB (<OUT>.gap).
// Purpose: find the first stage whose accepted-beat sequence depends on the input cadence.
//
// (original header follows)
// v6 S2 risk gate -- the UNMODIFIED theseus input_buffer + pfb_2x + circ_buffer run at M phases.
// Wired exactly as chan_top_2x_2048M_16iw_16ow_32tps.v:291-361 (incl. the I/Q swap at :198
// between pfb and circ_buffer); circ_buffer output is captured where the xfft would take it.
// M=16 = positive control (the v5 core, v5 ROM); M=4 = the v6 question (ROM from gen/rom_m4.v).
//
// Plusargs: +STIM=<hex file, one {I[15:0],Q[15:0]} word per line>  +OUT=<capture file>
//           +NS=<samples to send>  +CAD=<clocks per sample, continuous>  (default 1)
//           +BL=<burst length> +GL=<gap clocks>   (burst mode when BL > 0: BL samples back to
//            back, then GL idle clocks -- how CHDR packets reach the core on hardware)
// Capture line per accepted circ_buffer beat: <tdata hex> <tlast> <phase_out>
`timescale 1ns/1ps
module tb_pfb_stages #(parameter M = 4);

reg clk = 1'b0;
always #2.333 clk = ~clk;                      // ~214.3 MHz ce_clk

reg sync_reset = 1'b1;
reg done = 1'b0;                               // set at the end; keeps the timeout quiet after it

// ---------------- stimulus ----------------
reg  [31:0] stim [0:1048575];
reg  [1023:0] stim_f, out_f;
integer ns, cad, bl, gl, rg, fo, fbuf, fpfb, fgap;
integer rseed = 11;
initial begin
    if (!$value$plusargs("STIM=%s", stim_f)) begin $display("S2 ERROR: no +STIM"); $finish; end
    if (!$value$plusargs("OUT=%s",  out_f))  begin $display("S2 ERROR: no +OUT");  $finish; end
    if (!$value$plusargs("NS=%d",  ns))  ns  = 40000;
    if (!$value$plusargs("CAD=%d", cad)) cad = 1;
    if (!$value$plusargs("BL=%d",  bl))  bl  = 0;
    if (!$value$plusargs("GL=%d",  gl))  gl  = 0;
    if (!$value$plusargs("RG=%d",  rg))  rg  = 0;     // random cadence: each clock offer with probability 1/(rg+1)
    if (!$value$plusargs("RSEED=%d", rseed)) rseed = 11;  // seed of the random cadence
    $display("S2 ARGS ns=%0d cad=%0d bl=%0d gl=%0d rg=%0d", ns, cad, bl, gl, rg);
    $readmemh(stim_f, stim);
    fo = $fopen(out_f, "w");
    fbuf = $fopen({out_f, ".buf"}, "w");
    fpfb = $fopen({out_f, ".pfb"}, "w");
    fgap = $fopen({out_f, ".gap"}, "w");
end

wire [4:0] fft_size = M;

// input_buffer
reg         in_valid = 1'b0;
reg  [31:0] in_data  = 32'd0;
wire        in_ready;
wire        buffer_tvalid, buffer_tlast, buffer_tready;
wire [31:0] buffer_tdata;
wire [3:0]  buffer_phase;
// pfb
wire        pfb_tvalid, pfb_tlast, pfb_tready;
wire [31:0] pfb_tdata_s, pfb_tdata;
wire [3:0]  pfb_phase, circ_phase;
// circ_buffer
wire        circ_tvalid, circ_tlast;
wire [31:0] circ_tdata;
wire        circ_tready = 1'b1;                // the xfft in v5 never stalls circ_buffer

assign pfb_tdata = {pfb_tdata_s[15:0], pfb_tdata_s[31:16]};   // chan_top:198

input_buffer #(.DATA_WIDTH(32), .FFT_SIZE_WIDTH(5)) u_input_buffer (
    .clk(clk), .sync_reset(sync_reset),
    .s_axis_tvalid(in_valid), .s_axis_tdata(in_data), .s_axis_tready(in_ready),
    .fft_size(fft_size), .phase(buffer_phase),
    .m_axis_tvalid(buffer_tvalid), .m_axis_tdata(buffer_tdata),
    .m_axis_final_cnt(buffer_tlast), .m_axis_tready(buffer_tready));

`ifdef V6_PFB
v6_pfb_2x u_pfb (                               // v6 block 2 fix
`else
pfb_2x_2048Mmax_16iw_16ow_32tps u_pfb (         // theseus original
`endif
    .clk(clk), .sync_reset(sync_reset),
    .s_axis_tvalid(buffer_tvalid), .s_axis_tdata(buffer_tdata),
    .s_axis_tlast(buffer_tlast), .s_axis_tready(buffer_tready),
    .num_phases(fft_size), .phase(buffer_phase), .phase_out(pfb_phase),
    .s_axis_reload_tvalid(1'b0), .s_axis_reload_tdata(32'd0),
    .s_axis_reload_tlast(1'b0), .s_axis_reload_tready(),
    .m_axis_tvalid(pfb_tvalid), .m_axis_tdata(pfb_tdata_s),
    .m_axis_tlast(pfb_tlast), .m_axis_tready(pfb_tready));

circ_buffer #(.DATA_WIDTH(32), .FFT_SIZE_WIDTH(5)) u_circ_buffer (
    .clk(clk), .sync_reset(sync_reset),
    .s_axis_tvalid(pfb_tvalid), .s_axis_tdata(pfb_tdata),
    .s_axis_tlast(pfb_tlast), .s_axis_tready(pfb_tready),
    .fft_size(fft_size), .phase(pfb_phase), .phase_out(circ_phase),
    .m_axis_tvalid(circ_tvalid), .m_axis_tdata(circ_tdata),
    .m_axis_tlast(circ_tlast), .m_axis_tready(circ_tready));

// ---------------- driver ----------------
integer sent = 0, ptr = 0, cyc = 0, burst_cnt = 0, gap_cnt = 0, start_cyc = 0, last_in_cyc = 0;
integer refused = 0;                           // cycles in_valid=1 & in_ready=0
reg     started = 1'b0;
reg     offer_ok;
always @(posedge clk) begin
    cyc <= cyc + 1;
    if (started) begin
        if (in_valid && in_ready) begin sent <= sent + 1; last_in_cyc <= cyc; end
        if (in_valid && !in_ready) refused <= refused + 1;
        if (!in_valid || in_ready) begin       // the slot is free: offer the next sample or idle
            if (bl > 0) begin                  // burst mode
                offer_ok = (gap_cnt == 0);
                if (gap_cnt > 0) gap_cnt = gap_cnt - 1;
            end else if (rg > 0)
                offer_ok = (($unsigned($random(rseed)) % (rg + 1)) == 0);
            else
                offer_ok = (((cyc - start_cyc) % cad) == 0);
            if (offer_ok && ptr < ns) begin
                in_valid <= 1'b1;
                in_data  <= stim[ptr];
                ptr      <= ptr + 1;
                if (bl > 0) begin
                    if (burst_cnt == bl - 1) begin burst_cnt = 0; gap_cnt = gl; end
                    else burst_cnt = burst_cnt + 1;
                end
            end else
                in_valid <= 1'b0;
        end
    end
end

// ---------------- monitors ----------------
integer out_beats = 0, out_frames = 0, frame_len = 0, bad_frames = 0;
integer pfb_out = 0, circ_refused = 0, buf_refused = 0;
always @(posedge clk) if (!sync_reset) begin
    if (pfb_tvalid && pfb_tready)  pfb_out <= pfb_out + 1;
    if (pfb_tvalid && !pfb_tready) circ_refused <= circ_refused + 1;   // = v5 up_stall condition
    if (buffer_tvalid && !buffer_tready) buf_refused <= buf_refused + 1;
    if (circ_tvalid && circ_tready) begin
        $fwrite(fo, "%08x %0d %0d\n", circ_tdata, circ_tlast, circ_phase);
        out_beats <= out_beats + 1;
        if (circ_tlast) begin
            out_frames <= out_frames + 1;
            if (frame_len + 1 != M) bad_frames <= bad_frames + 1;
            frame_len <= 0;
        end else frame_len <= frame_len + 1;
    end
end

// ---------------- stage monitors (diagnostic) ----------------
// buffer -> pfb : {tdata} tlast phase ; pfb -> circ : {tdata as pfb drives it} tlast phase_out
integer gap_hist [0:63];
integer last_take = -1, gi;
initial for (gi = 0; gi < 64; gi = gi + 1) gap_hist[gi] = 0;
always @(posedge clk) if (!sync_reset) begin
    if (buffer_tvalid && buffer_tready) begin
        $fwrite(fbuf, "%08x %0d %0d\n", buffer_tdata, buffer_tlast, buffer_phase);
        if (last_take >= 0) gap_hist[(cyc - last_take) > 63 ? 63 : (cyc - last_take)] = gap_hist[(cyc - last_take) > 63 ? 63 : (cyc - last_take)] + 1;
        last_take = cyc;
    end
    if (pfb_tvalid && pfb_tready)
        $fwrite(fpfb, "%08x %0d %0d\n", pfb_tdata_s, pfb_tlast, pfb_phase);
end

// ---------------- sequence ----------------
initial begin
    repeat (40) @(posedge clk);
    sync_reset <= 1'b0;
    repeat (1500) @(posedge clk);               // mem_ctrl S_CONFIG copies 511 ROM words first
    start_cyc = cyc; started <= 1'b1;
    wait (sent >= ns);
    repeat (4000) @(posedge clk);
    $display("DIAG SUMMARY M=%0d CAD=%0d BL=%0d GL=%0d RG=%0d in=%0d in_cycles=%0d refused_in=%0d pfb_out=%0d circ_out=%0d frames=%0d bad_len_frames=%0d circ_refused_pfb=%0d pfb_refused_buf=%0d",
             M, cad, bl, gl, rg, sent, last_in_cyc - start_cyc, refused, pfb_out, out_beats, out_frames,
             bad_frames, circ_refused, buf_refused);
    for (gi = 1; gi < 64; gi = gi + 1) if (gap_hist[gi] != 0) $fwrite(fgap, "%0d %0d\n", gi, gap_hist[gi]);
    done = 1'b1;
    $fclose(fo); $fclose(fbuf); $fclose(fpfb); $fclose(fgap);
    $finish;
end

initial begin #50000000; if (!done) begin $display("S2 ERROR: timeout"); $fclose(fo); $finish; end end
endmodule

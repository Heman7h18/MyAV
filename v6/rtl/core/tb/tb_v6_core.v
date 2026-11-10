`timescale 1ns/1ps
// tb_v6_core.v -- v6 block 3 testbench: the whole core (input_buffer -> PFB -> circ_buffer -> FFT -> exp_shifter ->
// downselect -> count_cycle). Default DUT = v6_chan_top (M = 4). With +define+V5_CORE the DUT is the UNMODIFIED v5
// 1:16 core (theseus chan_top_2x_2048M_16iw_16ow_32tps, GATING=0, xfft IP) -- the quality control.
// Every accepted beat is written at four boundaries:
//   <OUT>.circ  circ_buffer -> FFT  : "<tdata> <tlast> <phase>"         (xfft layout: [15:0] re, [31:16] im)
//   <OUT>.fft   FFT -> exp_shifter  : "<tdata_raw> <tuser_raw> <tlast>"  (raw FFT output, before chan_top's swap)
//   <OUT>.shf   exp_shifter -> downselect : "<tdata> <tuser> <tlast>"    ([31:16] re, [15:0] im; tuser [3:0] channel)
//   <OUT>       core output         : "<tdata> <tuser> <tlast>"
// Plusargs: +STIM +OUT +NS (samples) ; input rhythm +CAD (clocks per sample) | +BL/+GL (bursts) | +RG/+RSEED (random) ;
//           +RR (output ready low with probability RR/(RR+4); 0 = always ready, the v5/v6 contract)
//           +SRAT=<n> soft reset (sync_reset only, 4 clocks) n clocks after the start; a line "R" is written into every
//            stage file at that moment. +SRBLK=1 pauses the input while the core is in reset (what the v6 sync gate
//            must do); 0 keeps offering, and the bench counts the samples the core acknowledged while in reset.
//           +HRCHK=1 at the end pulse hard_reset ALONE and report up_stall / frame_err afterwards (both must clear)
//           +FLAGT=<n> (v6 only) n clocks after the start, for 8 clocks: force circ_tlast high (a frame that is not
//            4 words -> frame_err) and fft_tready low (a stall of fft4 -> up_stall). The data of such a run is corrupt
//            on purpose; only the flags are judged.
// Prints "CORE SUMMARY ..." at the end.
module tb_v6_core;

reg clk = 1'b0;
always #2.3335 clk = ~clk;
reg sync_reset = 1'b1;
reg hard_reset = 1'b1;                          // ce_rst; only at power-up (and +HRCHK at the end)
reg done = 1'b0;

reg  [31:0] stim [0:1048575];
reg  [1023:0] stim_f, out_f;
integer ns, cad, bl, gl, rg, rr, rseed, fo, fc, ff, fs, srat, srblk, hrchk, flagt;
initial begin
    if (!$value$plusargs("STIM=%s", stim_f)) begin $display("CORE ERROR no +STIM"); $finish; end
    if (!$value$plusargs("OUT=%s",  out_f))  begin $display("CORE ERROR no +OUT");  $finish; end
    if (!$value$plusargs("NS=%d",  ns))  ns  = 40000;
    if (!$value$plusargs("CAD=%d", cad)) cad = 1;
    if (!$value$plusargs("BL=%d",  bl))  bl  = 0;
    if (!$value$plusargs("GL=%d",  gl))  gl  = 0;
    if (!$value$plusargs("RG=%d",  rg))  rg  = 0;
    if (!$value$plusargs("RR=%d",  rr))  rr  = 0;
    if (!$value$plusargs("RSEED=%d", rseed)) rseed = 11;
    if (!$value$plusargs("SRAT=%d", srat))   srat  = -1;
    if (!$value$plusargs("SRBLK=%d", srblk)) srblk = 1;
    if (!$value$plusargs("HRCHK=%d", hrchk)) hrchk = 0;
    if (!$value$plusargs("FLAGT=%d", flagt)) flagt = -1;
    $readmemh(stim_f, stim);
    fo = $fopen(out_f, "w");
    fc = $fopen({out_f, ".circ"}, "w");
    ff = $fopen({out_f, ".fft"}, "w");
    fs = $fopen({out_f, ".shf"}, "w");
    $display("CORE ARGS ns=%0d cad=%0d bl=%0d gl=%0d rg=%0d rr=%0d", ns, cad, bl, gl, rg, rr);
end

reg         in_valid = 1'b0;
reg  [31:0] in_data  = 32'd0;
wire        in_ready;
wire        m_valid, m_last;
wire [31:0] m_data;
wire [23:0] m_user;
reg         m_ready = 1'b0;
wire        eob;
wire [31:0] c_fft_max, c_num_taps, c_pfb_msb, c_fil_k, c_fil_off;

`ifdef V5_CORE
chan_top_2x_2048M_16iw_16ow_32tps #(.GATING(0)) dut (
    .clk(clk), .sync_reset(sync_reset), .hard_reset(hard_reset),
    .s_axis_tvalid(in_valid), .s_axis_tdata(in_data), .s_axis_tready(in_ready),
    .s_axis_reload_tvalid(1'b0), .s_axis_reload_tdata(32'd0), .s_axis_reload_tlast(1'b0), .s_axis_reload_tready(),
    .s_axis_select_tvalid(1'b0), .s_axis_select_tdata(32'd0), .s_axis_select_tlast(1'b0), .s_axis_select_tready(),
    .fft_size(12'd16), .avg_len(9'd0), .payload_length(16'd352), .eob_tag(eob),
    .FFT_MAX(c_fft_max), .NUM_TAPS(c_num_taps), .PFB_MSB(c_pfb_msb), .FIL_K(c_fil_k), .FIL_OFFSET(c_fil_off),
    .thr_t(16'd2033), .fcap(5'd22), .win_half(12'd818), .epoch(8'd0),
    .det_mask(), .det_occupancy(), .gate_mask_open(), .gate_seq(), .gate_flags(), .frame_count(), .gate_hold(),
    .m_axis_tvalid(m_valid), .m_axis_tdata(m_data), .m_axis_tuser(m_user), .m_axis_tlast(m_last), .m_axis_tready(m_ready));
wire up_stall = dut.up_stall;
wire frame_err = 1'b0;                          // the v5 top has no frame_err
localparam MCH = 16;
`else
wire up_stall, frame_err;
v6_chan_top #(.GATING(0)) dut (   // block 3 = the count_cycle path (block 4 gate: v6/rtl/gate)
    .clk(clk), .sync_reset(sync_reset), .hard_reset(hard_reset),
    .s_axis_tvalid(in_valid), .s_axis_tdata(in_data), .s_axis_tready(in_ready),
    .eob_tag(eob),
    .FFT_MAX(c_fft_max), .NUM_TAPS(c_num_taps), .PFB_MSB(c_pfb_msb), .FIL_K(c_fil_k), .FIL_OFFSET(c_fil_off),
    .up_stall(up_stall), .frame_err(frame_err),
    .m_axis_tvalid(m_valid), .m_axis_tdata(m_data), .m_axis_tuser(m_user), .m_axis_tlast(m_last), .m_axis_tready(m_ready));
localparam MCH = 4;
`endif

// ---------------- driver (same rhythms as the block 2 benches)
integer sent = 0, ptr = 0, cyc = 0, burst_cnt = 0, gap_cnt = 0, start_cyc = 0, acked_in_reset = 0;
wire in_reset = sync_reset || dut.reset_int;
reg started = 1'b0;
reg offer_ok;
always @(posedge clk) begin
    cyc <= cyc + 1;
    if (!sync_reset) m_ready <= (rr == 0) ? 1'b1 : (($unsigned($random(rseed)) % (rr + 4)) >= rr);
    if (started) begin
        if (in_valid && in_ready) sent <= sent + 1;
        if (in_valid && in_ready && in_reset) acked_in_reset = acked_in_reset + 1;
        // +SRBLK=1: a sync gate stops sending at the edge the reset starts -- withdraw a word already on offer
        if (srblk && srat >= 0 && (cyc - start_cyc) == srat) begin in_valid <= 1'b0; ptr <= ptr; end
        if (srblk && srat >= 0 && (cyc - start_cyc) == srat) begin
            // (withdrawn above; nothing new offered on this edge)
        end else if (!in_valid || in_ready) begin
            if (bl > 0) begin
                offer_ok = (gap_cnt == 0);
                if (gap_cnt > 0) gap_cnt = gap_cnt - 1;
            end else if (rg > 0)
                offer_ok = (($unsigned($random(rseed)) % (rg + 1)) == 0);
            else
                offer_ok = (((cyc - start_cyc) % cad) == 0);
            if (srblk && in_reset) offer_ok = 1'b0;
            if (offer_ok && ptr < ns) begin
                in_valid <= 1'b1; in_data <= stim[ptr]; ptr <= ptr + 1;
                if (bl > 0) begin
                    if (burst_cnt == bl - 1) begin burst_cnt = 0; gap_cnt = gl; end
                    else burst_cnt = burst_cnt + 1;
                end
            end else
                in_valid <= 1'b0;
        end
    end
end

// ---------------- stage monitors
integer n_circ = 0, n_fft = 0, n_shf = 0, n_out = 0, n_tlast = 0;
reg shf_af_ever = 1'b0, down_af_ever = 1'b0, pfb_af_ever = 1'b0;
always @(posedge clk) if (started && !in_reset) begin
    if (dut.circ_tvalid && dut.circ_tready) begin
        $fwrite(fc, "%08x %0d %0d\n", dut.circ_tdata, dut.circ_tlast, dut.circ_phase); n_circ = n_circ + 1;
    end
    if (dut.fft_tvalid && dut.fft_tready) begin
        $fwrite(ff, "%08x %04x %0d\n", dut.fft_tdata_s, dut.fft_tuser_raw, dut.fft_tlast); n_fft = n_fft + 1;
    end
    if (dut.shift_tvalid && dut.shift_tready) begin
        $fwrite(fs, "%08x %06x %0d\n", dut.shift_tdata, dut.shift_tuser, dut.shift_tlast); n_shf = n_shf + 1;
    end
    if (m_valid && m_ready) begin
        $fwrite(fo, "%08x %06x %0d\n", m_data, m_user, m_last); n_out = n_out + 1;
        if (m_last) n_tlast = n_tlast + 1;
    end
    if (dut.u_shifter.almost_full)   shf_af_ever  = 1'b1;
    if (dut.u_downselect.almost_full) down_af_ever = 1'b1;
    if (dut.u_pfb.almost_full)       pfb_af_ever  = 1'b1;
end

// mid-stream soft reset
integer resets = 0;
always @(posedge clk) if (started && srat >= 0 && resets == 0 && (cyc - start_cyc) == srat) begin
    resets = 1;
    $fwrite(fo, "R\n"); $fwrite(fc, "R\n"); $fwrite(ff, "R\n"); $fwrite(fs, "R\n");
    sync_reset <= 1'b1;
    repeat (4) @(posedge clk);
    sync_reset <= 1'b0;
end

`ifndef V5_CORE
// flag injection: a misframed fft4 input and an fft4 output stall, both for 8 clocks
always @(posedge clk) if (started && flagt >= 0 && (cyc - start_cyc) == flagt) begin
    force dut.circ_tlast = 1'b1;
    force dut.fft_tready = 1'b0;
    repeat (8) @(posedge clk);
    release dut.circ_tlast;
    release dut.fft_tready;
end
`endif

initial begin
    repeat (40) @(posedge clk);
    sync_reset <= 1'b0; hard_reset <= 1'b0;
    repeat (1500) @(posedge clk);               // mem_ctrl loads the taps first
    start_cyc = cyc; started <= 1'b1;
    wait (sent >= ns);
    repeat (6000) @(posedge clk);
    $display("CORE SUMMARY M=%0d in=%0d circ=%0d fft=%0d shf=%0d out=%0d packets=%0d up_stall=%0d frame_err=%0d shifter_almost_full_ever=%0d downselect_almost_full_ever=%0d pfb_almost_full_ever=%0d resets=%0d acked_in_reset=%0d FFT_MAX=%0d NUM_TAPS=%0d PFB_MSB=%0d",
             MCH, sent, n_circ, n_fft, n_shf, n_out, n_tlast, up_stall, frame_err, shf_af_ever, down_af_ever, pfb_af_ever,
             resets, acked_in_reset, c_fft_max, c_num_taps, c_pfb_msb);
    if (hrchk) begin
        hard_reset <= 1'b1;                     // hard reset ALONE (ce_rst): it, and only it, clears the flags
        repeat (4) @(posedge clk);
        hard_reset <= 1'b0;
        repeat (40) @(posedge clk);
        $display("CORE HARDRESET up_stall_after=%0d frame_err_after=%0d", up_stall, frame_err);
    end
    done = 1'b1;
    $fclose(fo); $fclose(fc); $fclose(ff); $fclose(fs);
    $finish;
end
initial begin #200000000; if (!done) begin $display("CORE ERROR timeout"); $finish; end end
endmodule

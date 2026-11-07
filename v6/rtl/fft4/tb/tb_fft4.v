`timescale 1ns/1ps
// tb_fft4.v -- v6 block 1 testbench. Drives src/fft4.v from a hex stimulus file, captures every
// accepted output beat to a text file for model/fft4_model.py check, and checks the AXI-stream and
// flow-control rules itself. ce_clk period 4.667 ns (214.286 MHz).
//
// Plusargs:
//   STIM=<file>   input words, 8 hex digits per line (model: fft4_model.py stim)
//   OUT=<file>    capture: "<tdata hex> <tuser hex> <tlast>" per accepted output beat;
//                 "RESET <f>" when a mid-run reset happened (input resumes at frame f)
//   NW=<n>        number of input words (multiple of 4)
//   VMODE=<m>     input valid: 0 every clock (full rate), 1 random ~50 %, 2 every 2nd clock (v5 core rate),
//                 3 bursts of 364 words + 200 idle clocks, 4 random gaps of 0..6 clocks
//   RMODE=<m>     output ready: 0 always high, 1 random ~70 %, 2 low 37 of every 100 clocks
//   SEED=<n>      random seed
//   TLERR=<n>, TLERR2=<n>   invert the input tlast of word n (two independent positions, -1 = none)
//   RSTAT=<c>     pull aresetn low for 3 clocks at clock c (once), s_valid held high across it
//
// Checked here (counted, printed in TB_SUMMARY; the gate script decides):
//   axi_err   output tvalid dropped, or tdata/tuser/tlast changed, while tvalid && !tready
//   cfg_err   s_axis_config_tready low after reset (the chan_top config FSM waits for it)
//   misc_err  status channel or a halt event active
//   ev_fs vs starts   one event_frame_started per frame whose first word was taken
module tb_fft4;

reg clk = 1'b0;
always #2.3335 clk = ~clk;

reg         aresetn = 1'b0;
reg         s_valid = 1'b0;
reg  [31:0] s_data  = 32'd0;
reg         s_last  = 1'b0;
wire        s_ready;
wire        m_valid;
wire [31:0] m_data;
wire [15:0] m_user;
wire        m_last;
reg         m_ready = 1'b0;
wire        ev_unexp, ev_missing, ev_fstart;
wire        cfg_ready, st_valid, h_status, h_in, h_out;
wire [7:0]  st_data;

fft4 dut (
    .aclk(clk), .aresetn(aresetn),
    .s_axis_data_tvalid(s_valid), .s_axis_data_tdata(s_data),
    .s_axis_data_tlast(s_last),   .s_axis_data_tready(s_ready),
    .m_axis_data_tvalid(m_valid), .m_axis_data_tdata(m_data),
    .m_axis_data_tuser(m_user),   .m_axis_data_tlast(m_last),
    .m_axis_data_tready(m_ready),
    .event_tlast_unexpected(ev_unexp), .event_tlast_missing(ev_missing),
    .s_axis_config_tvalid(1'b1), .s_axis_config_tdata(16'h0004), .s_axis_config_tready(cfg_ready),
    .m_axis_status_tvalid(st_valid), .m_axis_status_tdata(st_data), .m_axis_status_tready(1'b1),
    .event_frame_started(ev_fstart), .event_status_channel_halt(h_status),
    .event_data_in_channel_halt(h_in), .event_data_out_channel_halt(h_out));

// ------------------------------------------------------------------ settings
reg [1023:0] stim_file, out_file;
integer nw, vmode, rmode, seed, tlerr, tlerr2, rstat;
reg [31:0] mem [0:262143];
integer fo;

initial begin
    if (!$value$plusargs("STIM=%s", stim_file)) begin $display("TB_ERROR no +STIM"); $finish; end
    if (!$value$plusargs("OUT=%s",  out_file))  begin $display("TB_ERROR no +OUT");  $finish; end
    if (!$value$plusargs("NW=%d",     nw))     nw     = 4000;
    if (!$value$plusargs("VMODE=%d",  vmode))  vmode  = 0;
    if (!$value$plusargs("RMODE=%d",  rmode))  rmode  = 0;
    if (!$value$plusargs("SEED=%d",   seed))   seed   = 1;
    if (!$value$plusargs("TLERR=%d",  tlerr))  tlerr  = -1;
    if (!$value$plusargs("TLERR2=%d", tlerr2)) tlerr2 = -1;
    if (!$value$plusargs("RSTAT=%d",  rstat))  rstat  = -1;
    $readmemh(stim_file, mem, 0, nw - 1);
    fo = $fopen(out_file, "w");
    $display("TB settings: NW=%0d VMODE=%0d RMODE=%0d SEED=%0d TLERR=%0d TLERR2=%0d RSTAT=%0d",
             nw, vmode, rmode, seed, tlerr, tlerr2, rstat);
end

// ------------------------------------------------------------------ state
integer cyc = 0;                 // clocks since the first reset was released
integer sent = 0;                // index of the next input word (words before it were taken)
integer starts = 0;              // frames whose first word was taken
integer got = 0;                 // output beats taken
integer in_stall = 0;            // clocks with s_valid && !s_ready while out of reset
integer ev_u = 0, ev_m = 0, ev_fs = 0;
integer axi_err = 0, cfg_err = 0, misc_err = 0, resets = 0;
integer rst_left = 8;            // initial reset: 8 clocks
integer burst_pos = 0, idle_left = 0, rnd_wait = 0;
integer t_in [0:65535];          // clock at which word 3 of frame f was taken (since the last reset)
integer nf_in = 0, nf_out = 0, lat, lat_min = 1 << 30, lat_max = 0;
reg        want;
reg        p_stall = 1'b0;       // previous edge: m_valid && !m_ready (out of reset)
reg [31:0] p_data;
reg [15:0] p_user;
reg        p_last;

function tl;                     // input tlast for word n
    input integer n;
    tl = ((n % 4) == 3) ^ (n == tlerr) ^ (n == tlerr2);
endfunction

always @(*) begin
    case (vmode)
        0: want = 1'b1;
        1: want = rnd_wait[0];
        2: want = cyc[0];
        3: want = (idle_left == 0);
        default: want = (rnd_wait == 0);
    endcase
end

// One block, so the order inside a clock edge is fixed: output side, then reset, then input side.
always @(posedge clk) begin
    // ---- output side (sampled values = what the DUT drove during the last clock)
    if (aresetn) begin
        if (p_stall && (!m_valid || m_data !== p_data || m_user !== p_user || m_last !== p_last))
            axi_err = axi_err + 1;
        if (m_valid && m_ready) begin
            $fdisplay(fo, "%08x %04x %0d", m_data, m_user, m_last);
            got = got + 1;
            if (m_user[3:0] == 4'd0) begin
                lat = cyc - t_in[nf_out % 65536];
                if (lat < lat_min) lat_min = lat;
                if (lat > lat_max) lat_max = lat;
                nf_out = nf_out + 1;
            end
        end
        if (!cfg_ready) cfg_err = cfg_err + 1;
        if (st_valid || h_status || h_in || h_out) misc_err = misc_err + 1;
        p_stall = m_valid && !m_ready;
        p_data = m_data; p_user = m_user; p_last = m_last;
        cyc = cyc + 1;
    end else begin
        p_stall = 1'b0;
    end
    // events are registered one clock after the beat, so a beat taken on the edge that starts a
    // mid-run reset shows its event while aresetn is already low: count them on every edge
    if (ev_unexp)   ev_u  = ev_u + 1;
    if (ev_missing) ev_m  = ev_m + 1;
    if (ev_fstart)  ev_fs = ev_fs + 1;

    // ---- output ready pattern
    case (rmode)
        0: m_ready <= 1'b1;
        1: m_ready <= ($unsigned($random(seed)) % 10) < 7;
        default: m_ready <= (cyc % 100) >= 37;
    endcase

    // ---- reset
    if (rst_left > 0) begin
        rst_left = rst_left - 1;
        if (rst_left == 0) aresetn <= 1'b1;
    end else if (resets == 0 && rstat >= 0 && cyc == rstat) begin
        // this edge still takes a word if offered (aresetn was high): count it, then drop the
        // unfinished frame -- the DUT forgets it -- and continue at the next frame boundary
        if (s_valid && s_ready) begin
            if (sent % 4 == 0) starts = starts + 1;
            sent = sent + 1;
        end
        sent = ((sent + 3) / 4) * 4;
        resets = resets + 1;
        $fdisplay(fo, "RESET %0d", sent / 4);
        aresetn  <= 1'b0;
        rst_left = 3;
        nf_in = 0; nf_out = 0;
        if (sent < nw) begin                         // s_valid held high across the reset
            s_valid <= 1'b1; s_data <= mem[sent]; s_last <= tl(sent);
        end else s_valid <= 1'b0;
    end else if (aresetn) begin
        // ---- input side
        if (s_valid && !s_ready) in_stall = in_stall + 1;
        if (s_valid && s_ready) begin
            if (sent % 4 == 0) starts = starts + 1;
            if (sent % 4 == 3) begin t_in[nf_in % 65536] = cyc - 1; nf_in = nf_in + 1; end
            sent = sent + 1;
        end
        if (!(s_valid && !s_ready)) begin           // keep a word offered until it is taken
            if (sent < nw && want) begin
                s_valid <= 1'b1; s_data <= mem[sent]; s_last <= tl(sent);
            end else s_valid <= 1'b0;
        end
        rnd_wait = (vmode == 1) ? $random(seed)
                 : (rnd_wait > 0 ? rnd_wait - 1 : (vmode == 4 ? ($unsigned($random(seed)) % 7) : 0));
        if (vmode == 3) begin
            if (idle_left > 0) idle_left = idle_left - 1;
            else if (s_valid && s_ready) begin
                burst_pos = burst_pos + 1;
                if (burst_pos == 364) begin burst_pos = 0; idle_left = 200; end
            end
        end
    end
end

// ------------------------------------------------------------------ run
integer idle = 0;
initial begin
    @(posedge aresetn);
    while (!(sent >= nw && idle > 200) && cyc < 40 * nw + 10000) begin
        @(posedge clk);
        idle = (m_valid || s_valid || !aresetn) ? 0 : idle + 1;
    end
    $fclose(fo);
    $display("TB_SUMMARY nw=%0d sent=%0d out_words=%0d frames_out=%0d starts=%0d ev_frame_started=%0d in_stall=%0d ev_unexpected=%0d ev_missing=%0d axi_err=%0d cfg_err=%0d misc_err=%0d resets=%0d latency_min=%0d latency_max=%0d cycles=%0d %s",
             nw, sent, got, nf_out, starts, ev_fs, in_stall, ev_u, ev_m, axi_err, cfg_err, misc_err, resets,
             lat_min, lat_max, cyc, (sent >= nw) ? "DONE" : "WATCHDOG");
    $finish;
end

endmodule

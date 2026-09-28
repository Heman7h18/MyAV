`timescale 1ns/1ps
module tb_peak_downselect();

    reg clk, sync_reset;
    reg [11:0] fft_size;
    reg [31:0] mag_sq_threshold;

    // stimulus bus (stand-in for exp_shifter's output)
    reg         stim_tvalid;
    reg [31:0]  stim_tdata;
    reg [23:0]  stim_tuser;
    reg         stim_tlast;
    wire        eob_tag;
    wire        ds_s_axis_tready;

    // select-mask link: peak detector -> downselect
    wire        sel_tvalid;
    wire [31:0] sel_tdata;
    wire        sel_tlast;
    wire        sel_tready;

    // downselect output
    wire        m_tvalid;
    wire [31:0] m_tdata;
    wire [23:0] m_tuser;
    wire        m_tlast;
    wire        eob_downselect;

    assign eob_tag = stim_tlast; // matches real pipeline: eob_tag == tlast at this point (see exp_shifter)

    integer frame, ch, i_amp, q_amp;
    integer loud_a, loud_b, loud_c;

    // ---- DUTs (real, unmodified repo files) ----
    downselect_2048_2 #(.DATA_WIDTH(32)) u_downselect (
        .clk(clk), .sync_reset(sync_reset),
        .s_axis_tvalid(stim_tvalid), .s_axis_tdata(stim_tdata),
        .s_axis_tuser(stim_tuser), .s_axis_tlast(stim_tlast),
        .s_axis_tready(ds_s_axis_tready),
        .eob_tag(eob_tag),
        .s_axis_select_tvalid(sel_tvalid), .s_axis_select_tdata(sel_tdata),
        .s_axis_select_tlast(sel_tlast), .s_axis_select_tready(sel_tready),
        .m_axis_tvalid(m_tvalid), .m_axis_tdata(m_tdata), .m_axis_tuser(m_tuser),
        .m_axis_tlast(m_tlast), .eob_downselect(eob_downselect),
        .m_axis_tready(1'b1)
    );

    peak_thresh_downselect_gen #(.MAX_CHANNELS(2048)) u_peak (
        .clk(clk), .sync_reset(sync_reset),
        .s_axis_tvalid(stim_tvalid), .s_axis_tdata(stim_tdata),
        .s_axis_tuser(stim_tuser), .s_axis_tlast(stim_tlast),
        .eob_tag(eob_tag),
        .s_axis_tready(ds_s_axis_tready),
        .fft_size(fft_size), .mag_sq_threshold(mag_sq_threshold),
        .m_axis_select_tvalid(sel_tvalid), .m_axis_select_tdata(sel_tdata),
        .m_axis_select_tlast(sel_tlast), .m_axis_select_tready(sel_tready)
    );

    initial begin clk = 0; forever #2.5 clk = ~clk; end

    task send_channel(input integer c, input integer iamp, input integer qamp, input integer is_last);
    begin
        @(negedge clk);
        stim_tvalid = 1'b1;
        stim_tdata  = {iamp[15:0], qamp[15:0]};
        stim_tuser  = {13'd0, c[10:0]};
        stim_tlast  = is_last[0];
        @(posedge clk);
        while (ds_s_axis_tready !== 1'b1) begin
            @(posedge clk);
        end
        @(negedge clk);
        stim_tvalid = 1'b0;
    end
    endtask

    always @(posedge clk) begin
        if (m_tvalid) begin
            $display("[%0t] DOWNSELECT OUT | frame-relative chan=%0d  I=%0d Q=%0d  tlast=%b",
                      $time, m_tuser[10:0], $signed(m_tdata[31:16]), $signed(m_tdata[15:0]), m_tlast);
        end
        if (sel_tvalid && sel_tready) begin
            $display("[%0t] SELECT MASK WORD  = %032b  tlast=%b", $time, sel_tdata, sel_tlast);
        end
    end

    initial begin
        sync_reset = 1;
        fft_size = 12'd16;
        mag_sq_threshold = 32'd50_000_000; // amplitude ~7071 -> mag_sq ~ 2*7071^2 ~ 1e8; pick mid threshold
        stim_tvalid = 0; stim_tdata = 0; stim_tuser = 0; stim_tlast = 0;
        #50;
        sync_reset = 0;
        repeat(20) @(posedge clk); // let the peak detector's boot-mask push complete (mirrors a real boot sequence)

        // ---------------- Frame 0: loud channels = 3, 7, 12 ----------------
        // (boot default mask = pass-everything, so ALL 16 channels of frame 0 should appear)
        loud_a = 3; loud_b = 7; loud_c = 12;
        $display("\n=== FRAME 0 (loud chans %0d,%0d,%0d) -- expect ALL 16 chans (boot default = pass-all) ===", loud_a, loud_b, loud_c);
        for (ch = 0; ch < 16; ch = ch + 1) begin
            if (ch == loud_a || ch == loud_b || ch == loud_c) begin
                i_amp = 12000; q_amp = 9000;   // loud: mag_sq = 144e6 + 81e6 = 225e6 > threshold
            end else begin
                i_amp = 500; q_amp = 300;      // quiet: mag_sq = 250000+90000=340000 < threshold
            end
            send_channel(ch, i_amp, q_amp, (ch == 15));
        end

        repeat(10) @(posedge clk);

        // ---------------- Frame 1: loud channels = 2, 9, 15 (different set!) ----------------
        // Frame 1's OUTPUT should be gated by FRAME 0's measured mask (chans 3,7,12),
        // NOT frame 1's own loud channels -- this demonstrates the 1-frame latency.
        loud_a = 2; loud_b = 9; loud_c = 15;
        $display("\n=== FRAME 1 (loud chans %0d,%0d,%0d) -- expect chans 3,7,12 to pass (frame 0's mask) ===", loud_a, loud_b, loud_c);
        for (ch = 0; ch < 16; ch = ch + 1) begin
            if (ch == loud_a || ch == loud_b || ch == loud_c) begin
                i_amp = 12000; q_amp = 9000;
            end else begin
                i_amp = 500; q_amp = 300;
            end
            send_channel(ch, i_amp, q_amp, (ch == 15));
        end

        repeat(10) @(posedge clk);

        // ---------------- Frame 2: same loud set (2,9,15) again ----------------
        // Frame 2's OUTPUT should now be gated by FRAME 1's measured mask (chans 2,9,15).
        $display("\n=== FRAME 2 (loud chans %0d,%0d,%0d) -- expect chans 2,9,15 to pass (frame 1's mask) ===", loud_a, loud_b, loud_c);
        for (ch = 0; ch < 16; ch = ch + 1) begin
            if (ch == loud_a || ch == loud_b || ch == loud_c) begin
                i_amp = 12000; q_amp = 9000;
            end else begin
                i_amp = 500; q_amp = 300;
            end
            send_channel(ch, i_amp, q_amp, (ch == 15));
        end

        repeat(20) @(posedge clk);
        $display("\nSimulation complete.");
        $finish;
    end

endmodule

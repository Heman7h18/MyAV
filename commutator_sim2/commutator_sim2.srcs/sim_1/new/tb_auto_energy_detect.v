`timescale 1ns/1ps
module tb_auto_energy_detect();

    reg clk, sync_reset;
    reg [11:0] fft_size;
    reg [3:0]  sensitivity_shift;
    reg [3:0]  noise_alpha_shift;
    reg [15:0] warmup_frames;

    reg         stim_tvalid;
    reg [31:0]  stim_tdata;
    reg [23:0]  stim_tuser;
    reg         stim_tlast;
    wire        eob_tag;
    wire        ds_s_axis_tready;

    wire        sel_tvalid;
    wire [31:0] sel_tdata;
    wire        sel_tlast;
    wire        sel_tready;

    wire        m_tvalid;
    wire [31:0] m_tdata;
    wire [23:0] m_tuser;
    wire        m_tlast;
    wire        eob_downselect;
    wire [31:0] dbg_nf;

    assign eob_tag = stim_tlast;

    integer ch, i_amp, q_amp, frame;
    integer loud_a, loud_b, loud_c;
    reg loud_active;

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

    auto_energy_detect_downselect_gen #(.MAX_CHANNELS(2048)) u_auto (
        .clk(clk), .sync_reset(sync_reset),
        .s_axis_tvalid(stim_tvalid), .s_axis_tdata(stim_tdata),
        .s_axis_tuser(stim_tuser), .s_axis_tlast(stim_tlast),
        .eob_tag(eob_tag),
        .s_axis_tready(ds_s_axis_tready),
        .fft_size(fft_size),
        .sensitivity_shift(sensitivity_shift),
        .noise_alpha_shift(noise_alpha_shift),
        .warmup_frames(warmup_frames),
        .m_axis_select_tvalid(sel_tvalid), .m_axis_select_tdata(sel_tdata),
        .m_axis_select_tlast(sel_tlast), .m_axis_select_tready(sel_tready),
        .dbg_noise_floor_rd(dbg_nf)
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

    task send_frame(input integer set_loud);
    begin
        for (ch = 0; ch < 16; ch = ch + 1) begin
            if (set_loud == 1 && (ch == loud_a || ch == loud_b || ch == loud_c)) begin
                i_amp = 12000; q_amp = 9000;
            end else begin
                i_amp = 500; q_amp = 300;
            end
            send_channel(ch, i_amp, q_amp, (ch == 15));
        end
    end
    endtask

    always @(posedge clk) begin
        if (m_tvalid) begin
            $display("[%0t] DOWNSELECT OUT | chan=%0d  I=%0d Q=%0d",
                      $time, m_tuser[10:0], $signed(m_tdata[31:16]), $signed(m_tdata[15:0]));
        end
    end

    initial begin
        sync_reset = 1;
        fft_size = 12'd16;
        sensitivity_shift = 4'd2;   // threshold = floor * 5  (~+7dB margin)
        noise_alpha_shift = 4'd3;   // EMA time-constant ~ 8 frames
        warmup_frames     = 16'd6; // cold-start calibration window
        loud_a = 3; loud_b = 7; loud_c = 12;
        stim_tvalid = 0; stim_tdata = 0; stim_tuser = 0; stim_tlast = 0;
        #50;
        sync_reset = 0;
        repeat(20) @(posedge clk);

        $display("\n=== WARMUP: 6 all-quiet frames -- no manual threshold given, floor self-calibrates ===");
        for (frame = 0; frame < 6; frame = frame + 1) begin
            send_frame(0); // all quiet
            repeat(4) @(posedge clk);
        end
        $display("  after warmup: noise_floor[chan 3] = %0d  (quiet mag_sq ~ 340000)", u_auto.noise_floor_mem[3]);

        $display("\n=== FRAMES 6-9: channels 3,7,12 go LOUD and stay loud (mag_sq ~225e6) ===");
        for (frame = 6; frame < 10; frame = frame + 1) begin
            send_frame(1);
            repeat(4) @(posedge clk);
            $display("  end of frame %0d: noise_floor[chan 3] = %0d  <-- should stay near quiet baseline (self-censored)", frame, u_auto.noise_floor_mem[3]);
        end

        $display("\n=== FRAME 10: channels 3,7,12 return to quiet ===");
        send_frame(0);
        repeat(4) @(posedge clk);

        $display("\n=== FRAME 11: still quiet -- confirms detector correctly reverts (no stuck/false detect) ===");
        send_frame(0);
        repeat(20) @(posedge clk);

        $display("\nSimulation complete.");
        $finish;
    end

endmodule

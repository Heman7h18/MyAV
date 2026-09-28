`timescale 1ns / 1ps
// =============================================================================
// Testbench: tb_exp_shifter
// Target:    exp_shifter_2048Mmax_16iw_256avg_len.v
// Purpose:   Block 5 of the 1:16 Polyphase Channelizer
//
// Test Strategy:
//   - Inject simulated FFT output frames (16 bins)
//   - Vary the BLK_EXP (Block Exponent) in the tuser metadata
//   - Verify that the CIC filter correctly averages the exponent
//   - Verify that the data is shifted correctly to maintain constant magnitude
// =============================================================================

module tb_exp_shifter2;

    // =========================================================================
    // Signals
    // =========================================================================
    reg clk;
    reg sync_reset;

    // Input from FFT (m_axis_data_*)
    reg         s_axis_tvalid;
    reg  [31:0] s_axis_tdata;
    reg  [23:0] s_axis_tuser;
    reg         s_axis_tlast;
    wire        s_axis_tready;

    // Configuration
    reg  [11:0] fft_size;
    reg  [8:0]  avg_len;
    wire        eob_tag;

    // Output to Down-Select
    wire        m_axis_tvalid;
    wire [31:0] m_axis_tdata;
    wire [23:0] m_axis_tuser;
    wire        m_axis_tlast;
    reg         m_axis_tready;

    // =========================================================================
    // DUT Instantiation
    // =========================================================================
    exp_shifter_2048Mmax_16iw_256avg_len #(
        .HEAD_ROOM(7'd2)
    ) uut (
        .clk(clk),
        .sync_reset(sync_reset),
        
        .s_axis_tvalid(s_axis_tvalid),
        .s_axis_tdata(s_axis_tdata),
        .s_axis_tuser(s_axis_tuser),
        .s_axis_tlast(s_axis_tlast),
        .s_axis_tready(s_axis_tready),

        .fft_size(fft_size),
        .avg_len(avg_len),
        .eob_tag(eob_tag),

        .m_axis_tvalid(m_axis_tvalid),
        .m_axis_tdata(m_axis_tdata),
        .m_axis_tuser(m_axis_tuser),
        .m_axis_tlast(m_axis_tlast),
        .m_axis_tready(m_axis_tready)
    );

    // =========================================================================
    // Clock Generation (200 MHz)
    // =========================================================================
    initial clk = 0;
    always #5 clk = ~clk;

    // =========================================================================
    // Helpers
    // =========================================================================
    task send_fft_frame;
        input [4:0]  blk_exp;
        input [15:0] real_val;
        input [15:0] imag_val;
        integer i;
        begin
            for (i = 0; i < 16; i = i + 1) begin
                @(posedge clk);
                #1;
                s_axis_tvalid = 1'b1;
                s_axis_tdata  = {imag_val, real_val};
                
                // Pack tuser: {Reserved[2:0], BLK_EXP[4:0], Reserved[4:0], XK_INDEX[10:0]}
                // We know from exp_shifter.v:
                //   fft_bin      = tuser[10:0]
                //   filter_tdata = tuser[20:16] (which is the block exponent)
                s_axis_tuser  = {3'b0, blk_exp, 5'b0, i[10:0]};
                s_axis_tlast  = (i == 15) ? 1'b1 : 1'b0;

                while (s_axis_tready == 1'b0) @(posedge clk);
            end
            @(posedge clk);
            #1;
            s_axis_tvalid = 1'b0;
            s_axis_tlast  = 1'b0;
        end
    endtask

    // =========================================================================
    // Stimulus
    // =========================================================================
    initial begin
        // Initialize inputs
        sync_reset    = 1'b1;
        s_axis_tvalid = 1'b0;
        s_axis_tdata  = 32'd0;
        s_axis_tuser  = 24'd0;
        s_axis_tlast  = 1'b0;
        m_axis_tready = 1'b1;
        
        // Configuration
        fft_size = 12'd16;  // 16-point FFT
        avg_len  = 9'd3;    // Short averaging for simulation

        // Reset
        repeat(10) @(posedge clk);
        sync_reset = 1'b0;
        repeat(5)  @(posedge clk);

        $display("=== Starting Exponent Shifter Test ===");

        // Send Frame 1: BLK_EXP = 2
        $display("\n--- Sending Frame 1: BLK_EXP = 2 ---");
        send_fft_frame(5'd2, 16'd32765, 16'd0);
        //repeat(20) @(posedge clk);

        // Send Frame 2: BLK_EXP = 4 (simulating higher energy -> more right shifts)
        $display("\n--- Sending Frame 2: BLK_EXP = 6 ---");
        send_fft_frame(5'd6, 16'd32765, 16'd0);
       // repeat(50) @(posedge clk);
        
        $display("\n--- Sending Frame 3: BLK_EXP = 4 ---");
        send_fft_frame(5'd4, 16'd32765, 16'd0);
        //repeat(50) @(posedge clk);


        $display("\n=== Simulation Complete ===");
        $finish;
    end

    // =========================================================================
    // Monitor
    // =========================================================================
    integer out_count = 0;
    always @(posedge clk) begin
        if (m_axis_tvalid && m_axis_tready) begin
            $display("[TIME %0t ns] OUT[%0d]: Bin=%0d, Real=%0d, Imag=%0d, tlast=%b",
                $time,
                out_count,
                m_axis_tuser[10:0],
                $signed(m_axis_tdata[15:0]),
                $signed(m_axis_tdata[31:16]),
                m_axis_tlast
            );
            out_count = out_count + 1;
        end
    end

endmodule

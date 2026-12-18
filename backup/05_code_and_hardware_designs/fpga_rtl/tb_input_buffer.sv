`timescale 1ns / 1ps

module tb_input_buffer;

    parameter DATA_WIDTH = 32;
    parameter FFT_SIZE_WIDTH = 12;

    reg clk;
    reg sync_reset;
    reg s_axis_tvalid;
    reg [DATA_WIDTH-1:0] s_axis_tdata;
    wire s_axis_tready;
    reg [FFT_SIZE_WIDTH-1:0] fft_size;

    wire m_axis_tvalid;
    wire [DATA_WIDTH-1:0] m_axis_tdata;
    wire m_axis_final_cnt;
    wire [FFT_SIZE_WIDTH-2:0] phase;
    reg m_axis_tready;

    // Instantiate Top Commutator
    input_buffer #(
        .DATA_WIDTH(DATA_WIDTH),
        .FFT_SIZE_WIDTH(FFT_SIZE_WIDTH)
    ) uut (
        .clk(clk),
        .sync_reset(sync_reset),
        .s_axis_tvalid(s_axis_tvalid),
        .s_axis_tdata(s_axis_tdata),
        .s_axis_tready(s_axis_tready),
        .fft_size(fft_size),
        .m_axis_tvalid(m_axis_tvalid),
        .m_axis_tdata(m_axis_tdata),
        .m_axis_final_cnt(m_axis_final_cnt),
        .phase(phase),
        .m_axis_tready(m_axis_tready)
    );

    // Clock Generation (100 MHz)
    always #5 clk = ~clk;

    integer i;
    reg [15:0] i_val;
    reg [15:0] q_val;

    initial begin
        clk = 0;
        sync_reset = 1;
        s_axis_tvalid = 0;
        s_axis_tdata = 0;
        fft_size = 16; // 16-channel channelizer
        m_axis_tready = 1;

        #50;
        sync_reset = 0;
        #20;

        ("=== Starting Input Data Stream (16-channel Commutator Test) ===");
        
        // Push 32 complex IQ samples (2 frames of 16 channels)
        for (i = 0; i < 32; i = i + 1) begin
            while (!s_axis_tready) @(posedge clk);
            @(posedge clk);
            s_axis_tvalid <= 1;
            i_val = i;
            q_val = i + 256;
            s_axis_tdata <= {i_val, q_val};
        end

        @(posedge clk);
        s_axis_tvalid <= 0;

        // Wait for output processing
        #500;
        ("=== Simulation Completed Successfully ===");
        ;
    end

    // Monitor output
    always @(posedge clk) begin
        if (m_axis_tvalid && m_axis_tready) begin
            ("[T=%0t ns] Output Valid | Phase=%0d | Data=0x%08h | FinalCnt=%0b",
                     , phase, m_axis_tdata, m_axis_final_cnt);
        end
    end

endmodule

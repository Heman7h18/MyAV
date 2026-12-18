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

    // Instantiate Top Commutator Module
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
        fft_size = 16; // 16-channel configuration
        m_axis_tready = 1;

        #50;
        sync_reset = 0;
        #20;

        $display("=== Starting Input Data Stream (16-channel Commutator Test) ===");

        for (i = 0; i < 64; i = i + 1) begin
            @(posedge clk);
            s_axis_tvalid <= 1;
            i_val = i[15:0];
            q_val = i[15:0] + 16'd256;
            s_axis_tdata <= {i_val, q_val};
        end

        @(posedge clk);
        s_axis_tvalid <= 0;

        #500;
        $display("=== Simulation Completed Successfully ===");
        $finish;
    end

    // Monitor Output Data Stream
    always @(posedge clk) begin
        if (m_axis_tvalid && m_axis_tready) begin
            $display("[Time=%0t ns] Phase=%0d | Data=0x%08h | FinalCnt=%0b",
                     $time, phase, m_axis_tdata, m_axis_final_cnt);
        end
    end

endmodule

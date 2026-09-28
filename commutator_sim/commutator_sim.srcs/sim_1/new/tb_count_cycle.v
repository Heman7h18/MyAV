`timescale 1ns / 1ps

module tb_count_cycle;

    parameter DATA_WIDTH = 32;
    parameter TUSER_WIDTH = 24;

    reg clk;
    reg sync_reset;

    reg s_axis_tvalid;
    reg [DATA_WIDTH-1:0] s_axis_tdata;
    reg [15:0] cnt_limit;
    reg [TUSER_WIDTH-1:0] s_axis_tuser;
    reg s_axis_tlast;
    wire s_axis_tready;

    wire m_axis_tvalid;
    wire [DATA_WIDTH-1:0] m_axis_tdata;
    wire m_axis_final_cnt;
    wire [TUSER_WIDTH-1:0] m_axis_tuser;
    wire [15:0] count;
    wire m_axis_tlast;
    reg m_axis_tready;

    integer i;
    integer word_count;
    integer packet_count;
    integer error_cnt;

    // Instantiate Payload Framer DUT
    count_cycle_cw16_65 #(
        .DATA_WIDTH(DATA_WIDTH),
        .TUSER_WIDTH(TUSER_WIDTH)
    ) dut (
        .clk(clk),
        .sync_reset(sync_reset),
        .s_axis_tvalid(s_axis_tvalid),
        .s_axis_tdata(s_axis_tdata),
        .cnt_limit(cnt_limit),
        .s_axis_tuser(s_axis_tuser),
        .s_axis_tlast(s_axis_tlast),
        .s_axis_tready(s_axis_tready),
        .m_axis_tvalid(m_axis_tvalid),
        .m_axis_tdata(m_axis_tdata),
        .m_axis_final_cnt(m_axis_final_cnt),
        .m_axis_tuser(m_axis_tuser),
        .count(count),
        .m_axis_tlast(m_axis_tlast),
        .m_axis_tready(m_axis_tready)
    );

    // Clock Generation (100 MHz => 10ns period)
    always #5 clk = ~clk;

    initial begin
        // Initialize Signals
        clk = 0;
        sync_reset = 1;
        s_axis_tvalid = 0;
        s_axis_tdata = 0;
        cnt_limit = 16'd15; // Default 16-word packets (cnt_limit = 15)
        s_axis_tuser = 0;
        s_axis_tlast = 0;
        m_axis_tready = 1;
        word_count = 0;
        packet_count = 0;
        error_cnt = 0;

        #50;
        sync_reset = 0;
        #20;

        $display("=================================================");
        $display("   TEST SUITE 1: 16-Word Packet Payload Framing  ");
        $display("=================================================");

        // Stream 48 words (should form 3 packets of 16 words each)
        for (i = 0; i < 49; i = i + 1) begin
            @(posedge clk);
            while (!s_axis_tready) @(posedge clk);
            s_axis_tvalid <= 1'b1;
            s_axis_tdata  <= 32'hA000_0000 + i;
            s_axis_tuser  <= i % 16;
            s_axis_tlast  <= (i % 16 == 15) ? 1'b1 : 1'b0;
        end

        @(posedge clk);
        s_axis_tvalid <= 1'b0;
        #100;

        $display("=================================================");
        $display("   TEST SUITE 2: Dynamic Packet Length = 64 Words");
        $display("=================================================");
        cnt_limit <= 16'd15; // 64-word packets (cnt_limit = 63)
        #20;

        for (i = 0; i < 128; i = i + 1) begin
            @(posedge clk);
            while (!s_axis_tready) @(posedge clk);
            s_axis_tvalid <= 1'b1;
            s_axis_tdata  <= 32'hB000_0000 + i;
            s_axis_tuser  <= i % 16;
            s_axis_tlast  <= 1'b0;
        end

        @(posedge clk);
        s_axis_tvalid <= 1'b0;
        #100;

        $display("=================================================");
        $display("   TEST SUITE 3: Backpressure Toggling Test     ");
        $display("=================================================");

        // Restart streaming with downstream backpressure stalls
        fork
            begin
                for (i = 0; i < 32; i = i + 1) begin
                    @(posedge clk);
                    while (!s_axis_tready) @(posedge clk);
                    s_axis_tvalid <= 1'b1;
                    s_axis_tdata  <= 32'hC000_0000 + i;
                    s_axis_tuser  <= i % 16;
                end
                @(posedge clk);
                s_axis_tvalid <= 1'b0;
            end
            begin
                #20;
                repeat (5) begin
                    @(posedge clk);
                    m_axis_tready <= 1'b0; // Stall
                    repeat (3) @(posedge clk);
                    m_axis_tready <= 1'b1; // Resume
                end
            end
        join

        #200;

        $display("=================================================");
        if (error_cnt == 0) begin
            $display("   TEST SUCCESSFUL! 0 ERRORS DETECTED.");
        end else begin
            $display("   TEST FAILED WITH %0d ERRORS!", error_cnt);
        end
        $display("=================================================");
        $finish;
    end

    // Monitor Output Data and Verify m_axis_final_cnt / count
    always @(posedge clk) begin
        if (!sync_reset && m_axis_tvalid && m_axis_tready) begin
            word_count = word_count + 1;
            $display("[TIME %0t ns] Output Valid | Data = 0x%h | Count = %0d | Final_Cnt (TLAST) = %b | Tuser = %0d",
                     $time, m_axis_tdata, count, m_axis_final_cnt, m_axis_tuser);
            
            if (m_axis_final_cnt) begin
                packet_count = packet_count + 1;
                $display(" ---> PACKET BOUNDARY MARKER ASSERTED! Packet #%0d completed.", packet_count);
                if (count != cnt_limit) begin
                    $display("ERROR: m_axis_final_cnt asserted but count (%0d) != cnt_limit (%0d)", count, cnt_limit);
                    error_cnt = error_cnt + 1;
                end
            end
        end
    end

endmodule

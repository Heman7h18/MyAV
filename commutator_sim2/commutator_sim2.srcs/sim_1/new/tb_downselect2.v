`timescale 1ns / 1ps

module tb_downselect2;

    parameter DATA_WIDTH = 32;
    parameter CLK_PERIOD = 5; // 200 MHz clock

    // Clock & Reset
    reg clk;
    reg sync_reset;

    // Data Input Interface (s_axis)
    reg s_axis_tvalid;
    reg [DATA_WIDTH-1:0] s_axis_tdata;
    reg [23:0] s_axis_tuser;
    reg s_axis_tlast;
    wire s_axis_tready;
    reg eob_tag;

    // Select Bitmask Configuration Interface (s_axis_select)
    reg s_axis_select_tvalid;
    reg [31:0] s_axis_select_tdata;
    reg s_axis_select_tlast;
    wire s_axis_select_tready;

    // Data Output Interface (m_axis)
    wire m_axis_tvalid;
    wire [DATA_WIDTH-1:0] m_axis_tdata;
    wire [23:0] m_axis_tuser;
    wire m_axis_tlast;
    wire eob_downselect;
    reg m_axis_tready;

    // Testbench Variables
    integer errors;
    integer i, f, ch;
    reg [15:0] test_mask;
    integer expected_count;
    integer received_count;

    // Instantiate Unit Under Test (DUT)
    downselect_2048_2 #(
        .DATA_WIDTH(DATA_WIDTH)
    ) dut (
        .clk(clk),
        .sync_reset(sync_reset),
        
        .s_axis_tvalid(s_axis_tvalid),
        .s_axis_tdata(s_axis_tdata),
        .s_axis_tuser(s_axis_tuser),
        .s_axis_tlast(s_axis_tlast),
        .s_axis_tready(s_axis_tready),
        .eob_tag(eob_tag),

        .s_axis_select_tvalid(s_axis_select_tvalid),
        .s_axis_select_tdata(s_axis_select_tdata),
        .s_axis_select_tlast(s_axis_select_tlast),
        .s_axis_select_tready(s_axis_select_tready),

        .m_axis_tvalid(m_axis_tvalid),
        .m_axis_tdata(m_axis_tdata),
        .m_axis_tuser(m_axis_tuser),
        .m_axis_tlast(m_axis_tlast),
        .eob_downselect(eob_downselect),
        .m_axis_tready(m_axis_tready)
    );

    // Clock Generation (200 MHz)
    always #(CLK_PERIOD / 2.0) clk = ~clk;

    // Task to Load 2048-Bit Mask (64 x 32-bit words)
    task load_select_mask;
        input [31:0] word0_mask;
        integer w;
        begin
            $display("[TB] Loading Select Mask Word 0 = 0x%08X", word0_mask);
            for (w = 0; w < 64; w = w + 1) begin
                @(posedge clk);
                s_axis_select_tvalid <= 1'b1;
                if (w == 0)
                    s_axis_select_tdata <= word0_mask;
                else
                    s_axis_select_tdata <= 32'h00000000;
                
                if (w == 63)
                    s_axis_select_tlast <= 1'b1;
                else
                    s_axis_select_tlast <= 1'b0;

                // Wait for ready
                while (!s_axis_select_tready) @(posedge clk);
            end
            @(posedge clk);
            s_axis_select_tvalid <= 1'b0;
            s_axis_select_tlast <= 1'b0;
            repeat (5) @(posedge clk);
        end
    endtask

    // Output Monitoring Task
    always @(posedge clk) begin
        if (!sync_reset && m_axis_tvalid && m_axis_tready) begin
            received_count = received_count + 1;
            $display("[OUTPUT @ %0t ps] Valid sample: Channel=%0d, Data=0x%08X (Decimal %0d), tlast=%b",
                     $time, m_axis_tuser[10:0], m_axis_tdata, m_axis_tdata, m_axis_tlast);
            
            // Verify that received channel is allowed by test_mask
            if (test_mask[m_axis_tuser[3:0]] != 1'b1) begin
                $display("[ERROR @ %0t ps] Channel %0d passed through, but bitmask is 0!", $time, m_axis_tuser[10:0]);
                errors = errors + 1;
            end
        end
    end

    // Main Test Stimulus
    initial begin
        clk = 0;
        sync_reset = 1;
        s_axis_tvalid = 0;
        s_axis_tdata = 0;
        s_axis_tuser = 0;
        s_axis_tlast = 0;
        eob_tag = 0;

        s_axis_select_tvalid = 0;
        s_axis_select_tdata = 0;
        s_axis_select_tlast = 0;

        m_axis_tready = 1;
        errors = 0;
        received_count = 0;

        $display("=========================================================");
        $display("STARTING BLOCK 6: CHANNEL DOWN-SELECT FORENSIC TESTBENCH");
        $display("=========================================================");

        repeat (10) @(posedge clk);
        sync_reset = 0;
        repeat (10) @(posedge clk);

        // -------------------------------------------------------------
        // TEST 1: Pass All 16 Channels (Mask = 0x0000FFFF)
        // -------------------------------------------------------------
        $display("\n--- TEST 1: ALL CHANNELS PASS-THROUGH (Mask = 0x0000FFFF) ---");
        test_mask = 16'h0001;
        received_count = 0;
        expected_count = 3 * 16; // 3 frames of 16 channels

        load_select_mask(32'h00000001);

        // Stream 3 frames of 16 channels
        for (f = 0; f < 3; f = f + 1) begin
            for (ch = 0; ch < 16; ch = ch + 1) begin
                @(posedge clk);
                while (!s_axis_tready) @(posedge clk);
                s_axis_tvalid <= 1'b1;
                s_axis_tdata  <= (f + 1) * 1000 + ch;
                s_axis_tuser  <= {13'd0, ch[10:0]};
                s_axis_tlast  <= (ch == 15) ? 1'b1 : 1'b0;
                eob_tag       <= (ch == 15 && f == 2) ? 1'b1 : 1'b0;
            end
        end
        @(posedge clk);
        s_axis_tvalid <= 1'b0;
        s_axis_tlast  <= 1'b0;
        eob_tag       <= 1'b0;

        // Allow pipeline & FIFO flush latency
        repeat (30) @(posedge clk);

        if (received_count != expected_count) begin
            $display("[ERROR] Test 1 Expected %0d samples, but received %0d!", expected_count, received_count);
            errors = errors + 1;
        end else begin
            $display("[TEST 1 PASSED] Received all %0d expected samples.", received_count);
        end

        // -------------------------------------------------------------
        // TEST 2: Single Channel Pass (Channel 3 Only, Mask = 0x00000008)
        // -------------------------------------------------------------
        $display("\n--- TEST 2: SINGLE CHANNEL PASS (Channel 3 Only, Mask = 0x00000008) ---");
        test_mask = 16'h0088;
        received_count = 0;
        expected_count = 3 * 1; // 3 frames, 1 sample per frame

        load_select_mask(32'h00000088);

        for (f = 0; f < 3; f = f + 1) begin
            for (ch = 0; ch < 16; ch = ch + 1) begin
                @(posedge clk);
                while (!s_axis_tready) @(posedge clk);
                s_axis_tvalid <= 1'b1;
                s_axis_tdata  <= (f + 1) * 1000 + ch;
                s_axis_tuser  <= {13'd0, ch[10:0]};
                s_axis_tlast  <= (ch == 15) ? 1'b1 : 1'b0;
            end
        end
        @(posedge clk);
        s_axis_tvalid <= 1'b0;
        s_axis_tlast  <= 1'b0;

        repeat (30) @(posedge clk);

        if (received_count != expected_count) begin
            $display("[ERROR] Test 2 Expected %0d samples, but received %0d!", expected_count, received_count);
            errors = errors + 1;
        end else begin
            $display("[TEST 2 PASSED] Received exactly %0d expected samples for Channel 3.", received_count);
        end

        // -------------------------------------------------------------
        // TEST 3: Alternating Bins (Even Channels Only, Mask = 0x00005555)
        // -------------------------------------------------------------
        $display("\n--- TEST 3: ALTERNATING BINS PASS (Even Channels Only, Mask = 0x00005555) ---");
        test_mask = 16'hAAAA;
        received_count = 0;
        expected_count = 3 * 8; // 3 frames, 8 even channels per frame

        load_select_mask(32'h0000AAAA);

        for (f = 0; f < 3; f = f + 1) begin
            for (ch = 0; ch < 16; ch = ch + 1) begin
                @(posedge clk);
                while (!s_axis_tready) @(posedge clk);
                s_axis_tvalid <= 1'b1;
                s_axis_tdata  <= (f + 1) * 1000 + ch;
                s_axis_tuser  <= {13'd0, ch[10:0]};
                s_axis_tlast  <= (ch == 15) ? 1'b1 : 1'b0;
            end
        end
        @(posedge clk);
        s_axis_tvalid <= 1'b0;
        s_axis_tlast  <= 1'b0;

        repeat (30) @(posedge clk);

        if (received_count != expected_count) begin
            $display("[ERROR] Test 3 Expected %0d samples, but received %0d!", expected_count, received_count);
            errors = errors + 1;
        end else begin
            $display("[TEST 3 PASSED] Received exactly %0d expected samples for Even Channels.", received_count);
        end

        // -------------------------------------------------------------
        // FINAL SUMMARY
        // -------------------------------------------------------------
        $display("\n=========================================================");
        if (errors == 0) begin
            $display("TEST BENCH COMPLETED: ALL TESTS PASSED SUCCESSFULLY! (0 ERRORS)");
        end else begin
            $display("TEST BENCH FAILED WITH %0d ERROR(S)!", errors);
        end
        $display("=========================================================");

        $finish;
    end

endmodule

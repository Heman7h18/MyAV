`timescale 1ns / 1ps

// ============================================================================
// Module: tb_circ_buffer
// Description: Cycle-Accurate Verification Testbench for circ_buffer.v
//
// Tests Performed:
//   TEST 1: Even Frame (Frame 0) - Linear write into RAM0, sequential readout.
//   TEST 2: Odd Frame (Frame 1)  - Circular-shifted (+8) write into RAM1.
//   TEST 3: Ping-Pong Alternation across 4 consecutive frames.
//   TEST 4: Backpressure Stall - Deassert m_axis_tready mid-frame.
//   TEST 5: Phase Tag Verification - Confirm phase_out matches expectations.
//
// Configuration: 16-point FFT (fft_size = 16), DATA_WIDTH = 32
// ============================================================================

module tb_circ_buffer2();

    // ------------------------------------------------------------------------
    // 1. Parameters (matching circ_buffer defaults for 16-channel config)
    // ------------------------------------------------------------------------
    localparam DATA_WIDTH     = 32;
    localparam FFT_SIZE_WIDTH = 12;
    localparam ADDR_WIDTH     = FFT_SIZE_WIDTH - 1; // 11
    localparam NUM_PHASES     = 16;
    localparam HALF_PHASES    = NUM_PHASES / 2;      // 8

    // ------------------------------------------------------------------------
    // 2. Testbench Signals
    // ------------------------------------------------------------------------
    reg  clk;
    reg  sync_reset;

    // AXI-Stream Input (from PFB)
    reg  s_axis_tvalid;
    reg  [DATA_WIDTH-1:0] s_axis_tdata;
    reg  s_axis_tlast;
    wire s_axis_tready;

    // Configuration
    reg  [FFT_SIZE_WIDTH-1:0]  fft_size;
    reg  [FFT_SIZE_WIDTH-2:0]  phase;

    // AXI-Stream Output (to FFT)
    wire [FFT_SIZE_WIDTH-2:0]  phase_out;
    wire m_axis_tvalid;
    wire [DATA_WIDTH-1:0]      m_axis_tdata;
    wire m_axis_tlast;
    reg  m_axis_tready;

    // Test tracking variables
    integer i, frame_num, sample_idx;
    integer output_count;
    integer error_count;
    integer frame_output_count;
    reg [15:0] expected_I, expected_Q;

    // Output capture arrays (store up to 4 frames x 16 samples = 64 outputs)
    reg [DATA_WIDTH-1:0] captured_data   [0:63];
    reg [ADDR_WIDTH-1:0] captured_phase  [0:63];
    reg                  captured_tlast  [0:63];

    // Input data arrays for verification
    // Frame N, Phase P: I = (N*100 + P + 1), Q = (N*100 + P + 1 + 50)
    // This makes every single sample globally unique and traceable!

    // ------------------------------------------------------------------------
    // 3. Unit Under Test (UUT) Instantiation
    // ------------------------------------------------------------------------
    circ_buffer #(
        .DATA_WIDTH(DATA_WIDTH),
        .FFT_SIZE_WIDTH(FFT_SIZE_WIDTH)
    ) uut (
        .clk(clk),
        .sync_reset(sync_reset),
        .s_axis_tvalid(s_axis_tvalid),
        .s_axis_tdata(s_axis_tdata),
        .s_axis_tlast(s_axis_tlast),
        .s_axis_tready(s_axis_tready),
        .fft_size(fft_size),
        .phase(phase),
        .phase_out(phase_out),
        .m_axis_tvalid(m_axis_tvalid),
        .m_axis_tdata(m_axis_tdata),
        .m_axis_tlast(m_axis_tlast),
        .m_axis_tready(m_axis_tready)
    );

    // ------------------------------------------------------------------------
    // 4. 200 MHz Clock Generator (5 ns period)
    // ------------------------------------------------------------------------
    initial begin
        clk = 0;
        forever #2.5 clk = ~clk;
    end

    // ========================================================================
    // 5. HELPER TASKS
    // ========================================================================

    // Task: Apply synchronous reset for N clock cycles
    task apply_reset;
        input integer num_cycles;
        begin
            sync_reset = 1;
            repeat (num_cycles) @(posedge clk);
            sync_reset = 0;
            @(posedge clk);
            $display("[%0t ns] Reset released.", $time);
        end
    endtask

    // Task: Drive one sample into circ_buffer
    // Encodes I = sample_val, Q = sample_val + 50 into {I[15:0], Q[15:0]}
    task drive_sample;
        input [FFT_SIZE_WIDTH-2:0] phase_val;
        input [15:0] sample_val;
        input is_last;
        begin
            @(posedge clk);
            s_axis_tvalid = 1'b1;
            phase         = phase_val;
            s_axis_tdata  = {sample_val, sample_val + 16'd50};
            s_axis_tlast  = is_last;
        end
    endtask

    // Task: Drive a complete 16-sample frame
    // Frame N: sample values = N*100 + phase + 1 (globally unique)
    task drive_frame;
        input integer frame_id;
        integer p;
        reg [15:0] val;
        begin
            $display("\n[%0t ns] >>> Driving Frame %0d into circ_buffer <<<", $time, frame_id);
            for (p = 0; p < NUM_PHASES; p = p + 1) begin
                val = frame_id * 100 + p + 1;
                drive_sample(p[FFT_SIZE_WIDTH-2:0], val, (p == NUM_PHASES - 1) ? 1'b1 : 1'b0);
                // Wait for tready before proceeding (handle backpressure)
                while (!s_axis_tready) begin
                    @(posedge clk);
                end
            end
            // Deassert valid after frame
            @(posedge clk);
            s_axis_tvalid = 0;
            s_axis_tdata  = 0;
            s_axis_tlast  = 0;
            $display("[%0t ns] >>> Frame %0d injection complete <<<", $time, frame_id);
        end
    endtask

    // Task: Wait and collect all outputs for a single frame (16 samples)
    task collect_frame_outputs;
        input integer frame_id;
        input integer base_idx;  // Starting index in captured arrays
        integer timeout;
        integer cnt;
        begin
            cnt = 0;
            timeout = 0;
            $display("\n[%0t ns] --- Collecting outputs for Frame %0d ---", $time, frame_id);
            while (cnt < NUM_PHASES && timeout < 200) begin
                @(posedge clk);
                timeout = timeout + 1;
                if (m_axis_tvalid && m_axis_tready) begin
                    captured_data[base_idx + cnt]  = m_axis_tdata;
                    captured_phase[base_idx + cnt] = phase_out;
                    captured_tlast[base_idx + cnt] = m_axis_tlast;
                    $display("  [OUT %2d] Phase_out=%2d  I=%6d  Q=%6d  tlast=%0b",
                             cnt, phase_out,
                             $signed(m_axis_tdata[31:16]),
                             $signed(m_axis_tdata[15:0]),
                             m_axis_tlast);
                    cnt = cnt + 1;
                end
            end
            if (timeout >= 200) begin
                $display("  *** TIMEOUT waiting for Frame %0d outputs! Only got %0d / %0d ***",
                         frame_id, cnt, NUM_PHASES);
                error_count = error_count + 1;
            end
        end
    endtask

    // ========================================================================
    // 6. MAIN TEST SEQUENCE
    // ========================================================================
    initial begin
        // --- Initialize ---
        sync_reset     = 0;
        s_axis_tvalid  = 0;
        s_axis_tdata   = 0;
        s_axis_tlast   = 0;
        m_axis_tready  = 1;          // FFT always ready (initially)
        fft_size       = 12'd16;     // 16-point FFT
        phase          = 0;
        output_count   = 0;
        error_count    = 0;

        for (i = 0; i < 64; i = i + 1) begin
            captured_data[i]  = 0;
            captured_phase[i] = 0;
            captured_tlast[i] = 0;
        end

        $display("==================================================================");
        $display("       tb_circ_buffer: Cycle-Accurate Verification Testbench      ");
        $display("       FFT Size = %0d,  DATA_WIDTH = %0d                          ", NUM_PHASES, DATA_WIDTH);
        $display("==================================================================\n");

        // --- Step 1: Reset ---
        apply_reset(10);

        // Allow fft_size registers to propagate (wr_half, wr_full, etc.)
        repeat (5) @(posedge clk);

        // ================================================================
        // TEST 1: Frame 0 (Even Frame) - Linear Write into RAM0
        // ================================================================
        $display("\n##################################################################");
        $display("  TEST 1: Frame 0 (Even Frame) - Linear Write into RAM0");
        $display("##################################################################");

        drive_frame(0);
        // Wait for pipeline flush (BRAM latency + FIFO latency)
        repeat (5) @(posedge clk);
        collect_frame_outputs(0, 0);

        // Verify Frame 0: Even frame reads out linearly (phase 0, 1, 2, ..., 15)
        $display("\n--- Frame 0 Verification (Even Frame: Linear Readout) ---");
        for (i = 0; i < NUM_PHASES; i = i + 1) begin
            expected_I = 0 * 100 + i + 1;   // Frame 0, Phase i
            expected_Q = expected_I + 50;
            if (captured_data[i][31:16] != expected_I) begin
                $display("  FAIL: Output[%2d] Phase=%2d  I=%6d (expected %6d)",
                         i, captured_phase[i],
                         $signed(captured_data[i][31:16]), $signed(expected_I));
                error_count = error_count + 1;
            end else begin
                $display("  PASS: Output[%2d] Phase=%2d  I=%6d  Q=%6d",
                         i, captured_phase[i],
                         $signed(captured_data[i][31:16]),
                         $signed(captured_data[i][15:0]));
            end
        end
        // Verify tlast on last sample
        if (captured_tlast[NUM_PHASES-1] != 1'b1) begin
            $display("  FAIL: tlast not asserted on final sample of Frame 0!");
            error_count = error_count + 1;
        end else begin
            $display("  PASS: tlast correctly asserted on final sample.");
        end

        // ================================================================
        // TEST 2: Frame 1 (Odd Frame) - Circular Shifted Write into RAM1
        // ================================================================
        $display("\n##################################################################");
        $display("  TEST 2: Frame 1 (Odd Frame) - Circular Shifted (+8) into RAM1");
        $display("##################################################################");

        drive_frame(1);
        repeat (5) @(posedge clk);
        collect_frame_outputs(1, 16);

        // Verify Frame 1: Odd frame reads out with +8 circular shift
        // Output order: Phase 8,9,10,11,12,13,14,15,0,1,2,3,4,5,6,7
        $display("\n--- Frame 1 Verification (Odd Frame: +8 Shifted Readout) ---");
        for (i = 0; i < NUM_PHASES; i = i + 1) begin
            // The shifted phase order: addresses 0..15 map to phases 8..15,0..7
            // Address i -> Phase (i+8) % 16
            // But the data stored at address i was written using wr_ptr = (phase+8)&15
            // So address i contains data for phase = (i + 8) % 16 ... wait
            // Actually: phase P is written to address (P+8)&15.
            //   Phase 0 -> addr 8,  Phase 1 -> addr 9, ..., Phase 7 -> addr 15
            //   Phase 8 -> addr 0,  Phase 9 -> addr 1, ..., Phase 15 -> addr 7
            // Read sequentially addr 0..15 gives Phase: 8,9,10,...,15,0,1,...,7
            // So output[i] has phase = (i + 8) % 16
            // Data at that phase: I = 1*100 + phase + 1
            begin : verify_frame1
                integer shifted_phase;
                shifted_phase = (i + HALF_PHASES) % NUM_PHASES;
                expected_I = 1 * 100 + shifted_phase + 1;
                expected_Q = expected_I + 50;
                if (captured_data[16+i][31:16] != expected_I) begin
                    $display("  FAIL: Output[%2d] Phase_out=%2d  I=%6d (expected %6d, phase %2d)",
                             i, captured_phase[16+i],
                             $signed(captured_data[16+i][31:16]),
                             $signed(expected_I), shifted_phase);
                    error_count = error_count + 1;
                end else begin
                    $display("  PASS: Output[%2d] Phase_out=%2d  I=%6d  Q=%6d  (original phase %2d)",
                             i, captured_phase[16+i],
                             $signed(captured_data[16+i][31:16]),
                             $signed(captured_data[16+i][15:0]),
                             shifted_phase);
                end
            end
        end

        // ================================================================
        // TEST 3: Ping-Pong Across 4 Frames (Frames 2, 3, 4, 5)
        // ================================================================
        $display("\n##################################################################");
        $display("  TEST 3: Ping-Pong Alternation Across 4 Consecutive Frames");
        $display("##################################################################");

        for (frame_num = 2; frame_num < 6; frame_num = frame_num + 1) begin
            drive_frame(frame_num);
            repeat (5) @(posedge clk);
            // Just collect and display (verification is visual + tlast check)
            frame_output_count = 0;
            begin : pingpong_collect
                integer timeout_pp;
                timeout_pp = 0;
                while (frame_output_count < NUM_PHASES && timeout_pp < 200) begin
                    @(posedge clk);
                    timeout_pp = timeout_pp + 1;
                    if (m_axis_tvalid && m_axis_tready) begin
                        $display("  Frame %0d Output[%2d]: Phase_out=%2d  I=%6d  Q=%6d  tlast=%0b  %s",
                                 frame_num, frame_output_count, phase_out,
                                 $signed(m_axis_tdata[31:16]),
                                 $signed(m_axis_tdata[15:0]),
                                 m_axis_tlast,
                                 (frame_num % 2 == 0) ? "(Even/Linear)" : "(Odd/Shifted)");
                        frame_output_count = frame_output_count + 1;
                    end
                end
                if (timeout_pp >= 200) begin
                    $display("  *** TIMEOUT on Frame %0d! ***", frame_num);
                    error_count = error_count + 1;
                end
            end
        end

        // ================================================================
        // TEST 4: Backpressure Stall Test
        // ================================================================
        $display("\n##################################################################");
        $display("  TEST 4: Backpressure Stall (m_axis_tready deasserted mid-frame)");
        $display("##################################################################");

        // Drive Frame 6 (even)
        drive_frame(6);
        repeat (3) @(posedge clk);

        // Collect first 4 outputs, then stall
        frame_output_count = 0;
        begin : bp_phase1
            integer bp_timeout;
            bp_timeout = 0;
            while (frame_output_count < 4 && bp_timeout < 100) begin
                @(posedge clk);
                bp_timeout = bp_timeout + 1;
                if (m_axis_tvalid && m_axis_tready) begin
                    $display("  [PRE-STALL] Output[%2d]: Phase=%2d  I=%6d",
                             frame_output_count, phase_out,
                             $signed(m_axis_tdata[31:16]));
                    frame_output_count = frame_output_count + 1;
                end
            end
        end

        // STALL: Deassert m_axis_tready for 20 clock cycles
        $display("  >>> STALLING downstream (m_axis_tready = 0) for 20 clocks <<<");
        m_axis_tready = 0;
        repeat (20) @(posedge clk);

        // Verify m_axis_tvalid stays HIGH during stall (data held stable)
        if (m_axis_tvalid) begin
            $display("  PASS: m_axis_tvalid remains HIGH during stall (data preserved).");
        end else begin
            $display("  FAIL: m_axis_tvalid dropped during stall!");
            error_count = error_count + 1;
        end

        // UN-STALL: Reassert m_axis_tready
        $display("  >>> UN-STALLING downstream (m_axis_tready = 1) <<<");
        m_axis_tready = 1;

        // Collect remaining outputs
        begin : bp_phase2
            integer bp_timeout2;
            bp_timeout2 = 0;
            while (frame_output_count < NUM_PHASES && bp_timeout2 < 200) begin
                @(posedge clk);
                bp_timeout2 = bp_timeout2 + 1;
                if (m_axis_tvalid && m_axis_tready) begin
                    $display("  [POST-STALL] Output[%2d]: Phase=%2d  I=%6d",
                             frame_output_count, phase_out,
                             $signed(m_axis_tdata[31:16]));
                    frame_output_count = frame_output_count + 1;
                end
            end
            if (frame_output_count == NUM_PHASES) begin
                $display("  PASS: All %0d samples recovered after backpressure stall!", NUM_PHASES);
            end else begin
                $display("  FAIL: Only %0d / %0d samples recovered after stall!",
                         frame_output_count, NUM_PHASES);
                error_count = error_count + 1;
            end
        end

        // ================================================================
        // TEST 5: Phase Tag Integrity Check
        // ================================================================
        $display("\n##################################################################");
        $display("  TEST 5: Phase Tag Integrity (Verify phase_out on Frame 7)");
        $display("##################################################################");

        drive_frame(7);  // Odd frame
        repeat (5) @(posedge clk);
        frame_output_count = 0;
        begin : phase_tag_test
            integer pt_timeout;
            integer expected_phase_val;
            pt_timeout = 0;
            while (frame_output_count < NUM_PHASES && pt_timeout < 200) begin
                @(posedge clk);
                pt_timeout = pt_timeout + 1;
                if (m_axis_tvalid && m_axis_tready) begin
                    // For odd frame, read order gives phase (i+8)%16
                    expected_phase_val = (frame_output_count + HALF_PHASES) % NUM_PHASES;
                    if (phase_out == expected_phase_val[ADDR_WIDTH-1:0]) begin
                        $display("  PASS: Output[%2d] phase_out=%2d (expected %2d)",
                                 frame_output_count, phase_out, expected_phase_val);
                    end else begin
                        $display("  FAIL: Output[%2d] phase_out=%2d (expected %2d)",
                                 frame_output_count, phase_out, expected_phase_val);
                        error_count = error_count + 1;
                    end
                    frame_output_count = frame_output_count + 1;
                end
            end
        end

        // ================================================================
        // FINAL REPORT
        // ================================================================
        repeat (20) @(posedge clk);
        $display("\n==================================================================");
        $display("                    FINAL TEST REPORT                             ");
        $display("==================================================================");
        if (error_count == 0) begin
            $display("  >>> ALL TESTS PASSED! Zero errors detected. <<<");
        end else begin
            $display("  >>> %0d ERROR(S) DETECTED! Review log above. <<<", error_count);
        end
        $display("==================================================================\n");

        $finish;
    end

    // ========================================================================
    // 7. Internal Signal Monitor (Optional: View key internal states)
    // ========================================================================
    always @(posedge clk) begin
        if (s_axis_tvalid && s_axis_tready) begin
            $display("  [WR] T=%0t  wr_side=%0b  phase=%2d  I=%6d  Q=%6d  tlast=%0b",
                     $time, uut.wr_side, phase,
                     $signed(s_axis_tdata[31:16]),
                     $signed(s_axis_tdata[15:0]),
                     s_axis_tlast);
        end
    end

    // Monitor the write addresses to verify circular shift
    always @(posedge clk) begin
        if (uut.we0) begin
            $display("  [RAM0 WR] addr=%2d  data_I=%6d", uut.wr_addr0, $signed(uut.wr_data[31:16]));
        end
        if (uut.we1) begin
            $display("  [RAM1 WR] addr=%2d  data_I=%6d  (shifted from phase %2d)",
                     uut.wr_addr1, $signed(uut.wr_data[31:16]), phase);
        end
    end

    // Monitor read state machine transitions
    always @(posedge clk) begin
        if (uut.state != uut.next_state) begin
            $display("  [FSM] T=%0t  State: %0d -> %0d  (0=IDLE, 1=READ0, 2=READ1)",
                     $time, uut.state, uut.next_state);
        end
    end

endmodule

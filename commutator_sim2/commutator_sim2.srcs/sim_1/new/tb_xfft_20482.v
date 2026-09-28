`timescale 1ns / 1ps
// =============================================================================
// Testbench: tb_xfft_2048
// Target:    xfft_16 — 16-point FFT IP for 1:16 PFB Channelizer
//
// IP Configuration (from xfft_16.xci):
//   - C_NFFT_MAX        = 4     -> max 2^4 = 16 point
//   - C_HAS_NFFT        = 1     -> Runtime Configurable (matches theseus-cores)
//   - C_S_AXIS_CONFIG_TDATA_WIDTH = 16 bits
//   - C_M_AXIS_DATA_TDATA_WIDTH   = 32 bits
//   - C_M_AXIS_DATA_TUSER_WIDTH   = 16 bits
//   - Block Floating Point, Convergent Rounding
//
// Config Word Format (s_axis_config_tdata[15:0]):
//   bits [4:0]  = NFFT field  (value 4 -> 2^4 = 16-point FFT)
//   bit  [8]    = FWD_INV     (1 = Forward FFT, 0 = Inverse FFT)
//   -> 16'h0104 for Forward 16-point FFT
//
// tuser Output Layout (m_axis_data_tuser[15:0]):
//   bits [3:0]  = XK_INDEX   (bin number 0..15)
//   bits [12:8] = BLK_EXP    (block floating point exponent, 5 bits)
//
// Test 1 — Dirac Impulse:
//   Input[0] = 1000+j0,  Input[1..15] = 0+j0
//   Expected: All 16 bins = constant 1000+j0  (FFT of delta = flat spectrum)
//
// Test 2 — All-Ones Frame:
//   Input[0..15] = 1+j0
//   Expected: Bin[0] = 16+j0 (DC energy), Bins[1..15] = 0+j0
// =============================================================================

module tb_xfft_20482;

    // =========================================================================
    // Signal Declarations
    // =========================================================================
    reg aclk;
    reg aresetn;

    // Config Slave (16-bit, C_HAS_NFFT=1, C_NFFT_MAX=4)
    reg  [15:0] s_axis_config_tdata;
    reg         s_axis_config_tvalid;
    wire        s_axis_config_tready;

    // Data Slave (Input: 32-bit complex, {Imag[31:16], Real[15:0]})
    reg  [31:0] s_axis_data_tdata;
    reg         s_axis_data_tvalid;
    reg         s_axis_data_tlast;
    wire        s_axis_data_tready;

    // Data Master (Output: 32-bit complex, 16-bit tuser)
    wire [31:0] m_axis_data_tdata;
    wire [15:0] m_axis_data_tuser;
    wire        m_axis_data_tvalid;
    wire        m_axis_data_tlast;
    reg         m_axis_data_tready;

    // Status Master
    wire [7:0]  m_axis_status_tdata;
    wire        m_axis_status_tvalid;
    reg         m_axis_status_tready;

    // Event signals
    wire event_frame_started;
    wire event_tlast_unexpected;
    wire event_tlast_missing;

    // =========================================================================
    // DUT: xfft_16
    // =========================================================================
    xfft_16 uut (
        .aclk                    (aclk),
        .aresetn                 (aresetn),

        .s_axis_config_tdata     (s_axis_config_tdata),
        .s_axis_config_tvalid    (s_axis_config_tvalid),
        .s_axis_config_tready    (s_axis_config_tready),

        .s_axis_data_tdata       (s_axis_data_tdata),
        .s_axis_data_tvalid      (s_axis_data_tvalid),
        .s_axis_data_tlast       (s_axis_data_tlast),
        .s_axis_data_tready      (s_axis_data_tready),

        .m_axis_data_tdata       (m_axis_data_tdata),
        .m_axis_data_tuser       (m_axis_data_tuser),
        .m_axis_data_tvalid      (m_axis_data_tvalid),
        .m_axis_data_tready      (m_axis_data_tready),
        .m_axis_data_tlast       (m_axis_data_tlast),

        .m_axis_status_tdata     (m_axis_status_tdata),
        .m_axis_status_tvalid    (m_axis_status_tvalid),
        .m_axis_status_tready    (m_axis_status_tready),

        .event_frame_started     (event_frame_started),
        .event_tlast_unexpected  (event_tlast_unexpected),
        .event_tlast_missing     (event_tlast_missing)
    );

    // =========================================================================
    // Clock: 200 MHz (5 ns half-period) — matches USRP clock domain
    // =========================================================================
    initial aclk = 0;
    always #5 aclk = ~aclk;

    // =========================================================================
    // Helpers
    // =========================================================================
    integer i;
    integer output_count;
    integer test_num;

    // Send one AXI-Stream config beat (blocking, waits for handshake)
    task send_config;
        input [15:0] cfg;
        begin
            @(posedge aclk); #1;
            s_axis_config_tdata  = cfg;
            s_axis_config_tvalid = 1;
            // Wait for core to accept
            while (s_axis_config_tready == 1'b0) @(posedge aclk);
            @(posedge aclk); #1;
            s_axis_config_tvalid = 0;
        end
    endtask

    // Send one data sample (blocking, waits for tready)
    task send_sample;
        input [31:0] data;
        input        tlast;
        begin
            @(posedge aclk); #1;
            s_axis_data_tdata  = data;
            s_axis_data_tlast  = tlast;
            s_axis_data_tvalid = 1;
            while (s_axis_data_tready == 1'b0) @(posedge aclk);
            @(posedge aclk); #1;
            s_axis_data_tvalid = 0;
            s_axis_data_tlast  = 0;
        end
    endtask

    // =========================================================================
    // Stimulus
    // =========================================================================
    initial begin
        // Init
        aresetn              = 0;
        s_axis_config_tvalid = 0;
        s_axis_config_tdata  = 0;
        s_axis_data_tvalid   = 0;
        s_axis_data_tdata    = 0;
        s_axis_data_tlast    = 0;
        m_axis_data_tready   = 1;
        m_axis_status_tready = 1;
        output_count         = 0;
        test_num             = 0;

        // -------------------------------------------------------
        // Reset: ARESETn must be LOW for minimum 2 clock cycles
        // -------------------------------------------------------
        repeat(10) @(posedge aclk);
        aresetn = 1;
        repeat(5)  @(posedge aclk);

        // =======================================================
        // CONFIG: 16'h0104
        //   bits[4:0] = 5'd4  -> NFFT=4  -> 2^4=16 point FFT
        //   bit [8]   = 1     -> FWD_INV = 1 (Forward FFT)
        //   Matches theseus-cores chan_top: {11'd0, nfft} + FWD bit
        // =======================================================
        $display("=== Sending FFT Config: 16'h0104 (FWD, NFFT=4, 16-pt) ===");
        send_config(16'h0104);
        repeat(5) @(posedge aclk);

        // =======================================================
        // TEST 1: DIRAC IMPULSE
        //   x[0]=1000, x[1..15]=0
        //   Expected Output: X[k]=1000 for ALL k (flat spectrum)
        // =======================================================
        test_num = 1;
        $display("\n=== TEST 1: Dirac Impulse — Expecting flat output (Real=1000 all bins) ===");
        for (i = 0; i < 16; i = i + 1) begin
            if (i == 0)
                send_sample({16'd0, 16'd1000}, (i==15));  // {Imag, Real}
            else
                send_sample(32'd0, (i==15));
        end

        // Wait for all 16 output bins
        wait (output_count == 16);
        repeat(5) @(posedge aclk);

        // =======================================================
        // TEST 2: ALL-ONES FRAME
        //   x[0..15]=1+j0  (constant DC signal)
        //   Expected: X[0]=16, X[1..15]=0  (energy at DC bin only)
        // =======================================================
        test_num = 2;
        output_count = 0;
        $display("\n=== TEST 2: All-Ones — Expecting DC only (bin 0 = 16, rest = 0) ===");

        // Re-send config to start a fresh frame
        send_config(16'h0104);
        repeat(5) @(posedge aclk);

        for (i = 0; i < 16; i = i + 1)
            send_sample({16'd0, 16'd1}, (i==15));  // Real=1, Imag=0

        wait (output_count == 32);  // 16 from T1 + 16 from T2
        repeat(5) @(posedge aclk);

        // =======================================================
        // DONE
        // =======================================================
        $display("\n=== All Tests Complete. Total bins captured: %0d ===", output_count);
        $finish;
    end

    // =========================================================================
    // Output Monitor — fires on every valid output beat
    // =========================================================================
    always @(posedge aclk) begin
        if (m_axis_data_tvalid && m_axis_data_tready) begin
            output_count = output_count + 1;
            $display("[T%0d][TIME %0t ns] bin[%2d]  tdata=0x%08h  Real=%6d  Imag=%6d  blk_exp=%2d  tlast=%b",
                test_num,
                $time,
                m_axis_data_tuser[3:0],       // XK_INDEX = bin number 0..15
                m_axis_data_tdata,
                $signed(m_axis_data_tdata[15:0]),   // Real
                $signed(m_axis_data_tdata[31:16]),  // Imag
                m_axis_data_tuser[12:8],       // BLK_EXP
                m_axis_data_tlast);
        end
    end

    // =========================================================================
    // Error Monitor — watch for AXI framing violations
    // =========================================================================
    always @(posedge aclk) begin
        if (event_tlast_unexpected)
            $display("[ERROR @ %0t ns] event_tlast_unexpected!", $time);
        if (event_tlast_missing)
            $display("[ERROR @ %0t ns] event_tlast_missing!", $time);
    end

    // Safety timeout — prevent infinite hang
    initial begin
        #2000000;
        $display("[TIMEOUT] Simulation exceeded 2ms — check stimulus/handshaking");
        $finish;
    end

endmodule

`timescale 1ns / 1ps

// ============================================================================
// Module: tb_pfb
// Description: Complete Multi-Channel Testbench for PFB (pfb_2048Mmax_16iw_16ow_32tps)
// 
// Features:
// 1. Simulates ROM-to-RAM coefficient copy bootup sequence (65,536 cycles).
// 2. Simulates realistic Commutator output: multi-channel streaming across all 16 phases.
// 3. Assigns unique non-zero IQ data to each of the 16 channels.
// 4. Logs all filtered outputs and phase tags to console.
// ============================================================================

module tb_pfb_unzipped2();

    // ------------------------------------------------------------------------
    // 1. Testbench Signals
    // ------------------------------------------------------------------------
    reg clk;
    reg sync_reset;
    reg [11:0] num_phases;
    reg [10:0] phase;
    
    // Data Input Port (from Commutator)
    reg s_axis_tvalid;
    reg [31:0] s_axis_tdata;
    reg s_axis_tlast;
    wire s_axis_tready;
    
    // Reload Port (Tied off - using pre-programmed ROM coefficients)
    reg s_axis_reload_tvalid;
    reg [31:0] s_axis_reload_tdata;
    reg s_axis_reload_tlast;
    wire s_axis_reload_tready;
    
    // Data Output Port (to FFT stage)
    wire [10:0] phase_out;
    wire m_axis_tvalid;
    wire [31:0] m_axis_tdata;
    wire m_axis_tlast;
    reg m_axis_tready;

    integer sample_idx;
    integer curr_phase;
    integer frame_cnt;

    // ------------------------------------------------------------------------
    // 2. Unit Under Test (UUT) Instantiation
    // ------------------------------------------------------------------------
    pfb_2048Mmax_16iw_16ow_32tps uut (
        .clk(clk), 
        .sync_reset(sync_reset), 
        
        .num_phases(num_phases),
        .phase(phase),

        .s_axis_tvalid(s_axis_tvalid), 
        .s_axis_tdata(s_axis_tdata), 
        .s_axis_tlast(s_axis_tlast), 
        .s_axis_tready(s_axis_tready), 
        
        .s_axis_reload_tvalid(s_axis_reload_tvalid), 
        .s_axis_reload_tdata(s_axis_reload_tdata), 
        .s_axis_reload_tlast(s_axis_reload_tlast), 
        .s_axis_reload_tready(s_axis_reload_tready), 
        
        .phase_out(phase_out),
        .m_axis_tvalid(m_axis_tvalid), 
        .m_axis_tdata(m_axis_tdata), 
        .m_axis_tlast(m_axis_tlast), 
        .m_axis_tready(m_axis_tready)
    );

    // ------------------------------------------------------------------------
    // 3. 200 MHz Clock Generator (5 ns period)
    // ------------------------------------------------------------------------
    initial begin
        clk = 0;
        forever #2.5 clk = ~clk;
    end

    // ------------------------------------------------------------------------
    // 4. Test Stimulus Sequence
    // ------------------------------------------------------------------------
    initial begin
        // --- Step A: Initial Conditions ---
        sync_reset = 1;
        num_phases = 12'd16;    // 16 channels configured
        phase = 11'd0;
        s_axis_tvalid = 0;
        s_axis_tdata = 32'd0;
        s_axis_tlast = 0;
        
        // Reload port tied off (we use ROM default coefficients)
        s_axis_reload_tvalid = 0;
        s_axis_reload_tdata = 32'd0;
        s_axis_reload_tlast = 0;
        
        m_axis_tready = 1;      // Downstream FFT ready to accept data

        // --- Step B: Reset Pulse ---
        #100;
        sync_reset = 0;
        
        $display("------------------------------------------------------------------");
        $display("[%0t ns] Reset released. PFB bootup sequence starting...", $time);
        $display("Waiting 66,000 clock cycles for mem_ctrl to copy ROM taps into RAMs...");
        $display("------------------------------------------------------------------");

        // --- Step C: Wait for Coefficient Memory Initialization ---
        repeat (66000) @(posedge clk);
        
        $display("[%0t ns] Coefficient initialization complete!", $time);
        $display("Starting multi-channel streaming across all 16 phases...");

        // --- Step D: Inject Multi-Channel Stream (32 Full Frames = 512 samples) ---
        // Each channel (Phase 0 to 15) gets a unique non-zero IQ value
        for (sample_idx = 0; sample_idx < 512; sample_idx = sample_idx + 1) begin
            @(posedge clk);
            s_axis_tvalid = 1;
            curr_phase = sample_idx % 16;
            phase = curr_phase[10:0]; // Phase tag 0..15
            
            // Assign unique signed I and Q values for each phase:
            // I = (phase + 1) * 1000,  Q = (phase + 1) * 500
            // Example: Phase 0 -> I=1000, Q=500  (32'h03E801F4)
            //          Phase 1 -> I=2000, Q=1000 (32'h07D003E8)
            s_axis_tdata[31:16] = (curr_phase + 1) * 1000; // Real (I)
            s_axis_tdata[15:0]  = (curr_phase + 1) * 500;  // Imag (Q)
            
            // Assert tlast on Phase 15 (last channel of each frame)
            if (curr_phase == 15) begin
                s_axis_tlast = 1;
            end else begin
                s_axis_tlast = 0;
            end
        end

        // --- Step E: Stop Input Stream ---
        @(posedge clk);
        s_axis_tvalid = 0;
        s_axis_tdata = 0;
        s_axis_tlast = 0;

        $display("[%0t ns] 512 multi-channel samples sent. Draining DSP pipeline...", $time);
        
        // Wait 100 cycles to observe all outputs emerging from the pipeline
        repeat (100) @(posedge clk);
        
        $display("------------------------------------------------------------------");
        $display("[%0t ns] PFB Simulation Finished Successfully.", $time);
        $display("------------------------------------------------------------------");
        $finish;
    end
    
    // ------------------------------------------------------------------------
    // 5. Real-Time Output Monitor
    // ------------------------------------------------------------------------
    always @(posedge clk) begin
        if (m_axis_tvalid && m_axis_tready) begin
            $display("[%0t ns] PFB OUT | Phase: %2d | Real (I): %6d | Imag (Q): %6d | tlast: %b", 
                     $time, 
                     phase_out,
                     $signed(m_axis_tdata[31:16]), // Upper 16 bits = Filtered I
                     $signed(m_axis_tdata[15:0]),  // Lower 16 bits = Filtered Q
                     m_axis_tlast);
        end
    end

endmodule

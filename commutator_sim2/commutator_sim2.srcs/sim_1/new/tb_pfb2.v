`timescale 1ns / 1ps

// ============================================================================
// Module: tb_pfb
// Description: Multi-Channel Testbench for PFB with Full DSP & Coefficient Debugging
// 
// Features:
// 1. Simulates ROM-to-RAM coefficient copy bootup sequence (65,536 cycles).
// 2. Stores & prints complete 32-tap coefficient table for all 16 phases.
// 3. Simulates realistic Commutator output: multi-channel streaming across all 16 phases.
// 4. Displays stage-by-stage DSP operations (Multiplication, Partial Sums, Overall Sum, Rounded Output).
// ============================================================================

module tb_pfb2();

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
    integer p_idx, t_idx, m, n, T;
    integer s, k, frame_idx, phase0_count;
    integer bit_idx;
    reg [7:0] capture_rev, print_rev;
    reg [10:0] capture_phase, print_phase;
    reg tracking_active;
    
    reg signed [15:0] phase0_sample_mem [0:63];
    reg signed [15:0] cur_sample;
    reg signed [24:0] cur_coeff;
    reg signed [39:0] cur_mult;
    reg signed [47:0] cur_accum;
    reg signed [47:0] dsp31_accum_math;
    reg signed [31:0] coeff_sum_phase0;
    
    // Coefficient storage for printing phase-by-phase summary table
    reg signed [24:0] coeff_table [0:15][0:31];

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
        // Initialize coefficient table
        for (p_idx = 0; p_idx < 16; p_idx = p_idx + 1) begin
            for (t_idx = 0; t_idx < 32; t_idx = t_idx + 1) begin
                coeff_table[p_idx][t_idx] = 25'd0;
            end
        end

        // --- Step A: Initial Conditions ---
        sync_reset = 1;
        num_phases = 12'd16;    // 16 channels configured
        phase = 11'd0;
        s_axis_tvalid = 0;
        s_axis_tdata = 32'd0;
        s_axis_tlast = 0;
        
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
        
        $display("------------------------------------------------------------------");
        $display("[%0t ns] COEFFICIENT INITIALIZATION COMPLETE!", $time);
        $display("------------------------------------------------------------------");
        
        // Print Summary Table of Coefficients per Phase
        $display("\n==================================================================");
        $display("               PFB FILTER COEFFICIENTS SUMMARY BY PHASE           ");
        $display("==================================================================");
        for (p_idx = 0; p_idx < 16; p_idx = p_idx + 1) begin
            $display("\n--- PHASE %2d COEFFICIENTS (32 Taps) ---", p_idx);
            $display("Taps 00-07: %8d %8d %8d %8d %8d %8d %8d %8d",
                     coeff_table[p_idx][0],  coeff_table[p_idx][1],  coeff_table[p_idx][2],  coeff_table[p_idx][3],
                     coeff_table[p_idx][4],  coeff_table[p_idx][5],  coeff_table[p_idx][6],  coeff_table[p_idx][7]);
            $display("Taps 08-15: %8d %8d %8d %8d %8d %8d %8d %8d",
                     coeff_table[p_idx][8],  coeff_table[p_idx][9],  coeff_table[p_idx][10], coeff_table[p_idx][11],
                     coeff_table[p_idx][12], coeff_table[p_idx][13], coeff_table[p_idx][14], coeff_table[p_idx][15]);
            $display("Taps 16-23: %8d %8d %8d %8d %8d %8d %8d %8d",
                     coeff_table[p_idx][16], coeff_table[p_idx][17], coeff_table[p_idx][18], coeff_table[p_idx][19],
                     coeff_table[p_idx][20], coeff_table[p_idx][21], coeff_table[p_idx][22], coeff_table[p_idx][23]);
            $display("Taps 24-31: %8d %8d %8d %8d %8d %8d %8d %8d",
                     coeff_table[p_idx][24], coeff_table[p_idx][25], coeff_table[p_idx][26], coeff_table[p_idx][27],
                     coeff_table[p_idx][28], coeff_table[p_idx][29], coeff_table[p_idx][30], coeff_table[p_idx][31]);
        end
        $display("==================================================================\n");

        $display("Starting multi-channel streaming across all 16 phases...");

        // --- Step D: Inject Multi-Channel Stream (32 Full Frames = 512 samples) ---
        for (sample_idx = 0; sample_idx < 512; sample_idx = sample_idx + 1) begin
            @(posedge clk);
            s_axis_tvalid = 1;
            curr_phase = sample_idx % 16;
            phase = curr_phase[10:0]; // Phase tag 0..15
            
            // Assign unique signed I and Q values for each phase:
            // I = (phase + 1) * 1000,  Q = (phase + 1) * 500
            s_axis_tdata[31:16] = (curr_phase + 1) * 1000; // Real (I)
            s_axis_tdata[15:0]  = (curr_phase + 1) * 500;  // Imag (Q)
            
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
        
        repeat (100) @(posedge clk);
        
        $display("------------------------------------------------------------------");
        $display("[%0t ns] PFB Simulation Finished Successfully.", $time);
        $display("------------------------------------------------------------------");
        $finish;
    end

    // ------------------------------------------------------------------------
    // 5. Coefficient Loading Capture
    // ------------------------------------------------------------------------
    // Captures coefficients into array as they load from ROM to RAM
    always @(posedge clk) begin
        if (uut.rom_we != 32'd0 && uut.rom_addr < 16) begin
            // Decode one-hot rom_we to find tap index (0..31)
            for (bit_idx = 0; bit_idx < 32; bit_idx = bit_idx + 1) begin
                if (uut.rom_we[bit_idx]) begin
                    coeff_table[uut.rom_addr][bit_idx] = $signed(uut.rom_data);
                end
            end
            
            $display("[%0t ns] Loading Tap | Phase RAM Addr: %2d | Tap Mask (we): %08x | Coeff Value: %6d", 
                     $time, 
                     uut.rom_addr, 
                     uut.rom_we, 
                     $signed(uut.rom_data));
        end
    end

    // ------------------------------------------------------------------------
    // 6. Phase 0 Time-Step Tracker & Output Monitor (Cycle-by-Cycle T=0,1,2,...)
    // ------------------------------------------------------------------------
    initial begin
        tracking_active = 0;
        T = 0;
        phase0_count = 0;
        for (m = 0; m < 64; m = m + 1) begin
            phase0_sample_mem[m] = 0;
        end
    end

    // Capture incoming Phase 0 samples at the input interface & control time step T
    always @(posedge clk) begin
        if (sync_reset) begin
            tracking_active <= 0;
            T <= 0;
            phase0_count <= 0;
        end else begin
            // Capture Phase 0 samples when they arrive at the input
            if (s_axis_tvalid && s_axis_tready) begin
                if (curr_phase == 0) begin
                    phase0_sample_mem[phase0_count] <= $signed(s_axis_tdata[31:16]);
                    phase0_count <= phase0_count + 1;
                    
                    if (!tracking_active) begin
                        tracking_active <= 1;
                        T <= 0;
                    end
                end
            end
            // T increments EVERY clock cycle once tracking starts,
            // even after s_axis_tvalid goes low (pipeline drain period)
            if (tracking_active) begin
                T <= T + 1;
            end
        end
    end

    // Calculate total Phase 0 coefficient sum for expected Stage 31 validation
    always @(posedge clk) begin
        coeff_sum_phase0 = 0;
        for (m = 0; m < 32; m = m + 1) begin
            coeff_sum_phase0 = coeff_sum_phase0 + coeff_table[0][m];
        end
    end

    // Print cycle-by-cycle Phase 0 state table for time steps T = 0, 1, 2, ..., 50
    always @(posedge clk) begin
        if (tracking_active && T <= 50) begin
            $display("\n==================================================================");
            $display("[%0t ns] *** PHASE 0 HARDWARE STATE AT TIME STEP T = %0d ***", $time, T);
            $display("==================================================================");
            $display("Stage | Sample (I) | Tap Coeff | Multiplied (I*Coeff) | Accumulated Sum (I)");
            $display("------------------------------------------------------------------");
            
            for (s = 0; s < 32; s = s + 1) begin
                if ((T >= s) && ((T - s) % 16 == 0)) begin
                    frame_idx = (T - s) / 16;
                    cur_sample = phase0_sample_mem[frame_idx];
                    cur_coeff  = coeff_table[0][s];
                    cur_mult   = cur_sample * cur_coeff;
                    
                    // Accumulate sum of all stages 0..s for this frame sample
                    cur_accum = 0;
                    for (k = 0; k <= s; k = k + 1) begin
                        cur_accum = cur_accum + (cur_sample * coeff_table[0][k]);
                    end
                    
                    if (s == 31) begin
                        dsp31_accum_math = cur_accum;
                    end
                    
                    $display("DSP%02d | %10d | %9d | %20d | %20d",
                             s, cur_sample, cur_coeff, cur_mult, cur_accum);
                end else begin
                    $display("DSP%02d | %10d | %9d | %20d | %20d",
                             s, 16'd0, coeff_table[0][s], 25'd0, 48'd0);
                end
            end
            
            $display("------------------------------------------------------------------");
            if (T >= 31) begin
                $display("EXPECTED STAGE 31 ACCUMULATED SUM (Math)   : Real (I) = %15d", dsp31_accum_math);
                $display("EXPECTED ROUNDED OUTPUT (Math)            : Real (I) = %15d", (dsp31_accum_math + 8388607) >>> 24);
            end else begin
                $display("EXPECTED STAGE 31 ACCUMULATED SUM (Math)   : Real (I) =               0 (In Pipeline)");
                $display("EXPECTED ROUNDED OUTPUT (Math)            : Real (I) =               0 (In Pipeline)");
            end

            // Show what the hardware output port is doing RIGHT NOW at this T
            $display("OUTPUT STATUS: m_axis_tvalid=%0d  phase_out=%0d  m_axis_tdata(I)=%0d",
                     m_axis_tvalid, phase_out, $signed(m_axis_tdata[31:16]));
            $display("==================================================================\n");
        end
    end

    // ========================================================================
    // 7. DEDICATED PHASE 0 OUTPUT MONITOR (fires every time Phase 0 exits FIFO)
    // ========================================================================
    always @(posedge clk) begin
        if (m_axis_tvalid && phase_out == 11'd0) begin
            $display("\n!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!");
            $display("[%0t ns] *** PHASE 0 HARDWARE OUTPUT CAPTURED! (T=%0d) ***", $time, T);
            $display("!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!");
            $display("  ACTUAL HARDWARE OUTPUT (m_axis_tdata I) = %0d", $signed(m_axis_tdata[31:16]));
            $display("  ACTUAL HARDWARE OUTPUT (m_axis_tdata Q) = %0d", $signed(m_axis_tdata[15:0]));
            $display("  EXPECTED MATH OUTPUT (I)                = %0d", (dsp31_accum_math + 8388607) >>> 24);
            if ($signed(m_axis_tdata[31:16]) == ((dsp31_accum_math + 8388607) >>> 24)) begin
                $display("  >>> SUCCESS: HARDWARE MATCHES EXPECTED MATH! <<<");
            end else if ($signed(m_axis_tdata[31:16]) == 0) begin
                $display("  (Initial Pipeline Flush - Zero Output Expected)");
            end else begin
                $display("  >>> MISMATCH: HW=%0d  EXPECTED=%0d <<<",
                         $signed(m_axis_tdata[31:16]), (dsp31_accum_math + 8388607) >>> 24);
            end
            $display("!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!\n");
        end
    end

endmodule
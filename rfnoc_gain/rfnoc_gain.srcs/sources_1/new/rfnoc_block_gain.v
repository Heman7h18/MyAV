module rfnoc_gain_block (
    input clk,
    input reset,

    // Settings Register Interface (Host -> FPGA)
    input set_stb,
    input [7:0] set_addr,
    input [31:0] set_data,

    // Input AXI-Stream (from noc_shell)
    input [31:0] s_axis_tdata,
    input s_axis_tvalid,
    output s_axis_tready,

    // Output AXI-Stream (to noc_shell)
    output [31:0] m_axis_tdata,
    output m_axis_tvalid,
    input m_axis_tready
);

    // 1. Settings Register: Store the gain value
    reg [15:0] gain;
    always @(posedge clk) begin
        if (reset) begin
            gain <= 16'd1; // Default gain is 1 (no change)
        end else if (set_stb && (set_addr == 8'd128)) begin
            gain <= set_data[15:0]; // Update gain from host
        end
    end

    // 2. AXI-Stream Handshake Logic
    // We are ready to accept input data ONLY when the downstream block is ready to accept our output.
    assign s_axis_tready = m_axis_tready;

    // Output is valid only when input is valid and we are ready
    assign m_axis_tvalid = s_axis_tvalid && m_axis_tready;

    // 3. DSP Logic: Multiply sample by gain
    // In RFNoC, the 32-bit data is complex IQ:
    // - Real part: [31:16]
    // - Imag part: [15:0]
    wire signed [15:0] in_real = s_axis_tdata[31:16];
    wire signed [15:0] in_imag = s_axis_tdata[15:0];

    wire signed [31:0] out_real_full = in_real * $signed({1'b0, gain});
    wire signed [31:0] out_imag_full = in_imag * $signed({1'b0, gain});

    // Truncate back to 16 bits (simple truncation for this example)
    assign m_axis_tdata = {out_real_full[15:0], out_imag_full[15:0]};

endmodule
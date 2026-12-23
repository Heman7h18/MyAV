`timescale 1ns / 1ps
// dsp48_pfb_fast.v -- SIMULATION ONLY: functional equivalents of the three theseus PFB DSP wrappers (same module names), without the
// Xilinx DSP48E1 primitive model (66 of them per lane made a core run at 75 clocks / s). Registers as configured there: A / B two
// stages, M one, P one, all on ce, power-up 0; mac: P = PCIN + A x B; rnd: P = PCIN + 8388607 + carry (registered).
// Proof of equivalence: scripts/run_core7.sh gives bit-identical files at every stage with these and with the primitives.
module dsp48_pfb_mac (input clk, input ce, input [24:0] a, input [15:0] b, input [47:0] pcin, output [47:0] pcout, output [47:0] p);
reg signed [24:0] a1 = 0, a2 = 0; reg signed [15:0] b1 = 0, b2 = 0; reg signed [47:0] m = 0; reg [47:0] pr = 0;
always @(posedge clk) if (ce) begin a1 <= a; a2 <= a1; b1 <= b; b2 <= b1; m <= a2 * b2; pr <= pcin + m; end
assign p = pr; assign pcout = pr;
endmodule
module dsp48_pfb_mac_0 (input clk, input ce, input [24:0] a, input [15:0] b, output [47:0] pcout, output [47:0] p);
reg signed [24:0] a1 = 0, a2 = 0; reg signed [15:0] b1 = 0, b2 = 0; reg signed [47:0] m = 0; reg [47:0] pr = 0;
always @(posedge clk) if (ce) begin a1 <= a; a2 <= a1; b1 <= b; b2 <= b1; m <= a2 * b2; pr <= m; end
assign p = pr; assign pcout = pr;
endmodule
module dsp48_pfb_rnd (input clk, input ce, input [47:0] pcin, output [15:0] p);
reg [47:0] pr = 0; reg p_d = 0, cr = 0;          // p_d as in the wrapper; cr = the primitive's CARRYINREG
always @(posedge clk) if (ce) begin p_d <= pr[0]; cr <= p_d; pr <= pcin + 48'd8388607 + {47'd0, cr}; end
assign p = pr[39:24];
endmodule

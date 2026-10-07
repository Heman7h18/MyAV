// fp_uart_x300_mut -- TEST ONLY: deliberately broken copies of fp_uart_x300 for the negative
// controls of tb_fp_uart_x300 (never in any image). Local work, never published.
//   MUTANT 1: every front-panel pin forced to an output (other pins no longer stock)
//   MUTANT 2: the other pins' stock outputs lost (only the UART bit survives)
module fp_uart_x300_mut #(
    parameter [7:0] SR_BASE = 8'd248,
    parameter [7:0] RB_ADDR = 8'd24,
    parameter       TX_PIN  = 1,
    parameter       MUTANT  = 1
)(
    input         clk,
    input         rst,
    input         set_stb,
    input  [7:0]  set_addr,
    input  [31:0] set_data,
    input  [7:0]  rb_addr,
    input  [63:0] rb_data_in,
    output [63:0] rb_data_out,
    input  [31:0] gpio_out_in,
    input  [31:0] gpio_ddr_in,
    output [31:0] gpio_out,
    output [31:0] gpio_ddr
);

localparam [31:0] MARKER = 32'h46505541;
localparam [31:0] PIN    = 32'd1 << TX_PIN;

wire        txd;
wire [31:0] status;

fp_uart_tx #(.SR_BASE(SR_BASE)) u_uart (
    .clk(clk), .rst(rst),
    .set_stb(set_stb), .set_addr(set_addr), .set_data(set_data),
    .txd(txd), .status(status));

assign gpio_out    = (MUTANT == 2) ? ({32{txd}} & PIN) : (gpio_out_in & ~PIN) | ({32{txd}} & PIN);
assign gpio_ddr    = (MUTANT == 1) ? 32'hFFFFFFFF : gpio_ddr_in | PIN;
assign rb_data_out = (rb_addr == RB_ADDR) ? {MARKER, status} : rb_data_in;

endmodule

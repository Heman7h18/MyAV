// fp_uart_x300 -- X310 front-panel UART for the SN74LV8153 antenna switch: glue between radio 0's
// db_fe settings / readback bus, the stock front-panel GPIO and fp_uart_tx.
// Local work (HemP / Avgardesystems), never published.
//
// Instantiated once in x300_core.v, on radio_clk / radio_rst, on the settings bus of radio 0
// channel 0 (db_fe_set_*[0]) -- the only db_fe instance whose front-panel GPIO reaches the pins.
//  * ONE fixed pin: Data[TX_PIN] (TX_PIN 1 = DB-15 pin 3) is an output carrying the UART's serial
//    data (idle high). That is the only change on the connector: the other 11 pins are exactly the
//    stock fp_gpio_atr outputs (pin 2 = Data[0] etc. untouched).
//  * Settings: fp_uart_tx's registers at SR_BASE (248 CTRL, 249 RAW, 250 PAIR, 251 CLEAR).
//  * Readback RB_ADDR (24) -> {"FPUA", uart status}; every other address passes through unchanged.
//    The readback strobe is not touched (it stays db_control's). The mux is combinational.
module fp_uart_x300 #(
    parameter [7:0] SR_BASE = 8'd248,
    parameter [7:0] RB_ADDR = 8'd24,
    parameter       TX_PIN  = 1
)(
    input         clk,
    input         rst,
    input         set_stb,
    input  [7:0]  set_addr,
    input  [31:0] set_data,
    input  [7:0]  rb_addr,
    input  [63:0] rb_data_in,
    output [63:0] rb_data_out,
    input  [31:0] gpio_out_in,                 // from the stock fp_gpio_atr (db_control)
    input  [31:0] gpio_ddr_in,
    output [31:0] gpio_out,                    // to the pins (x300.v gpio_atr_io)
    output [31:0] gpio_ddr
);

localparam [31:0] MARKER = 32'h46505541;   // "FPUA": tells the host this image has the UART
localparam [31:0] PIN    = 32'd1 << TX_PIN;

wire        txd;
wire [31:0] status;

fp_uart_tx #(.SR_BASE(SR_BASE)) u_uart (
    .clk(clk), .rst(rst),
    .set_stb(set_stb), .set_addr(set_addr), .set_data(set_data),
    .txd(txd), .status(status));

assign gpio_out    = (gpio_out_in & ~PIN) | ({32{txd}} & PIN);
assign gpio_ddr    = gpio_ddr_in | PIN;
assign rb_data_out = (rb_addr == RB_ADDR) ? {MARKER, status} : rb_data_in;

endmodule

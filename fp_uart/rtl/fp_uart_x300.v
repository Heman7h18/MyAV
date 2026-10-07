// fp_uart_x300 -- glue between X310 radio 0's db_fe settings / readback bus, the stock front-panel
// GPIO and fp_uart_tx. Local work (HemP / Avgardesystems), never published.
//
// Instantiated once in x300_core.v, on radio_clk / radio_rst, on the settings bus of radio 0
// channel 0 (db_fe_set_*[0]) -- the only db_fe instance whose front-panel GPIO reaches the pins.
//  * PIN OWNERSHIP: the UART owns ONE front-panel pin, AFTER the stock fp_gpio_atr:
//        gpio_out = (stock_out & ~own) | (txd & own),   gpio_ddr = stock_ddr | own
//    so nothing UHD writes to the stock GPIO registers (UHD init sets them all to inputs) can turn
//    the data pin into an input or pull it low. Register SR_PIN (default 252): [4] own enable,
//    [3:0] pin 0..11 (12..15 = none). Power-up value: enable, pin DEFAULT_PIN (3 = Data[3] = DB-15
//    pin 5). The register is NOT cleared by radio_rst (UHD resets the radio at every device open):
//    a pin chosen at run time stays owned and high through radio resets; only an FPGA load brings
//    back the default. The writer must wait until the UART is idle (status busy 0, queue 0) before
//    moving the pin: a move takes effect 2 clocks after the write, even in the middle of a frame.
//  * NOT covered here (board level): the pad is driven only after radio_clk runs (the IOB
//    registers in the stock gpio_atr_io have no initial value). Before that -- during FPGA
//    configuration (PUDC_B high: no pull) and after it until radio_clk starts, which may be the
//    first UHD device open (x300.v:388) -- the pin floats, then sits at 0 V through the stock
//    PULLDOWN (x300.xdc:520).
//  * readback: RB_ADDR (24) -> {"FPUA", uart status}; RB_ADDR + 1 (25) -> {"FPUA", 27'd0, own
//    enable, pin}. Every other address passes through unchanged. The readback strobe is NOT
//    touched: it stays db_control's spi_readback_stb_hold (the radio core's readback hold-off).
//    The mux must stay combinational (noc_shell samples the readback data on its strobe).
//  * MUTANT (test only, default 0 = the real design): 1 = pin register cleared by rst (the old
//    behaviour), 2 = every pin forced to an output, 3 = stock outputs lost on the other pins.
module fp_uart_x300 #(
    parameter [7:0] SR_BASE     = 8'd248,
    parameter [7:0] SR_PIN      = 8'd252,
    parameter [7:0] RB_ADDR     = 8'd24,
    parameter [3:0] DEFAULT_PIN = 4'd3,
    parameter       DEFAULT_OWN = 1,
    parameter       MUTANT      = 0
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

wire        txd;
wire [31:0] status;

fp_uart_tx #(.SR_BASE(SR_BASE)) u_uart (
    .clk(clk), .rst(rst),
    .set_stb(set_stb), .set_addr(set_addr), .set_data(set_data),
    .txd(txd), .status(status));

// ---- pin ownership register (power-up value only: radio_rst does not clear it)
reg       own_en = (DEFAULT_OWN != 0);
reg [3:0] own_pin = DEFAULT_PIN;
always @(posedge clk) begin
    if (MUTANT == 1 && rst) begin
        own_en  <= (DEFAULT_OWN != 0);
        own_pin <= DEFAULT_PIN;
    end else if (set_stb && set_addr == SR_PIN) begin
        own_en  <= set_data[4];
        own_pin <= set_data[3:0];
    end
end
// registered mask (one clock after a write; the pins see it through gpio_atr_io's IOB register)
reg [31:0] own = (DEFAULT_OWN != 0) ? (32'd1 << DEFAULT_PIN) : 32'd0;
always @(posedge clk)
    own <= (own_en && own_pin < 4'd12) ? (32'd1 << own_pin) : 32'd0;

assign gpio_out = (MUTANT == 3) ? ({32{txd}} & own) : (gpio_out_in & ~own) | ({32{txd}} & own);
assign gpio_ddr = (MUTANT == 2) ? (gpio_ddr_in | {32{own_en}}) : (gpio_ddr_in | own);

assign rb_data_out = (rb_addr == RB_ADDR)        ? {MARKER, status} :
                     (rb_addr == RB_ADDR + 8'd1) ? {MARKER, 27'd0, own_en, own_pin} :
                                                   rb_data_in;

endmodule

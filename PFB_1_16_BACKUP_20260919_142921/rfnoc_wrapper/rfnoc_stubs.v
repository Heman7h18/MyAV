//
// RFNoC Infrastructure Helper Stubs for Standalone Vivado Synthesis
// Based on Ettus Research RFNoC 3.x Architecture
//

`timescale 1ns/1ps

module setting_reg #(
  parameter [7:0] my_addr = 0,
  parameter awidth = 8,
  parameter width = 32,
  parameter at_reset = 0
)(
  input clk, input rst,
  input strobe, input [awidth-1:0] addr, input [31:0] in,
  output reg [width-1:0] out,
  output reg changed
);
  always @(posedge clk) begin
    if (rst) begin
      out <= at_reset[width-1:0];
      changed <= 1'b0;
    end else if (strobe && (addr == my_addr)) begin
      out <= in[width-1:0];
      changed <= 1'b1;
    end else begin
      changed <= 1'b0;
    end
  end
endmodule

module axi_setting_reg #(
  parameter [7:0] ADDR = 0,
  parameter USE_ADDR_LAST = 0,
  parameter [7:0] ADDR_LAST = 0,
  parameter WIDTH = 32,
  parameter USE_FIFO = 0,
  parameter FIFO_SIZE = 5
)(
  input clk, input reset,
  input set_stb, input [7:0] set_addr, input [31:0] set_data,
  output reg error_stb,
  output reg [WIDTH-1:0] o_tdata,
  output reg o_tlast,
  output reg o_tvalid,
  input o_tready
);
  always @(posedge clk) begin
    if (reset) begin
      o_tdata  <= {WIDTH{1'b0}};
      o_tlast  <= 1'b0;
      o_tvalid <= 1'b0;
      error_stb <= 1'b0;
    end else begin
      if (set_stb && (set_addr >= ADDR) && (!USE_ADDR_LAST || (set_addr <= ADDR_LAST))) begin
        o_tdata  <= set_data[WIDTH-1:0];
        o_tlast  <= USE_ADDR_LAST && (set_addr == ADDR_LAST);
        o_tvalid <= 1'b1;
      end else if (o_tready && o_tvalid) begin
        o_tvalid <= 1'b0;
        o_tlast  <= 1'b0;
      end
    end
  end
endmodule

module cvita_hdr_encoder (
  input [1:0] pkt_type,
  input eob,
  input has_time,
  input [11:0] seqnum,
  input [15:0] payload_length,
  input [15:0] dst_sid,
  input [15:0] src_sid,
  input [63:0] vita_time,
  output [127:0] header
);
  assign header = {
    pkt_type, 1'b0, eob, has_time, 12'd0, seqnum, payload_length,
    dst_sid, src_sid, vita_time
  };
endmodule

module noc_shell #(
  parameter NOC_ID = 64'h0,
  parameter STR_SINK_FIFOSIZE = 11
)(
  input bus_clk, input bus_rst,
  input [63:0] i_tdata, input i_tlast, input i_tvalid, output i_tready,
  output [63:0] o_tdata, output o_tlast, output o_tvalid, input o_tready,
  input clk, input reset,
  output reg [31:0] set_data, output reg [7:0] set_addr, output reg set_stb,
  input rb_stb, input [63:0] rb_data, output reg [7:0] rb_addr,
  output [63:0] cmdout_tdata, output cmdout_tlast, output cmdout_tvalid, input cmdout_tready,
  input [63:0] ackin_tdata, input ackin_tlast, input ackin_tvalid, output ackin_tready,
  output [63:0] str_sink_tdata, output str_sink_tlast, output str_sink_tvalid, input str_sink_tready,
  input [63:0] str_src_tdata, input str_src_tlast, input str_src_tvalid, output str_src_tready,
  output [15:0] src_sid, output [15:0] next_dst_sid, output [15:0] resp_in_dst_sid, output [15:0] resp_out_dst_sid,
  input [63:0] vita_time, output clear_tx_seqnum,
  output [63:0] debug
);
  assign i_tready = 1'b1;
  assign o_tdata  = str_src_tdata;
  assign o_tlast  = str_src_tlast;
  assign o_tvalid = str_src_tvalid;
  assign str_src_tready = o_tready;

  assign str_sink_tdata  = i_tdata;
  assign str_sink_tlast  = i_tlast;
  assign str_sink_tvalid = i_tvalid;

  assign src_sid          = 16'h0001;
  assign next_dst_sid     = 16'h0002;
  assign resp_in_dst_sid  = 16'h0000;
  assign resp_out_dst_sid = 16'h0000;
  assign clear_tx_seqnum  = 1'b0;
  assign debug            = 64'd0;

  always @(posedge clk) begin
    if (reset) begin
      set_data <= 32'd0;
      set_addr <= 8'd0;
      set_stb  <= 1'b0;
      rb_addr  <= 8'd0;
    end
  end
endmodule

module axi_wrapper #(
  parameter SIMPLE_MODE = 0,
  parameter RESIZE_OUTPUT_PACKET = 0
)(
  input bus_clk, input bus_rst,
  input clk, input reset,
  input clear_tx_seqnum,
  input [15:0] next_dst,
  input set_stb, input [7:0] set_addr, input [31:0] set_data,
  input [63:0] i_tdata, input i_tlast, input i_tvalid, output i_tready,
  output [63:0] o_tdata, output o_tlast, output o_tvalid, input o_tready,
  output [31:0] m_axis_data_tdata, output m_axis_data_tlast, output m_axis_data_tvalid, input m_axis_data_tready,
  output [127:0] m_axis_data_tuser,
  input [31:0] s_axis_data_tdata, input s_axis_data_tlast, input s_axis_data_tvalid, output s_axis_data_tready,
  input [127:0] s_axis_data_tuser,
  output [31:0] m_axis_config_tdata, output m_axis_config_tlast, output m_axis_config_tvalid, input m_axis_config_tready,
  output [31:0] m_axis_pkt_len_tdata, output m_axis_pkt_len_tvalid, input m_axis_pkt_len_tready
);
  assign m_axis_data_tdata  = i_tdata[31:0];
  assign m_axis_data_tlast  = i_tlast;
  assign m_axis_data_tvalid = i_tvalid;
  assign i_tready            = m_axis_data_tready;
  assign m_axis_data_tuser  = 128'd0;

  assign o_tdata             = {32'd0, s_axis_data_tdata};
  assign o_tlast             = s_axis_data_tlast;
  assign o_tvalid            = s_axis_data_tvalid;
  assign s_axis_data_tready  = o_tready;

  assign m_axis_config_tdata  = 32'd0;
  assign m_axis_config_tlast  = 1'b0;
  assign m_axis_config_tvalid = 1'b0;
  assign m_axis_pkt_len_tdata = 32'd0;
  assign m_axis_pkt_len_tvalid= 1'b0;
endmodule

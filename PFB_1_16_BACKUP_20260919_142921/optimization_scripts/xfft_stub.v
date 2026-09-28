// Elaboration-only stub of the Xilinx xfft IP (2048-pt config, kept in Step 6).
// Port widths match ip/xfft/xfft.xci: data 32-bit, tuser 24-bit, config 16-bit.
module xfft(
  input aclk, input aresetn,
  input s_axis_config_tvalid, input [15:0] s_axis_config_tdata, output s_axis_config_tready,
  input s_axis_data_tvalid, input [31:0] s_axis_data_tdata, input s_axis_data_tlast, output s_axis_data_tready,
  output m_axis_data_tvalid, output [31:0] m_axis_data_tdata, output [23:0] m_axis_data_tuser, output m_axis_data_tlast, input m_axis_data_tready,
  output m_axis_status_tvalid, output [7:0] m_axis_status_tdata, input m_axis_status_tready,
  output event_frame_started, output event_tlast_unexpected, output event_tlast_missing,
  output event_status_channel_halt, output event_data_in_channel_halt, output event_data_out_channel_halt);
  assign s_axis_config_tready=1'b1; assign s_axis_data_tready=1'b1;
  assign m_axis_data_tvalid=1'b0; assign m_axis_data_tdata=32'd0; assign m_axis_data_tuser=24'd0; assign m_axis_data_tlast=1'b0;
  assign m_axis_status_tvalid=1'b0; assign m_axis_status_tdata=8'd0;
  assign event_frame_started=1'b0; assign event_tlast_unexpected=1'b0; assign event_tlast_missing=1'b0;
  assign event_status_channel_halt=1'b0; assign event_data_in_channel_halt=1'b0; assign event_data_out_channel_halt=1'b0;
endmodule

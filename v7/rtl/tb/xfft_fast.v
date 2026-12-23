`timescale 1ns / 1ps
// xfft_fast.v -- SIMULATION ONLY stand-in for the 16-point xfft IP in the v7 lane / wrapper benches (the encrypted IP model runs at
// about 3,000 clocks a minute with 4 lanes). Same ports, layout and framing: inverse DFT, block floating point (smallest exponent
// that fits 16 bits, half-even not modelled: round half away), natural order, tuser {3'd0, BLK_EXP, 4'd0, XK_INDEX}. NOT bit-exact to
// the IP (its internal rounding differs). The real IP is checked in the core bench, and in a subset of the lane scenarios.
module xfft (
    input aclk, input aresetn,
    input [15:0] s_axis_config_tdata, input s_axis_config_tvalid, output s_axis_config_tready,
    input [31:0] s_axis_data_tdata, input s_axis_data_tvalid, output s_axis_data_tready, input s_axis_data_tlast,
    output reg [31:0] m_axis_data_tdata, output reg [15:0] m_axis_data_tuser, output reg m_axis_data_tvalid = 1'b0, input m_axis_data_tready, output reg m_axis_data_tlast,
    output [7:0] m_axis_status_tdata, output m_axis_status_tvalid, input m_axis_status_tready,
    output reg event_frame_started = 1'b0, output reg event_tlast_unexpected = 1'b0, output reg event_tlast_missing = 1'b0,
    output event_status_channel_halt, output event_data_in_channel_halt, output event_data_out_channel_halt);
assign s_axis_config_tready = 1'b1; assign m_axis_status_tdata = 8'd0; assign m_axis_status_tvalid = 1'b0;
assign event_status_channel_halt = 1'b0; assign event_data_in_channel_halt = 1'b0; assign event_data_out_channel_halt = 1'b0;
localparam LAT = 60;                             // clocks from the last input word of a frame to its first output word
real xr [0:15], xi [0:15], c [0:15], s [0:15], yr [0:15], yi [0:15], mx, a, b, d;
reg signed [31:0] ir, ii; reg [31:0] om [0:127]; reg [4:0] oe [0:7];
reg [3:0] n = 4'd0; reg [2:0] wf = 3'd0, rf = 3'd0; reg [3:0] rn = 4'd0; reg [LAT-1:0] dl = {LAT{1'b0}}; reg [3:0] avail = 4'd0;
integer k, j, e;
assign s_axis_data_tready = aresetn & (avail < 4'd5);
initial for (k = 0; k < 16; k = k + 1) begin c[k] = $cos(6.283185307179586 * k / 16.0); s[k] = $sin(6.283185307179586 * k / 16.0); end
wire take = s_axis_data_tvalid & s_axis_data_tready, last = take & (n == 4'd15);
wire ofree = ~m_axis_data_tvalid | m_axis_data_tready, send = ofree & (avail != 4'd0), fend = send & (rn == 4'd15);
always @(posedge aclk) begin
    event_frame_started <= take & (n == 4'd0); event_tlast_unexpected <= take & s_axis_data_tlast & (n != 4'd15); event_tlast_missing <= last & ~s_axis_data_tlast;
    if (!aresetn) begin n <= 4'd0; wf <= 3'd0; rf <= 3'd0; rn <= 4'd0; dl <= {LAT{1'b0}}; avail <= 4'd0; m_axis_data_tvalid <= 1'b0; end
    else begin
        dl <= {dl[LAT-2:0], last};
        avail <= avail + {3'd0, dl[LAT-1]} - {3'd0, fend};
        if (take) begin
            xr[n] = $itor($signed(s_axis_data_tdata[15:0])); xi[n] = $itor($signed(s_axis_data_tdata[31:16])); n <= n + 4'd1;
            if (n == 4'd15) begin
                mx = 0.0;
                for (k = 0; k < 16; k = k + 1) begin
                    a = 0.0; b = 0.0;
                    for (j = 0; j < 16; j = j + 1) begin e = (j * k) % 16; a = a + xr[j] * c[e] - xi[j] * s[e]; b = b + xr[j] * s[e] + xi[j] * c[e]; end
                    yr[k] = a; yi[k] = b; if (a > mx) mx = a; if (-a > mx) mx = -a; if (b > mx) mx = b; if (-b > mx) mx = -b;
                end
                e = 0; d = 1.0; while (mx / d > 32767.0) begin d = d * 2.0; e = e + 1; end
                for (k = 0; k < 16; k = k + 1) begin ir = $rtoi(yr[k] / d + (yr[k] < 0 ? -0.5 : 0.5)); ii = $rtoi(yi[k] / d + (yi[k] < 0 ? -0.5 : 0.5)); om[wf * 16 + k] = {ii[15:0], ir[15:0]}; end
                oe[wf] = e; wf <= wf + 3'd1;
            end
        end
        if (ofree) begin
            m_axis_data_tvalid <= send;
            if (send) begin m_axis_data_tdata <= om[rf * 16 + rn]; m_axis_data_tuser <= {3'd0, oe[rf], 4'd0, rn}; m_axis_data_tlast <= (rn == 4'd15); rn <= rn + 4'd1; if (rn == 4'd15) rf <= rf + 3'd1; end
        end
    end
end
endmodule

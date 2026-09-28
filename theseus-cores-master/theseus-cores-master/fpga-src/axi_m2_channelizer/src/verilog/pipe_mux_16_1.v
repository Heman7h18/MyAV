//
//     Licensed to the Apache Software Foundation (ASF) under one
// or more contributor license agreements.  See the NOTICE file
// distributed with this work for additional information
// regarding copyright ownership.  The ASF licenses this file
// to you under the Apache License, Version 2.0 (the
// "License"); you may not use this file except in compliance
// with the License.  You may obtain a copy of the License at
//
//   http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing,
// software distributed under the License is distributed on an
// "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY
// KIND, either express or implied.  See the License for the
// specific language governing permissions and limitations
// under the License.


/*****************************************************************************/
//
// File        : pipe_mux_16_1.v
// Description : 16:1 bit multiplexer, drop-in replacement for pipe_mux_2048_1.
//
//   Selects input_word[sel] and presents it on output_word.
//
//   LATENCY IS LOAD-BEARING.  downselect_2048 gates the mux result
//   (mask_value) against take_d[4] -- i.e. the input stream delayed by 5
//   clocks -- and pushes tdata_d[5]/tlast_d[5] one clock later.  The original
//   pipe_mux_2048_1 is a radix-8/8/8/4 pipelined tree: one input register
//   plus four mux stages = 5 clocks from {sel, input_word} to output_word.
//   This module MUST reproduce that 5-clock latency exactly or the output
//   FIFO will be fed the mask of the wrong sample.
//
//   For 16 channels a radix-2 binary tree is exactly log2(16) = 4 mux
//   stages, so with the input register the latency is 5 with no padding:
//
//     input_word_d   (1)  register the input word
//     mux_d0  16->8  (2)  select on sel[0]
//     mux_d1   8->4  (3)  select on sel[1]
//     mux_d2   4->2  (4)  select on sel[2]
//     mux_d3   2->1  (5)  select on sel[3]  -> output_word
//
//   sel is pipelined 5 deep (sel_d0..sel_d4) so sel_o is aligned with
//   output_word, and valid_i is pipelined 5 deep to valid_o, matching the
//   original port-for-port.
//
/*****************************************************************************/

module pipe_mux_16_1
(
    input clk,
    input sync_reset,
    input valid_i,
    input [3:0] sel,
    input [15:0] input_word,
    output valid_o,
    output [3:0] sel_o,
    output output_word
);

reg [15:0] input_word_d;

reg [3:0] sel_d0, sel_d1, sel_d2, sel_d3, sel_d4;
reg valid_d0, valid_d1, valid_d2, valid_d3, valid_d4;

reg [7:0] mux_d0;   // stage 0 : 16 -> 8, indexed by sel[0]
reg [3:0] mux_d1;   // stage 1 :  8 -> 4, indexed by sel[1]
reg [1:0] mux_d2;   // stage 2 :  4 -> 2, indexed by sel[2]
reg       mux_d3;   // stage 3 :  2 -> 1, indexed by sel[3]

assign output_word = mux_d3;
assign sel_o       = sel_d4;
assign valid_o     = valid_d4;

integer i;
always @(posedge clk)
begin
    if (sync_reset) begin
        input_word_d <= 16'd0;
        sel_d0 <= 4'd0; sel_d1 <= 4'd0; sel_d2 <= 4'd0; sel_d3 <= 4'd0; sel_d4 <= 4'd0;
        valid_d0 <= 1'b0; valid_d1 <= 1'b0; valid_d2 <= 1'b0; valid_d3 <= 1'b0; valid_d4 <= 1'b0;
        mux_d0 <= 8'd0;
        mux_d1 <= 4'd0;
        mux_d2 <= 2'd0;
        mux_d3 <= 1'b0;
    end else begin
        // input register (delay 1)
        input_word_d <= input_word;

        // sel pipeline: each stage consumes the sel value delayed to match
        // the mux stage it drives, and sel_d4 aligns sel_o with output_word.
        sel_d0 <= sel;
        sel_d1 <= sel_d0;
        sel_d2 <= sel_d1;
        sel_d3 <= sel_d2;
        sel_d4 <= sel_d3;

        valid_d0 <= valid_i;
        valid_d1 <= valid_d0;
        valid_d2 <= valid_d1;
        valid_d3 <= valid_d2;
        valid_d4 <= valid_d3;

        // stage 0 : pick low bit of each adjacent pair  -> input_word[2i + sel[0]]
        for (i = 0; i < 8; i = i + 1)
            mux_d0[i] <= input_word_d[2*i + sel_d0[0]];

        // stage 1 : pick on sel[1]
        for (i = 0; i < 4; i = i + 1)
            mux_d1[i] <= mux_d0[2*i + sel_d1[1]];

        // stage 2 : pick on sel[2]
        for (i = 0; i < 2; i = i + 1)
            mux_d2[i] <= mux_d1[2*i + sel_d2[2]];

        // stage 3 : pick on sel[3]  -> input_word[sel]
        mux_d3 <= mux_d2[sel_d3[3]];
    end
end

endmodule

// Unit test for chan_pkt_gate. Input stream like downselect output: ch0..ch15 repeating,
// ~60% valid duty. Each record embeds its own ground truth: {true_frame[11:0], ch[3:0], pat[15:0]}.
`timescale 1ns/1ps
module tb_gate_unit #(parameter OUTF = "gate_out.txt", parameter EVF = "gate_ev.txt",
  parameter BP = 0,    // 0: m_ready always 1; 1: 400-of-2000-cycle stall + ~6% random stall
                       // 2 (v4.5): 1500-of-3000-cycle stall (longer than any hold residue)
  parameter HOLD = 0,  // v4.5: 1 = input at 100% duty, obeying backlog_hold RES cycles late
  parameter RES = 200);//       (models the core's in-flight records; measured ~157 at 1 rec/cycle)
reg clk = 0, rst = 1;
always #2.5 clk = ~clk;
reg [15:0] mask = 16'd0; reg [4:0] fcap = 5'd22; reg [7:0] epoch = 8'd0;
reg s_valid = 0; reg [3:0] ch = 0; reg [31:0] tf = 0;   // true frame index
wire [15:0] pat = tf[15:0] * 16'd31 + {12'd0, ch} * 16'd7;
wire [31:0] s_data = {tf[11:0], ch, pat};           // combinational: always the offered record
wire s_ready, m_valid, m_last; wire m_ready; wire [31:0] m_data, fc; wire [7:0] seq, fl; wire [15:0] mo;
chan_pkt_gate #(.INST_ID(2)) dut (.clk(clk), .rst(rst), .hard_rst(1'b0), .s_valid(s_valid), .s_data(s_data),
  .s_ch(ch), .s_ready(s_ready), .mask_in(mask), .fcap(fcap), .epoch(epoch),
  .m_valid(m_valid), .m_data(m_data), .m_last(m_last), .m_ready(m_ready),
  .frame_count(fc), .seq(seq), .flags_sticky(fl), .mask_open(mo));
integer fo, fe, cyc = 0, lfsr = 32'h1ACE, stall = 0, maxstall = 0, nrec = 0, occ_max = 0;
reg [255:0] hold_sr = 256'd0;                            // v4.5: backlog_hold, RES cycles late
reg done = 1'b0;                                         // v4.5: input stopped, draining
assign m_ready = (BP == 0) ? 1'b1 :
                 (BP == 2) ? ((cyc % 3000) >= 1500) :
                             (((cyc % 2000) >= 400) && (lfsr[7:4] != 4'd0));
wire [10:0] occ = dut.wp - dut.rp;                       // 11-bit, wraps like the RTL
integer ostall = 0;
always @(posedge clk) begin if (occ > occ_max) occ_max = occ; if (m_valid && !m_ready) ostall = ostall + 1; end
initial begin fo = $fopen(OUTF, "w"); fe = $fopen(EVF, "w"); end
// schedule, in true frames: (frame, mask, fcap); resets and skips below
task at_frame; begin
  case (tf)
    40: mask <= 16'h0010;    300: mask <= 16'h0214;   600: mask <= 16'hFFFF;
    900: mask <= 16'h8001;  1100: mask <= 16'h0001;  1300: mask <= 16'h8000;
    1500: mask <= 16'h0000; 1520: fcap <= 5'd0;      1540: mask <= 16'h0421;
    1700: mask <= 16'h0000; 1720: fcap <= 5'd31;     1740: mask <= 16'h7FFE;
    1900: mask <= 16'h0000; 1920: fcap <= 5'd5;      1940: mask <= 16'h1248;
    2400: mask <= 16'h0000; 2420: fcap <= 5'd22;     2440: mask <= 16'hA5A5;
    default: ;
  endcase
end endtask
always @(posedge clk) begin
  cyc <= cyc + 1;
  lfsr <= {lfsr[30:0], lfsr[31] ^ lfsr[21] ^ lfsr[1] ^ lfsr[0]};
  if (cyc == 20) rst <= 1'b0;
  // mid-packet resets at two points: stream restarts at a frame boundary with true frame 0
  if (!rst && ((tf == 700 && ch == 5 && epoch == 0) || (tf == 250 && ch == 9 && epoch == 1)) && s_valid && s_ready) begin
    rst <= 1'b1; epoch <= epoch + 8'd1; $fwrite(fe, "R %0d %0d %0d\n", cyc, epoch + 1, tf);
  end else if (rst && cyc > 20) begin
    rst <= 1'b0; tf <= 0; ch <= 0; s_valid <= 0;
  end else if (!rst) begin
    if (s_valid && !s_ready) begin
      stall = stall + 1; if (stall > maxstall) maxstall = stall;
    end else begin
      stall = 0;
      if (s_valid && s_ready) begin
        nrec = nrec + 1;
        if (tf > 2600 && tf % 97 == 0 && ch == 4'd7) mask <= lfsr[15:0];   // mid-frame change
        if (ch == 4'd0) $fwrite(fe, "F %0d %h %0d\n", tf, dut.mask_r, dut.pkt_open);
        // advance to the next record (with two injected upstream losses)
        if (ch == 4'd15) begin tf <= tf + 1; ch <= 4'd0; at_frame; end
        else ch <= ch + 4'd1;
        if (epoch == 0 && tf == 500 && ch == 6) begin ch <= 4'd8; $fwrite(fe, "L %0d 7\n", tf); end
        if (epoch == 0 && tf == 640 && ch == 15) begin ch <= 4'd1; tf <= tf + 1; $fwrite(fe, "L %0d 0\n", tf + 1); end
      end
      s_valid <= done ? 1'b0 : HOLD ? ~hold_sr[RES-1] : (lfsr[3:0] < 4'd10);  // ~62% duty, or held
    end
  end
  if (m_valid && m_ready) $fwrite(fo, "%h %0d\n", m_data, m_last);
  // end: stop the input at true frame 3400 of epoch 2, then DRAIN the gate completely so every
  // committed packet reaches the output file (only the still-open packet stays behind)
  if (tf == 3400 && ch == 0 && epoch == 2 && !done) begin
    done <= 1'b1; s_valid <= 1'b0;
  end
  if (done && !dut.cm && dut.hq_cnt == 0 && dut.rp == dut.cp && !dut.ra_v && !dut.ob_v) begin
    $display("GATE UNIT BP=%0d records=%0d maxstall=%0d flags=%h peak_buffer=%0d out_stall_cycles=%0d", BP, nrec, maxstall, fl, occ_max, ostall);
    $fwrite(fe, "S %0d %h\n", maxstall, fl); $fclose(fo); $fclose(fe); $finish;
  end
end
// v4.5: backlog_hold delay line, statistics, and a liveness watchdog (a deadlock fails fast)
integer hold_cyc = 0, idle = 0, cocc_max = 0, hq_max = 0;
wire [10:0] cocc_w = dut.cp - dut.rp;
always @(posedge clk) begin
  hold_sr <= {hold_sr[254:0], dut.backlog_hold};
  if (dut.backlog_hold) hold_cyc = hold_cyc + 1;
  if (cocc_w > cocc_max) cocc_max = cocc_w;
  if (dut.hq_cnt > hq_max) hq_max = dut.hq_cnt;
  if (rst || done || (s_valid && s_ready)) idle = 0; else idle = idle + 1;
  if (idle == 20000) begin
    $display("GATE UNIT DEADLOCK: no record accepted for 20000 cycles at tf=%0d epoch=%0d hold=%0d", tf, epoch, dut.backlog_hold);
    $fwrite(fe, "S 99 ff\n"); $fclose(fo); $fclose(fe); $finish;
  end
end
always @(posedge clk) if (tf == 3400 && ch == 0 && epoch == 2 && !done)
  $display("GATE UNIT HOLD=%0d RES=%0d hold_cycles=%0d committed_peak=%0d hq_peak=%0d", HOLD, RES, hold_cyc, cocc_max, hq_max);
initial begin #200000000; $display("GATE UNIT TIMEOUT"); $fwrite(fe, "T\n"); $fclose(fo); $fclose(fe); $finish; end
endmodule

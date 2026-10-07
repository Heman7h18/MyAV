// fp_uart_tx -- UART transmitter for an X310 front-panel GPIO pin, with an SN74LV8153 mode.
// Local work (HemP / Avgardesystems), never published. Simulation phase only: NOT in any image.
//
// Clock: radio_clk (the master clock rate: 200 MHz, or 184.32 MHz -- the host computes
// clks_per_bit from the actual rate). Single clock domain, synchronous active-high reset.
// Settings bus exactly like Ettus setting_reg users: set_stb, set_addr[7:0], set_data[31:0];
// exact address decode (the radio's db_fe bus also carries strobes for other addresses).
//
// Registers (SR_BASE = parameter):
//   SR_BASE+0 CTRL  [31] enable, [27:24] gap_bits (idle bit-times after every frame, 0..15),
//                   [19:0] clks_per_bit (values below 16 are treated as 16).
//                   Writing enable=0 FLUSHES the queue; the entry already on the wire (a single
//                   byte, or BOTH frames of an LV8153 pair) always completes.
//                   clks_per_bit and gap_bits are latched when an ENTRY starts: both frames of a
//                   pair always use the same values, and no CTRL write (not even enable=0 with
//                   other fields, e.g. CTRL = 0) changes an entry that is already on the wire.
//                   A CTRL write decoded on the very clock an entry starts applies from the next one.
//   SR_BASE+1 RAW   [7:0] one UART byte. NOT SAFE while an LV8153 is listening: the chip may take
//                   any byte (any address, even bit0 = 0) as a frame and shift its pairing.
//   SR_BASE+2 PAIR  [10:8] LV8153 address A2..A0, [7:0] data byte. One queue entry = two frames,
//                   frame1 = {data[3:0], A2, A1, A0, 1}, frame2 = {data[7:4], A2, A1, A0, 1}
//                   (bit 0 = first bit after the start bit = the chip's second start bit ST1).
//   SR_BASE+3 CLEAR any write clears the sticky flags.
// Status (for a readback register at integration):
//   [31] overflow_sticky (a push found the queue full: that whole entry was dropped)
//   [30] rejected_sticky (a push while disabled: dropped)
//   [29] busy (an entry is on the wire)   [28] enable
//   [27:22] 0   [21:16] queue entries waiting (0..32)
//   [15:0] frames sent (wraps; counted when a frame ENDS, i.e. after its gap_bits idle time)
// The settings-bus inputs are registered (one clock of latency) for 200 MHz timing; status
// reflects a write two clocks after its strobe.
// Line format: 8N1, LSB first, idle high, start bit low; with gap_bits = 0, queued frames
// follow each other with no idle time at all (the next start bit begins on the clock edge
// where the previous stop bit ends).
//
// MUTANT (test only, default 0 = the real design): deliberately broken variants that the
// testbench must reject. 1 MSB first, 2 pair order swapped, 3 address bits reversed,
// 4 bit period one clock too long, 5 one idle clock between frames, 6 stop bit dropped,
// 7 flush aborts the second frame of a pair, 8 register decode ignores set_stb,
// 9 a push into a full queue is refused even when an entry leaves on the same clock,
// 10 a flush on the clock where frame 1 ends drops frame 2, 11 frame 2 re-reads clks_per_bit.
module fp_uart_tx #(
    parameter [7:0] SR_BASE = 8'd248,
    parameter       MUTANT  = 0
)(
    input             clk,
    input             rst,
    input             set_stb,
    input      [7:0]  set_addr,
    input      [31:0] set_data,
    output reg        txd,
    output     [31:0] status
);

localparam [7:0] A_CTRL  = SR_BASE;
localparam [7:0] A_RAW   = SR_BASE + 8'd1;
localparam [7:0] A_PAIR  = SR_BASE + 8'd2;
localparam [7:0] A_CLEAR = SR_BASE + 8'd3;

// ---------------------------------------------------------------- control register
reg        enable;
reg [3:0]  gap_bits;
reg [19:0] cpb_reg;
reg        ovf_st, rej_st;

// registered settings bus (timing); Ettus cmd_pkt_proc holds set_addr/set_data after the strobe,
// so decoding MUST include the strobe
reg        stb_r = 1'b0;
reg [7:0]  addr_r;
reg [31:0] data_r;
always @(posedge clk) begin
    stb_r  <= rst ? 1'b0 : set_stb;
    addr_r <= set_addr;
    data_r <= set_data;
end
wire stb_d    = (MUTANT == 8) ? 1'b1 : stb_r;
wire wr_ctrl  = stb_d & (addr_r == A_CTRL);
wire wr_raw   = stb_d & (addr_r == A_RAW);
wire wr_pair  = stb_d & (addr_r == A_PAIR);
wire wr_clear = stb_d & (addr_r == A_CLEAR);
wire flush    = wr_ctrl & ~data_r[31];

// ---------------------------------------------------------------- queue: 32 entries x 17 bits
// entry = {is_pair, frame2[7:0], frame1[7:0]}; a pair is ONE entry, so it can never be split.
reg  [16:0] q [0:31];
reg  [5:0]  wp, rp;                       // 6-bit pointers, 32 entries
wire [5:0]  qcnt  = wp - rp;
wire        qfull = (qcnt == 6'd32);
wire        qne   = (wp != rp);
wire [16:0] qhead = q[rp[4:0]];

wire [2:0] pa = data_r[10:8];
wire [2:0] pa_m = (MUTANT == 3) ? {pa[0], pa[1], pa[2]} : pa;
wire [7:0] f1 = {data_r[3:0], pa_m, 1'b1};
wire [7:0] f2 = {data_r[7:4], pa_m, 1'b1};
wire [16:0] e_pair = (MUTANT == 2) ? {1'b1, f1, f2} : {1'b1, f2, f1};
wire [16:0] e_raw  = {1'b0, 8'd0, data_r[7:0]};
wire        push_req = wr_raw | wr_pair;

// ---------------------------------------------------------------- transmitter state
reg        busy;           // an entry is on the wire
reg [9:0]  sh;             // frame shift register, bit 0 goes out next: {stop, data[7:0], start}
reg [3:0]  bits_left;      // bits still to send in this frame incl. the current one
reg [19:0] cnt;            // clock counter within the current bit
reg [19:0] cpb_l;          // last count of a bit (clks_per_bit - 1), latched for this frame
reg [3:0]  gap_l, gap_left;
reg        in_gap;
reg        second_pending; // the entry is a pair and frame 2 has not started yet
reg [7:0]  f2_hold;
reg [15:0] frames_sent;

wire [19:0] cpb_eff = (cpb_reg < 20'd16) ? 20'd16 : cpb_reg;
wire [19:0] cpb_last = (MUTANT == 4) ? cpb_eff : cpb_eff - 20'd1;   // latched at frame start
wire        bit_end = busy & (cnt == cpb_l);
wire        frame_bits_done = bit_end & ~in_gap & (bits_left == 4'd1);
wire        gap_done  = bit_end & in_gap & (gap_left == 4'd1);
// the current frame (incl. its gap) ends on this edge
wire        frame_end = (frame_bits_done & (gap_l == 4'd0)) | gap_done;
// next action at the end of a frame
wire        take_second = frame_end & second_pending & ~(flush && MUTANT == 10);
wire        entry_end   = frame_end & ~second_pending;
wire        can_pop     = qne & enable & ~flush;
wire        pop = (~busy & can_pop) | (entry_end & can_pop & (MUTANT != 5));

function [9:0] frame_bits; input [7:0] b;
    integer i; reg [7:0] r;
    begin
        if (MUTANT == 1) begin for (i = 0; i < 8; i = i + 1) r[i] = b[7 - i]; end
        else r = b;
        frame_bits = {1'b1, r, 1'b0};
    end
endfunction

wire [3:0] nbits = (MUTANT == 6) ? 4'd9 : 4'd10;

always @(posedge clk) begin
    if (rst) begin
        enable <= 1'b0; gap_bits <= 4'd0; cpb_reg <= 20'd20833;
        ovf_st <= 1'b0; rej_st <= 1'b0;
        wp <= 6'd0; rp <= 6'd0;
        txd <= 1'b1; busy <= 1'b0; sh <= 10'h3FF; bits_left <= 4'd0; cnt <= 20'd0;
        cpb_l <= 20'd15; gap_l <= 4'd0; gap_left <= 4'd0; in_gap <= 1'b0;
        second_pending <= 1'b0; f2_hold <= 8'hFF; frames_sent <= 16'd0;
    end else begin
        // ---- registers
        if (wr_ctrl) begin
            enable <= data_r[31]; gap_bits <= data_r[27:24]; cpb_reg <= data_r[19:0];
        end
        if (wr_clear) begin ovf_st <= 1'b0; rej_st <= 1'b0; end

        // ---- queue write (pop handled below; flush overrides)
        if (push_req) begin
            if (!enable)
                rej_st <= 1'b1;
            else if (qfull && (!pop || MUTANT == 9))
                ovf_st <= 1'b1;
            else begin
                q[wp[4:0]] <= wr_pair ? e_pair : e_raw;
                wp <= wp + 6'd1;
            end
        end
        if (flush)
            rp <= wp;                                      // drop everything queued
        else if (pop)
            rp <= rp + 6'd1;

        // ---- transmitter
        if (busy) begin
            if (bit_end) cnt <= 20'd0; else cnt <= cnt + 20'd1;
            if (bit_end && !in_gap) begin
                sh <= {1'b1, sh[9:1]};
                bits_left <= bits_left - 4'd1;
                if (bits_left == 4'd1) begin
                    if (gap_l != 4'd0) begin in_gap <= 1'b1; gap_left <= gap_l; txd <= 1'b1; end
                end else
                    txd <= sh[1];
            end
            if (bit_end && in_gap) begin
                gap_left <= gap_left - 4'd1;
                if (gap_left == 4'd1) in_gap <= 1'b0;
            end
            if (frame_end) frames_sent <= frames_sent + 16'd1;
            if (flush && (MUTANT == 7)) second_pending <= 1'b0;   // mutant: split the pair
        end

        // start of a frame: the second half of a pair, or a freshly popped entry
        if (take_second && !(flush && MUTANT == 7)) begin
            sh <= frame_bits(f2_hold); txd <= 1'b0; bits_left <= nbits; cnt <= 20'd0;
            if (MUTANT == 11) begin cpb_l <= cpb_last; gap_l <= gap_bits; end   // real: keep the entry's
            in_gap <= 1'b0;
            second_pending <= 1'b0;
        end else if (pop) begin
            sh <= frame_bits(qhead[7:0]); txd <= 1'b0; bits_left <= nbits; cnt <= 20'd0;
            cpb_l <= cpb_last; gap_l <= gap_bits; in_gap <= 1'b0;
            busy <= 1'b1;
            second_pending <= qhead[16];
            f2_hold <= qhead[15:8];
        end else if (frame_end) begin
            busy <= 1'b0; txd <= 1'b1; in_gap <= 1'b0; second_pending <= 1'b0;
        end
    end
end

initial txd = 1'b1;      // idle-high from configuration, before the first reset

// synthesis translate_off
initial if (MUTANT < 0 || MUTANT > 11) begin $display("fp_uart_tx: MUTANT %0d does not exist", MUTANT); $finish; end
// synthesis translate_on
// MUTANT 5: one idle clock between entries -- the entry ends, the next pop happens from idle.
assign status = {ovf_st, rej_st, busy, enable, 6'd0, qcnt, frames_sent};   // 1+1+1+1+6+6+16 = 32

endmodule

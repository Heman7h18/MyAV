// lv8153_model -- behavioural model of a TI SN74LV8153 serial-to-parallel interface, for simulation.
// Written from datasheet SCLS555 (June 2004). Push-pull outputs only (OUTSEL = H, OE = L).
// Local work, never published.
//
// FROM THE DATASHEET (p.3 "data transmission protocol", p.6-7 switching characteristics):
//   frame = 2 START (ST0 = 0, ST1 = 1), 3 ADDRESS (A0..A2), 4 DATA, 1 STOP, LSB first.
//   The period between the falling edge of ST0 and the rising edge of ST1 is measured to
//   generate the internal clock (one bit time Tb). Two consecutive frames = 8 bits: the first
//   carries D0-D3, the second D4-D7; the address in the second frame must equal the first,
//   otherwise the data is dropped. Y changes Pw/2 after the start of D7 (tpd D7->Y = Pw/2),
//   i.e. at the centre of D7. Data rate 2..24 kbps. RESET low: Y = L in push-pull mode.
// ASSUMPTIONS (not specified by the datasheet; labelled so nobody mistakes them for facts):
//   A1 frames are paired purely by count; a frame for another address still counts.
//   A2 a frame whose stop bit reads 0 is discarded and pairing restarts (frame error).
//   A3 a measured Tb outside 2..24 kbps: the frame is discarded and pairing restarts.
//   A4 SOUT goes low for one Tb starting at the D7 centre of an accepted pair (p.2 says "when
//      latch data is changed", p.6 note 4 "when data is received correctly": ambiguous).
//   A5 RESET low also clears the pairing state. DOUBTFUL: the p.4 logic diagram wires RESET
//      (and power-on reset) only into the 8-bit output register, not into the 4-bit register or
//      the timing/address block. Parameter RESET_CLEARS_PAIR = 0 models the opposite. The real
//      chip decides (bench check with the CP2102: one lone frame, RESET pulse, then a pair).
//   A8 while RESET is low the receiver is stopped (a frame being received is aborted and
//      nothing is received until RESET goes high). Tied to A5: RESET_CLEARS_PAIR = 0 also turns
//      A8 off -- the receiver keeps running through RESET and only the outputs are held at 0.
//   A6 any idle time between the two frames of a pair is accepted (p.3 only shows them adjacent).
//   A7 the two frames of a pair may use different bit rates (each frame is timed on its own).
//   No timeout of any kind is modelled (none is specified).
`timescale 1ns/1ps
module lv8153_model #(
    parameter [2:0] ADDR = 3'd0,
    parameter       RESET_CLEARS_PAIR = 1        // assumption A5
)(
    input            d,
    input            resetn,
    output reg [7:0] y,
    output reg       sout
);

integer n_frames = 0, n_pairs = 0, n_ferr = 0, n_rate = 0, n_adrop = 0, n_foreign = 0;
integer n_lat = 0;
reg [7:0] hist [0:4095];       // every latched value, in order

real    t0, t1, tbit, tgt;
reg     half;                  // 1 = the first frame of a pair has been received
reg [2:0] a_first;
reg [3:0] lo_nib;
reg [6:0] b;                   // A0, A1, A2, D0..D3 (or D4..D7), in arrival order
reg       stopb;
integer   k;

initial begin y = 8'h00; sout = 1'b1; half = 1'b0; end

// RESET low: Y = 0 (datasheet). A5 + A8: also clears the pairing and stops the receiver.
always @(negedge resetn) begin
    if (RESET_CLEARS_PAIR) begin disable rx; half <= 1'b0; end
    y <= 8'h00; sout <= 1'b1;
end

always begin : rx
    if (RESET_CLEARS_PAIR) wait (resetn === 1'b1);
    @(negedge d);                                   // ST0 falling edge
    if (resetn === 1'b1 || !RESET_CLEARS_PAIR) begin
        t0 = $realtime;
        @(posedge d);                               // ST1 rising edge
        t1 = $realtime;
        tbit = t1 - t0;
        if (tbit < 41666.0 || tbit > 500000.0) begin   // A3
            n_rate = n_rate + 1;
            half = 1'b0;
        end else begin
            for (k = 0; k < 7; k = k + 1) begin     // bit centres: A0 at t1 + 1.5 Tb ... D7 at t1 + 7.5 Tb
                tgt = t1 + (k + 1.5) * tbit;
                #(tgt - $realtime);
                b[k] = d;
                if (k == 6 && half) begin           // centre of D7 of a second frame: latch now
                    n_frames = n_frames + 1;
                    if (b[2:0] != a_first) begin
                        n_adrop = n_adrop + 1;
                    end else if (a_first != ADDR) begin
                        n_foreign = n_foreign + 1;  // A1: a pair for another chip
                    end else if (resetn !== 1'b1) begin
                        n_pairs = n_pairs + 1;      // A8 off: received while RESET holds Y at 0
                    end else begin
                        y <= {b[6:3], lo_nib};
                        hist[n_lat] = {b[6:3], lo_nib};
                        n_lat = n_lat + 1;
                        n_pairs = n_pairs + 1;
                        sout <= 1'b0;               // A4
                        sout <= #(tbit) 1'b1;
                    end
                end
            end
            tgt = t1 + 8.5 * tbit;                  // stop bit centre
            #(tgt - $realtime);
            stopb = d;
            if (!half) begin
                if (stopb) begin
                    n_frames = n_frames + 1;
                    half = 1'b1; a_first = b[2:0]; lo_nib = b[6:3];
                end else begin
                    n_ferr = n_ferr + 1;            // A2
                end
            end else begin
                half = 1'b0;                        // pair complete (Y already updated, per tpd)
                if (!stopb) n_ferr = n_ferr + 1;
            end
        end
    end
end

endmodule

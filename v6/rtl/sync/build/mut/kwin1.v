`timescale 1ns / 1ps
// v6 block 6 -- v6_sync_ctrl: group release for NL lanes + the 64-bit counter. Design: v6/rtl/sync/DESIGN.md rev 4, 3.
//
// Per lane i (all from registers):
//   G_i       = gmask_i | (1 << i), latched on lane i's accepted arm (arm_ok[i]); reset value 1 << i
//   all_i     = every j in G_i is ARMED and ready                                  (registered)
//   any_i     = some j in G_i is ready (ready implies ARMED)                        (registered)
//   fill_i    = some j in G_i is ARMED with its hold FIFO half full                 (registered)
//   kc_i      = clocks all_i has been high (stops at 15); trigger at kc_i == K - 2 with all_i still high and
//               every member of G_i still ARMED on that clock
//   tc_i      = clocks any_i has been high (cleared when any_i falls or lane i leaves ARMED); timeout at tc_i == TMO - 2
//   trig_i    = ARMED_i & (K window done | timeout | fill_i), not while lane i's release is on its way
//   rel_i     = ARMED_i & OR over j (trig_j & G_j[i])   -- the decision: the first trigger of any group member
//               releases every ARMED member together
//   release_i = rel_i registered: the release edge, one clock after the decision, the same clock for the whole group
//               (= last first-ready + K, or first ready + TMO); a released lane is in RUN one clock later.
// mask_err_i (sticky until lane i's next arm): gmask_i lacked bit i, or an ARMED lane j in G_i has G_j != G_i.
// member_missing_i (same): a lane of G_i was not ARMED on lane i's release edge.
// cnt: 0 on the clock after ce_rst falls, + 1 per clock.

module v6_sync_ctrl #(
    parameter NL = 4
)(
    input               clk,
    input               ce_rst,
    input        [3:0]  k_in,         // 5..10 (clamped), reset value set by the wrapper (8)
    input       [19:0]  tmo_in,       // 0, 1 -> 2
    input  [NL*4-1:0]   gmask,        // lane i's mask in [4i+3:4i] (bits >= NL ignored)
    input    [NL-1:0]   arm_ok,       // lane i accepted an arm this clock (from the lane)
    input    [NL-1:0]   armed,
    input    [NL-1:0]   ready,
    input    [NL-1:0]   fill,
    output   [NL-1:0]   release_out,
    output reg [NL-1:0] mask_err = {NL{1'b0}},
    output reg [NL-1:0] member_missing = {NL{1'b0}},
    output reg [63:0]   cnt = 64'd0
);

integer i, j;                  // clocked block
integer ci, cj;                // combinational block (own loop variables)
// K and TMO are host settings (static while lanes are ARMED, host obligation H5): clamped and registered here, so
// the decision path never carries the subtract. A change acts 1 clock later.
// The release is REGISTERED (rel_r): the decision `rel` is taken on clock d, the lanes see release_out on clock d + 1
// (the release edge). So the triggers compare against K - 2 and TMO - 2, and the release edge stays where the design
// puts it: last first-ready + K, first ready + TMO. In the image the lanes sit in 4 noc_blocks and this module at the
// top level: lane state -> decision -> rel_r and rel_r -> lane state are separate register-to-register paths.
wire [3:0]  kc_lim = (k_in < 4'd5) ? 4'd5 : (k_in > 4'd10) ? 4'd10 : k_in;
wire [19:0] tmo    = (tmo_in < 20'd2) ? 20'd2 : tmo_in;
reg  [3:0]  kc_m2  = 4'd6;                  // K - 2 (reset K 8)
reg  [19:0] tmo_m2 = 20'd65534;             // TMO - 2 (reset TMO 65,536)
always @(posedge clk) begin kc_m2 <= kc_lim - 4'd2; tmo_m2 <= tmo - 20'd2; end

reg  [NL-1:0] G [0:NL-1];
reg  [NL-1:0] all_r = 0, any_r = 0, fill_r = 0;
reg     [3:0] kc [0:NL-1];
reg    [19:0] tc [0:NL-1];
reg  [NL-1:0] trig;
reg  [NL-1:0] rel;                 // decision (combinational)
reg  [NL-1:0] rel_r = {NL{1'b0}};   // release_out: the decision, one clock later

initial for (i = 0; i < NL; i = i + 1) begin G[i] = (1 << i); kc[i] = 4'd0; tc[i] = 20'd0; end

always @(posedge clk) begin
    if (ce_rst) cnt <= 64'd0; else cnt <= cnt + 64'd1;
end

// K window: all_r is registered, so a member that left ARMED on the clock before the decision is still in all_r;
// the K trigger therefore also needs every member ARMED on the decision clock. A member halted / reset up to the
// clock before the decision cancels the window; on the decision clock or the release edge it is too late: the others
// are released (member_missing is set if the member is not ARMED on the release edge).
// A lane whose release is already on its way (rel_r) neither triggers nor is released again.
always @(*) begin
    for (ci = 0; ci < NL; ci = ci + 1)
        trig[ci] = armed[ci] & ~rel_r[ci] & ((all_r[ci] & ((G[ci] & ~armed) == {NL{1'b0}}) & (kc[ci] == kc_m2 + 4'd1))
                                             | (any_r[ci] & (tc[ci] == tmo_m2)) | fill_r[ci]);
    for (ci = 0; ci < NL; ci = ci + 1) begin
        rel[ci] = 1'b0;
        for (cj = 0; cj < NL; cj = cj + 1) rel[ci] = rel[ci] | (trig[cj] & G[cj][ci]);
        rel[ci] = rel[ci] & armed[ci] & ~rel_r[ci];
    end
end
always @(posedge clk) rel_r <= ce_rst ? {NL{1'b0}} : rel;
assign release_out = rel_r;

always @(posedge clk) begin
    for (i = 0; i < NL; i = i + 1) begin
        if (ce_rst) begin
            G[i] <= (1 << i); kc[i] <= 4'd0; tc[i] <= 20'd0;
            all_r[i] <= 1'b0; any_r[i] <= 1'b0; fill_r[i] <= 1'b0;
            mask_err[i] <= 1'b0; member_missing[i] <= 1'b0;
        end else begin
            if (arm_ok[i]) begin
                G[i] <= gmask[4*i +: NL] | (1 << i);
                mask_err[i] <= ~gmask[4*i + i];
                member_missing[i] <= 1'b0;
            end else begin
                if (armed[i])
                    for (j = 0; j < NL; j = j + 1)
                        if (G[i][j] && armed[j] && G[j] != G[i]) mask_err[i] <= 1'b1;
                // on the release edge (rel_r): a lane of G_i that is not ARMED now
                if (rel_r[i] && armed[i] && ((G[i] & ~armed) != {NL{1'b0}})) member_missing[i] <= 1'b1;
            end
            // on lane i's arm clock G_i is still the old mask: lane i's terms restart from 0 and are evaluated with the
            // new mask one clock later (lane i itself is never ready earlier than 1024 clocks after its arm; a member
            // that is already ready keeps its own counters and triggers, so a group release is not delayed)
            all_r[i]  <= ~arm_ok[i] & ((G[i] & ~(armed & ready)) == {NL{1'b0}});
            any_r[i]  <= ~arm_ok[i] & ((G[i] & ready) != {NL{1'b0}});
            fill_r[i] <= ~arm_ok[i] & ((G[i] & armed & fill) != {NL{1'b0}});
            // K window: counts clocks with all_r high (a member leaving ARMED drops all_r and restarts it)
            if (!all_r[i] || !armed[i] || rel[i]) kc[i] <= 4'd0;
            else if (kc[i] != 4'd15) kc[i] <= kc[i] + 4'd1;
            // timeout: counts clocks with any_r high while lane i is ARMED
            if (!any_r[i] || !armed[i] || rel[i]) tc[i] <= 20'd0;
            else if (tc[i] != 20'hFFFFF) tc[i] <= tc[i] + 20'd1;
        end
    end
end

endmodule

"""v6.1 copy (source = v6/rtl/v61/src/noc_block_channelizer_v6.v, + 5 v6.1 mutants). v6 block 7 negative controls (DESIGN.md section 6 item 12): each mutant = one exact text replacement in
src/noc_block_channelizer_v6.v (must occur exactly once), and the scenario that must catch it.
  python3 mutants.py <out dir>   -> <out dir>/<name>.v ; prints "<name> <scenario>" lines"""
import os, sys

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'src', 'noc_block_channelizer_v6.v')

MUT = [
    # name, scenario, old, new
    ('nocid_v5', 'regs', "parameter NOC_ID = 64'h5636_4348_414E_3434,", "parameter NOC_ID = 64'hF2A3373CFBFB4BFA,"),
    ('ht124', 'df', ".in_has_time(m_axis_data_tuser[125])", ".in_has_time(m_axis_data_tuser[124])"),
    ('eob125', 'df', ".in_eob(m_axis_data_tuser[124])", ".in_eob(m_axis_data_tuser[125])"),
    ('timehdr', 'df', ".in_time(m_axis_data_tuser[63:0])", ".in_time(m_axis_data_tuser[127:64])"),
    ('nolast', 'df', ".in_last(m_axis_data_tlast)", ".in_last(1'b0)"),
    ('holdpulse', 'clr', "wire       clr_hold = clear_tx_seqnum | (hold_cnt != 6'd0);", "wire       clr_hold = clear_tx_seqnum;"),
    ('hold4', 'clr', "else if (clear_tx_seqnum) hold_cnt <= 6'd63;", "else if (clear_tx_seqnum) hold_cnt <= 6'd3;"),
    ('dfready', 'clr', "assign     m_axis_data_tready = lane_in_ready & ~clr_hold;", "assign     m_axis_data_tready = lane_in_ready;"),
    ('badstate', 'clr', "if (clear_tx_seqnum & ~arm_quiet) clr_bad <= 1'b1;", "if (clear_tx_seqnum & (state != 2'd0)) clr_bad <= 1'b1;"),
    ('badarm', 'clr', "else if (clrf_p)                  clr_bad <= 1'b0;", "else if (clrf_p | arm_ok)         clr_bad <= 1'b0;"),
    ('rxnobit', 'clr', "if (set_data[0] && clr_rx_cnt != 4'hF)", "if (clr_rx_cnt != 4'hF)"),
    ('haltsoft', 'flags1', "setting_reg #(.my_addr(SR_HALT), .awidth(8)", "setting_reg #(.my_addr(SR_SOFT_RESET), .awidth(8)"),
    ('tarmp', 'flags1', "if (ce_rst | arm_ok) begin\n      t_lo <=", "if (ce_rst | arm_p) begin\n      t_lo <="),
    ('thalf', 'flags1', "wire [63:0] t_start = (t_lo_w & t_hi_w) ?", "wire [63:0] t_start = (t_lo_w | t_hi_w) ?"),
    ('tnoclr', 'flags1', "if (ce_rst | arm_ok) begin\n      t_lo <=", "if (ce_rst) begin\n      t_lo <="),
    ('tswap', 'df', "? {t_hi, t_lo} : {64{1'b1}};", "? {t_lo, t_hi} : {64{1'b1}};"),
    ('shadowp', 'flags1', "      if (arm_ok) begin\n        t_used <= t_start;", "      if (arm_p) begin\n        t_used <= t_start;"),
    ('bcastlvl', 'bcast', "else bcast <= ld_pending & ((set_stb && set_addr == SR_TW_BCAST) ? set_data[0] : bcast);",
     "else bcast <= (set_stb && set_addr == SR_TW_BCAST) ? set_data[0] : bcast;"),
    ('twogate', 'bcast', "tw_o_we <= ~ce_rst & twd_p & ld_pending;", "tw_o_we <= ~ce_rst & twd_p;"),
    ('bcastoff', 'bcast', "wire        bc_we   = twi_we & bcast;", "wire        bc_we   = twi_we;"),
    ('ptrfix', 'tap', "else if (twd_p)                                    tw_ptr <= tw_ptr + 14'd1;",
     "else if (twd_p)                                    tw_ptr <= tw_ptr;"),
    ('collbc', 'bcast', "wire        lane_tw_we   = own_we | bc_we;           // own write wins on a collision\n  wire [13:0] lane_tw_addr = own_we ? tw_ptr  : twi_addr;",
     "wire        lane_tw_we   = own_we | bc_we;           // own write wins on a collision\n  wire [13:0] lane_tw_addr = bc_we ? twi_addr : tw_ptr;"),
    ('armaddr', 'flags1', "localparam SR_ARM        = 151;", "localparam SR_ARM        = 160;"),
    ('noload', 'flags2', ".release_in(sync_release), .load(load_reg),", ".release_in(sync_release), .load(1'b0),"),
    ('loant', 'df', ".lo_half(lo_half), .ant(ant),", ".lo_half({24'd0, ant}), .ant(lo_half[7:0]),"),
    ('stalenot', 'df', "rb_data <= {notime_pkts, stale_pkts, 3'd0,", "rb_data <= {stale_pkts, notime_pkts, 3'd0,"),
    ('fcap5', 'regs', ".thr_t(thr_t), .fcap(fcap), .win_half(win_half),", ".thr_t(thr_t), .fcap({4'd0, fcap[4:0]}), .win_half(win_half),"),
    ('nostep', 'regs', ".step(rs_step), .tw_we(lane_tw_we),", ".step(32'd0), .tw_we(lane_tw_we),"),
    ('nontick', 'df', ".t_start(t_start), .n_tick(n_tick),", ".t_start(t_start), .n_tick(16'd0),"),
    ('norel', 'df', ".release_in(sync_release),", ".release_in(1'b0),"),
    ('nocnt', 'df', ".wr_soft(soft_p), .cnt(sync_cnt),", ".wr_soft(soft_p), .cnt(64'd0),"),
    ('nok', 'df', "assign sync_k     = k_reg;", "assign sync_k     = 4'd8;"),
    ('notmo', 'flags2', "assign sync_tmo   = tmo_reg;", "assign sync_tmo   = 20'd65536;"),
    ('nogmask', 'df', "assign sync_gmask = gmask;", "assign sync_gmask = SELF_MASK;"),
    ('nosoft', 'flags1', ".wr_soft(soft_p), .cnt(sync_cnt),", ".wr_soft(1'b0), .cnt(sync_cnt),"),
    ('faultstuck', 'fault', "rb_data <= {59'd0, f_order, f_disc, frame_err,", "rb_data <= {59'd0, f_order, 1'b0, frame_err,"),
    ('missswap', 'flags2', "sync_member_missing, sync_mask_err, fifo_full_seen,", "sync_mask_err, sync_member_missing, fifo_full_seen,"),
    ('outvalid', 'bp', "if (s_axis_data_tvalid & s_axis_data_tready & s_axis_data_tlast) out_pkts", "if (s_axis_data_tvalid & s_axis_data_tlast) out_pkts"),
    ('lvlshift', 'df', "3'd0, ld_pending, lvl_max, arm_quiet,", "3'd0, ld_pending, lvl_max[10:0], 1'b0, arm_quiet,"),
    ('discbit', 'fault', "wire f_disc = gate_flags[3], f_order = gate_flags[1];", "wire f_disc = gate_flags[0], f_order = gate_flags[1];"),
    ('orderbit', 'fault', "wire f_disc = gate_flags[3], f_order = gate_flags[1];", "wire f_disc = gate_flags[3], f_order = gate_flags[2];"),
    ('tbypass', 'flags1', ".t_start(t_start), .n_tick(n_tick),", ".t_start({t_hi, t_lo}), .n_tick(n_tick),"),
    ('ftxbit', 'clr', "if (set_stb && set_addr == 8'd126) flush_tx <= set_data[1];", "if (set_stb && set_addr == 8'd126) flush_tx <= set_data[0];"),
    ('tlohi', 'flags1', "flush_rx, flush_tx, t_hi_w, t_lo_w, clr_hold,", "flush_rx, flush_tx, t_lo_w, t_hi_w, clr_hold,"),
    # v6.1
    ('modeaddr', 'regs', "localparam SR_MODE       = 160;", "localparam SR_MODE       = 161;"),
    ('norefuse', 'mode', "wire        mode_raw = mode_req & mode_ok;", "wire        mode_raw = mode_req;"),
    ('rbmode', 'regs', "mode_act, mode_req};", "mode_req, mode_act};"),
    ('version1', 'regs', "64'h5636_0004_0000_0002;", "64'h5636_0004_0000_0001;"),
    ('fcap349', 'regs', ".width(9), .at_reset(347)) sr_fcap", ".width(9), .at_reset(349)) sr_fcap"),
    ('satshift', 'tap', "rs_tw_err, rs_sat, rs_sat_cnt, 2'd0, rs_tw_cnt};", "rs_tw_err, rs_sat, rs_sat_cnt[14:0], 1'b0, 2'd0, rs_tw_cnt};"),
]


def main():
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    src = open(SRC).read()
    for name, scn, old, new in MUT:
        n = src.count(old)
        if n != 1:
            print('BADMUT %s occurs %d times' % (name, n))
            continue
        open(os.path.join(out, name + '.v'), 'w').write(src.replace(old, new))
        print(name, scn)


if __name__ == '__main__':
    main()

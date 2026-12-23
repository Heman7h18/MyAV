#!/usr/bin/env python3
"""v7: writes every v7 source that is a COPY of a v6 / v6.1 / v5 file with a few exact changes. Each change is a literal
(old, new, count) substitution that must match exactly `count` times, so nothing else can differ. Hand-written v7 file (not from here):
v7_chan_pkt_gate.v. Re-run: python3 v7/rtl/scripts/derive.py [--check]  (--check: compare with the files on disk only)."""
import os, re, sys
V7 = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
Y = os.path.normpath(os.path.join(V7, '..', '..'))
TH = Y + '/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/'
out = {}

def derive(dst, src, head, subs):
    s = open(os.path.join(Y, src)).read()
    for old, new, n in subs:
        assert s.count(old) == n, '%s: %d matches (want %d) for: %r' % (dst, s.count(old), n, old)
        s = s.replace(old, new)
    ts = '`timescale 1ns / 1ps\n'
    if s.lstrip().startswith(ts.strip()):
        s = s.lstrip()[len(ts):]
        out[dst] = ts + head + s
    else:
        out[dst] = head + s

# ---- PFB: tap ROM (M = 16), tap controller, filter
rom = open(TH + 'pfb_2x_2048Mmax_16iw_16ow_32tps_dp_rom.v').read()
n5 = 'pfb_2x_2048Mmax_16iw_16ow_32tps_dp_rom'
i = rom.index('module ' + n5)
out['v7_tap_rom_m16.v'] = '''// v7_tap_rom_m16.v -- v7 tap ROM, M = 16: the v5 1:16 ROM (theseus
// pfb_2x_2048Mmax_16iw_16ow_32tps_dp_rom.v, all 512 values and the logic unchanged), only the module is renamed.
// Channelizer(M=16, max_M=16, gen_2X=True, taps_per_phase=32, desired_msb=39, qvec=(16,15), qvec_coef=(25,24)).
// Layout: addr = col*16 + phase.
''' + rom[i:].replace('module ' + n5, 'module v7_tap_rom_m16', 1)
derive('v7_mem_ctrl_pfb.v', 'v6/rtl/pfb/src/v6_mem_ctrl_pfb.v',
       '// v7_mem_ctrl_pfb.v -- v7: v6_mem_ctrl_pfb.v, module renamed, reads the M = 16 ROM v7_tap_rom_m16. Logic unchanged.\n',
       [('module v6_mem_ctrl_pfb\n', 'module v7_mem_ctrl_pfb\n', 1), ('\nv6_tap_rom_m4 coeff_mem (', '\nv7_tap_rom_m16 coeff_mem (', 1)])
derive('v7_pfb_2x.v', 'v6/rtl/pfb/src/v6_pfb_2x.v',
       '// v7_pfb_2x.v -- v7: v6_pfb_2x.v (incl. its phase-tag fix = no C20 / C21), module renamed, tap controller v7_mem_ctrl_pfb\n'
       '// (M = 16 taps). Logic unchanged; num_phases = 16 comes from v7_chan_top.\n',
       [('module v6_pfb_2x\n', 'module v7_pfb_2x\n', 1),
        ('v6_mem_ctrl_pfb tap_ctrl                      // v6: renamed copy that reads the M=4 ROM v6_tap_rom_m4',
         'v7_mem_ctrl_pfb tap_ctrl                      // v7: reads the M=16 ROM v7_tap_rom_m16', 1)])

# ---- core top
derive('v7_chan_top.v', 'v6/rtl/core/src/v6_chan_top.v', '''// v7_chan_top.v -- v7 (2026-12-23): the 1:16 channelizer core = v6_chan_top with M = 16. Changes against v6_chan_top.v:
//   fft4 -> xfft (the v5 16-point Xilinx FFT IP, fpga-src/axi_m2_channelizer/ip/xfft, same ports); nfft 4, FFT_MAX 16,
//   NUM_TAPS 512, fft_size_s 16; v6_pfb_2x -> v7_pfb_2x (M = 16 taps, with the v6 phase-tag fix the v5 core lacks);
//   exp_shifter HEAD_ROOM parameter 2 -> 4: output = X / 16 = unity gain, exactly the v6 level (X / 4 at M = 4): a
//     full-scale tone comes out at full scale, no wrap (v5 with HEAD_ROOM 2 wrapped above 25 % of full scale, C19) and the
//     W4 dBFS codes keep their v6.1 meaning. exp_shifter itself is unchanged (floor rule);
//   detector M = 16 (= the v5 detector), v7_chan_pkt_gate (16 channels); mask ports 16 bit, occupancy 5 bit.
// Everything else (resets, handshakes, circ_buffer, downselect, stall / framing monitors) is v6_chan_top, text below.
''', [
    ('module v6_chan_top #(', 'module v7_chan_top #(\n    parameter HEAD_ROOM   = 7\'d4,   // v7: output = X / 2^HEAD_ROOM; 4 = unity gain at M = 16', 1),
    ('    output  [3:0] det_mask,\n    output  [2:0] det_occupancy,\n    output  [3:0] gate_mask_open,',
     '    output [15:0] det_mask,\n    output  [4:0] det_occupancy,\n    output [15:0] gate_mask_open,', 1),
    ("assign FFT_MAX = 32'd4;\nassign NUM_TAPS = 32'd128;", "assign FFT_MAX = 32'd16;\nassign NUM_TAPS = 32'd512;", 1),
    ("next_nfft = 5'b00010;          // 1:4 hardwired (fft4 ignores the word)", "next_nfft = 5'b00100;          // 1:16 hardwired: 16-point", 1),
    ("        nfft <= 5'b00010;\n        fft_size_s <= 12'd4;", "        nfft <= 5'b00100;\n        fft_size_s <= 12'd16;", 1),
    ("16'd352;   // 4 x 88 frames;", "16'd352;   // 16 x 22 frames;", 1),
    ('\nv6_pfb_2x u_pfb(', '\nv7_pfb_2x u_pfb(', 1),
    ('\nfft4 u_fft(', '\nxfft u_fft(', 1),
    (".HEAD_ROOM(7'd2))", '.HEAD_ROOM(HEAD_ROOM))', 1),
    ("reg [8:0] fcap_r = 9'd349;", "reg [8:0] fcap_r = 9'd344;", 1),
    ('        .M(4),\n', '        .M(16),\n', 1),
    ('    v6_chan_pkt_gate u_gate (', '    v7_chan_pkt_gate u_gate (', 1),
    ('.s_ch(down_sel_tuser[1:0])', '.s_ch(down_sel_tuser[3:0])', 1),
    ("    assign det_mask       = 4'd0;\n    assign det_occupancy  = 3'd0;", "    assign det_mask       = 16'd0;\n    assign det_occupancy  = 5'd0;", 1),
    ("    assign gate_mask_open = 4'd0;", "    assign gate_mask_open = 16'd0;", 1),
    ('// v6_chan_top.v -- v6 blocks 3 + 4:', '// ---- v6_chan_top.v header (the v6 text; M = 4 numbers there read as listed above) ----\n// v6 blocks 3 + 4:', 1),
])
# ---- sync lane: 512 flush zeros
derive('v7_sync_lane.v', 'v6/rtl/v61/src/v6_sync_lane.v', '''// v7_sync_lane.v -- v7 (2026-12-23): v6.1 v6_sync_lane with FLUSH = 512 zeros instead of 128 after the release: the PFB holds
// 32 taps x 16 phases = 512 input samples (128 at M = 4), so 512 zeros (64 frames of 8 samples) push all old content out.
// They take 1024 clocks into the core (1 sample / 2 clocks); the hold FIFO (2048) fills by at most 478 samples meanwhile
// at 100 MS/s. Nothing else changed.
''', [('module v6_sync_lane #(', 'module v7_sync_lane #(\n    parameter FLUSH       = 512,    // v7: zeros fed to the core after a release (= PFB length at M = 16)', 1),
      ("reg   [7:0] zcnt = 8'd0;", "reg   [9:0] zcnt = 10'd0;", 1),
      ("(zcnt != 8'd0)", "(zcnt != 10'd0)", 3), ("(zcnt == 8'd0)", "(zcnt == 10'd0)", 1),
      ("zcnt != 8'd0) zcnt <= zcnt - 8'd1;", "zcnt != 10'd0) zcnt <= zcnt - 10'd1;", 1),
      ("zcnt <= 8'd128;", 'zcnt <= FLUSH;', 1), ("zcnt <= 8'd0;", "zcnt <= 10'd0;", 4)])
# ---- lane
derive('v7_lane.v', 'v6/rtl/v61/src/v6_lane.v', '''// v7_lane.v -- v7 (2026-12-23): v6.1 v6_lane with the 1:16 core: v7_sync_lane (512 flush zeros), v7_chan_top; mask ports
// 16 bit, occupancy 5 bit. Resampler, raw packer (v6_raw_pkt, packets unchanged) and the channelizer / raw switch as v6.1.
''', [('module v6_lane #(', 'module v7_lane #(', 1),
      ('    output      [3:0] det_mask, gate_mask_open,\n    output      [2:0] det_occupancy,',
       '    output     [15:0] det_mask, gate_mask_open,\n    output      [4:0] det_occupancy,', 1),
      ('v6_sync_lane #(.SETTLE_LOG2(SETTLE_LOG2)) u_sync (', 'v7_sync_lane #(.SETTLE_LOG2(SETTLE_LOG2)) u_sync (', 1),
      ('// The restart flush (128 zero samples, v6_sync_lane) drains the old PFB content into the core\'s first 64 frames\n// (2 input samples per frame at M = 4).',
       '// The restart flush (512 zero samples, v7_sync_lane) drains the old PFB content into the core\'s first 64 frames\n// (8 input samples per frame at M = 16).', 1),
      ('v6_chan_top #(.GATING(GATING)', 'v7_chan_top #(.GATING(GATING)', 1)])
# ---- reference group (benches, OOC)
derive('v7_sync_group.v', 'v6/rtl/v61/src/v6_sync_group.v', '// v7_sync_group.v -- v7: v6.1 v6_sync_group with v7_lane (mask 16 bit, occupancy 5 bit per lane). Benches + OOC only.\n',
     [('module v6_sync_group #(', 'module v7_sync_group #(', 1), ('    v6_lane #(', '    v7_lane #(', 1),
      ('    output   [NL*4-1:0]   det_mask, gate_mask_open,\n    output   [NL*3-1:0]   det_occupancy,',
       '    output  [NL*16-1:0]   det_mask, gate_mask_open,\n    output   [NL*5-1:0]   det_occupancy,', 1),
      ('.det_mask(det_mask[4*g +: 4])', '.det_mask(det_mask[16*g +: 16])', 1),
      ('.gate_mask_open(gate_mask_open[4*g +: 4]), .det_occupancy(det_occupancy[3*g +: 3])',
       '.gate_mask_open(gate_mask_open[16*g +: 16]), .det_occupancy(det_occupancy[5*g +: 5])', 1)])
# ---- RFNoC wrapper
derive('noc_block_channelizer_v7.v', 'v6/rtl/v61/src/noc_block_channelizer_v6.v', '''// noc_block_channelizer_v7.v -- v7 (2026-12-23): the v6.1 wrapper around v7_lane (1:16). Register map unchanged except:
// NOC_ID "V7CHAN16", RB_VERSION 5637_0010_0000_0001 ("V7", M 16, map 1), fcap reset 344 (8 header words + 344 = 352),
// RB_STATUS (131) carries 16-bit masks [15:0] / [31:16] and the 5-bit occupancy [36:32] in the fields v6 already reserved.
''', [('module noc_block_channelizer_v6 #(', 'module noc_block_channelizer_v7 #(', 1),
      ('64\'h5636_4348_414E_3434,    // ASCII "V6CHAN44"', '64\'h5637_4348_414E_3136,    // ASCII "V7CHAN16"', 1),
      ('64\'h5636_0004_0000_0002;   // "V6", M 4, register-map version 2 (v6.1)', '64\'h5637_0010_0000_0001;   // "V7", M 16, register-map version 1', 1),
      ('.my_addr(SR_FCAP), .awidth(8), .width(9), .at_reset(347)', '.my_addr(SR_FCAP), .awidth(8), .width(9), .at_reset(344)', 1),
      ('  wire  [3:0] det_mask, gate_mask_open;\n  wire  [2:0] det_occupancy;', '  wire [15:0] det_mask, gate_mask_open;\n  wire  [4:0] det_occupancy;', 1),
      ("gate_flags, 5'd0, det_occupancy, 12'd0, gate_mask_open, 12'd0, det_mask}", "gate_flags, 3'd0, det_occupancy, gate_mask_open, det_mask}", 1),
      ('  v6_lane #(.GATING(GATING)', '  v7_lane #(.GATING(GATING)', 1)])

chk = '--check' in sys.argv
bad = 0
for f, s in sorted(out.items()):
    p = os.path.join(V7, 'src', f)
    if chk:
        same = os.path.exists(p) and open(p).read() == s
        bad += not same
        print('%s %s' % ('same' if same else 'DIFFERS', f))
    else:
        open(p, 'w').write(s); print('wrote', f, len(s.splitlines()), 'lines')
sys.exit(1 if bad else 0)

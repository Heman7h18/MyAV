#!/usr/bin/env python3
"""
Step 6 -- chan_top datapath integration + downselect default-streaming.

Same discipline as Steps 3-5: each edit is (regex, replacement, expected_count);
the script ABORTS without writing if any count is wrong.

chan_top: narrow the three internal phase buses to [3:0], instantiate the two
buffers at FFT_SIZE_WIDTH(5), slice fft_size_s[4:0] to the narrowed children,
NUM_TAPS 65536->512.  Everything FFT-related (FFT_MAX, S_CONFIG FSM, nfft tree,
fft_tuser wiring, PFB_MSB) is KEPT -- Step 6 retains the 2048-pt runtime FFT.

downselect: reset defaults changed to all-pass streaming (select_reg=FFFF,
load_done=1) so all 16 channels stream from power-up with no mask-load deadlock.
Load FSM untouched; a host mask write still overrides.
"""
import re, sys

V = ('/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/'
     'fpga-src/axi_m2_channelizer/src/verilog/')
CT = V + 'chan_top_2x_2048M_16iw_16ow_32tps.v'
DS = V + 'downselect_2048.v'
fail = []

def apply(path, rules, label):
    text = open(path).read()
    print('=' * 72); print(label); print('=' * 72)
    for name, pat, rep, want in rules:
        got = len(re.findall(pat, text))
        if got != want:
            print('  FAIL  %-40s matched %d, expected %d' % (name, got, want)); fail.append(name); continue
        text = re.sub(pat, rep, text)
        print('  ok    %-40s x%d' % (name, got))
    return text

# ---------------- chan_top ----------------
ct_rules = [
    ('buffer_phase 11->4', r'wire \[10:0\] buffer_phase;', 'wire [3:0] buffer_phase;', 1),
    ('pfb_phase 11->4',    r'wire \[10:0\] pfb_phase;',    'wire [3:0] pfb_phase;', 1),
    ('circ_phase 11->4',   r'wire \[10:0\] circ_phase;',   'wire [3:0] circ_phase;', 1),
    ('NUM_TAPS 65536->512', r"assign NUM_TAPS = 32'd65536;", "assign NUM_TAPS = 32'd512;", 1),
    ('input_buffer FFT_SIZE_WIDTH 12->5 + circ (both instances)',
     r'\.FFT_SIZE_WIDTH\(12\)\)', '.FFT_SIZE_WIDTH(5))', 2),
    ('input_buffer fft_size slice',
     r'\.fft_size\(fft_size_s\),\n    \.phase\(buffer_phase\)',
     '.fft_size(fft_size_s[4:0]),\n    .phase(buffer_phase)', 1),
    ('pfb_2x num_phases slice',
     r'\.num_phases\(fft_size_s\),', '.num_phases(fft_size_s[4:0]),', 1),
    ('circ_buffer fft_size slice',
     r'\.fft_size\(fft_size_s\),\n    \.phase\(pfb_phase\)',
     '.fft_size(fft_size_s[4:0]),\n    .phase(pfb_phase)', 1),
    # SIM_BIN_WRITE debug pads: {21'd0, 11-bit phase, 32-bit tdata}=64 -> {28'd0, 4-bit, 32}=64
    ('sim debug pad buffer', r"\{21'd0, buffer_phase, buffer_tdata\}", "{28'd0, buffer_phase, buffer_tdata}", 1),
    ('sim debug pad pfb',    r"\{21'd0, pfb_phase, pfb_tdata\}",       "{28'd0, pfb_phase, pfb_tdata}", 1),
]
ct = apply(CT, ct_rules, 'chan_top_2x_2048M_16iw_16ow_32tps.v')

# guard: exp_shifter fft_size stays full-width (NOT sliced) -- it is [11:0]
if '.fft_size(fft_size_s),' not in ct:
    print('  FAIL  exp_shifter .fft_size(fft_size_s) full-width feed missing/altered'); fail.append('expshift-fftsize')
else:
    print('  ok    exp_shifter still fed full fft_size_s (its port is [11:0])')

# guard: things that MUST remain (Step 7 territory)
for tok, lbl in [("assign FFT_MAX = 32'd2048;", 'FFT_MAX kept 2048'),
                 ("assign PFB_MSB = 32'd39;", 'PFB_MSB kept 39'),
                 (".m_axis_data_tuser(fft_tuser)", 'fft_tuser wiring kept'),
                 ("next_nfft = 5'b00100;", 'nfft tree kept')]:
    print('  %s  %s' % ('ok   ' if tok in ct else 'FAIL ', lbl))
    if tok not in ct: fail.append(lbl)

# ---------------- downselect default streaming ----------------
ds_rules = [
    ('select_reg init FFFF',      r"reg \[15:0\] select_reg = 16'd0;",      "reg [15:0] select_reg = 16'hFFFF;", 1),
    ('next_select_reg init FFFF', r"reg \[15:0\] next_select_reg = 16'd0;", "reg [15:0] next_select_reg = 16'hFFFF;", 1),
    ('load_done reset ->1',       r"load_done <= 1'b0;",                    "load_done <= 1'b1;      // default: stream all 16 channels from power-up", 1),
]
ds = apply(DS, ds_rules, 'downselect_2048.v  (default all-pass streaming)')
# also force select_reg reset value in the clocked select_reg block: it resets via
# initial value only (no explicit reset in that always block), so the initial = 16'hFFFF covers reset.
# Verify select_reg has no separate reset assignment that would override:
if re.search(r"select_reg <= 16'd0", ds):
    print('  FAIL  select_reg 0-reset overrides FFFF'); fail.append('ds-selreg-reset')
else:
    print('  ok    no conflicting select_reg reset assignment (initial=FFFF governs)')

print()
if fail:
    print('STEP 6: ABORTED, nothing written  (%s)' % ', '.join(fail)); sys.exit(1)
open(CT,'w').write(ct); open(DS,'w').write(ds)
print('STEP 6: applied'); print('  %s' % CT); print('  %s' % DS)

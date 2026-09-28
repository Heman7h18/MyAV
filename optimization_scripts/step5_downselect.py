#!/usr/bin/env python3
"""
Step 5 -- narrow downselect_2048.v from 2048 channels to 16, and swap its
          multiplexer from pipe_mux_2048_1 to pipe_mux_16_1.

Same discipline as Steps 3/4: every edit is (regex, replacement, expected
count); the script ABORTS without writing if any count is wrong.

DELIBERATELY NOT TOUCHED (these are correctness-sensitive):
  * tlast_d[5:0], eob_tag_d[5:0], tdata_d[0:5], tuser_d[0:5], take_d[4:0]
      -> these are shift-register DEPTHS aligned to the 5-cycle mux latency
         and the 6-cycle path to the output FIFO push.  pipe_mux_16_1
         preserves the 5-cycle latency, so none of these change.
  * the mask-load FSM (select_take / load_done / new_mask / select_addr
         increment) -> unchanged; with 16 channels the host writes exactly
         one 32-bit mask word, so select_addr simply never leaves 0.
  * module name downselect_2048 -> kept, so chan_top needs no edit in Step 5
         (a cosmetic rename of the "2048" names is a later pass).
"""
import re
import sys

V = ('/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/'
     'fpga-src/axi_m2_channelizer/src/verilog/')
DS = V + 'downselect_2048.v'

text = open(DS).read()
orig = text

RULES = [
    ('select_reg 2048->16',
     r'reg \[2047:0\] select_reg = 2048\'d0;',
     "reg [15:0] select_reg = 16'd0;", 1),
    ('next_select_reg 2048->16',
     r'reg \[2047:0\] next_select_reg = 2048\'d0;',
     "reg [15:0] next_select_reg = 16'd0;", 1),
    ('curr_channel/chan_out 11->4',
     r'wire \[10:0\] curr_channel, chan_out;',
     'wire [3:0] curr_channel, chan_out;', 1),
    ('curr_channel tap 11->4',
     r'assign curr_channel = s_axis_tuser\[10:0\];',
     'assign curr_channel = s_axis_tuser[3:0];', 1),
    ('mux instance name',
     r'pipe_mux_2048_1 u_pipe_mux',
     'pipe_mux_16_1 u_pipe_mux', 1),
]

print('=' * 74)
print('STEP 5  downselect_2048.v  scalar/width rules')
print('=' * 74)
fail = []
for name, pat, rep, want in RULES:
    got = len(re.findall(pat, text))
    if got != want:
        print('  FAIL  %-34s matched %d, expected %d' % (name, got, want))
        fail.append(name)
        continue
    text = re.sub(pat, rep, text)
    print('  ok    %-34s x%d' % (name, got))

# --- replace the 64-way mask-write case with a single 16-bit write ----------
print()
print('=' * 74)
print('Collapse the 64-word mask case -> single 16-bit word')
print('=' * 74)
# Match the whole case(select_addr) ... endcase block.
case_pat = re.compile(r'case \(select_addr\).*?endcase', re.DOTALL)
m = case_pat.search(text)
if not m:
    print('  FAIL  could not find case(select_addr) block')
    sys.exit(1)
old_case = m.group(0)
n_words = len(re.findall(r"6'd\d+\s*:", old_case))
print('  found case block with %d word entries (+ default)' % n_words)
if n_words != 64:
    print('  FAIL  expected 64 word entries, found %d' % n_words)
    fail.append('mask-case-count')
new_case = ('// 16 channels fit in one 32-bit mask word; select_addr is\n'
            '        // always 0, so the 64-way case collapses to a single write.\n'
            '        // Bit n of select_reg = channel n (n = 0..15).\n'
            '        next_select_reg[15:0] = select_dina[15:0];')
text = case_pat.sub(new_case, text)
print('  ok    replaced with single next_select_reg[15:0] <= select_dina[15:0]')

# --- residue check ----------------------------------------------------------
print()
print('=' * 74)
print('RESIDUE CHECK  (2048-era widths that must be gone)')
print('=' * 74)
res = []
for n, line in enumerate(text.split('\n'), 1):
    # select_reg / curr_channel / mux references only -- NOT tlast_d[5:0] etc.
    if re.search(r"\[2047:|2048'd|pipe_mux_2048|"
                 r"(?:curr_channel|chan_out)\b.*\[10:0\]|"
                 r"s_axis_tuser\[10:0\]", line):
        res.append((n, line.strip()))
if res:
    for n, l in res:
        print('  line %-4d %s' % (n, l))
    fail.append('residue')
else:
    print('  none -- clean')

# --- confirm the depth shift-registers are UNTOUCHED ------------------------
print()
print('  guard: shift-register depths preserved (must all be present):')
for tok in ('reg [4:0] take_d;', 'reg [5:0] tlast_d;', 'reg [5:0] eob_tag_d;',
            'reg [DATA_WIDTH-1:0] tdata_d[0:5];', 'reg [23:0] tuser_d[0:5];'):
    ok = tok in text
    print('    %-40s %s' % (tok, 'present' if ok else '*** MISSING ***'))
    if not ok:
        fail.append('depth:' + tok)

print()
if fail:
    print('STEP 5: ABORTED, file NOT written  (%s)' % ', '.join(fail))
    sys.exit(1)
open(DS, 'w').write(text)
print('STEP 5: applied, %d -> %d bytes' % (len(orig), len(text)))
print('  %s' % DS)

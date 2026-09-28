#!/usr/bin/env python3
"""
Step 7 -- chan_top tuser remap for the fixed 16-point xfft, + FFT_MAX.

The IP swap (ip/xfft/xfft.xci transform_length 2048->16) is already done.
The 16-pt IP emits a 16-bit m_axis_data_tuser instead of 24-bit.  This script:
  - renames the FFT's tuser net to fft_tuser_raw [15:0]
  - remaps it into the 24-bit fft_tuser the downstream expects
  - FFT_MAX 2048 -> 16

Config FSM, config word 0x0004, PFB_MSB, NUM_TAPS(512 from Step6) all UNCHANGED
-- HemP's Phase 0 sim proved 0x0004 drives a length-16 IP to correct 16-pt output.

Verified tuser layout (IP C_M_AXIS_DATA_TUSER_WIDTH=16, xk_index, BFP):
  raw[3:0]  = XK_INDEX (channel 0..15), byte-aligned so raw[7:4] are pad
  raw[12:8] = BLK_EXP  (0..4)
The exponent is at [12:8], NOT [8:4] -- [8:4] = {BLK_EXP[0],4'b0} = only {0,16},
which was the original xfft_16 bug.
"""
import re, sys
V = ('/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/'
     'fpga-src/axi_m2_channelizer/src/verilog/')
CT = V + 'chan_top_2x_2048M_16iw_16ow_32tps.v'
text = open(CT).read(); orig = text
fail = []

REMAP = (
"// FFT tuser remap -- fixed 16-point xfft emits a 16-bit byte-aligned tuser:\n"
"//   raw[3:0]  XK_INDEX (channel 0..15); raw[7:4] are pad zeros\n"
"//   raw[12:8] BLK_EXP  (block floating-point exponent 0..4)\n"
"// Downstream (exp_shifter/downselect) use the 24-bit layout: index at [10:0],\n"
"// exponent at [20:16].  Exponent source is [12:8] NOT [8:4] -- XK_INDEX is\n"
"// byte-aligned so BLK_EXP starts at bit 8; reading [8:4] yields {BLK_EXP[0],0}\n"
"// = only {0,16}, the original xfft_16 remap bug.\n"
"assign fft_tuser[10:0]  = {7'd0, fft_tuser_raw[3:0]};\n"
"assign fft_tuser[15:11] = 5'd0;\n"
"assign fft_tuser[20:16] = fft_tuser_raw[12:8];\n"
"assign fft_tuser[23:21] = 3'd0;\n")

RULES = [
    # add the 16-bit raw net right after the fft_tuser declaration
    ('declare fft_tuser_raw',
     r'wire \[23:0\] fft_tuser;\n',
     'wire [23:0] fft_tuser;\nwire [15:0] fft_tuser_raw;   // raw 16-bit tuser from the 16-pt xfft\n', 1),
    # FFT instance drives the raw net now
    ('FFT instance tuser -> raw',
     r'\.m_axis_data_tuser\(fft_tuser\),',
     '.m_axis_data_tuser(fft_tuser_raw),', 1),
    # insert the remap right after the fft_tdata I/Q-swap assign
    ('insert remap after fft_tdata assign',
     r"(assign fft_tdata = \{fft_tdata_s\[LOWER_IDX:0\],fft_tdata_s\[UPPER_IDX:HALF_IDX\]\};\n)",
     r"\1\n" + REMAP, 1),
    ('FFT_MAX 2048 -> 16',
     r"assign FFT_MAX = 32'd2048;",
     "assign FFT_MAX = 32'd16;", 1),
]
print('='*72); print('Step 7  chan_top tuser remap'); print('='*72)
for name, pat, rep, want in RULES:
    got = len(re.findall(pat, text))
    if got != want:
        print('  FAIL  %-38s matched %d, expected %d' % (name, got, want)); fail.append(name); continue
    text = re.sub(pat, rep, text)
    print('  ok    %-38s x%d' % (name, got))

# guards: things that MUST remain unchanged
for tok, lbl in [("assign fft_config_tdata = {11'd0,nfft};", 'config word {11,nfft} kept'),
                 ("next_nfft = 5'b00100;", 'nfft=4 for FFT_16 kept'),
                 ("assign PFB_MSB = 32'd39;", 'PFB_MSB=39 kept'),
                 ("assign NUM_TAPS = 32'd512;", 'NUM_TAPS=512 kept'),
                 (".s_axis_tuser(fft_tuser),", 'exp_shifter still reads 24-bit fft_tuser')]:
    ok = tok in text
    print('  %s %s' % ('ok   ' if ok else 'FAIL ', lbl))
    if not ok: fail.append(lbl)

print()
if fail:
    print('STEP 7: ABORTED (%s)' % ', '.join(fail)); sys.exit(1)
open(CT,'w').write(text)
print('STEP 7 chan_top: applied  (%d -> %d bytes)' % (len(orig), len(text)))

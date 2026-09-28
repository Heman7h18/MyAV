#!/usr/bin/env python3
"""
Step 4 -- narrow mem_ctrl's address bus and shrink the tap staging ROM
          from 65536 x 25 to 512 x 25, pre-loaded with the real M=16 taps.

Address map (unchanged in structure, only narrowed):
    old 16-bit staging addr = {tap_col[4:0], phase[10:0]}   word = col*2048 + ph
    new  9-bit staging addr = {tap_col[4:0], phase[3:0]}    word = col*16   + ph

gen_tap_vec() emits the columns in exactly that order, which Gate V1 already
proved byte-for-byte, so rom[i] = taps[i] with no reordering.

Resolves the port width mismatch left open by Step 3:
    pfb_2x .taps_addr(rom_addr) is [3:0]; mem_ctrl's output becomes [3:0].
"""
import re
import struct
import sys

V = ('/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/'
     'fpga-src/axi_m2_channelizer/src/verilog/')
MEM = V + 'mem_ctrl_pfb_2x_2048Mmax_16iw_16ow_32tps.v'
ROM = V + 'pfb_2x_2048Mmax_16iw_16ow_32tps_dp_rom.v'
TAPS = '/home/avgarde/MyAV/M_16_taps_max16.bin'

DEPTH = 512
ADDR_MSB = 8          # 9-bit staging address
PHASE_MSB = 3         # 4-bit phase handed to the working tap RAMs
TERMINAL = DEPTH - 2  # FSM checks N-2 then idles, so last address written is N-1

fail = []


def apply(path, rules, label):
    text = open(path).read()
    print('=' * 74)
    print(label)
    print('=' * 74)
    for name, pat, rep, want in rules:
        got = len(re.findall(pat, text))
        if got != want:
            print('  FAIL  %-44s matched %d, expected %d' % (name, got, want))
            fail.append(name)
            continue
        text = re.sub(pat, rep, text)
        print('  ok    %-44s x%d' % (name, got))
    return text


# ---------------------------------------------------------------- mem_ctrl --
mem_rules = [
    ('output taps_addr 11->4',
     r'output \[10:0\] taps_addr,', 'output [3:0] taps_addr,', 1),
    ('decl wr_addr 16->9',
     r'reg \[15:0\] wr_addr, next_wr_addr;',
     'reg [%d:0] wr_addr, next_wr_addr;' % ADDR_MSB, 1),
    ('decl taps_addr_d1..d3 16->9',
     r'reg \[15:0\] taps_addr_d1, taps_addr_d2, taps_addr_d3;',
     'reg [%d:0] taps_addr_d1, taps_addr_d2, taps_addr_d3;' % ADDR_MSB, 1),
    ('decl taps_addr_int 16->9',
     r'reg \[15:0\] taps_addr_int, next_taps_addr;',
     'reg [%d:0] taps_addr_int, next_taps_addr;' % ADDR_MSB, 1),
    ('FSM terminal count 65534->510',
     r"taps_addr_int == 16'd65534",
     "taps_addr_int == 9'd%d" % TERMINAL, 1),
    ('tap-column we decode [15:11]->[8:4]',
     r'case \(taps_addr_d2\[15:11\]\)',
     'case (taps_addr_d2[%d:%d])' % (ADDR_MSB, PHASE_MSB + 1), 1),
    # Was an implicit 16->11 truncation to the phase field.  Made explicit:
    # same silicon, but the intent is now readable.
    ('taps_addr drives phase field only',
     r'assign taps_addr = taps_addr_d3;',
     'assign taps_addr = taps_addr_d3[%d:0];  // phase field only' % PHASE_MSB, 1),
]
mem_text = apply(MEM, mem_rules, 'mem_ctrl_pfb_2x_2048Mmax_16iw_16ow_32tps.v')

# -------------------------------------------------------------------- ROM --
rom_rules = [
    ('port addra 16->9',
     r'input \[15:0\] addra,', 'input [%d:0] addra,' % ADDR_MSB, 1),
    ('port addrb 16->9',
     r'input \[15:0\] addrb,', 'input [%d:0] addrb,' % ADDR_MSB, 1),
    ('rom array 65536->512',
     r'reg \[24:0\] rom \[65535:0\];',
     'reg [24:0] rom [%d:0];' % (DEPTH - 1), 1),
    ('decl addrb_d 16->9',
     r'reg \[15:0\] addrb_d;', 'reg [%d:0] addrb_d;' % ADDR_MSB, 1),
    ('decl addra_d 16->9',
     r'reg \[15:0\] addra_d;', 'reg [%d:0] addra_d;' % ADDR_MSB, 1),
]
rom_text = apply(ROM, rom_rules, 'pfb_2x_2048Mmax_16iw_16ow_32tps_dp_rom.v')

# --- replace the initial block with the real coefficients -------------------
print()
print('=' * 74)
print('ROM initial block -- bake in the real M=16 taps')
print('=' * 74)

raw = open(TAPS, 'rb').read()
if len(raw) != DEPTH * 4:
    print('  FAIL  %s is %d bytes, expected %d' % (TAPS, len(raw), DEPTH * 4))
    sys.exit(1)
taps = struct.unpack('>%di' % DEPTH, raw)          # big-endian int32
print('  read  %d words from %s' % (len(taps), TAPS))

lo, hi = -(1 << 24), (1 << 24) - 1
oor = [(i, v) for i, v in enumerate(taps) if not (lo <= v <= hi)]
if oor:
    print('  FAIL  %d taps outside 25-bit signed range: %s' % (len(oor), oor[:4]))
    fail.append('tap-range')
else:
    print('  ok    all %d taps inside 25-bit signed range [%d, %d]'
          % (DEPTH, lo, hi))

lines = rom_text.split('\n')
try:
    i0 = next(n for n, l in enumerate(lines) if l.strip() == 'initial')
    iLast = next(n for n, l in enumerate(lines)
                 if l.strip().startswith('rom[%d] =' % (65536 - 1)))
except StopIteration:
    print('  FAIL  could not locate the initial block')
    sys.exit(1)
if lines[iLast + 1].strip() != 'end':
    print('  FAIL  line after rom[65535] is %r, expected "end"'
          % lines[iLast + 1].strip())
    sys.exit(1)
print('  ok    located initial block: lines %d..%d (%d rom entries)'
      % (i0 + 1, iLast + 2, iLast - i0 - 1))

body = ['initial', 'begin',
        '    // PFB prototype coefficients, M=16, 2x oversampled, 32 taps/phase.',
        '    // Source : M_16_taps_max16.bin, generated by theseus-cores',
        '    //          channelizer.py Channelizer(M=16, max_M=16, gen_2X=True,',
        '    //          taps_per_phase=32, desired_msb=39, qvec=(16,15),',
        '    //          qvec_coef=(25,24)).gen_tap_file()',
        '    // Layout : addr = {tap_col[4:0], phase[3:0]}, i.e. col*16 + phase.',
        '    // Baking these in means the core comes out of configuration with a',
        '    // working filter; SR_RELOAD can still overwrite them at runtime.']
for i, v in enumerate(taps):
    body.append("    rom[%d] = 25'b%s;" % (i, format(v & 0x1FFFFFF, '025b')))
body.append('end')

rom_text = '\n'.join(lines[:i0] + body + lines[iLast + 2:])
print('  ok    wrote %d coefficient lines (%d nonzero)'
      % (DEPTH, sum(1 for v in taps if v)))

# ---------------------------------------------------------------- residue --
print()
print('=' * 74)
print('RESIDUE CHECK')
print('=' * 74)
res = []
for name, text in (('mem_ctrl', mem_text), ('dp_rom', rom_text)):
    for n, line in enumerate(text.split('\n'), 1):
        if re.search(r"\[15:\d+\]|16'd\d+|rom \[65535|\[10:0\]", line):
            res.append('  %s:%d  %s' % (name, n, line.strip()))
if res:
    print('\n'.join(res))
    fail.append('residue')
else:
    print('  none -- clean')

print()
if fail:
    print('STEP 4: ABORTED, nothing written  (%s)' % ', '.join(fail))
    sys.exit(1)

open(MEM, 'w').write(mem_text)
open(ROM, 'w').write(rom_text)
print('STEP 4: applied')
print('  %s' % MEM)
print('  %s' % ROM)

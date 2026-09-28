#!/usr/bin/env python3
import argparse
import struct
import numpy as np
import os
import sys

ap = argparse.ArgumentParser(
    description="Parse and validate a channelizer chan_results.bin capture."
)
ap.add_argument("-f", "--file", default="/home/avgarde/MyAV/chan_results.bin",
                help="chan_results.bin to parse")
args = ap.parse_args()

filepath = args.file
if not os.path.exists(filepath):
    sys.exit("no such file: %s" % filepath)
file_size = os.path.getsize(filepath)
num_records = file_size // 8

print("=" * 60)
print(f"PARSING CHAN_RESULTS.BIN ({file_size} bytes, {num_records} samples)")
print("=" * 60)

with open(filepath, "rb") as f:
    data = f.read()

# Array of 64-bit unsigned ints.
# BIG-endian: the RTL packs {7'd0, tlast, tuser[23:0], tdata[31:0]} and writes
# it MSB-first. A little-endian unpack puts the channel index into the I high
# byte instead of tuser, giving chan_idx == 0 for every record and leaving the
# reserved bits [63:57] non-zero in ~32% of records -- structurally impossible.
words = struct.unpack(f">{num_records}Q", data)

chan_counts = {ch: 0 for ch in range(16)}
chan_power = {ch: 0.0 for ch in range(16)}

first_samples = []

# round-robin tracking: consecutive records should advance +1 mod 16
rr_ok = 0
rr_total = 0
prev_ch = None

# tuser sideband tracking
eob_count = 0
eob_ok_all = True
pad_zero_all = True
bfp_seen = set()

for i, word in enumerate(words):
    # Extract fields
    tdata = word & 0xFFFFFFFF
    tuser = (word >> 32) & 0xFFFFFF
    tlast = (word >> 56) & 0x1

    # Extract I/Q components (16-bit signed)
    raw_q = tdata & 0xFFFF
    raw_i = (tdata >> 16) & 0xFFFF
    
    # 2's complement conversion
    q_val = np.int16(np.uint16(raw_q))
    i_val = np.int16(np.uint16(raw_i))
    
    # Metadata.
    # tuser layout, as built by chan_top + exp_shifter:
    #   [10:0]  channel index      (chan_top line 136)
    #   [15:11] zero padding       (chan_top line 137)
    #   [20:16] BFP block exponent (chan_top line 138)
    #   [22:21] zero padding
    #   [23]    eob_tag -- NOT padding. exp_shifter line 134 overwrites it with
    #           the FFT's tlast, which fires on the last bin of each M-point
    #           frame, i.e. channel M-1. So tuser reads 0x00000E then 0x80000F.
    chan_idx = tuser & 0x7FF
    bfp_exp = (tuser >> 16) & 0x1F
    eob_tag = (tuser >> 23) & 0x1
    pad_lo = (tuser >> 11) & 0x1F
    pad_hi = (tuser >> 21) & 0x3
    eob_ok_all = eob_ok_all and (eob_tag == (1 if chan_idx == 15 else 0))
    pad_zero_all = pad_zero_all and (pad_lo == 0) and (pad_hi == 0)
    if eob_tag:
        eob_count += 1


    # Accumulate power
    pwr = float(i_val)**2 + float(q_val)**2
    if chan_idx in chan_counts:
        chan_counts[chan_idx] += 1
        chan_power[chan_idx] += pwr

    # round-robin check
    if prev_ch is not None:
        rr_total += 1
        if (chan_idx - prev_ch) % 16 == 1:
            rr_ok += 1
    prev_ch = chan_idx


    bfp_seen.add(int(bfp_exp))

    if i < 16:
        first_samples.append((i, chan_idx, i_val, q_val, bfp_exp, tlast, tuser, eob_tag))

print("\n--- FIRST 16 SAMPLES SPECTRAL HEADER TRACE ---")
print(f"{'Sample':<8}{'tuser':<10}{'Channel':<10}{'Real (I)':<12}{'Imag (Q)':<12}"
      f"{'BFP Exp':<10}{'EOB':<6}{'TLAST':<6}")
print("-" * 76)
for idx, ch, i_v, q_v, exp_v, tl, tu, eob in first_samples:
    print(f"{idx:<8}{('0x%06X' % tu):<10}{ch:<10}{i_v:<12}{q_v:<12}"
          f"{exp_v:<10}{eob:<6}{tl:<6}")

print("\n--- PER-CHANNEL SPECTRAL ENERGY DISTRIBUTION ---")
print(f"{'Channel #':<12}{'Sample Count':<16}{'Total Power':<20}{'Avg Power/Sample':<20}{'RMS':<12}")
print("-" * 80)
for ch in range(16):
    cnt = chan_counts[ch]
    tot_p = chan_power[ch]
    avg_p = (tot_p / cnt) if cnt > 0 else 0.0
    rms = np.sqrt(avg_p)
    print(f"Ch {ch:<8}{cnt:<16}{tot_p:<20.1f}{avg_p:<20.1f}{rms:<12.2f}")

# --------------------------------------------------------------------------
# VALIDATION -- measured, not asserted. Each check prints its own numbers.
# --------------------------------------------------------------------------
print("\n--- VALIDATION ---")

counts = [chan_counts[ch] for ch in range(16)]
present = [ch for ch in range(16) if chan_counts[ch] > 0]
missing = [ch for ch in range(16) if chan_counts[ch] == 0]

check_present = len(missing) == 0
print("  channels present      : %d / 16   %s"
      % (len(present), "OK" if check_present else "MISSING %s" % missing))

nonzero = [c for c in counts if c > 0]
check_equal = bool(nonzero) and min(nonzero) == max(nonzero) and check_present
if nonzero:
    print("  samples per channel   : min %d  max %d   %s"
          % (min(nonzero), max(nonzero), "OK (equal)" if min(nonzero) == max(nonzero)
             else "UNEQUAL"))
else:
    print("  samples per channel   : no channels populated")

rr_rate = (100.0 * rr_ok / rr_total) if rr_total else 0.0
check_rr = rr_rate == 100.0
print("  round-robin +1 mod 16 : %d / %d steps = %.2f%%   %s"
      % (rr_ok, rr_total, rr_rate, "OK" if check_rr else "BROKEN"))

check_accounted = sum(counts) == num_records
print("  records accounted for : %d / %d   %s"
      % (sum(counts), num_records, "OK" if check_accounted else "SOME OUT OF RANGE 0..15"))

# tuser sidebands
print("  BFP exponents seen    : %s" % sorted(bfp_seen))
check_eob = eob_ok_all and eob_count == counts[15]
print("  eob_tag tuser[23]     : %d set, expected %d (once per 16-ch frame, on ch15)   %s"
      % (eob_count, counts[15], "OK" if check_eob else "MISMATCH vs ch15"))
print("  tuser padding zero    : %s   %s"
      % (pad_zero_all, "OK" if pad_zero_all else "[15:11] or [22:21] NON-ZERO"))

passed = (check_present and check_equal and check_rr and check_accounted
          and check_eob and pad_zero_all)
print("=" * 60)
print("RESULT: %s" % ("PASS" if passed else "FAIL"))
print("=" * 60)
sys.exit(0 if passed else 1)

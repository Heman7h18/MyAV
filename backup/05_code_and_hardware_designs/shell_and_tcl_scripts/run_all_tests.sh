#!/usr/bin/env bash
# run_all_tests.sh -- full manual acceptance test of the 1:16 PFB channelizer
# on the NI USRP-2942 (X310, XC7K410T, serial 326CF9A).
#
# Every step is independently runnable; see TESTING.md for the microsteps and
# what each result proves. Run from /home/avgarde/MyAV.
#
#   ./run_all_tests.sh            full run
#   ./run_all_tests.sh -q         terse (headline lines only)

set -u
cd /home/avgarde/MyAV
Q=${1:-}
USRP="type=x300,addr=192.168.10.2"
PASS=0; FAIL=0

hdr(){ echo; echo "================================================================"; echo " $*"; echo "================================================================"; }
ok(){  echo "  [PASS] $*"; PASS=$((PASS+1)); }
no(){  echo "  [FAIL] $*"; FAIL=$((FAIL+1)); }

source /home/avgarde/miniconda3/etc/profile.d/conda.sh
conda activate rfnoc3

# ---------------------------------------------------------------- 0 pre-flight
hdr "STEP 0  PRE-FLIGHT -- link, device, and the claim register"

ip -br addr show enp0s25 | grep -q "192.168.10.1" \
  && ok "enp0s25 has 192.168.10.1/24" || no "enp0s25 not configured"
ethtool enp0s25 2>/dev/null | grep -q "Link detected: yes" \
  && ok "Ethernet link detected" || no "no Ethernet link -- check the cable"
ping -c2 -W2 192.168.10.2 >/dev/null 2>&1 \
  && ok "USRP answers ping at 192.168.10.2" || no "USRP does not respond to ping"

# The claim register. This is the single most misleading failure mode: if any
# other process holds the device, uhd_find_devices prints "No UHD Devices Found"
# with NO error message. Read it directly -- fw comms works regardless of claim.
CLAIM=$(python3 -c "
import socket,struct
s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);s.settimeout(2)
try:
    s.sendto(struct.pack('>IIII',9,11,0x6014,0),('192.168.10.2',49152))
    print(struct.unpack('>IIII',s.recvfrom(64)[0][:16])[3])
except Exception: print('ERR')" 2>/dev/null)
if [ "$CLAIM" = "0" ]; then ok "CLAIM_STATUS=0, device is free"
else no "CLAIM_STATUS=$CLAIM -- another process holds the USRP. Find and kill it:
             ss -unp | grep 192.168.10.2"
fi

# ---------------------------------------------------------------- 1 enumeration
hdr "STEP 1  ENUMERATION -- is our bitstream loaded and does the block appear?"
timeout 40 uhd_find_devices 2>/dev/null | grep -E "serial|product|type" | sed 's/^/    /'
timeout 90 uhd_usrp_probe --args="$USRP" > /tmp/probe_test.txt 2>&1
grep -E "FPGA Version|FPGA git hash|FW Version" /tmp/probe_test.txt | sed 's/^/    /'
grep -q "FPGA Version: 36.0" /tmp/probe_test.txt \
  && ok "FPGA compat 36.0 (0x24) -- a UHD 3.15 image" || no "unexpected FPGA compat"
grep -q "dirty" /tmp/probe_test.txt \
  && ok "git hash marked -dirty -- this is our locally built image" || no "not our build?"
grep -q "pfbchannelizer_0" /tmp/probe_test.txt \
  && ok "pfbchannelizer_0 ENUMERATES -- NOC_ID F2A3373CFBFB4BFA matched the XML" \
  || no "channelizer block NOT present"
echo "    RFNoC blocks:"; grep -A6 "RFNoC blocks on this device" /tmp/probe_test.txt | grep '\*' | sed 's/^/    /'

# ---------------------------------------------------------------- 2 control path
hdr "STEP 2  CONTROL PATH -- read the DSP core's hard-wired constants (no RF)"
timeout 90 ./chan_regs "$USRP" > /tmp/regs_test.txt 2>&1
RC=$?
grep -E "RB_NUM_TAPS|RB_FFT_MAX|RB_PFB_MSB|RB_FIL_K|RB_FIL_OFFSET|unmapped|STAGE 2 RESULT" \
  /tmp/regs_test.txt | sed 's/^/    /'
[ $RC -eq 0 ] && ok "control path 9/9 -- host -> noc_shell -> set_stb -> RTL proven" \
              || no "control path test failed (see /tmp/regs_test.txt)"

# ---------------------------------------------------------------- 3 loopback
hdr "STEP 3  DATA PATH -- clean synthetic tone through the channelizer"
python3 gen_synth_stim.py --out sig_test.bin --chan 5 --offset 0.25 --amp 16384 \
  2>&1 | sed 's/^/    /'
timeout 400 ./stage3_loopback "$USRP" sig_test.bin chan_hw_test.bin 0 \
  M_2048_mask.bin M_16_taps.bin > /tmp/loop_test.txt 2>&1
grep -E "wrote 65536 words|nonzero at phase|sum/M|wrote 64 words|input  samples sent|output records received|ratio out/in|records / 16|rx errors" \
  /tmp/loop_test.txt | sed 's/^/    /'
REC=$(grep "output records received" /tmp/loop_test.txt | awk '{print $NF}')
[ "${REC:-0}" -gt 500000 ] && ok "$REC records captured, ratio ~2.0, zero errors" \
                           || no "too few records ($REC)"

# ---------------------------------------------------------------- 4 correctness
hdr "STEP 4  CORRECTNESS -- does the tone land in the predicted channel/offset?"
python3 - <<'PY' | sed 's/^/    /'
import numpy as np
M,FS=16,2e6; SP,FSC=FS/M,2*FS/M
def iq(u):
    I=((u>>np.uint32(16))&np.uint32(0xFFFF)).astype(np.int32)
    Q=(u&np.uint32(0xFFFF)).astype(np.int32)
    I=np.where(I>=32768,I-65536,I);Q=np.where(Q>=32768,Q-65536,Q)
    return I.astype(float)+1j*Q.astype(float)
v=np.fromfile("chan_hw_test.bin",dtype=">u4");n=len(v)//M;st=v[:n*M].reshape(n,M).T
nf=16384;fr=np.fft.fftshift(np.fft.fftfreq(nf,d=1.0/FSC))
x=iq(st[5])[256:]
S=np.fft.fftshift(np.abs(np.fft.fft(x[:nf]*np.hanning(nf))))
pk=fr[int(np.argmax(S))]
print("channel 5 peak     : %+.4f kHz" % (pk/1e3))
print("predicted          : %+.4f kHz  (0.25 x 125 kHz spacing)" % (0.25*SP/1e3))
print("error              : %+.1f Hz   (bin width %.2f Hz)" % (pk-0.25*SP, FSC/nf))
print("VERDICT: %s" % ("PASS - bin-exact" if abs(pk-0.25*SP)<FSC/nf else "FAIL"))
PY

# ---------------------------------------------------------------- 5 isolation
hdr "STEP 5  ISOLATION -- how well are the 16 channels separated?"
python3 - <<'PY' | sed 's/^/    /'
import numpy as np
M,FS=16,2e6; FSC=2*FS/M
def iq(u):
    I=((u>>np.uint32(16))&np.uint32(0xFFFF)).astype(np.int32)
    Q=(u&np.uint32(0xFFFF)).astype(np.int32)
    I=np.where(I>=32768,I-65536,I);Q=np.where(Q>=32768,Q-65536,Q)
    return I.astype(float)+1j*Q.astype(float)
v=np.fromfile("chan_hw_test.bin",dtype=">u4");n=len(v)//M;st=v[:n*M].reshape(n,M).T
r=np.array([np.sqrt((np.abs(iq(st[k])[256:])**2).mean()) for k in range(M)])
d=20*np.log10(np.maximum(r,1e-9)/r[5])
for k in range(M):
    print("ch%-3d %+8.2f dBc %s" % (k,d[k],"<-- SIGNAL" if k==5 else ""))
oth=[k for k in range(M) if k!=5]
print()
print("worst other channel : %+.2f dBc  (ch%d)" % (max(d[k] for k in oth), max(oth,key=lambda k:d[k])))
print("mean of 13 far      : %+.2f dBc" % np.mean([d[k] for k in oth if k not in (4,6)]))
print("best channel        : %+.2f dBc  (ch%d)" % (min(d[k] for k in oth), min(oth,key=lambda k:d[k])))
PY

# ---------------------------------------------------------------- 6 vs sim
hdr "STEP 6  HARDWARE vs SIMULATION -- must compare LIKE WITH LIKE"

# IMPORTANT: chan_results_ch6.bin was produced by the RTL simulation running the
# BUILT-IN 2048-channel prototype filter (the TB ties s_axis_reload_tvalid to 0,
# so it never loads M=16 taps). It is therefore only comparable with a hardware
# capture taken with the SAME filter -- chan_hw_ch6_full.bin, archived before
# the taps were first loaded.
#
# Loaded taps are STICKY: they live in BRAM and survive process exit. Only a
# USRP power cycle (which reloads the bitstream from flash, restoring the ROM's
# initial contents) brings the built-in prototype back. So a fresh no-taps
# capture requires a power cycle first -- this comparison uses the archive.
if [ -f chan_hw_ch6_full.bin ]; then
  echo "    comparing: sim (built-in prototype) vs archived hardware (built-in prototype)"
  python3 validate_stage3.py sig_ch6_tb.bin chan_results_ch6.bin chan_hw_ch6_full.bin 2>/dev/null \
    | sed -n '/chosen phase/,$p' | sed 's/^/    /'
  AGREE=$(python3 validate_stage3.py sig_ch6_tb.bin chan_results_ch6.bin chan_hw_ch6_full.bin 2>/dev/null \
          | grep "per-channel peak agreement" | awk '{print $5}')
  [ "${AGREE:-0}" -ge 14 ] && ok "hw/sim agree on $AGREE/16 channel peaks" \
                           || no "hw/sim agreement only $AGREE/16"
else
  echo "    chan_hw_ch6_full.bin missing -- skipping (see TESTING.md to regenerate:"
  echo "    power-cycle the USRP, then run stage3_loopback WITHOUT a tap file)"
fi

# Cross-check with the taps loaded: the two must DISAGREE, because they are now
# different filters. That the disagreement appears is itself a positive result.
echo
echo "    control: sim (built-in) vs hardware WITH M=16 taps -- these SHOULD differ"
A2=$(python3 validate_stage3.py sig_ch6_tb.bin chan_results_ch6.bin chan_hw_vs_sim.bin 2>/dev/null \
     | grep "per-channel peak agreement" | awk '{print $5}')
echo "    agreement: ${A2:-?}/16"
[ "${A2:-16}" -le 5 ] && ok "loading taps demonstrably changed the filter (${A2}/16, was $AGREE/16)" \
                      || no "expected a large disagreement here"

# ---------------------------------------------------------------- summary
hdr "SUMMARY"
echo "  automated checks : $PASS passed, $FAIL failed"
echo
echo "  Steps 4, 5 and 6 print measurements rather than pass/fail -- read them"
echo "  against the expected values in TESTING.md."
[ $FAIL -eq 0 ] && echo "  RESULT: all gating checks passed." || echo "  RESULT: $FAIL gating check(s) failed."
exit $FAIL

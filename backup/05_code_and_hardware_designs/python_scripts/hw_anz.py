#!/usr/bin/env python3
"""hw_anz.py -- analyse a HARDWARE channelizer capture.

Hardware format differs from simulation:
  sim : 8-byte records {7'd0, tlast, tuser[23:0], tdata[31:0]}  -- has tuser
  hw  : 4-byte sc16 records (I,Q) only -- m_axis_tuser is UNCONNECTED at
        noc_block_channelizer.v:342, so there is no channel index in the stream.
So hardware MUST be de-interleaved BY POSITION: record r -> channel r % 16.
"""
import sys, numpy as np

M=16; FS_IN=2e6; SPACING=FS_IN/M; FS_CH=2.0*FS_IN/M      # 125 kHz spacing, 250 kS/s per ch
GOLD={5:31.25, 10:31.25, 12:31.25, 3:-41.5039, 2:41.2598}

path=sys.argv[1]
# HW capture = BIG-ENDIAN 32-bit words, I = bits[31:16], Q = bits[15:0]
# (matches the FPGA tdata layout; this is what validate_stage3.py uses).
# Reading it as little-endian int16 pairs slices I/Q out of the wrong bytes
# and turns a clean tone into noise -- that was a real bug here.
w=np.fromfile(path, dtype='>u4')
n=len(w)
I=np.frombuffer(np.ascontiguousarray((w>>16).astype('<u2')).tobytes(),dtype='<i2').astype(np.float64)
Q=np.frombuffer(np.ascontiguousarray((w&0xFFFF).astype('<u2')).tobytes(),dtype='<i2').astype(np.float64)
x=I+1j*Q
print("="*70); print("HW CAPTURE:", path); print("="*70)
print("  sc16 records      : %d"%n)
print("  frames (rec/16)   : %.4f   %s"%(n/16, "whole" if n%16==0 else "*** PARTIAL ***"))

SKIP=64

# The capture does not necessarily start on channel 0 -- m_axis_tuser is
# unconnected in hardware, so there is no channel tag to key on.  Sweep all 16
# de-interleave phases and pick the one that best matches the golden tones.
def peak_of(stream):
    N=1<<int(np.floor(np.log2(len(stream)))); N=min(N,16384)
    X=np.fft.fftshift(np.abs(np.fft.fft(stream[:N]*np.hanning(N))))
    fr=np.fft.fftshift(np.fft.fftfreq(N,1/FS_CH))
    return fr[int(np.argmax(X))]/1e3, FS_CH/N

best_ph, best_err = 0, 1e18
for ph in range(M):
    tot=0.0
    for k,g in GOLD.items():
        s=x[ph:][k::M][SKIP:]
        if len(s)<1024: tot=1e18; break
        f,_=peak_of(s); tot+=abs(f-g)
    if tot<best_err: best_err, best_ph = tot, ph
print("  de-interleave phase: %d  (total golden error %.3f kHz)"%(best_ph,best_err))
x = x[best_ph:]

ok=True
print("\n  ch   peak kHz    golden      error       verdict")
print("  " + "-"*56)
for k in range(M):
    s=x[k::M][SKIP:]
    N=1<<int(np.floor(np.log2(len(s)))); N=min(N,16384)
    X=np.fft.fftshift(np.abs(np.fft.fft(s[:N]*np.hanning(N))))
    fr=np.fft.fftshift(np.fft.fftfreq(N,1/FS_CH))
    f=fr[int(np.argmax(X))]/1e3
    if k in GOLD:
        err=(f-GOLD[k])*1e3
        good=abs(err) < 2*(FS_CH/N)
        ok &= good
        print("  %2d  %+9.4f  %+9.4f  %+8.1f Hz   %s"%(k,f,GOLD[k],err,"OK" if good else "*** OFF ***"))
    else:
        print("  %2d  %+9.4f        --         --"%(k,f))
print("\n  bin width %.2f Hz"%(FS_CH/N))
print("  VERDICT: %s\n"%("PASS -- golden mapping on hardware" if ok else "FAIL"))
sys.exit(0 if ok else 1)

#!/usr/bin/env python3
"""soak_report.py -- summarise a soak log.  Usage: soak_report.py soak_logs/soak_*_rate.log"""
import re, sys, glob
files = sys.argv[1:] or sorted(glob.glob('/home/avgarde/MyAV/soak_logs/*_rate.log'))
if not files: sys.exit("no logs")
f = files[-1]
rate_re = re.compile(r'inst(\d+)\s+(\d+) rec/s\s+ovf\s+(\d+)')
per = {}
first = last = None
lines = 0
for ln in open(f, errors='replace'):
    if first is None and 'T' in ln[:20]: first = ln[:19]
    if 'T' in ln[:20]: last = ln[:19]
    for m in rate_re.finditer(ln):
        i, r, o = int(m.group(1)), int(m.group(2)), int(m.group(3))
        d = per.setdefault(i, {'n':0,'sum':0,'min':10**9,'max':0,'ovf':0,'zero':0,'low':0})
        d['n'] += 1; d['sum'] += r; d['ovf'] += o
        d['min'] = min(d['min'], r); d['max'] = max(d['max'], r)
        if r == 0: d['zero'] += 1
        if r < 350000: d['low'] += 1
    lines += 1
print("\n=== %s ===" % f)
print("  window : %s  ->  %s   (%d lines)" % (first, last, lines))
if not per: sys.exit("  no per-second rate lines found")
for i in sorted(per):
    d = per[i]
    hrs = d['n']/3600.0
    print("\n  inst%d   %d samples (%.2f h of per-second reports)" % (i, d['n'], hrs))
    print("    mean rec/s   %10.0f" % (d['sum']/d['n']))
    print("    min / max    %10d / %d" % (d['min'], d['max']))
    print("    TOTAL ovf    %10d" % d['ovf'])
    print("    seconds at 0 rec/s          %6d" % d['zero'])
    print("    seconds under 350k rec/s    %6d   (%.4f%% of run)" % (d['low'], 100.0*d['low']/d['n']))
    verdict = "CLEAN" if (d['ovf']==0 and d['zero']==0 and d['low']==0) else "DEGRADED -- inspect"
    print("    VERDICT      %s" % verdict)
print()

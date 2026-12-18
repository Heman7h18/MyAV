#!/usr/bin/env python3
"""Verify the v5 image (v4.5 + fp_uart) before it may be called flashable. Copied 2026-10-14 from build 2's
verify_image.py; only change: the new image must also differ from build 2 (fb808fd5) and the antsw image (280d7a05).
Local only. Read-only.
usage: verify_image.py <impl_out_dir>
Checks (all must PASS):
 - x300.bin size == 15,877,916 bytes (the v3 image that is flashed and working, same device/format)
 - .bin starts with 32 x FF, then the bus-width pattern 000000BB 11220044 FFFFFFFF FFFFFFFF, then the
   sync word AA995566 at byte 48 -- identical to the working v3 .bin
 - device IDCODE in the .bin == the one in the v3 .bin (XC7K410T)
 - .bin == the configuration data inside x300.bit (the .bit minus its Xilinx header), byte for byte
 - post-route timing summary: "All user specified timing constraints are met", WNS/WHS/WPWS >= 0,
   0 failing endpoints; bus_clk and ce_clk rows present and >= 0
 - route status: 0 routing errors, 0 unrouted nets;  DRC: 0 errors (critical warnings are listed)
 - every report newer than the checkpoint it came from
"""
import hashlib, os, re, sys
d = sys.argv[1]
V3 = "/home/avgarde/MyAV/bitstream_archive/v3_build_outputs_20260923/build/usrp_x310_fpga_RFNOC_HG.bin"
res = []
def chk(n, ok, det=""): res.append((n, bool(ok), det))
b = open(os.path.join(d, "x300.bin"), "rb").read()
bit = open(os.path.join(d, "x300.bit"), "rb").read()
v3 = open(V3, "rb").read()
md5 = lambda x: hashlib.md5(x).hexdigest()
chk("size == 15,877,916 bytes (same as the working v3 .bin)", len(b) == 15877916 == len(v3), f"{len(b):,} (v3 {len(v3):,})")
hdr = bytes.fromhex("ff" * 32 + "000000bb11220044ffffffffffffffff" + "aa995566")
chk("header: 32 x FF, bus-width pattern 000000BB 11220044, sync word AA995566 at byte 48", b[:52] == hdr and v3[:52] == hdr,
    b[:52].hex()[-40:])
def idcode(x):
    i = x.find(bytes.fromhex("30018001")); return x[i + 4:i + 8].hex() if i >= 0 else None
chk("device IDCODE == v3 image's", idcode(b) is not None and idcode(b) == idcode(v3), f"{idcode(b)} (v3 {idcode(v3)})")
off = bit.find(bytes.fromhex("ffffffff"))
chk(".bin == configuration data of x300.bit (byte for byte after the .bit header)", off > 0 and bit[off:] == b,
    f".bit header {off} bytes, .bit {len(bit):,}")
chk(".bin differs from v3, build 1, build 2 and the antsw image (it is a new image)", md5(b) not in (md5(v3), "db211c198f1c77a25e622f755797e1cb",
    "fb808fd52f2b9d06bba267ad99679305", "280d7a051bfa1dc2641b4bf2d85e61e0"), f"md5 {md5(b)}")

ts = open(os.path.join(d, "post_route_timing_summary.rpt")).read()
chk('timing summary: "All user specified timing constraints are met."', "All user specified timing constraints are met." in ts)
m = re.search(r"WNS\(ns\)\s+TNS\(ns\)\s+TNS Failing Endpoints\s+TNS Total Endpoints\s+WHS\(ns\)\s+THS\(ns\)\s+THS Failing Endpoints\s+THS Total Endpoints\s+WPWS\(ns\)\s+TPWS\(ns\)\s+TPWS Failing Endpoints\s+TPWS Total Endpoints\s*\n[-\s]+\n\s*(.+)", ts)
vals = m.group(1).split() if m else []
if len(vals) >= 12:
    wns, tns, tf, tt, whs, ths, hf, ht, wp, tp, pf, pt = vals[:12]
    chk("design WNS >= 0, WHS >= 0, WPWS >= 0, 0 failing endpoints (setup, hold, pulse width)",
        float(wns) >= 0 and float(whs) >= 0 and float(wp) >= 0 and tf == hf == pf == "0",
        f"WNS {wns} ({tt} endpoints)  WHS {whs} ({ht})  WPWS {wp} ({pt})  failing {tf}/{hf}/{pf}")
else:
    chk("design timing table parsed", False, "table not found")
clk = {}
sec = ts.split("Intra Clock Table")[1].split("Inter Clock Table")[0] if "Intra Clock Table" in ts else ""
for line in sec.splitlines():
    t = line.split()
    if len(t) >= 9 and t[0] in ("bus_clk", "ce_clk", "radio_clk", "ioport2_clk") and t[0] not in clk:
        clk[t[0]] = (t[1], t[5])
chk("radio_clk (fp_uart), bus_clk and ce_clk rows present, setup and hold slack >= 0", all(k in clk and float(clk[k][0]) >= 0 and float(clk[k][1]) >= 0 for k in ("radio_clk", "bus_clk", "ce_clk")),
    "  ".join(f"{k}: WNS {v[0]} WHS {v[1]}" for k, v in clk.items()))
rs = open(os.path.join(d, "route_status.rpt")).read()
g = lambda k: (re.search(r"# of " + k + r"[.\s]*:\s*(\d+)", rs) or [None, None])[1]
chk("route status: 0 nets with routing errors, every routable net fully routed", g("nets with routing errors") == "0" and g("routable nets") is not None
    and g("routable nets") == g("fully routed nets"), f"errors {g('nets with routing errors')}, routable {g('routable nets')}, fully routed {g('fully routed nets')}")
drc = open(os.path.join(d, "post_imp_drc.rpt")).read()
rows = re.findall(r"^\|\s*(\S+)\s*\|\s*(Error|Critical Warning|Warning|Advisory)\s*\|.*\|\s*(\d+)\s*\|\s*$", drc, re.M)
errs = [(r, n) for r, sv, n in rows if sv == "Error"]
crit = [(r, n) for r, sv, n in rows if sv == "Critical Warning"]
chk("DRC: 0 violations of severity Error", rows and not errs, f"errors {errs}; critical warnings {crit}; {len(rows)} rule rows")
dcp = os.path.getmtime(os.path.join(d, "post_route.dcp"))
chk("reports written after the final checkpoint (not stale)", all(os.path.getmtime(os.path.join(d, f)) >= dcp - 1
    for f in ("post_route_timing_summary.rpt", "route_status.rpt", "x300.bit", "x300.bin")))
print(f"== image {d}")
print(f"   x300.bin md5 {md5(b)}   x300.bit md5 {md5(bit)}")
for n, ok, det in res: print(f"  {'PASS' if ok else 'FAIL'}  {n}  {det}")
v = all(ok for _, ok, _ in res)
print(f"  IMAGE VERDICT: {'PASS -- flashable by the CONSTRAINTS rules (flash the .bin, not the .bit)' if v else 'FAIL -- NOT flashable'}")
sys.exit(0 if v else 1)

#!/usr/bin/env python3
"""v6.1 ONE-LANE copy (2026-12-18): 1 DDC + 1 lane, HG.
Verify the v6 image (4 x DDC + 4 x v6 1:4 lane + v6_sync_ctrl + fp_uart) before it may be called flashable.
Copied 2026-11-11 from v5/build/verify_image_v5.py; changes: this PC's paths; the new image must also differ from the
v5 image and from EVERY .bin archived in bitstream_archive/; the v6 content of the routed netlist (reports_v6.tcl:
exact instance names + module) and its minimum size per lane; check_timing no worse than the v5 image's; no XDC
critical warning that the v5 build did not have.
Local only. Read-only.
usage: verify_image_v6.py <impl_out_dir> <reports_v6 result.txt> <Ettus build.log of this build>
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
V3 = "/home/avgarde-imsi-2/MyAV/bitstream_archive/v3_build_outputs_20260923/build/usrp_x310_fpga_RFNOC_HG.bin"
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
ARCH = "/home/avgarde-imsi-2/MyAV/bitstream_archive"
olds = {}
for root, _, files in os.walk(ARCH):
    for fn in files:
        if fn.endswith(".bin") and not os.path.samefile(os.path.join(root, fn), os.path.join(d, "x300.bin")):
            olds[md5(open(os.path.join(root, fn), "rb").read())] = os.path.join(root, fn)
chk(".bin differs from every .bin in bitstream_archive/ (it is a new image)", md5(b) not in olds,
    f"md5 {md5(b)}; {len(olds)} archived images compared" + (f"; SAME AS {olds[md5(b)]}" if md5(b) in olds else ""))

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
chk("DRC: 0 violations of severity Error", "Report DRC" in drc and not errs, f"errors {errs}; critical warnings {crit}; {len(rows)} rule rows")
rv, ended, ckp = {}, False, None
for line in open(sys.argv[2]):
    t = line.split()
    if t and t[0] == "CELLS":
        rv[t[1]] = (int(t[2]), t[3], t[4:])
    elif t and t[0] == "END":
        ended = True
    elif t and t[0] == "CHECKPOINT":
        ckp = t[1]
want = dict(channelizer=1, lane=1, resampler=1, core=1, sync_lane=1, raw=1, dbfs=1, sync_ctrl=1, ddc=1, fp_uart=1)   # ONE lane   # v6.1: + raw, dbfs v6.1: + raw, dbfs
chk("reports_v6 result complete and of this checkpoint", ended and ckp == os.path.join(d, "post_route.dcp"), f"checkpoint {ckp}")
chk("routed netlist: v6 instances by exact name and module: " + ", ".join(f"{k} x{v}" for k, v in want.items()),
    all(rv.get(k, (None,))[0] == v for k, v in want.items()), "  ".join(f"{k} {rv.get(k, ('missing', ''))[:2]}" for k in want))
# size per lane from the hierarchical utilisation (gross optimisation-away check; OOC: resampler 70 DSP / 16 BRAM,
# core + gate 75 DSP / 39 BRAM tiles, so a lane must hold far more than 120 DSP / 40 BRAM tiles)
uh = open(os.path.join(d, "post_route_util_hier.rpt")).read().splitlines()
hdr = [c.strip() for c in next(l for l in uh if l.startswith("|") and "Instance" in l).strip("|").split("|")]
lanes = {}
for l in uh:
    c = [x.strip() for x in l.strip().strip("|").split("|")]
    if len(c) == len(hdr) and re.fullmatch(r"inst_channelizer", c[0]):
        r = dict(zip(hdr, c))
        lanes[c[0]] = (float(r["RAMB36"]) + float(r["RAMB18"]) / 2, int(r["DSP48 Blocks"]))
chk("per lane: >= 40 BRAM tiles and >= 120 DSP48 (nothing optimised away)", len(lanes) == 1 and all(b >= 40 and p >= 120 for b, p in lanes.values()),
    "  ".join(f"{k}: BRAM {v[0]:g} DSP {v[1]}" for k, v in sorted(lanes.items())))
# check_timing (no clock, unconstrained endpoints, missing I/O delays, loops ...) no worse than the v5 image
V5 = "/home/avgarde-imsi-2/MyAV/bitstream_archive/v5_build_outputs_20261014/impl/post_route_timing_summary.rpt"
def ctim(txt):
    sec = txt.split("check_timing report")[1].split("Design Timing Summary")[0] if "check_timing report" in txt else ""
    out, item = {}, None
    for l in sec.splitlines():
        m = re.match(r"\s*(\d+)\. checking (\S+)", l)
        if m: item = m.group(2); continue
        m = re.match(r"\s*There (?:is|are) (\d+) (.*)", l)
        if m and item: out[(item, re.sub(r"(\w)s\b", r"\1", re.sub(r"\s+", " ", m.group(2)).strip()))] = int(m.group(1))
    return out
c6, c5 = ctim(ts if "ts" in dir() else open(os.path.join(d, "post_route_timing_summary.rpt")).read()), ctim(open(V5).read())
worse = {k: (v, c5.get(k, 0)) for k, v in c6.items() if v > c5.get(k, 0)}
chk("check_timing: every count <= the v5 image's (no clock / unconstrained / missing delay / loops)", c6 and not worse,
    f"{len(c6)} lines; worse than v5: {worse}")
# constraint critical warnings (a constraint that matched nothing is silently dropped and makes timing easier):
# only constraint IDs are compared -- timing-result / IP / licence messages differ between flows and are not
# constraints. Baseline per message text = the larger count of the v5 build (synthesis log: same 4-DDC + fp_uart top)
# and the antsw build (a full stock flow that met timing). argv[4] (optional) = the closure log, scanned as well.
CID = re.compile(r"^CRITICAL WARNING: \[(Vivado 12-4739|Vivado 12-180|Vivado 12-508|Common 17-55|Constraints 18-\d+|Designutils 20-1280)\]")
def cws(paths):
    out = {}
    for path in paths:
        for l in open(path, errors="replace"):
            if CID.match(l):
                k = re.sub(r"/home/[^ \]']*/usrp3/", "", l.strip())
                k = re.sub(r"/home/[^ \]']*/MyAV/", "", k)
                out[k] = out.get(k, 0) + 1
    return out
BA = "/home/avgarde-imsi-2/MyAV/bitstream_archive"
b5 = cws([BA + "/v5_build_outputs_20261014/synth/build.log"]); ba = cws([BA + "/antsw_build_outputs_20261008/build.log"])
base = {k: max(b5.get(k, 0), ba.get(k, 0)) for k in set(b5) | set(ba)}
w6 = cws([sys.argv[3]] + ([sys.argv[4]] if len(sys.argv) > 4 else []))
extra = {k: v for k, v in w6.items() if v > base.get(k, 0)}
chk("constraint critical warnings (12-4739 / 12-180 / 12-508 / 17-55 / 18-* / 20-1280): none beyond the v5 / antsw builds'", not extra,
    f"{sum(w6.values())} here, baseline {sum(base.values())}; new: {list(extra)[:3]}")
lic = sum(1 for l in open(sys.argv[3], errors="replace") if "[Vivado 12-1790]" in l)
print(f"   INFO  evaluation-licence warning [Vivado 12-1790] lines in this build log: {lic} (every earlier image had it)")
dcp = os.path.getmtime(os.path.join(d, "post_route.dcp"))
chk("reports written after the final checkpoint (not stale)", all(os.path.getmtime(os.path.join(d, f)) >= dcp - 1
    for f in ("post_route_timing_summary.rpt", "route_status.rpt", "x300.bit", "x300.bin")))
print(f"== image {d}")
print(f"   x300.bin md5 {md5(b)}   x300.bit md5 {md5(bit)}")
for n, ok, det in res: print(f"  {'PASS' if ok else 'FAIL'}  {n}  {det}")
v = all(ok for _, ok, _ in res)
print(f"  IMAGE VERDICT: {'PASS -- flashable by the CONSTRAINTS rules (flash the .bin, not the .bit)' if v else 'FAIL -- NOT flashable'}")
sys.exit(0 if v else 1)

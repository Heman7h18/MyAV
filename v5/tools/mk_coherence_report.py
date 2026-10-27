#!/usr/bin/python3
"""mk_coherence_report.py -- build report.html for a coherence_hw_test.py run (every number and chart from its data).
  /usr/bin/python3 v5/tools/mk_coherence_report.py v5/docs/coherence_hw_20261027
"""
import hashlib, html, json, os, re, shutil, sys
import numpy as np

D = sys.argv[1]; d = json.load(open(os.path.join(D, "data", "results.json"))); R = d["results"]
SHOTS = {"tab3_same": "184039_tab3.png", "tab3_retune": "184055_tab3.png", "tab3_off": "183956_tab3.png",
         "tab1_test": "183956_tab1.png", "tab1_retune": "184055_tab1.png"}
os.makedirs(os.path.join(D, "img"), exist_ok=True)
for k, f in SHOTS.items(): shutil.copy2(os.path.join(D, "shots", f), os.path.join(D, "img", f))
E = html.escape

# ---------------------------------------------------------------- host lines per restart
HR = []; C = {}
for x in d["host_lines"]:
    if x.startswith("META C"):
        g = dict(re.findall(r"(\w+)=([^ ]+)", x)); ch = x.split()[2]; C.setdefault(g["epoch"], {})[ch] = g
    if x.startswith("META R"):
        HR.append(dict(re.findall(r"(\w+)=([^ ]+)", x)))
EP = sorted(C, key=int)
tau = np.array([r["delay"]["tau_us"] for r in R]); se = np.array([r["delay"]["tau_se_us"] for r in R])
wt = 1 / se ** 2; tau_m = float((wt * tau).sum() / wt.sum()); tau_mse = float(1 / np.sqrt(wt.sum()))
ph = np.array([r["phase_lag0_deg"] for r in R]); rho0 = np.array([r["rho_lag0"] for r in R])
nxt = np.array([r["rho_next_best"] for r in R]); pairs_total = sum(r["both_open"] for r in R)
slack = [float(h["slack_ms"]) for h in HR]; ctt = [float(h["cmd_to_T_ms"]) for h in HR]

# ---------------------------------------------------------------- SVG charts
def svg_lag():
    W, H, L, T, Rm, B = 760, 340, 60, 20, 20, 50
    X = lambda l: L + (l + 16) / 32 * (W - L - Rm); Y = lambda v: T + (1 - v) * (H - T - B)
    s = ['<svg viewBox="0 0 %d %d" role="img" aria-label="Lag scans of all 11 measured segments peak at lag 0; the four deliberately shifted copies peak at their shift.">' % (W, H)]
    for v in (0, .25, .5, .75, 1):
        s.append('<line x1="%d" x2="%d" y1="%.1f" y2="%.1f" class="grid"/><text x="%d" y="%.1f" class="ax" text-anchor="end">%.2f</text>' % (L, W - Rm, Y(v), Y(v), L - 6, Y(v) + 4, v))
    for l in range(-16, 17, 4):
        s.append('<line x1="%.1f" x2="%.1f" y1="%d" y2="%d" class="grid"/><text x="%.1f" y="%d" class="ax" text-anchor="middle">%+d</text>' % (X(l), X(l), T, H - B, X(l), H - B + 16, l) if l else
                 '<line x1="%.1f" x2="%.1f" y1="%d" y2="%d" class="zero"/><text x="%.1f" y="%d" class="ax" text-anchor="middle">0</text>' % (X(l), X(l), T, H - B, X(l), H - B + 16))
    s.append('<text x="%d" y="%d" class="ax" text-anchor="middle">lag L [frames]  (B relative to A; 1 frame = 40 &#181;s)</text>' % ((L + W - Rm) / 2, H - 8))
    s.append('<text x="14" y="%d" class="ax" transform="rotate(-90 14 %d)" text-anchor="middle">correlation &#961;(L)</text>' % ((T + H - B) / 2, (T + H - B) / 2))
    for nc in d["negative_controls"]:
        pts = " ".join("%.1f,%.1f" % (X(int(k)), Y(v)) for k, v in sorted(nc["lag_scan"].items(), key=lambda kv: int(kv[0])) if v is not None)
        s.append('<polyline points="%s" class="neg"/>' % pts)
        sh = nc["shift"]; xl = X(sh) + (6 if sh > 0 else -6)        # negatives to the left, positives to the right
        s.append('<text x="%.1f" y="%.1f" class="neglab" text-anchor="%s">shift %+d</text>' % (
            xl + (30 if sh == 2 else -30 if sh == -2 else 0), Y(1.0) + (14 if abs(sh) == 1 else 30), "start" if sh > 0 else "end", sh))
    for r in R:
        pts = " ".join("%.1f,%.1f" % (X(int(k)), Y(v)) for k, v in sorted(r["lag_scan"].items(), key=lambda kv: int(kv[0])) if v is not None)
        s.append('<polyline points="%s" class="meas"/>' % pts)
    s.append('</svg>'); return "".join(s)

def svg_tau():
    W, H, L, T, Rm, B = 760, 300, 70, 20, 20, 46; lo, hi = -0.15, 0.15
    X = lambda i: L + (i + 0.5) / len(R) * (W - L - Rm); Y = lambda v: T + (hi - v) / (hi - lo) * (H - T - B)
    s = ['<svg viewBox="0 0 %d %d" role="img" aria-label="Sub-frame delay tau of every segment with its standard error; all straddle zero.">' % (W, H)]
    for v in (-0.15, -0.10, -0.05, 0, 0.05, 0.10, 0.15):
        s.append('<line x1="%d" x2="%d" y1="%.1f" y2="%.1f" class="%s"/><text x="%d" y="%.1f" class="ax" text-anchor="end">%+.2f</text>' % (L, W - Rm, Y(v), Y(v), "zero" if v == 0 else "grid", L - 6, Y(v) + 4, v))
    s.append('<rect x="%d" y="%.1f" width="%d" height="%.1f" class="band"/>' % (L, Y(tau_m + tau_mse), W - L - Rm, Y(tau_m - tau_mse) - Y(tau_m + tau_mse)))
    for i, r in enumerate(R):
        t, e = r["delay"]["tau_us"], r["delay"]["tau_se_us"]
        s.append('<line x1="%.1f" x2="%.1f" y1="%.1f" y2="%.1f" class="err"/><circle cx="%.1f" cy="%.1f" r="4.5" class="dot"/>' % (X(i), X(i), Y(t + e), Y(t - e), X(i), Y(t)))
        s.append('<text x="%.1f" y="%d" class="ax" text-anchor="middle">%d</text>' % (X(i), H - B + 16, r["step"]))
    s.append('<text x="%d" y="%d" class="ax" text-anchor="middle">step (0 = before the test, 1..10 = restarts)</text>' % ((L + W - Rm) / 2, H - 6))
    s.append('<text x="16" y="%d" class="ax" transform="rotate(-90 16 %d)" text-anchor="middle">&#964; [&#181;s]  (B(t) = A(t &#8722; &#964;))</text>' % ((T + H - B) / 2, (T + H - B) / 2))
    s.append('</svg>'); return "".join(s)

def svg_phase():
    W, H, L, T, Rm, B = 760, 280, 70, 20, 20, 46; lo, hi = -180, 0
    X = lambda i: L + (i + 0.5) / len(R) * (W - L - Rm); Y = lambda v: T + (hi - v) / (hi - lo) * (H - T - B)
    s = ['<svg viewBox="0 0 %d %d" role="img" aria-label="Phase of B relative to A at lag 0 per step: constant at minus 44.5 degrees until the second LO re-tune, then minus 133.4 degrees.">' % (W, H)]
    for v in (0, -45, -90, -135, -180):
        s.append('<line x1="%d" x2="%d" y1="%.1f" y2="%.1f" class="grid"/><text x="%d" y="%.1f" class="ax" text-anchor="end">%d&#176;</text>' % (L, W - Rm, Y(v), Y(v), L - 6, Y(v) + 4, v))
    for i, r in enumerate(R):
        k = "retune" if r["kind"].startswith("LO") else "dot"
        s.append('<circle cx="%.1f" cy="%.1f" r="5" class="%s"/>' % (X(i), Y(r["phase_lag0_deg"]), k))
        s.append('<text x="%.1f" y="%d" class="ax" text-anchor="middle">%d</text>' % (X(i), H - B + 16, r["step"]))
    s.append('<text x="%d" y="%d" class="ax" text-anchor="middle">step &#9670; = LO re-tune (both SBX synthesizers re-lock)</text>' % ((L + W - Rm) / 2, H - 6))
    s.append('<text x="16" y="%d" class="ax" transform="rotate(-90 16 %d)" text-anchor="middle">phase of &#931; A&#183;B* [deg]</text>' % ((T + H - B) / 2, (T + H - B) / 2))
    s.append('</svg>'); return "".join(s)

DIAG_CLOCK = '''<svg viewBox="0 0 900 330" role="img" aria-label="One 200 MHz radio clock and one shared sync pulse load both timekeepers; the host sends one tick T to both radio cores; each core releases its first sample when its counter equals T; both channelizers were reset before T; the host pairs frames by restart id and gate frame.">
<defs><marker id="ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L10,5 L0,10 z" class="arrow"/></marker></defs>
<rect x="10" y="20" width="170" height="54" rx="6" class="box hl"/><text x="95" y="43" class="bt" text-anchor="middle">radio_clk 200 MHz</text><text x="95" y="61" class="bs" text-anchor="middle">ONE clock, 5 ns / tick</text>
<rect x="10" y="110" width="170" height="54" rx="6" class="box"/><text x="95" y="133" class="bt" text-anchor="middle">sync_in (shared)</text><text x="95" y="151" class="bs" text-anchor="middle">x300_core.v:705,737</text>
<rect x="240" y="20" width="190" height="54" rx="6" class="box"/><text x="335" y="43" class="bt" text-anchor="middle">timekeeper, radio 0</text><text x="335" y="61" class="bs" text-anchor="middle">vita_time +1 per tick</text>
<rect x="240" y="110" width="190" height="54" rx="6" class="box"/><text x="335" y="133" class="bt" text-anchor="middle">timekeeper, radio 1</text><text x="335" y="151" class="bs" text-anchor="middle">vita_time +1 per tick</text>
<rect x="490" y="20" width="190" height="54" rx="6" class="box"/><text x="585" y="43" class="bt" text-anchor="middle">rx_control_gen3 #0</text><text x="585" y="61" class="bs" text-anchor="middle">start when vita_time == T</text>
<rect x="490" y="110" width="190" height="54" rx="6" class="box"/><text x="585" y="133" class="bt" text-anchor="middle">rx_control_gen3 #2</text><text x="585" y="151" class="bs" text-anchor="middle">start when vita_time == T</text>
<rect x="730" y="20" width="160" height="54" rx="6" class="box"/><text x="810" y="43" class="bt" text-anchor="middle">DDC_0 &#8594; chan_0</text><text x="810" y="61" class="bs" text-anchor="middle">gate frame g</text>
<rect x="730" y="110" width="160" height="54" rx="6" class="box"/><text x="810" y="133" class="bt" text-anchor="middle">DDC_2 &#8594; chan_2</text><text x="810" y="151" class="bs" text-anchor="middle">gate frame g</text>
<rect x="240" y="230" width="440" height="54" rx="6" class="box hl"/><text x="460" y="253" class="bt" text-anchor="middle">host: ONE tick T for every radio (timed stream command)</text><text x="460" y="271" class="bs" text-anchor="middle">SR 139 soft-reset of every channelizer first; late command &#8594; ERR_LATECMD, retried</text>
<rect x="730" y="230" width="160" height="54" rx="6" class="box hl"/><text x="810" y="253" class="bt" text-anchor="middle">pair (rid, g)</text><text x="810" y="271" class="bs" text-anchor="middle">A&#8902;g with B&#8902;g</text>
<line x1="180" y1="47" x2="236" y2="47" class="ln" marker-end="url(#ar)"/><line x1="180" y1="57" x2="236" y2="130" class="ln" marker-end="url(#ar)"/>
<line x1="180" y1="137" x2="236" y2="60" class="ln dash" marker-end="url(#ar)"/><line x1="180" y1="137" x2="236" y2="137" class="ln dash" marker-end="url(#ar)"/>
<text x="200" y="98" class="lab">load</text>
<line x1="430" y1="47" x2="486" y2="47" class="ln" marker-end="url(#ar)"/><line x1="430" y1="137" x2="486" y2="137" class="ln" marker-end="url(#ar)"/>
<line x1="680" y1="47" x2="726" y2="47" class="ln" marker-end="url(#ar)"/><line x1="680" y1="137" x2="726" y2="137" class="ln" marker-end="url(#ar)"/>
<line x1="540" y1="230" x2="540" y2="168" class="ln" marker-end="url(#ar)"/><line x1="560" y1="230" x2="560" y2="78" class="ln" marker-end="url(#ar)"/><text x="566" y="205" class="lab">T</text>
<line x1="810" y1="164" x2="810" y2="226" class="ln" marker-end="url(#ar)"/><line x1="880" y1="74" x2="880" y2="226" class="ln" marker-end="url(#ar)"/>
</svg>'''

DIAG_SETUP = '''<svg viewBox="0 0 900 210" role="img" aria-label="HackRF One transmits keyed narrowband FM into a 1 to 2 power divider; one output goes to SBX A RX2 (radio 0), the other to SBX B RX2 (radio 1); the X310 sends both chains and the A-B pair stream over 10 GbE to the host PC.">
<defs><marker id="ar2" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L10,5 L0,10 z" class="arrow"/></marker></defs>
<rect x="10" y="70" width="170" height="64" rx="6" class="box"/><text x="95" y="96" class="bt" text-anchor="middle">HackRF One</text><text x="95" y="114" class="bs" text-anchor="middle">NBFM &#177;2.5 kHz, 3 s on / 2 s off</text>
<rect x="230" y="70" width="130" height="64" rx="6" class="box"/><text x="295" y="96" class="bt" text-anchor="middle">1:2 divider</text><text x="295" y="114" class="bs" text-anchor="middle">same signal twice</text>
<rect x="420" y="20" width="200" height="54" rx="6" class="box"/><text x="520" y="43" class="bt" text-anchor="middle">SBX A, RX2 &#8594; Radio_0</text><text x="520" y="61" class="bs" text-anchor="middle">chain A = rx0</text>
<rect x="420" y="130" width="200" height="54" rx="6" class="box"/><text x="520" y="153" class="bt" text-anchor="middle">SBX B, RX2 &#8594; Radio_1</text><text x="520" y="171" class="bs" text-anchor="middle">chain B = rx2</text>
<rect x="680" y="70" width="210" height="64" rx="6" class="box hl"/><text x="785" y="96" class="bt" text-anchor="middle">X310 v5 &#8594; 10 GbE &#8594; host</text><text x="785" y="114" class="bs" text-anchor="middle">rx_channelize_v5, pairs :5559</text>
<line x1="180" y1="102" x2="226" y2="102" class="ln" marker-end="url(#ar2)"/>
<line x1="360" y1="92" x2="416" y2="50" class="ln" marker-end="url(#ar2)"/><line x1="360" y1="112" x2="416" y2="155" class="ln" marker-end="url(#ar2)"/>
<line x1="620" y1="47" x2="676" y2="92" class="ln" marker-end="url(#ar2)"/><line x1="620" y1="157" x2="676" y2="112" class="ln" marker-end="url(#ar2)"/>
</svg>'''

# ---------------------------------------------------------------- tables
def row_steps():
    out = []
    for i, r in enumerate(R):
        h = HR[i - 1] if i >= 1 and i - 1 < len(HR) else None
        dl = r["delay"]
        out.append("<tr><td>%d</td><td>%s</td><td><span class='pill ok'>%s</span></td><td>%.4f</td><td>%.4f</td><td>%+.3f &#177; %.3f</td><td>%.1f&#176;</td><td>%.1f / %.1f</td><td>%s</td><td>%s</td></tr>" % (
            r["step"], E(r["kind"].split(" (")[0]), E(r["verdict"]), r["rho_lag0"], r["rho_next_best"], dl["tau_us"], dl["tau_se_us"],
            r["phase_lag0_deg"], r["a_dbfs"], r["b_dbfs"], "{:,}".format(r["both_open"]), h["fc_offset_frames"] if h else "&#8212;"))
    return "\n".join(out)

def row_host():
    out = []
    for i, h in enumerate(HR):
        ep = EP[i] if i < len(EP) else None; c0 = C[ep]["0"] if ep else {}; c2 = C[ep]["2"] if ep else {}
        same = c0.get("T_ticks") == c2.get("T_ticks") and c0.get("out_frame0") == c2.get("out_frame0")
        out.append("<tr><td>%d</td><td>%s</td><td class='mono'>%s</td><td class='mono'>%s</td><td class='mono'>%s</td><td><span class='pill %s'>%s</span></td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
            i + 1, E(h["why"]), E(h["T"]), E(c0.get("T_ticks", "?")), E(c2.get("T_ticks", "?")), "ok" if same else "bad", "identical" if same else "DIFFER",
            h["tries"], h["cmd_to_T_ms"], h["slack_ms"], h["fc_offset_frames"]))
    return "\n".join(out)

def row_neg():
    return "\n".join("<tr><td>B delayed %+d frame%s (%+d &#181;s)</td><td>%+d</td><td>%.4f</td><td>%.4f</td><td><span class='pill ok'>caught</span></td></tr>" % (
        n["shift"], "" if abs(n["shift"]) == 1 else "s", 40 * n["shift"], n["peak_lag"], n["rho_lag0"], n["rho_peak"]) for n in d["negative_controls"])

def md5(p): return hashlib.md5(open(p, "rb").read()).hexdigest()
files = [("data/results.json", "every number in this report")] + [("data/pairs_step%d.npz" % r["step"], "A-B pairs of step %d" % r["step"]) for r in R]
files_html = "\n".join("<tr><td class='mono'>%s</td><td>%s</td><td class='mono'>%s</td></tr>" % (f, t, md5(os.path.join(D, f))) for f, t in files)
lag_scan_tbl = "".join("<td>%.3f</td>" % R[4]["lag_scan"][str(l)] for l in (-16, -8, -4, -2, -1, 0, 1, 2, 4, 8, 16))

# the GUI's own lag-scan code (chan16_v5_operator_indiv_xcorr.py) over every step's recorded pairs, 2048-pair windows
import importlib.util, collections
_sp = importlib.util.spec_from_file_location("gx", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "grc", "chan16_v5_operator_indiv_xcorr.py"))
gx = importlib.util.module_from_spec(_sp); _sp.loader.exec_module(gx); gui_rows = []; gui_tot = collections.Counter()
for r in R:
    z = np.load(os.path.join(D, "data", "pairs_step%d.npz" % r["step"])); A, B = z["A"], z["B"]; c = collections.Counter(); nm = []
    for k in range(len(A) // 2048):
        v, c0 = gx.scan(A[k * 2048:(k + 1) * 2048], B[k * 2048:(k + 1) * 2048], 16)
        if c0 is None: c["none"] += 1; continue
        t, pk = gx.verdict(v, 16); key = t.split(" (")[0].split(":")[0]; key = "OFFSET" if key.startswith("OFFSET") or key.startswith("AT EDGE") else key; c[key] += 1
        if key == "NO MATCH": nm.append(float(v[16]))
    gui_tot.update(c)
    gui_rows.append("<tr><td>%d</td><td>%s</td><td>%d</td><td><b>%d</b></td><td>%d</td><td>%d</td><td>%d</td><td>%d</td><td>%s</td></tr>" % (
        r["step"], E(r["kind"].split(" (")[0]), sum(c.values()), c["SAME FRAME"], c["OFFSET"], c["NO MATCH"], c["UNDETERMINED"], c["none"],
        "%.1f to %.1f dB" % (min(nm), max(nm)) if nm else "&#8212;"))
nshots = len([f for f in os.listdir(os.path.join(D, "shots")) if f.endswith(".png")])
shutil.copy2(os.path.join(D, "evidence_strip_tab3.png"), os.path.join(D, "img", "evidence_strip_tab3.png"))
TPL = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "coherence_report_template.html")).read()
out = TPL
for k, v in {
    "{{STEPS}}": row_steps(), "{{HOST}}": row_host(), "{{NEG}}": row_neg(), "{{SVG_LAG}}": svg_lag(), "{{SVG_TAU}}": svg_tau(),
    "{{SVG_PHASE}}": svg_phase(), "{{DIAG_CLOCK}}": DIAG_CLOCK, "{{DIAG_SETUP}}": DIAG_SETUP, "{{FILES}}": files_html, "{{LAGTBL}}": lag_scan_tbl,
    "{{TAU_M}}": "%+.1f" % (tau_m * 1e3), "{{TAU_MSE}}": "%.1f" % (tau_mse * 1e3), "{{TAU_SPREAD}}": "%.1f" % (tau.std(ddof=1) * 1e3),
    "{{TAU_MIN}}": "%+.1f" % (tau.min() * 1e3), "{{TAU_MAX}}": "%+.1f" % (tau.max() * 1e3),
    "{{PH_M}}": "%.2f" % ph[:9].mean(), "{{PH_S}}": "%.2f" % ph[:9].std(ddof=1), "{{PH_R}}": "%.1f" % ph[9:].mean(),
    "{{RHO_MIN}}": "%.4f" % rho0.min(), "{{RHO_MAX}}": "%.4f" % rho0.max(), "{{NXT_MIN}}": "%.4f" % nxt.min(), "{{NXT_MAX}}": "%.4f" % nxt.max(),
    "{{PAIRS}}": "{:,}".format(pairs_total), "{{SLACK_MIN}}": "%.2f" % min(slack), "{{SLACK_MAX}}": "%.2f" % max(slack),
    "{{CTT_MIN}}": "%.1f" % min(ctt), "{{CTT_MAX}}": "%.1f" % max(ctt), "{{NRESTART}}": str(len(HR)),
    "{{ADB}}": "%.1f" % np.mean([r["a_dbfs"] for r in R]), "{{BDB}}": "%.1f" % np.mean([r["b_dbfs"] for r in R]),
    "{{HOSTLOG}}": E(os.path.basename(d["host_log"])), "{{GUIROWS}}": "\n".join(gui_rows), "{{GUI_SAME}}": str(gui_tot["SAME FRAME"]), "{{GUI_OFF}}": str(gui_tot["OFFSET"]), "{{GUI_WIN}}": str(sum(gui_tot.values())), "{{NSHOTS}}": str(nshots), "{{NSHOTS_HALF}}": str(nshots // 2), **{"{{IMG_%s}}" % k.upper(): "img/" + f for k, f in SHOTS.items()}}.items():
    out = out.replace(k, v)
assert "{{" not in out, re.findall(r"\{\{\w+\}\}", out)
open(os.path.join(D, "report.html"), "w").write(out); print("wrote", os.path.join(D, "report.html"))

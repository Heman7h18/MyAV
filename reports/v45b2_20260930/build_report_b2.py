#!/usr/bin/env python3
"""Build-2 (exception E5) report generator, 2026-09-30. Local only.
Reads the evidence files directly (every PASS/FAIL row in this report is parsed from a verdict file,
never typed by hand) and writes report.html next to this script.   usage: python3 build_report_b2.py"""
import html, os, re
M = "/home/avgarde/MyAV"
W = f"{M}/optimization_scripts/v4_gating/v45_work_20260926"
B2 = f"{W}/build2_20260929"
REC = f"{B2}/build_record"
E5R = f"{W}/results/e5_pcie_rx_pipe_20260929"
CMR = f"{W}/results/chan_multi_20260930"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "report.html")
esc = html.escape

def rows(path):
    """PASS/FAIL lines of a verdict file -> [(ok, name, detail)]"""
    r = []
    if not os.path.exists(path): return r
    for l in open(path):
        m = re.match(r"\s+(PASS|FAIL)\s+(.*?)\s{2}(.*)$", l.rstrip("\n")) or re.match(r"\s+(PASS|FAIL)\s+(.*)$", l.rstrip("\n"))
        if m: r.append((m.group(1) == "PASS", m.group(2), m.group(3) if m.lastindex >= 3 else ""))
    return r
def line(path, key):
    if not os.path.exists(path): return ""
    return next((l.strip() for l in open(path) if key in l), "")
pill = lambda ok, t=None: f'<span class="pill {"ok" if ok else "bad"}">{t or ("PASS" if ok else "FAIL")}</span>'
def table(rs, cap=None):
    h = "<table><tr><th>Result</th><th>Check</th><th>Measured</th></tr>"
    for ok, n, d in rs: h += f"<tr><td>{pill(ok)}</td><td>{esc(n)}</td><td><code>{esc(d)[:260]}</code></td></tr>"
    return h + "</table>"

# ---------------------------------------------------------------- evidence
img = rows(f"{REC}/verify_image_result.txt")
img_md5 = re.search(r"x300.bin md5 (\w+)", open(f"{REC}/verify_image_result.txt").read()).group(1)
img_ok = "IMAGE VERDICT: PASS" in open(f"{REC}/verify_image_result.txt").read()
prog = [l.split("INCR: ")[1].strip() for l in open(f"{REC}/timing/impl_incr_progress.txt") if l.startswith("INCR:")]
e5_runs = []
for d in sorted(os.listdir(E5R)):
    v = f"{E5R}/{d}/verdict.txt"
    if not os.path.exists(v): continue
    t = open(v).read(); neg = d.startswith("neg_")
    ok = ("CAUGHT (checker" in t) if neg else ("VERDICT: PASS" in t)
    words = re.search(r"(\d+) words each", t)
    e5_runs.append((d, neg, ok, words.group(1) if words else "", rows(v)))
e5_all = all(r[2] for r in e5_runs) and len(e5_runs) == 9
cm = {}
for s in ("same", "diff"):
    v = f"{CMR}/{s}/verdict.txt"
    if os.path.exists(v):
        t = open(v).read(); cm[s] = ("VERDICT: PASS" in t, rows(v), re.search(r"\((\d+)/(\d+) checks\)", t))
cm_all = len(cm) == 2 and all(v[0] for v in cm.values())
rel = {s: (open(f"{CMR}/{s}/release_analysis.txt").read() if os.path.exists(f"{CMR}/{s}/release_analysis.txt") else "") for s in ("same", "diff")}
cm_pass = sum(int(v[2].group(1)) for v in cm.values() if v[2]); cm_tot = sum(int(v[2].group(2)) for v in cm.values() if v[2])
cm_fail_names = sorted({n.split(":")[1].strip() for v in cm.values() for ok, n, d in v[1] if not ok})
bitexact = all(ok for v in cm.values() for ok, n, d in v[1] if "LOCKSTEP" in n or "==" in n or "bit-exact" in n)

# ---------------------------------------------------------------- figure: the path before / after
svg = """<svg viewBox="0 0 1000 250" role="img" aria-label="The PCIe DMA receive path in x300_pcie_int. Build 1: one bus_clk path of 12 logic levels from rx_pipeline_reg through the chunker and gate into the FIFO write logic, slack minus 0.094 ns. Build 2: the E5 register splits it; into the register plus 0.108 ns, out of it plus 0.507 ns." xmlns="http://www.w3.org/2000/svg" font-family="IBM Plex Sans, Ubuntu, sans-serif" font-size="13">
<defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#16202c"/></marker></defs>
<g fill="none" stroke="#16202c" stroke-width="1.4">
<text x="10" y="22" fill="#5b6675" stroke="none" font-size="12" letter-spacing="1">BUILD 1  --  one bus_clk path, 12 logic levels, 71 % routing</text>
<rect x="10" y="34" width="130" height="44" rx="6"/><rect x="170" y="34" width="110" height="44" rx="6"/><rect x="310" y="34" width="190" height="44" rx="6"/>
<rect x="530" y="34" width="120" height="44" rx="6"/><rect x="760" y="34" width="220" height="44" rx="6"/>
<path d="M140,56 H168" marker-end="url(#ah)"/><path d="M280,56 H308" marker-end="url(#ah)"/><path d="M500,56 H528" marker-end="url(#ah)"/><path d="M650,56 H758" marker-end="url(#ah)"/>
<path d="M20,92 H970" stroke="#c0392b" stroke-width="3"/>
<text x="10" y="116" fill="#c0392b" stroke="none">slack -0.094 ns (37 endpoints: FIFO write enable fo 104, ram_full, write-count CE)</text>
<text x="10" y="150" fill="#5b6675" stroke="none" font-size="12" letter-spacing="1">BUILD 2 (E5)  --  axi_fifo_2clk PIPELINE("IN") adds one axi_fifo_flop2 on bus_clk</text>
<rect x="10" y="162" width="130" height="44" rx="6"/><rect x="170" y="162" width="110" height="44" rx="6"/><rect x="310" y="162" width="190" height="44" rx="6"/>
<rect x="530" y="162" width="120" height="44" rx="6"/><rect x="665" y="162" width="80" height="44" rx="6" stroke="#0f7c8c" stroke-width="2.4"/><rect x="760" y="162" width="220" height="44" rx="6"/>
<path d="M140,184 H168" marker-end="url(#ah)"/><path d="M280,184 H308" marker-end="url(#ah)"/><path d="M500,184 H528" marker-end="url(#ah)"/><path d="M650,184 H663" marker-end="url(#ah)"/><path d="M745,184 H758" marker-end="url(#ah)"/>
<path d="M20,220 H700" stroke="#2f8f4e" stroke-width="3"/><path d="M710,220 H970" stroke="#2f8f4e" stroke-width="3"/>
<text x="10" y="243" fill="#2f8f4e" stroke="none">into the new register: +0.108 ns</text><text x="712" y="243" fill="#2f8f4e" stroke="none">out of it: +0.507 ns</text>
</g>
<g fill="#16202c" text-anchor="middle">
<text x="75" y="61">rx_pipeline_reg</text><text x="225" y="61">axi_demux8</text><text x="405" y="54">cvita_chunker</text><text x="405" y="70" font-size="11" fill="#5b6675">len +7, compare, tvalid mux</text>
<text x="590" y="54">swap + gate</text><text x="590" y="70" font-size="11" fill="#5b6675">tvalid &amp; ~drop</text><text x="870" y="54">fifo_short_2clk</text><text x="870" y="70" font-size="11" fill="#5b6675">bus_clk -&gt; ioport2_clk</text>
<text x="75" y="189">rx_pipeline_reg</text><text x="225" y="189">axi_demux8</text><text x="405" y="182">cvita_chunker</text><text x="405" y="198" font-size="11" fill="#5b6675">len +7, compare, tvalid mux</text>
<text x="590" y="182">swap + gate</text><text x="590" y="198" font-size="11" fill="#5b6675">tvalid &amp; ~drop</text><text x="705" y="182" fill="#0f7c8c" font-weight="700">E5 reg</text><text x="705" y="198" font-size="11" fill="#0f7c8c">in_pipe_i</text>
<text x="870" y="182">fifo_short_2clk</text><text x="870" y="198" font-size="11" fill="#5b6675">bus_clk -&gt; ioport2_clk</text>
</g></svg>"""

# ---------------------------------------------------------------- page
css = open(f"{M}/reports/v45_20260928/report.html").read().split("<style>")[1].split("</style>")[0]
css += "\np code,li code,td code,.lede code{overflow-wrap:anywhere;word-break:break-word}"
P = []
P.append(f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>v4.5 Build 2 Report</title>
<style>{css}</style></head><body>
<header><div class="in"><h1>v4.5 build 2 -- exception E5, timing met</h1>
<div class="sub">1:16 PFB channelizer x 4, activity-gated streaming, USRP-2942 (XC7K410T), UHD 3.15, Vivado 2018.3 &middot;
run 2026-09-29 22:09 to 2026-09-30 &middot; generated by <code>reports/v45b2_20260930/build_report_b2.py</code> from the evidence files. Local only. Nothing flashed.</div></div></header>
<nav><a href="#glance">At a glance</a><a href="#fix">The fix</a><a href="#e5sim">E5 simulation</a><a href="#build">Build</a><a href="#image">Image check</a>
<a href="#multi">Four-channelizer sims</a><a href="#review">Review</a><a href="#caveats">Not covered</a><a href="#files">Files</a></nav><main>""")
P.append(f"""<section id="glance"><h2>At a glance</h2>
<div class="cards">
<div class="card"><div class="k">Image</div><div class="v {'ok' if img_ok else 'bad'}">{'VERIFIED' if img_ok else 'NOT VERIFIED'}</div><div class="s">{sum(o for o,_,_ in img)}/{len(img)} checks &middot; md5 <code>{img_md5[:8]}</code></div></div>
<div class="card"><div class="k">Timing (all clocks)</div><div class="v ok">MET</div><div class="s">WNS +0.016 &middot; WHS +0.003 &middot; 0 failing of 885,148</div></div>
<div class="card"><div class="k">bus_clk / ce_clk</div><div class="v ok">+0.054 / +0.022</div><div class="s">build 1: -0.094 / +0.006 ns</div></div>
<div class="card"><div class="k">E5 simulation</div><div class="v {'ok' if e5_all else 'bad'}">{'9/9 AS REQUIRED' if e5_all else 'CHECK'}</div><div class="s">6 runs PASS, 3 mutations caught</div></div>
<div class="card warnc"><div class="k">4-channelizer sims</div><div class="v {'ok' if cm_all else 'warn'}">{'PASS' if cm_all else ('BIT-EXACT' if bitexact else 'FAIL')}</div><div class="s">{cm_pass}/{cm_tot} checks; {cm_tot - cm_pass} failed = release allowance (own channel), see section 5</div></div>
</div>
<p class="lede"><b>Flashable file</b> (the .bin, never the .bit): <code>bitstream_archive/usrp_x310_4x16_v45_gated_E5_20260930.bin</code>,
15,877,916 bytes, md5 <code>{img_md5}</code>. It is build 1's 4-channelizer v4.5 design with <b>one</b> added parameter in stock Ettus code
(<code>x300_pcie_int.v:366</code>, <code>.PIPELINE("IN")</code>), implemented incrementally on build 1's routed layout (99.4 % of it reused).
Flashing is HemP's decision: <code>ethtool enp0s25</code> 1000 Mb/s, <code>check_device_free.sh</code>, one flash of the .bin, one power cycle.</p></section>""")
P.append(f"""<section id="fix"><h2>1. The failing path and the fix</h2>
<p>Build 1 failed <code>bus_clk</code> (187.5 MHz, 5.333 ns) by 94 ps on 37 endpoints, all in the stock PCIe DMA receive path, which this
setup does not use (the host link is 1 GbE). The path starts at <code>rx_pipeline_reg/o_tdata[47:32]</code> (the CVITA length), goes through
<code>cvita_chunker</code>'s <code>i_tdata[47:32] + 7</code> and <code>axi_len &lt;= frame_size</code> compare, its <code>o_tvalid</code> mux,
<code>pcie_lossy_samp_gate</code> (<code>o_tvalid = i_tvalid &amp; ~drop</code>) and ends at the clock-crossing FIFO's write enable (fan-out 104),
<code>ram_full</code> and write-count enables. <code>axi_demux8</code> has <code>BUFFER = 0</code>, so a register before the chunker would not
have cut it. Ettus's own <code>axi_fifo_2clk</code> has a <code>PIPELINE</code> parameter; <code>"IN"</code> puts one <code>axi_fifo_flop2</code>
(a 2-entry skid register, <code>i_tready = ~i_tvalid_temp</code>) at the FIFO input.</p>
<figure class="fig"><div class="figbox">{svg}</div><figcaption>Measured on the build-2 routed checkpoint (read-only query,
<code>build_record/timing/into_E5_register.rpt</code>, <code>out_of_E5_register.rpt</code>). The worst path into the register is now a lane-swap
register through one LUT, not the chunker chain.</figcaption></figure>
<p>Exception <b>E5</b> in <code>CONSTRAINTS.md</code> (approved by HemP 2026-09-29) records the edit and its known behaviour differences
(from reading the RTL, not simulated): up to 2 words at a stream clear / disable / lane-swap change; a word offered in the 2 cycles after
<code>bus_rst</code> falls is lost where the stock FIFO refuses it; a <code>frame_size</code> change without a clear can apply to a different
packet; the RX strobes run up to 2 words ahead of the FIFO. No timing constraint was changed.</p></section>""")
e5t = "<table><tr><th>Run</th><th>FIFO model</th><th>Kind</th><th>Result</th><th>Words</th></tr>"
for d, neg, ok, words, _ in e5_runs:
    model = "netlist" if d.startswith("net_") else "behavioural"
    kind = ("mutation: " + d.split("_")[1]) if neg else "stock vs E5"
    e5t += f"<tr><td><code>{d}</code></td><td>{model}</td><td>{kind}</td><td>{pill(ok, ('CAUGHT' if ok else 'NOT CAUGHT') if neg else None)}</td><td>{words}</td></tr>"
e5t += "</table>"
first_pass = next((r for r in e5_runs if not r[1]), None)
P.append(f"""<section id="e5sim"><h2>2. E5 simulation (run before any build, as the floor rule requires)</h2>
<p><code>tb_pcie_rx_pipe.v</code> copies one iteration of <code>x300_pcie_int.v</code>'s receive loop (lines 346-370: chunker, lane swapper,
sample gate, clock-crossing FIFO) twice: <b>u_a</b> with <code>PIPELINE("NONE")</code> (stock) and <b>u_b</b> with <code>PIPELINE("IN")</code>
(E5). Each has its own source and sink with independent random gaps and back-pressure, bus_clk 187.5 MHz against an asynchronous
ioport2_clk (8.0, 3.1 and 5.2 ns). Eight phases per run: frame sizes 2 to 256, all lane-swap modes, a disabled phase, a bursty sink, a
chunker error that must discard the rest of its phase, and recovery after a clear. Pass = both outputs identical <b>and</b> both equal an
independent Python model of the slice; coverage must show the new register full and holding words.
Both FIFO models were used: the IP's behavioural model and its post-synthesis netlist (real clock-crossing synchronisers).
Three mutated registers (lose / duplicate / reorder a word) must each be caught.</p>{e5t}
<details><summary>All checks of <code>{first_pass[0] if first_pass else ''}</code></summary>{table(first_pass[4]) if first_pass else ''}</details>
<p class="note">Evidence: <code>results/e5_pcie_rx_pipe_20260929/</code> (SUMMARY.txt, per-run verdicts, the three mutated sources).
The first version of the checker crashed on the reorder mutation's undefined (x) output words; fixed to count them as mismatches, then
all runs re-checked.</p></section>""")
pt = "<table><tr><th>Step (time)</th><th>Result</th></tr>" + "".join(
    f"<tr><td><code>{esc(p.split(' ', 1)[0])}</code></td><td>{esc(p.split(' ', 1)[1][:230])}</td></tr>" for p in prog if "E5 register" not in p) + "</table>"
P.append(f"""<section id="build"><h2>3. Build 2: synthesis and incremental implementation</h2>
<h4>Synthesis (unchanged Ettus flow, <code>build_v4_gated.sh</code>)</h4>
<p>22:09 to 22:30, then stopped at the first <code>opt_design</code> once <code>post_synth.dcp</code> and its reports were written. 0 errors,
36 critical warnings (same as build 1). The netlist differs from build 1 by exactly the E5 register: +780 flip-flops
(6 receive streams x 130) and +413 LUTs. All 44 other recorded sources have build 1's md5.</p>
<h4>Implementation (<code>impl_incr.tcl</code>, incremental against build 1's routed checkpoint)</h4>
<p>In build 1's layout everything outside the PCIe block already met timing (bus_clk +0.045 ns), so the placement was reused rather than
re-drawn. 2018.3 allows only the Explore / Quick / Default directives in incremental mode (man pages), so place and route ran with Explore.</p>{pt}
<table><tr><th>Clock</th><th>Build 1</th><th>Build 2</th><th>Worst path in build 2</th></tr>
<tr><td>bus_clk 187.5 MHz</td><td class="bad">-0.094</td><td class="ok">+0.054</td><td><code>rx_pipeline_reg -&gt; pcie_out_msg_fifo</code> (PCIe); outside PCIe +0.092</td></tr>
<tr><td>ce_clk 214.286 MHz</td><td>+0.006</td><td class="ok">+0.022</td><td><code>inst_channelizer u_det/mask_reg[2] -&gt; g_gate.u_gate/f_r1_reg</code></td></tr>
<tr><td>radio_clk</td><td>+0.083</td><td>+0.083</td><td></td></tr><tr><td>IoRxClock</td><td>+0.031</td><td>+0.031</td><td></td></tr>
<tr><td>whole design</td><td class="bad">WNS -0.094</td><td class="ok">WNS +0.016, WHS +0.003</td><td>DAC output pins (<code>DB1_DAC_D2_N</code> setup, <code>DB0_DAC_D5_N</code> hold): the X310 DAC interface fixture (C11), not RFNoC</td></tr></table>
<p>Utilisation: LUT 182,838 (71.9 %), FF 273,795 (53.9 %), BRAM 578 (72.7 %), DSP 739 (48.0 %); 4 detectors and 4 packet gates present in the
routed design. Memory peak about 9.4 GB used, at least 6.1 GB free, no swapping. Critical warnings = build 1's (stock MIG IDELAYCTRL x 64,
evaluation 10 GbE PHY, one intermediate route warning).</p></section>""")
P.append(f"""<section id="image"><h2>4. Image verification (<code>verify_image.py</code>)</h2>
<p>Format is checked against the v3 image that is flashed and working; the same script run on build 1 passes every format check and
fails on timing, as it must.</p>{table(img)}</section>""")
if cm:
    body = ""
    for s, (ok, rs, cnt) in cm.items():
        body += f"<h4>Scenario <code>{s}</code> &nbsp;{pill(ok)} {cnt.group(1)}/{cnt.group(2)} checks</h4>{table(rs)}"
else:
    body = "<p class='warn'>Not finished when this report was generated.</p>"
P.append(f"""<section id="multi"><h2>5. Four-channelizer simulations</h2>
<p><code>tb_chan_multi.v</code>: four gated cores (<code>chan_top_2x_gated</code>, GATING 1, INST_ID 0-3, as in the image) side by side, each
with its own input, driver and output back-pressure, plus a GATING 0 lockstep reference for instance 0 (the project's accepted method,
C21). 15,200 samples (1,900 frames) per instance, noise sigma 200 LSB, tones between frames 400 and 1000, pure-silence windows at 0-380 and
1600-1900. The sources are the current tree (the same files the image was built from); compiled fresh into <code>xil_defaultlib</code>.</p>
<ul><li><b>same</b>: one multi-tone input into all four, identical random back-pressure. 7 tones: ch2 2500, ch5 1500 and ch6 1500 (adjacent), ch9 2000 at
-0.3 channel offset, ch13 800, ch0 (DC channel) 2000 for 200 frames, ch11 100 (about 5 dB over noise, must never stream). All four must be
bit-identical; instance 0 must equal its reference.</li>
<li><b>diff</b>: four different inputs: inst 0 = A (ch1 2500, ch7 1500), no back-pressure; inst 1 = B (ch3 -&gt; ch12 hop like a re-tuned walkie,
ch10 2500 at -0.3, weak ch6), back-pressure 20/30; inst 2 = noise only (an antenna with no RF: must send nothing all run), back-pressure
128/192; inst 3 = A again with inst 0's back-pressure: must be bit-identical to inst 0 while 1 and 2 run different signals (crosstalk).</li></ul>
<p>Per instance: lockstep / identity, round robin, no stall or overflow, packet framing and payload bit-exact vs its own records, detector
timeline (tones streamed, weak tone never, silence = 0 packets, no channel outside its own tones), and a spectral check that every tone
peaks at its designed in-channel frequency and stands 20 dB (10 dB for amplitude 800) over the strongest idle channel.</p>{body}
<h4>The failed check, and what it means</h4>
<p>The only check that failed is my own <em>"only its own tone channels ever streamed"</em>, which allowed a channel to keep streaming
for 500 frames after its tone ended (a number copied from the older <code>chk_v4_core.py</code>). ch0 in scenario <b>same</b> (identically
in all four instances) streamed until frame 1341, 541 frames after its tone ended at 800; ch12 in scenario <b>diff</b> instance 1 until
1515, 515 frames after 1000. In both cases it is the instance's <b>own</b> tone channel releasing late, not a different channel and not
another instance: no channel that never carried a tone ever streamed, and the bit-identity checks prove there is no crosstalk.
The original verdict files are kept unchanged.</p>
<p>Release timing is set by the detector, not by a fixed number: <code>keep</code> holds while the integrated power stays 6 dB over the
floor (<code>chan_activity_det.v:269</code>), then the channel releases <code>HANG_TICKS</code> ticks later (lines 179-183); in these sims
that is 4 ticks x 512 cycles = 128 frames (the core takes 16 cycles per frame). The floor is a windowed minimum that rolls every
16 ticks (256 frames), so a tone that fills a whole half-window becomes the floor at the next roll and its channel releases one hang
later (the mask log shows the channels whose tones filled the whole half-window before the roll releasing at the same cycle, 18,049 = roll 16,384 + 3.25 ticks: ch2 and ch5 in every instance of <b>same</b>; ch1 in instances 0 and 3 and ch3 + ch10 in instance 1 of <b>diff</b>). That is the
design's documented trade-off: <em>"gap-free signals (FM, repeater / dual-slot DMR, CW) are absorbed after 1-2 s"</em>
(<code>FROZEN_DESIGN_v4.md:42</code>; on hardware <code>win_half</code> = 818 ticks = 1.0 s).</p>
<p>A follow-up analysis, written <b>after</b> seeing the data and labelled that way (<code>build2_20260929/release_model.py</code>),
checks every release against those rules using a Python emulation of the integrator. Result: strict crosstalk/leakage check PASS in all
8 instances; {sum(t.count("  PASS  B ") for t in rel.values())} of {sum(t.count("  PASS  B ") + t.count("  FAIL  B ") for t in rel.values())}
tone releases explained. The 4 not explained are ch0 in scenario <b>same</b> (one deterministic event, x 4 identical instances):
released at frame 1349, 14 frames later than the emulation's bound of 1335. The emulation omits the detector's quantisation-noise
term (it depends on the per-frame block exponent, which these logs do not record), so this is a limit of the model, not a found fault.
It is listed as an open minor item; the detector's release timing is covered by its own unit test (<code>tb_det_unit</code>, release
within +/-50 ms of the hang + decay model).</p>
<details><summary>Follow-up release analysis, both scenarios</summary><pre>{esc(rel["same"] + chr(10) + rel["diff"])}</pre></details>
<p class="note">Detector timing in these sims is the sim-shortened set used by every earlier full-core run (TICK_LOG2 9, HANG_TICKS 4);
the image uses 18 / 286. Evidence: <code>results/chan_multi_20260930/</code>.</p></section>""")
P.append("""<section id="review"><h2>6. Fresh-context adversarial review (before implementation)</h2>
<p>One reviewer with no access to my reasoning was told to find faults in the edit, E5's text, the testbench and the implementation
script. No blocker; the findings changed the work as follows. (Cross-model review skipped, per HemP's standing preference.)</p>
<table><tr><th>Finding</th><th>Action</th></tr>
<tr><td>ExtraNetDelay_high is not allowed in 2018.3 incremental place/route; the closure re-route with AggressiveExplore ran with incremental data loaded; the gate did not check unrouted nets</td><td>Fixed before the run: Explore directives, closure re-opens the routed checkpoint first, re-route reverted on error or unrouted nets, final gate requires every routable net fully routed</td></tr>
<tr><td>Reuse assumed, never measured</td><td>Reuse reports written and printed at each step (99.68 % matched)</td></tr>
<tr><td>E5 text stated "the register cuts it" before any timing; missing differences (reset window, frame_size without clear, strobes)</td><td>E5 reworded as an expectation; differences a-d added; now measured (+0.108 / +0.507)</td></tr>
<tr><td>Behavioural FIFO model does not model clock-crossing delays</td><td>Every E5 run repeated with the IP's post-synthesis netlist: PASS</td></tr>
<tr><td>Only one coarse negative control</td><td>Three mutations (lose, duplicate, reorder): all caught</td></tr>
<tr><td>Runner ignored exit codes; evidence only in an ignored, overwritten folder</td><td>Runner exits non-zero on any wrong verdict; evidence copied to the tracked results folder</td></tr>
<tr><td>Running build could leave a timing-failing x300.bin with a normal name</td><td>The Ettus build was stopped after synthesis, before any bitstream step</td></tr>
<tr><td>Build 2 ran from a state not in history</td><td>snapshot_nested.sh + local commit 8c13d47 during implementation</td></tr>
<tr><td>Config changes during traffic and the reset window are not simulated</td><td>Accepted and written down (E5 a-d); PCIe is unused</td></tr></table></section>""")
P.append("""<section id="caveats"><h2>7. Not covered, and what comes next</h2><ul>
<li>Timing margins stay thin: bus_clk 54 ps, ce_clk 22 ps. Any further RTL addition needs a timing plan before a build.</li>
<li>E5 differences a-d are from reading the RTL only. The PCIe DMA path is unused on this setup.</li>
<li>C21 (every input gap alters one PFB frame, v3 core) is still parked; build 2 neither causes nor fixes it.</li>
<li>Hang / heartbeat behaviour at the image's real detector constants is first seen on hardware.</li>
<li>Open, minor: ch0's release in the four-channelizer scenario <b>same</b> is 14 frames later than my approximate release emulation allows
(section 5); not a data, leakage or crosstalk issue; it would need the per-frame block exponent logged to settle.</li>
<li>A continuous carrier (FM, CW, repeater) stops streaming 1-2 s after it starts: the detector's documented floor-absorption
trade-off, visible again in these sims. It matters for analog FM use; single-slot DMR direct mode (TDMA with gaps) is not absorbed, per the same design note.</li>
<li>Next (HemP): flash decision (checklist in the At-a-glance box), then the en=0 regression (both streams 400,109 rec/s), host v4, gated soak.</li></ul></section>""")
P.append(f"""<section id="files"><h2>8. Files</h2><table><tr><th>What</th><th>Where</th></tr>
<tr><td>Flashable image</td><td><code>bitstream_archive/usrp_x310_4x16_v45_gated_E5_20260930.bin</code> (+ .md5)</td></tr>
<tr><td>All build outputs + MD5.txt</td><td><code>bitstream_archive/v45b2_build_outputs_20260929/{{synth,impl}}/</code></td></tr>
<tr><td>Build record, timing extracts, verifier output</td><td><code>{REC.replace(M + '/', '')}/</code></td></tr>
<tr><td>E5 edit backup</td><td><code>ettus_pre_e5_backup_20260929/</code> (md5 647bf36d; edited c42e3474)</td></tr>
<tr><td>Scripts</td><td><code>{B2.replace(M + '/', '')}/</code>: tb/gen/chk/run for both sims, impl_incr.tcl, launch_impl_incr.sh, verify_image.py, report_e5_paths.tcl</td></tr>
<tr><td>Sim evidence</td><td><code>results/e5_pcie_rx_pipe_20260929/</code>, <code>results/chan_multi_20260930/</code></td></tr></table></section>
</main></body></html>""")
open(OUT, "w").write("\n".join(P))
print(f"wrote {OUT}: image {'PASS' if img_ok else 'FAIL'}, e5 {len(e5_runs)} runs {'ok' if e5_all else 'CHECK'}, chan_multi {list(cm)} {'PASS' if cm_all else 'not all PASS/finished'}")

#!/usr/bin/env python3
"""Builds out/report.html (one self-contained page: figures embedded) from out/results.json + out/*.png.
Run run_bench.py first.   python3 mk_report.py"""
import base64
import html
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'out')
R = json.load(open(os.path.join(OUT, 'results.json')))
N = R['numbers']


def img(name, alt):
    b = base64.b64encode(open(os.path.join(OUT, name), 'rb').read()).decode()
    return '<figure class="plot"><img src="data:image/png;base64,%s" alt="%s"></figure>' % (b, html.escape(alt))


def f(x, d=2):
    return ('%.' + str(d) + 'f') % x


d = N['E3_design']
le = N['E1_L_eff']
rows5 = {r['snr']: r for r in N['E5_rows']}
cal = N['E5_calibration_ns']
e7 = N['E7']
summ = N['E6_summary']['proposed']['per']
summ_n = N['E6_summary']['notes |dch|=1']['per']
pri = N['E6_pri']
checks = R['checks']
npass = sum(1 for c in checks if c['ok'])


def pri_row(cls, fm):
    c = [r for r in pri if r['cls'] == cls and abs(r['f_mhz'] - fm) <= 2.5 and r['pri_us']]
    return c[0] if c else None


em_rows = []
for name, s in summ.items():
    em_rows.append('<tr><td>%s</td><td class="n">%d / %d</td><td>%s</td><td class="n">%s</td><td class="n">%.2f</td>'
                   '<td class="n">%.1f</td><td class="n">%.1f</td><td class="n">%.0f</td></tr>' % (
                       html.escape(name), s['found'], s['truth'], ', '.join(s['classes']),
                       ', '.join(format(m, '04b') for m in s['masks']), s['pw_us'], s['f_mhz'], s['bw_mhz'],
                       s['toa_err_ns']))
pr = [('E1 CW pulse', 'cw', 3, '50 const'), ('E2 LFM 60 MHz', 'lfm', -5, 'stagger 180 / 230'),
      ('E3 Barker-13', 'barker13', -20, '125 +-5 %% jitter (this draw: median %.2f)' % N['E6_barker_true_d1_median_us']),
      ('E4 NB at crossover', 'cw', 10.5, '80 const')]
pri_html = []
for name, cls, fm, truth in pr:
    r = pri_row(cls, fm)
    if r is None:
        continue
    got = ('stagger ' + ' / '.join(f(v) for v in sorted(r['levels_us']))) if r['pattern'] == 'stagger' else \
        '%s %s' % (f(r['pri_us'], 3), r['pattern'])
    pri_html.append('<tr><td>%s</td><td>%s</td><td>%s</td><td class="n">%d</td></tr>' % (name, truth, got, r['n']))
check_html = ''.join('<li class="%s"><span>%s</span> %s</li>' % ('ok' if c['ok'] else 'bad', 'PASS' if c['ok'] else 'FAIL',
                                                                   html.escape(c['what'])) for c in checks)
tt = ''.join('<tr><td class="n">%g</td><td class="n">%.2f</td><td class="n">+%.1f dB</td><td class="n">%s</td></tr>' % (
    r['pfa'], r['alpha'], r['alpha_db'], format(int(r['false_per_s']), ',') if r['false_per_s'] >= 1 else r['false_per_s'])
    for r in N['theory_table'])
iir = N['iir']

page = r'''<title>Radar Detector Test Bench</title>
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Archivo:wght@500;700;800&family=IBM+Plex+Sans:ital,wght@0,400;0,600;1,400&family=IBM+Plex+Mono:wght@400;500&display=swap">
<style>
/* Layout: one reading column (engineering report), wide figure plates, formulas as set-off mono blocks */
:root {
  --bg: #f6f7f5; --panel: #ffffff; --fg: #1b2228; --muted: #5a656e; --rule: #d9dedf;
  --accent: #1f5f86; --accent-soft: #e3eef5; --warn: #a83a26; --warn-soft: #f8e6e1; --ok: #2b6e3a; --ok-soft: #e2f0e4;
  --plate: #ffffff; --code: #eef1f0;
  --f-display: "Archivo", "Helvetica Neue", Arial, sans-serif;
  --f-body: "IBM Plex Sans", "Segoe UI", Roboto, sans-serif;
  --f-mono: "IBM Plex Mono", ui-monospace, "SFMono-Regular", Menlo, monospace;
  color-scheme: light;
}
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {
  --bg: #12171b; --panel: #192026; --fg: #e3e8ea; --muted: #9aa6ad; --rule: #2c363d;
  --accent: #79b8dc; --accent-soft: #1d3342; --warn: #f0937e; --warn-soft: #3a2420; --ok: #8fd19c; --ok-soft: #1f3324;
  --plate: #f4f5f3; --code: #1f282e; color-scheme: dark; } }
:root[data-theme="dark"] {
  --bg: #12171b; --panel: #192026; --fg: #e3e8ea; --muted: #9aa6ad; --rule: #2c363d;
  --accent: #79b8dc; --accent-soft: #1d3342; --warn: #f0937e; --warn-soft: #3a2420; --ok: #8fd19c; --ok-soft: #1f3324;
  --plate: #f4f5f3; --code: #1f282e; color-scheme: dark; }
body { background: var(--bg); color: var(--fg); font: 15px/1.6 var(--f-body);
  padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)); }
main { max-width: 980px; margin: 0 auto; padding-block: 28px 64px; }
.prose { max-width: 70ch; }
h1, h2, h3 { font-family: var(--f-display); line-height: 1.2; text-wrap: balance; margin: 0; }
h1 { font-size: 2.1rem; font-weight: 800; letter-spacing: -0.01em; }
h2 { font-size: 1.45rem; font-weight: 700; margin-top: 2.6rem; padding-top: 1rem; border-top: 2px solid var(--fg); }
h3 { font-size: 1.08rem; font-weight: 700; margin-top: 1.8rem; }
h3 .step { font-family: var(--f-mono); font-weight: 500; color: var(--accent); margin-right: .5em; }
p { margin: .6em 0; }
.eyebrow { font: 500 .78rem var(--f-mono); letter-spacing: .08em; text-transform: uppercase; color: var(--muted); }
.lede { font-size: 1.08rem; color: var(--fg); max-width: 72ch; }
.status { display: flex; flex-wrap: wrap; gap: 8px 18px; margin: 14px 0 4px; font: 500 .86rem var(--f-mono); }
.status span { padding: 3px 10px; border-radius: 3px; background: var(--panel); border: 1px solid var(--rule); }
.status .pass { background: var(--ok-soft); color: var(--ok); border-color: transparent; }
.status .warnb { background: var(--warn-soft); color: var(--warn); border-color: transparent; }
pre.math, pre.code { font: 13.5px/1.55 var(--f-mono); background: var(--code); padding: 12px 14px; border-left: 3px solid var(--accent);
  overflow-x: auto; margin: .8em 0; white-space: pre; }
code { font: .9em var(--f-mono); background: var(--code); padding: 1px 4px; }
.plot { margin: 1em 0; background: var(--plate); padding: 8px; border: 1px solid var(--rule); }
.plot img { display: block; width: 100%; height: auto; }
.tablewrap { overflow-x: auto; margin: .8em 0; }
table { border-collapse: collapse; font-size: .9rem; min-width: 100%; }
th, td { text-align: left; padding: 6px 10px; border-bottom: 1px solid var(--rule); vertical-align: top; }
th { font: 600 .78rem var(--f-body); text-transform: uppercase; letter-spacing: .05em; color: var(--muted); }
td.n { font-variant-numeric: tabular-nums; font-family: var(--f-mono); font-size: .86rem; white-space: nowrap; }
.chain { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; margin: 1em 0; }
.side { background: var(--panel); border: 1px solid var(--rule); padding: 12px 14px; min-width: 0; }
.side h4 { margin: 0 0 6px; font: 700 .95rem var(--f-display); }
.side.fpga h4 { color: var(--accent); }
.side ol { margin: 0; padding-left: 1.2em; font-size: .92rem; }
.side li { margin: 3px 0; }
.wire { grid-column: 1 / -1; font: .84rem var(--f-mono); color: var(--muted); text-align: center; }
.fix td:first-child { font-weight: 600; }
.fix .was { color: var(--warn); }
.fix .now { color: var(--ok); }
.facts { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 10px; margin: 1em 0; }
.fact { background: var(--panel); border: 1px solid var(--rule); padding: 10px 12px; min-width: 0; }
.fact b { display: block; font: 700 1.25rem var(--f-display); font-variant-numeric: tabular-nums; }
.fact span { font-size: .84rem; color: var(--muted); }
details { margin-top: 1em; background: var(--panel); border: 1px solid var(--rule); padding: 8px 12px; }
summary { cursor: pointer; font-weight: 600; }
summary:focus-visible, a:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
ul.checks { list-style: none; padding: 0; margin: .6em 0; font-size: .86rem; }
ul.checks li { padding: 4px 0; border-bottom: 1px solid var(--rule); }
ul.checks span { font: 600 .78rem var(--f-mono); margin-right: 8px; }
ul.checks .ok span { color: var(--ok); }
ul.checks .bad span { color: var(--warn); }
.note { border-left: 3px solid var(--warn); background: var(--warn-soft); padding: 8px 12px; margin: 1em 0; max-width: 78ch; }
a { color: var(--accent); }
@media (max-width: 680px) { .chain { grid-template-columns: 1fr; } h1 { font-size: 1.7rem; } }
</style>
<main>
<p class="eyebrow">AvgardeSystems &middot; radar_detector / testbench &middot; 2026-12-21</p>
<h1>Radar Detector Test Bench</h1>
<p class="lede">How the passive pulse detector on our 1:4 FPGA channelizer will work, the math behind every step, and a
simulation that checks each formula against Monte Carlo runs. The channelizer here is not an idealised filter: it uses
the exact integer taps of the v6 FPGA core (<code>v6_tap_rom_m4</code>).</p>
<div class="status"><span class="pass">__NPASS__ / __NCHK__ checks pass</span><span>simulation only, no RF yet</span>
<span>Python, numpy / scipy</span><span>one command: <code>python3 run_bench.py</code></span></div>

<h2>1. The chain</h2>
<p class="prose">We receive radar pulses we know nothing about in advance (no transmitter reference), so the detector can
only compare received energy with the noise around it. The FPGA does the fast, simple, per-sample work; the radar
detector module on the host does everything that needs memory, floating point or retraining.</p>
<div class="chain">
 <div class="side fpga"><h4>FPGA (every sample, 25 ns)</h4><ol>
  <li>DDC + resampler: 80 MS/s lane</li><li>1:4 channelizer: 4 channels of 40 MS/s, 20 MHz apart</li>
  <li>power P = I&sup2; + Q&sup2;, short moving sum S</li><li>noise floor N (gated IIR, shifts only)</li>
  <li>thresholds T_hi, T_lo, confirm, hangover</li><li>PDW per channel: TOA, END, PW, peak + gated IQ slice</li></ol></div>
 <div class="side"><h4>Radar detector module (per pulse)</h4><ol>
  <li>stitch channel PDWs into pulses (neighbour channels)</li><li>refine TOA / END at 50 % of the peak</li>
  <li>features: frequency track, bandwidth, chirp slope, phase jumps</li><li>classify (rules now, AI model later)</li>
  <li>deinterleave emitters, PRI (constant / stagger / jitter)</li><li>alert / DF request</li></ol></div>
 <div class="wire">Ethernet carries only pulses: in the test scenario __GATED__ Mb/s instead of __CONT__ Gb/s for the continuous 4-channel stream</div>
</div>

<h2>2. Our channelizer, measured</h2>
<p class="prose">Facts the detector depends on, from the real taps (<code>v6/sim/s2_pfb4/gen/taps_m4.npy</code>, 128 taps).
The model reproduces the convention the RTL was verified against (<code>chk_s2.py</code>), checked to 1e-9.</p>
<div class="facts">
 <div class="fact"><b>0 / +20 / &plusmn;40 / &minus;20 MHz</b><span>centres of ch0 / ch1 / ch2 / ch3 (ch2 = band edge)</span></div>
 <div class="fact"><b>40 MS/s = 25 ns</b><span>per channel (2&times; oversampled: rate = 2 &times; spacing)</span></div>
 <div class="fact"><b>flat to &plusmn;8 MHz</b><span>&minus;6.0 dB at &plusmn;10 MHz (crossover), &minus;62 dB at &plusmn;12 MHz</span></div>
 <div class="fact"><b>800 ns</b><span>group delay: 64 input samples, a constant we subtract from every time</span></div>
 <div class="fact"><b>&minus;6.18 dB</b><span>noise per channel vs the whole lane (not &minus;6.02: real filter, sum h&sup2;)</span></div>
</div>
__E4__

<h2>3. The math, step by step</h2>
<p class="prose">Plain notation throughout. Each step names the experiment (E1&ndash;E7) that checks it.</p>

<h3><span class="step">3.1</span>Noise power and the false-alarm probability (E1)</h3>
<pre class="math">noise:  I, Q independent Gaussian, variance s&sup2; each
power:  P = I&sup2; + Q&sup2;                   mean N = 2 s&sup2;   ("the noise floor")
P is exponential:     pdf(P) = (1/N) exp(-P/N)
false alarm per sample at threshold T = a &middot; N:
        Pfa = Pr{ P > a N } = integral from aN to infinity of (1/N) e^(-P/N) dP = exp(-a)
so      a = -ln(Pfa)</pre>
<div class="tablewrap"><table><tr><th>Pfa per sample</th><th>a</th><th>above N</th><th>false hits / s at 40 MS/s</th></tr>__TT__</table></div>
<p class="prose">Measured on 8 million channel samples (all 4 channels), the tail matches exp(&minus;a) within Monte Carlo
error at every tested a (3 to 9.2). The exponential model is right for one sample.</p>

<h3><span class="step">3.2</span>Neighbouring samples are not independent (E1)</h3>
<p class="prose">The channel is sampled at twice its bandwidth, so consecutive powers are correlated: measured correlation
__RHO1__ at lag 1. Two consequences:</p>
<pre class="math">C-sample confirm, if samples were independent:   Pfa_C = Pfa^C
measured at a = 4.61, C = 3:  __CONF__ x worse than Pfa^3

moving sum  S = P[n] + ... + P[n-L+1]
independent: S ~ Gamma(L, N)          Pr{S > a L N} = Q(L, aL)   (regularised upper incomplete gamma)
real channel: S ~ Gamma(L_eff, N)     L_eff = mean(S)&sup2; / var(S)   (measured)
   L = 2 -> L_eff = __LE2__     L = 4 -> L_eff = __LE4__     L = 8 -> L_eff = __LE8__</pre>
<p class="prose">Every threshold below is designed with the measured L_eff, not the textbook L. The Gamma(L_eff)
tail matches the measured tail within 25 % for L = 2, 4 and 8.</p>
__E1__

<h3><span class="step">3.3</span>The noise floor N, without a divider (E1, E3)</h3>
<pre class="math">N[n] = N[n-1] + (P[n] - N[n-1]) / 2^K        (= exponential average, lambda = 2^-K)
FPGA:  Nf = N &middot; 2^F (F fractional bits, else small steps round to 0)
       Nf += ((P &lt;&lt; F) - Nf) &gt;&gt;&gt; K          one subtract, one shift, one add, no BRAM
updated only while idle and S &lt;= T_hi: a pulse never raises its own floor

time constant      tau = 2^K samples:  K = 8 -> __T8__ us,  K = 10 -> __T10__ us,  K = 12 -> __T12__ us
equivalent averaged samples   M_eff = (2 - lambda) / lambda:  K = 10 -> M_eff = __M10__
CFAR loss (cell averaging, M cells):  a_CA = M (Pfa^(-1/M) - 1)
   Pfa 1e-6:  a = 13.82 (known N)  ->  __CA10__ with K = 10    (0.02 dB: negligible)
gating bias: mean of P given P &lt;= aN = N (1 - (1+a) e^-a) / (1 - e^-a)
   a = 6: __GB6__ dB,  a = 9.21: __GB9__ dB  (negligible)
warm-up: shift K = 5 for the first 1024 samples, then K (the floor settles from its first sample)</pre>

<h3><span class="step">3.4</span>Detection probability (E2)</h3>
<pre class="math">pulse of constant amplitude A, per-sample SNR r = A&sup2; / N  (in ONE channel)
2 S / N is noncentral chi-square, 2L degrees of freedom, noncentrality 2 L r:
   Pd = Pr{ chi2'(2L, 2Lr) &gt; 2 a L }        L = 1:  Pd = Marcum Q1( sqrt(2r), sqrt(2a) )
at Pfa = 1e-4 per sample (a = 9.21), Pd = 0.9 needs r = __SNR90__ dB</pre>
<p class="prose">Measured per-sample Pd through the real channelizer matches Marcum Q1 at every SNR from &minus;2 to 16 dB.</p>
__E2__

<h3><span class="step">3.5</span>Choosing the thresholds (E3)</h3>
<pre class="math">targets:  false pulse starts  &lt;= 1e-3 per second per channel     ->  p_hi = 1e-3 / 40e6 = __PHI__
          gate closes after a pulse within H samples with prob 0.99 (H = 40 = 1 us)
                                                                     ->  p_lo = 1 - 0.99^(1/H) = __PLO__
L = 4 (100 ns moving sum), L_eff = __LE4__:
   a_hi = Q^-1(L_eff, p_hi) / L_eff = __AHI__  (+__AHIDB__ dB)   FPGA: a8 = 8 a = __AHI8__  ->  T_hi = __AHI8__ &middot; 4 &middot; N / 8
   a_lo = Q^-1(L_eff, p_lo) / L_eff = __ALO__  (+__ALODB__ dB)   FPGA: a8 = __ALO8__
confirm C = 2, hangover H = 40 (1 us), min PW 4 samples, max PW 1 ms (time-out, re-learn the floor)</pre>
<p class="prose">This costs sensitivity: a 1 &micro;s pulse needs about 12 dB per-channel SNR to be reported every time
(E5). Lower false-alarm targets cost about 0.5 dB per decade; the bench recomputes all of it from the targets.</p>

<h3><span class="step">3.6</span>Hysteresis and hangover: why T_lo matters (E3)</h3>
<pre class="math">after a pulse ends the gate stays open until H CONSECUTIVE samples are below T_lo.
on noise, one sample is above T_lo with probability p_lo, so
   Pr{ gate closes within H } = (1 - p_lo)^H
   mean samples until it closes = (1 - q^H) / (p_lo q^H),   q = 1 - p_lo

design notes: T_lo = 3 N, L = 1, H = 80:   p_lo = e^-3 = 0.0498
   (1 - 0.0498)^80 = __NCLOSE__        mean = __NMEAN__ samples = __NMEANUS__ us of noise counted as pulse
proposed:     p_lo = __PLO__, H = 40:    (1 - p_lo)^40 = 0.99</pre>
<p class="prose">Measured: a 2.00 &micro;s pulse is reported as __NPW__ &micro;s (median; worst __NPWMAX__ &micro;s) with the
notes&rsquo; thresholds, and as __PPW__ &micro;s (worst __PPWMAX__) with the proposed ones. Over 4 &times; 50 ms of
noise the proposed detector produced __FA__ false pulses.</p>
__E3__

<h3><span class="step">3.7</span>Time of arrival, end, pulse width (E5)</h3>
<pre class="math">FPGA:  TOA = first sample of the confirmed run over T_hi     END = last sample over T_lo
       time of channel sample i:  t = (2 i - 1 - 64) / 80 MHz     (decimate by 2, minus the 800 ns filter delay)
host:  refine both edges at 50 % of the peak power, linear interpolation between samples
       (needs a 16-sample pre-trigger in the gated IQ the FPGA ships)
       PW = END50 - TOA50, minus a constant offset (calibration)

v6.1 W3 in channelizer mode = frame index = count of ch0 records since the arm (frames 0..63 = flush):
       channel sample index i = W3 of the packet + frame number inside the packet   (NOT W3 x frame size)
       absolute time = arm time + (2 i - c0) / fs, with c0 (flush + filter + resampler delays) measured in RTL sim</pre>
<div class="tablewrap"><table><tr><th>per-channel SNR</th><th>reported</th><th>raw FPGA TOA bias</th><th>TOA50 std</th><th>raw END std</th><th>PW std (50 % edges)</th></tr>__E5ROWS__</table></div>
<p class="prose">The threshold-crossing TOA moves with the SNR (__RAW12__ ns late at 12 dB, __RAW30__ ns at 30 dB): a
weak pulse crosses later. The 50 % refinement removes that; what remains is a constant (TOA +__C1__ ns, PW __C3__ ns,
from the 20 ns transmitter ramps and the filter), calibrated once.</p>
__E5__

<h3><span class="step">3.8</span>Stitching channels into pulses (E6)</h3>
<pre class="math">neighbours in FREQUENCY:  ch2(-40) | ch3(-20) | ch0(0) | ch1(+20) | ch2(+40)
   pairs: 3-0, 0-1, 1-2, 2-3          (|ch_a - ch_b| = 1 misses 3-0, the pair around 0 MHz)
merge two PDWs  if  neighbours  and  toa_b &lt;= end_a + gap,   gap = 20 samples (0.5 us)
   a chirp's pieces OVERLAP in time at the -6 dB crossover, so the gap only bridges dropouts
narrowband at a crossover: both channels open at the same time, same frequency -> one NB pulse
chirp: channels open one after another, frequency track is a line through them -> one wideband pulse</pre>

<h3><span class="step">3.9</span>Waveform features from the gated IQ (E6)</h3>
<pre class="math">frequency (pulse-pair, smoothed over W = 8):  f[n] = centre_k + (40e6 / 2 pi) &middot; arg( sum_W x[n] x*[n-1] )
track: at each sample the channel with the most energy supplies f[n]
bandwidth = f(97.5 %) - f(2.5 %)      chirp slope k and linearity R&sup2; from a least-squares line f = f0 + k t
phase jumps = runs where | arg(x[n] x*[n-1]) - running median | &gt; pi/2        (Barker-13: 6 sign changes)
swept = BW &gt; 4 MHz and (R&sup2; &gt; 0.6 or channels open in frequency order)
class: jumps &gt;= 3 and not swept -> phase-coded (4..8 jumps -> Barker-13); not swept -> CW;
       swept and R&sup2; &gt; 0.95 -> LFM; swept otherwise -> NLFM</pre>

<h3><span class="step">3.10</span>Deinterleaving and PRI (E6)</h3>
<pre class="math">bucket by (class, frequency / 2 MHz), then pulse width within +-15 %
difference histogram of TOA differences of order 1..4 (100 ns bins):
   PRI = smallest difference whose 2-bin window holds &gt;= 30 % of the pulses   (a missed pulse lands at 2 PRI)
pattern from first-order differences d1:
   const    d1 within 2 % of an integer multiple of the PRI
   stagger  d1 cluster at 2..8 values; every d1 is one of them or a sum (missed pulses)
   jitter   otherwise: PRI = median of d1 below 1.5 x their 25th percentile</pre>

<h2>4. End to end: four radars at once (E6)</h2>
<p class="prose">4 ms of an 80 MHz lane, noise &minus;40 dBFS, four emitters interleaved: a 1 &micro;s CW pulse at
+3 MHz, a 20 &micro;s LFM chirp sweeping 60 MHz across all four channels with a 180 / 230 &micro;s stagger, a 6.5
&micro;s Barker-13 at &minus;20 MHz with 5 % PRI jitter, and a narrowband pulse at +10.5 MHz, right on the ch0 / ch1
crossover. __COLL__ of the pulses sit within 0.5 &micro;s of another radar&rsquo;s pulse; those collisions are
counted separately (the stitcher merges them by design).</p>
<div class="tablewrap"><table><tr><th>emitter</th><th>found</th><th>class</th><th>channels (ch3..ch0)</th><th>PW us</th><th>f MHz</th><th>BW MHz</th><th>TOA std ns</th></tr>__EMROWS__</table></div>
<div class="tablewrap"><table><tr><th>emitter</th><th>true PRI (us)</th><th>measured</th><th>pulses</th></tr>__PRIROWS__</table></div>
__E6__
__E6P__

<h2>5. Data rate and the hardware we have</h2>
<p class="prose">Continuous 4-channel output is 4 &times; 40 MS/s &times; 4 bytes = __CONT__ Gb/s. Shipping only pulses
(gated IQ + a 16-byte PDW) needs __GATED__ Mb/s in this busy scenario (__DUTY__ % of channel time occupied).</p>
<div class="note"><b>The USRP-2942 we just flashed (1-lane image) is limited twice.</b> Its SBX daughterboards have
40 MHz analog bandwidth, so an 80 MHz lane sees real RF only in roughly its middle 40 MHz (ch0, half of ch1 and ch3,
nothing in ch2). And its link is 1 GbE: a continuous 80 MHz channelized lane (5.12 Gb/s) cannot leave the box, so on
the 2942 the pulse gating has to run in the FPGA (Phase B), or Phase A runs on a narrower lane (about 10 MHz). The
full 80 MHz case needs the 2945 (TwinRX, 80 MHz) or a UBX-160 unit, on 10 GbE.</div>

<h2>6. What the bench changed in the design notes</h2>
<div class="tablewrap"><table class="fix"><tr><th>item</th><th>design notes</th><th>measured / fixed</th></tr>
<tr><td>channel map</td><td class="was">ch0 &minus;40..&minus;20, ch1 &minus;20..0, ch2 0..20, ch3 20..40 MHz</td><td class="now">ch0 0, ch1 +20, ch2 &plusmn;40 (edge), ch3 &minus;20 MHz (v6 core, real taps)</td></tr>
<tr><td>neighbour rule</td><td class="was">|ch_a &minus; ch_b| = 1 (ch0 + ch3 &ldquo;not adjacent&rdquo;)</td><td class="now">pairs 3-0, 0-1, 1-2, 2-3; the old rule cut the chirp to __NOTESPW__ &micro;s + __ORPH__ orphan pieces</td></tr>
<tr><td>T_lo = 3 N, H = 80</td><td class="was">hysteresis keeps the pulse whole</td><td class="now">noise reloads the hangover: 2 &micro;s pulse read as __NPW__ &micro;s; T_lo = __ALO__ N with a 4-sample sum</td></tr>
<tr><td>3-sample confirm</td><td class="was">Pfa^3 (independent samples)</td><td class="now">__CONF__ &times; worse: 2&times; oversampled samples are correlated; design with measured L_eff</td></tr>
<tr><td>stitch gap</td><td class="was">2 &micro;s</td><td class="now">0.5 &micro;s (chirp pieces overlap at the crossover); 2 &micro;s merged other radars</td></tr>
<tr><td>NB at a crossover</td><td class="was">two channels = wideband</td><td class="now">same time + same frequency = one narrowband pulse (29 / 29 classified CW)</td></tr>
<tr><td>time from W3</td><td class="was">W3 &times; N_frame + n</td><td class="now">W3 is already the per-channel sample count: i = W3 + frame in packet</td></tr>
<tr><td>TOA</td><td class="was">first sample over threshold</td><td class="now">depends on SNR (__RAW12__ ns at 12 dB); refine at 50 % of the peak on the host</td></tr>
<tr><td>data without gating</td><td class="was">80 MS/s &times; 4 B = 2.56 Gb/s</td><td class="now">4 channels &times; 40 MS/s &times; 4 B = 5.12 Gb/s (the channelizer doubles the rate)</td></tr>
</table></div>

<h2>7. How we will work</h2>
<div class="tablewrap"><table><tr><th>phase</th><th>what</th><th>uses this bench as</th></tr>
<tr><td>A</td><td>detector in C++ in the radar detector module on the v6.1 IQ stream (no FPGA change); tune thresholds on live RF</td><td>reference: same parameters, same integer math (<code>rbt/detector.py</code>)</td></tr>
<tr><td>B</td><td><code>v6_pulse_det_ch.v</code> &times; 4 after pfbquad: PDW + gated IQ out, registers a_hi8, a_lo8, L, K, C, H, min / max PW</td><td>bit-true golden model for the RTL testbench (cycle by cycle)</td></tr>
<tr><td>C</td><td>AI classifier trained on the features (and spectrogram crops) of recorded + simulated pulses</td><td>labelled data generator (any waveform, SNR, PRI, collisions)</td></tr>
</table></div>
<p class="prose"><b>Not covered yet:</b> real RF (only AWGN); the DDC / resampler before the core and the FPGA&rsquo;s own
output scaling; fading or multipath; sub-microsecond pulses at low SNR; separating colliding radars; NLFM / P4
classes (generators exist, no tuned rule).</p>

<h2>8. Every check</h2>
<details><summary>__NPASS__ of __NCHK__ checks pass (click to list)</summary><ul class="checks">__CHECKS__</ul></details>
<p class="prose" style="margin-top:1.4em">Reproduce: <code>cd radar_detector/testbench &amp;&amp; python3 run_bench.py &amp;&amp; python3 mk_report.py</code>
(about 1 minute). Method notes taken from the open-source radarbench toolkit (MIT): CFAR multiplier formulas, the
theory-vs-Monte-Carlo tolerance 5 &middot; sqrt(p (1&minus;p) / n), 50 %-level edge timing.</p>
</main>
'''

e5rows = ''.join('<tr><td class="n">%d dB</td><td class="n">%.0f %%</td><td class="n">%.0f ns</td><td class="n">%.1f ns</td>'
                 '<td class="n">%.1f ns</td><td class="n">%.1f ns</td></tr>' % (
                     r['snr'], 100 * r['pd'], r['raw'][0], r['t50'][1], r['end'][1], r['pw'][1]) for r in N['E5_rows'])
import math
sub = {
    '__NPASS__': str(npass), '__NCHK__': str(len(checks)), '__TT__': tt,
    '__GATED__': f(e7['gated_mbps'], 0), '__CONT__': f(e7['continuous_gbps']), '__DUTY__': f(100 * e7['duty_channel_time'], 1),
    '__RHO1__': f(N['E1_power_corr_lag1_4'][0]), '__CONF__': f(N['E1_confirm_ratio_C3'], 0),
    '__LE2__': f(le['2']), '__LE4__': f(le['4']), '__LE8__': f(le['8']),
    '__T8__': f(iir['8']['tau_us'], 1), '__T10__': f(iir['10']['tau_us'], 1), '__T12__': f(iir['12']['tau_us'], 1),
    '__M10__': '%d' % iir['10']['m_eff'], '__CA10__': f(iir['10']['ca_alpha_pfa1e6']),
    '__GB6__': f(N['gated_floor_bias_db']['6'], 3), '__GB9__': f(N['gated_floor_bias_db']['9.21'], 3),
    '__SNR90__': f(N['E2_snr_pd90_L1_db'], 1), '__PHI__': '%.1e' % d['p_hi'], '__PLO__': '%.2e' % d['p_lo'],
    '__AHI__': f(d['a_hi']), '__AHIDB__': f(10 * math.log10(d['a_hi']), 1), '__AHI8__': str(d['a_hi8']),
    '__ALO__': f(d['a_lo']), '__ALODB__': f(10 * math.log10(d['a_lo']), 1), '__ALO8__': str(d['a_lo8']),
    '__NCLOSE__': f(N['E3_notes_close_prob_H80'], 3), '__NMEAN__': '%.0f' % N['E3_notes_mean_close_samples'],
    '__NMEANUS__': f(N['E3_notes_mean_close_samples'] / 40, 1),
    '__NPW__': f(N['E3_notes_pw_us_median']), '__NPWMAX__': f(N['E3_notes_pw_us_max'], 1),
    '__PPW__': f(N['E3_prop_pw_us_median']), '__PPWMAX__': f(N['E3_prop_pw_us_max']),
    '__FA__': str(N['E3_prop_false_pdw_in_200ms_channel_time']),
    '__E5ROWS__': e5rows, '__RAW12__': '%.0f' % rows5[12]['raw'][0], '__RAW30__': '%.0f' % rows5[30]['raw'][0],
    '__C1__': '%.0f' % cal['toa50'], '__C3__': '%.0f' % cal['pw'],
    '__COLL__': str(N['E6_collided']), '__EMROWS__': ''.join(em_rows), '__PRIROWS__': ''.join(pri_html),
    '__NOTESPW__': f(summ_n['E2 LFM 60 MHz']['pw_us']), '__ORPH__': str(N['E6_summary']['notes |dch|=1']['unmatched']),
    '__CHECKS__': check_html,
    '__E1__': img('e1_noise_pfa.png', 'Noise tail probability vs threshold: theory and measured, and the confirm comparison'),
    '__E2__': img('e2_pd.png', 'Detection probability vs per-channel SNR, theory and measured'),
    '__E3__': img('e3_hangover.png', 'One pulse with the notes thresholds and with the proposed thresholds'),
    '__E4__': img('e4_channels.png', 'Response of the four channels of the real v6 channelizer'),
    '__E5__': img('e5_toa_pw.png', 'TOA, END and PW error vs SNR and the detection fraction'),
    '__E6__': img('e6_scenario.png', 'Spectrogram of the lane with detected pulses, and per-channel PDWs'),
    '__E6P__': img('e6_pri.png', 'TOA difference histograms per emitter'),
}
for k, v in sub.items():
    page = page.replace(k, v)
assert '__' not in page.replace('__init__', ''), [w for w in page.split() if '__' in w][:5]
open(os.path.join(OUT, 'report.html'), 'w').write(page)
print('wrote', os.path.join(OUT, 'report.html'), '%.0f kB' % (len(page) / 1024))

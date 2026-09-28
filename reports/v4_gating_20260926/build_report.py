#!/usr/bin/env python3
"""Assembles report.html (interactive, inline SVG) and report_print.html (PNG, for the PDF)
from one content source, then converts the print version to report.pdf with LibreOffice.
Local only -- nothing is uploaded. Run after make_figs.py."""
import os, re, subprocess, html

HERE = os.path.dirname(os.path.abspath(__file__))
FIG = os.path.join(HERE, "figs")
TITLE = "Activity-Gated Streaming v4.4 &mdash; Verification Report"

def fig(name, caption):
    return f"@@FIG:{name}|{caption}@@"

P = []  # sections: (id, title, html)
def sec(sid, title, body): P.append((sid, title, body))

def table(head, rows, cls=""):
    h = "".join(f"<th>{c}</th>" for c in head)
    b = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f'<table class="{cls}"><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table>'

OK = '<span class="pill ok">PASS</span>'
BAD = '<span class="pill bad">FAIL</span>'
WARNP = '<span class="pill warn">OPEN</span>'
INFO = '<span class="pill info">NOTE</span>'

# ======================================================================= content
sec("glance", "At a glance", f"""
<p class="lede">Yesterday (25 Sep 2026) the two new FPGA modules, the activity detector and the selective
channel gate, were written, unit-tested, synthesised and integrated into the <b>local</b> theseus tree.
A new full-core simulation then ran the whole channelizer twice side by side, a v3 reference and the new
gated core, on the same input samples. <b>Nothing has been built or flashed.</b></p>
@@CARDS@@
{table(["Question", "Answer", "Status"], [
 ["Do the detector and gate do what the spec says?", "Yes, in every unit and full-core run: headers, lengths, payload bit-exact, pure silence, weak tone rejected, resets leave no fragment.", OK],
 ["Can the new logic corrupt data upstream?", "Yes, but only near the core's absolute maximum input rate: the gate's 5 stall cycles per packet pile up and reach circ_buffer. Not at 200 kS/s or 1 GbE rates.", WARNP],
 ["Is the old (v3) core fully trustworthy?", "New finding C20: a steady input cadence of 3 or more clocks per sample cuts channel isolation from 31.8 dB to 19.5 dB. Hardware is believed safe because samples arrive in packet bursts.", WARNP],
 ["What is waiting on HemP?", "The fcap decision (clamp, or a zero-stall gate). Then a burst-mode sim, then the build.", WARNP],
])}
""")

sec("why", "The problem and the architecture", f"""
<p>Goal: only channels that carry a signal leave the FPGA, as one stream per antenna, with the antenna's
metadata in front of the IQ. When nothing is active, <b>nothing is sent</b> (pure silence, no heartbeat).</p>
<p><b>Why the decision must be made in the FPGA:</b> once a channel is masked, its samples never reach the
host, so the host can never notice that channel becoming active. Detection has to see all 16 channels all
the time, and only the FPGA does.</p>
{fig("f1_architecture", "Where the new logic sits. The detector only observes; the gate replaces count_cycle; the skid buffer was added after full-core round 1.")}
{table(["Block", "What it does", "Why it is there"], [
 ["<code>chan_activity_det</code>", "Watches every accepted FFT output beat; keeps a smoothed power, a noise floor and an on/off decision per channel; outputs <code>mask[15:0]</code>.", "Needs absolute power: taps the FFT output (mantissa + BLK_EXP) before <code>exp_shifter</code>, which wraps on strong signals (C19)."],
 ["skid buffer (64)", "Elastic buffer between downselect and gate, registered output.", "Absorbs the gate's short input stalls so downselect never fills. Added after round 1; not sufficient at the core's absolute max rate (section 7)."],
 ["<code>chan_pkt_gate</code>", "Builds packets of whole frames for the channels in the mask, adds a 3-word header, commits a packet only when complete.", "Replaces <code>count_cycle</code>. Guarantees no fragment ever reaches the CHDR framer, even across a reset."],
 ["out FIFO 512 + 'room'", "Existing v3 FIFO. The gate's reader now waits for FIFO space.", "Review cycle 1 found the FIFO could overflow when a 339-word packet landed on a stalled output (256 + 339 &gt; 512)."],
 ["Registers", "SR 137-140 set threshold, frames-per-packet cap, floor window, soft reset. RB 131/134/136 read status, frame counter, instance ID.", "HemP decision H2: threshold and bandwidth are run-time controls from the host."],
])}
<p class="note">All new logic runs on <code>ce_clk</code> (214.286 MHz). No new clock domain. <code>exp_shifter</code> is byte-identical to the v3 baseline (md5 3b2851bc...). <code>avg_len</code> is tied to 0 in RTL (HemP D1).</p>
""")

sec("iface", "Interfaces: registers and packet format", f"""
{table(["Address", "Name", "Width / reset", "Meaning"], [
 ["SR 137", "THRESH_T", "16 bit, 2033", "ON threshold as a linear power ratio in 8.8 fixed point: 2033 / 256 = 7.94 = 9.0 dB. Clamped in RTL to at least 1019 (6.0 dB)."],
 ["SR 138", "FCAP", "5 bit, 22", "Maximum frames per packet (clamped 1..22). <b>Subject of the pending decision.</b>"],
 ["SR 139", "SOFT_RESET", "any write", "Pulses a reset of core + detector + gate assembly; epoch +1. Never resets committed packets, the output FIFO or the framer."],
 ["SR 140", "WIN_HALF", "12 bit, 818", "Noise-floor half window in detector ticks: 818 x 1.2233 ms = 1.0 s."],
 ["RB 131", "STATUS", "64 bit", "{epoch, seq, flags, occupancy, mask being assembled, detector mask}"],
 ["RB 134", "FRAME_COUNT", "32 bit", "Frames counted by the gate. The host's liveness signal when nothing is streamed."],
 ["RB 136", "INST_ID", "0..3", "Which antenna this channelizer is. The host verifies the mapping at start."],
 ["RB 130", "AVG_LEN", "reads 0", "avg_len is tied to 0 inside chan_top."],
 ["RB 141", "OVERFLOW", "1 bit", "Output-FIFO overflow OR gate-buffer overflow. Must stay 0."],
])}
{fig("f2_packet", "Every packet is self-describing: the host needs no side channel to know which antenna, which channels, which frame.")}
<p><b>Worked example from the simulation:</b> only ch6 active (mask 0x0040), so k = 1 and F = min(22, 349/1) = 22.
Length = 3 + 22 x 1 = <b>25 words</b>. The epoch-3 packets in the full-core log are exactly 25 words long, with
W1 = 388, 410, 432 ... (steps of 22 frames).</p>
""")

sec("det", "The detector, conceptually", f"""
{fig("f9_detector_concept", "Illustration only (not simulation data): how one channel moves in and out of the mask.")}
{table(["Step", "What the RTL does (chan_activity_det.v)", "Number"], [
 ["1. Absolute power", "p = (I x I + Q x Q) shifted left by 2 x BLK_EXP (exponent clamped to 7), plus the expected BFP rounding-error power 2^(16+2e)/6.", "62-bit, 16 fractional bits"],
 ["2. Smoothing", "P = P + (p - P) / 64 per channel; first sample initialises P.", "alpha = 2^-6"],
 ["3. Warm-up", "No decision and no floor update for the first 256 frames after any reset (PFB fill + settling).", "256 frames"],
 ["4. Noise floor", "Floor = minimum of P over the current and previous half window (min over 1-2 windows), never below 1.", "half window 818 ticks = 1.0 s"],
 ["5. Two-pass evaluation", "Pass 1: excess E = max(P - Floor, 0) for all 16 channels and the largest excess Emax. Pass 2: decide using that Emax (no stale-value race at onset).", "per frame when idle"],
 ["6. Thresholds", "ON when P &gt; Floor x T. KEEP when P &gt; Floor x T / 2.", "T = 9 dB, KEEP = 6 dB"],
 ["7. Guards (turn-on only)", "Leak guard: E must exceed Emax / 512 (27 dB). Image guard: E must exceed E(mirror) / 16 (12 dB).", "blocks -31 dBc leakage, -19.9 dB image"],
 ["8. Debounce + hang", "2 consecutive ON evaluations to switch on; KEEP refreshes a 286-tick hang; released when the hang runs out.", "hang 350 ms (HemP's GRC value)"],
])}
<h4>Accepted trade-offs (documented in FROZEN_DESIGN_v4.md)</h4>
<ul>
 <li>A gap-free signal (FM carrier, CW, repeater) is absorbed into the floor after 1-2 s. DMR has gaps, so it is held.</li>
 <li>A signal present from reset, or in all 16 channels at once, is not detected (there is no noise reference).</li>
 <li>The minimum-statistics floor sits about 1-1.5 dB below the mean noise, so the effective threshold is a little closer to the noise than the nominal 9 dB.</li>
</ul>
""")

sec("gate", "The gate, conceptually", """
<ul>
 <li><b>Whole frames only.</b> A packet starts at a ch0 record and contains F complete frames of the k active channels, in ascending channel order. F = min(clamp(fcap,1,22), floor(349/k)), so no packet exceeds 352 words (the 1472-byte MTU limit is 366).</li>
 <li><b>Commit, then release.</b> Words go into a 1024 x 33-bit buffer (1 RAMB36). The read side only ever sees committed (complete) packets.</li>
 <li><b>Soft reset rewinds, never cuts.</b> A soft reset moves the write pointer back to the last commit, which discards only the unfinished packet. The reader ignores the soft reset, so a packet already being read out always completes.</li>
 <li><b>ce_rst clears everything.</b> The output FIFO and CHDR framer are cleared by ce_rst too, so the reader is cleared as well: no half packet can continue afterwards.</li>
 <li><b>One-word hold register.</b> Every word is written one step late, so the <code>tlast</code> bit lands on the true last word even when a packet has to close early.</li>
 <li><b>Frame counter.</b> +1 at every ch0 record the gate sees, zero at reset. W1 carries it, so the host can place every frame on a common timeline and zero-fill gaps.</li>
 <li><b>Silence.</b> When the mask is 0, frames are still counted but nothing is written: zero packets.</li>
 <li><b>Stalls.</b> The gate holds its input for 4 cycles at each packet start (3 header words + the held ch0 record) and 1 cycle at each close. This is the root of the rate limit in section 7.</li>
</ul>
""")

sec("ladder", "Verification ladder", f"""
{table(["#", "Stage", "What it proves", "Result", "Evidence file"], [
 ["1", "Detector unit tests (xsim, 3 scenarios)", "Detection, rejection, release timing, thresholds, quantisation", OK, "evidence/detector_unit_H/L/Q.txt"],
 ["2", "Gate unit test, BP=0 and BP=1", "Framing, bit-exactness, resets, stall bound, output back-pressure", OK, "evidence/gate_unit_BP0/BP1.txt"],
 ["3", "OOC synthesis + place-and-route at 214.286 MHz", "Each module meets timing on the XC7K410T-2", OK, "evidence/ooc_*.rpt"],
 ["4", "Two fresh-context adversarial reviews", "Independent search for defects in the integration", "13 findings fixed or documented", "section 6.4"],
 ["5", "Integrated core + wrapper compile / elaboration", "Ports, widths, parameters bind", OK, "(xvlog / xelab logs)"],
 ["6", "Full-core sim rounds 1-2 (core max rate)", "End-to-end integration under stress", BAD + " upstream", "evidence/fullcore_round1/2_*.txt"],
 ["7", "Full-core sim round 3 (1 sample / 4 cycles)", "Integration inside a lower rate", BAD + " (C20)", "evidence/fullcore_round3_*.txt"],
 ["8", "Cadence study (reference core only)", "Root cause of round-3 failure", "C20 found", "evidence/c20_cadence.txt"],
])}
""")

sec("detres", "6.1 Detector unit tests (real RTL output)", f"""
<p>Stimulus: FFT-output records generated in Python (<code>gen_det_stim.py</code>) with a measured leakage profile,
fed into the RTL in xsim (<code>tb_det_unit.v</code>); the mask output is checked against a release model
(<code>chk_det_unit.py</code>). Outputs are newer than the current detector source (16:58 vs 16:55).</p>
{fig("f3_detector_H", "Scenario H. Green = channel in the mask. Every dotted box that must stay off stays off. ch4 stays on until tick 908 after the tone ends at 600: that is the 286-tick hang plus integrator decay, and the checker's model predicts 908.0.")}
{table(["Scenario", "Check", "Result"], [
 ["H (high noise)", "ch4 +50 dB on within 5 ticks of onset (first tick 200)", OK],
 ["H", "ch3/ch5 leakage (-31 dBc) and ch12 image never on", OK],
 ["H", "ch4 release: off at tick 908, model 908.0, error 0.0 ticks", OK],
 ["H", "ch9 DMR-like 25-on/25-off bursts held through every gap; release error +0.2 ticks", OK],
 ["H", "ch11 +5 dB never on; ch0 DC spur never on; ch7 carrier present from reset never on (by design)", OK],
 ["L (low noise, realistic leakage)", "ch6 +96 dB bursts on at tick 200, held through gaps, no other channel ever on", OK],
 ["L", "threshold raised to 24 dB: ch13 +20 dB NOT on; back to 9 dB: on within 5 ticks", OK],
 ["L", "threshold written as 0: clamped to 6 dB, no noise channel on", OK],
 ["Q (quantisation, ideal isolation)", "strong bursts raise BLK_EXP; no false channel afterwards (qnoise term works)", OK],
])}
""")

sec("gateres", "6.2 Gate unit test", f"""
<p>Every input record carries its own truth: <code>{{frame[11:0], channel, pattern}}</code>, so each output word is
checked bit-exactly against its position. Injected faults: 2 upstream record losses and 2 mid-packet resets.</p>
{table(["Check", "BP=0 (output always ready)", "BP=1 (output stalled 400/2000 cycles + 6% random)"], [
 ["Packets / words, all bit-exact", "413 / 22,994", "413 / 22,994"],
 ["Output cycles stalled by back-pressure", "0", "14,500"],
 ["Peak gate-buffer occupancy (of 1,020)", "339", "554"],
 ["Max consecutive input stall (limit 5)", "4", "4"],
 ["No fragment, headers valid, F within 1..min(22,349/k)", OK, OK],
 ["Short packet only where a loss was injected", OK, OK],
 ["Nothing sent while mask = 0", OK, OK],
 ["Buffer overflow flag", "0", "0"],
])}
<p class="note">Same packets in both modes proves output back-pressure never changes what the gate emits, and the input stall stays 4 cycles: back-pressure does not reach the gate's input.</p>
""")

sec("ooc", "6.3 Synthesis and the BRAM decision", f"""
{table(["Module (out-of-context, 214.286 MHz, xc7k410t-2)", "WNS", "LUT", "FF", "BRAM", "DSP"], [
 ["chan_activity_det", "+0.294 ns", "3,715", "6,647", "0", "6"],
 ["chan_pkt_gate, LUT memory (Vivado default)", "+0.680 ns", "1,121 (704 as memory)", "448", "0", "0"],
 ["chan_pkt_gate, 1 x RAMB36 (HemP decision, exception E3)", "<b>+1.158 ns</b>", "<b>265</b>", "390", "1", "0"],
])}
{fig("f8_bram", "HemP's BRAM call was right: BRAM is both faster and much smaller here.")}
<p><b>Finding worth remembering:</b> Vivado 2018.3 <i>silently ignored</i> <code>ram_style="block"</code> once the
214.286 MHz clock constraint was loaded (warning Synth 8-6849, fell back to LUT memory). Without the constraint it
used BRAM, so a synthesis-only check would have given a false "yes". It maps to BRAM only when the write and read
ports share one always block and the outputs come from internal registers via <code>assign</code>. Reproduced on a
15-line minimal module (evidence/bram_rejection_min_case_synth.log). Four instances: BRAM 578 &rarr; 582 tiles (73.2%).</p>
""")

sec("review", "6.4 Adversarial reviews (fresh-context reviewer, told to find faults)", f"""
{table(["Cycle", "Finding", "Severity", "Outcome"], [
 ["1", "Gate buffer did not map to BRAM under the clock constraint", "blocker", "fixed (structure change, 1 RAMB36)"],
 ["1", "512 output FIFO can overflow: a whole committed packet (up to 339 words) lands on a stalled output holding 256", "blocker", "fixed: gate reader waits for FIFO 'room'"],
 ["1", "No integrated simulation yet", "blocker for build", "addressed: full-core sim built (section 6.5)"],
 ["1", "CONSTRAINTS rows still expected heartbeats (removed in v4.4)", "should-fix", "fixed: pure-silence rows"],
 ["1", "ce_rst mid-readout lets a packet tail reach the framer", "minor", "fixed: ce_rst also clears the reader"],
 ["1", "About 31 input samples accepted and discarded per soft reset", "minor", "fixed: input blocked for reset + 40 cycles"],
 ["1", "Spec drift (T_MIN 1017 vs 1019, qnoise text, RB 131 layout)", "minor", "fixed in FROZEN_DESIGN_v4.md"],
 ["2", "A refused buffer word would merge the next packet into an oversize one", "should-fix", "fixed: packet discarded whole"],
 ["2", "Soft reset with GATING=0 would create oversize packets", "should-fix", "fixed: soft reset only when GATING=1"],
 ["2", "Reader back-pressure and new paths never exercised", "should-fix", "fixed: BP=1 unit test"],
 ["2", "Framer is also reset by UHD's stream clear, which the gate never sees", "should-fix", "documented: host must stop and drain before starting (H5)"],
 ["2", "RB 141 could no longer ever set", "minor", "fixed: ORs the gate overflow flag"],
 ["2", "W1 frame counter wraps after about 47.7 h at 25,000 frames/s", "minor", "documented: host must handle the wrap"],
])}
""")

sec("fullcore", "6.5 Full-core simulation", f"""
<p><b>Design of the test.</b> Two complete channelizers run in the same testbench on the <i>same input
samples</i>, each with its own input index so an input hold in one never shifts the other's data:</p>
<ul>
 <li><code>u_ref</code>: GATING=0, the v3 path, output always ready. The reference.</li>
 <li><code>u_gd</code>: GATING=1, detector + skid + gate, output back-pressured with pattern BP 0-4 (always ready, 20/10, 8/8, random 50%, 128/64).</li>
 <li>Resets fire at fixed <i>input sample</i> indices in both DUTs: soft reset at frame 800, ce_rst at frame 1700, soft reset at frame 2100.</li>
 <li>Garbage is driven on the gated DUT's tied-off tap-reload and mask ports; UHD's init values (fft_size 128, avg_len 128, payload 255) are driven on the old ports. All must be ignored.</li>
 <li>Stimulus 3,500 frames: noise (sigma 200 LSB), ch3 and ch10 strong tones, a weak ch12 tone (about 5 dB over noise, must never stream), a 12-channel burst (frames 1500-1800, fcap forced to 1 for part of it), a ch6 tone after the second reset.</li>
</ul>
{fig("f4_fullcore_timeline", "Round 1, BP=0: what was actually streamed. Tones stream, the weak tone never does, and all three shaded windows are pure silence. Signals present across a reset are not re-detected (by design).")}
<h4>Results, all 12 runs</h4>
{table(["Round", "Input rate", "BP", "almost_full cycles", "records != reference", "skid", "gate checks", "Verdict"], [
 ["1", "core max (1 rec/cycle)", "0 / 1 / 2 / 3 / 4", "334 / 354 / 362 / 343 / 334", "862 / 6491 / 6475 / 306 / 306 *", "(none)", "all pass", BAD],
 ["2", "core max, + 64 skid", "0 / 1 / 2 / 3 / 4", "132 / 162 / 162 / 133 / 142", "3680 / 8826 / 8842 / 8842 / 3696", "full 154-194 cycles", "all pass", BAD],
 ["3", "1 sample / 4 cycles", "0 / 3", "0 / 0", "<b>0 / 0</b> of 52,481", "peak 5 of 64", "all pass except 'stray channels'", BAD + " (C20)"],
])}
<p class="note">* Round 1 was checked by the original checker, which also counted the post-reset transient
(PFB history RAM is not cleared by reset, as in v3). From round 2 on, 64 frames after each reset are excluded.
Negative control: the new checker still fails round 1 on the real corruption (frames 870-881 and 644/688/...),
so the exclusion hides nothing.</p>
<h4>Round 1: what went wrong</h4>
{fig("f5_corruption", "Same samples, same frame. The reference core's channels sit at noise level (about 130-690); the gated core's frame is smeared across all 16 channels (about 700-2,500). The pattern repeats every 44 frames and is identical at BP=0 and BP=3, because output back-pressure never reaches the gate's input.")}
<p><b>Mechanism:</b> the gate stalls its input 5 cycles per packet. At the core's maximum rate records arrive at
1 per cycle, so the stalls accumulate in downselect's 32-deep FIFO until <code>almost_full</code> rises. That
back-pressures exp_shifter, the FFT and circ_buffer, whose known theseus defect (found 2026-09-17) then corrupts
whole frames. The gate itself still emitted exactly what it received (payload check passed); the damage happened
before it.</p>
<p><b>Round 2</b> added the 64-deep skid buffer. It filled too, which proved the problem is <i>capacity</i>, not
burst size (section 7). <b>Round 3</b> throttled the input to 1 sample every 4 cycles: <code>almost_full</code> 0
cycles, skid peak 5, and the gated core matched the reference record for record, 52,481 of 52,481. The only failure
left was channels streaming that carried no tone; they traced to C20.</p>
""")

sec("c20", "6.6 New defect C20: the v3 core depends on input cadence", f"""
{fig("f7_c20", "Reference (untouched v3) core, identical samples. Left: isolation of the ch3 tone for each cadence. Right: frame 650 channel by channel.")}
{table(["Cycles per input sample", "Input starts at cycle", "ch3 vs other channels", "Records identical to the 1-cycle run"], [
 ["1", "40", "31.8 dB", "12,570 / 12,570"], ["2", "40", "31.8 dB", "12,570 / 12,570"],
 ["3", "40", "19.5 dB", "233 / 12,570"], ["4", "40", "19.5 dB", "233 / 12,336"], ["6", "40", "19.5 dB", "233 / 12,001"],
 ["1", "2000", "31.8 dB", "12,570 / 12,570"], ["3", "2000", "19.5 dB", "233 / 12,570"], ["4", "2000", "19.5 dB", "233 / 12,368"],
])}
<ul>
 <li><b>What it is:</b> fed a steady cadence of 3 or more clocks per sample, the core produces a different, degraded
 output (the tone leaks into every channel about 19.5 dB down instead of about 31.8 dB), from frame 11 onwards and persistently.
 1 or 2 clocks per sample give bit-identical, clean output.</li>
 <li><b>What it is not:</b> not the new RTL (the reference DUT shows it); not a tap-load start-up artefact (identical result with input starting at cycle 2000, after the 511-cycle tap copy).</li>
 <li><b>Why hardware has looked fine (inference, not yet proven):</b> samples arrive in CHDR packets and leave the input FIFO back-to-back, so inside a packet the core always sees the fast cadence. That fits the clean DMR decode and the -31 dBc isolation measured on hardware.</li>
 <li><b>Status:</b> logged as a CONSTRAINTS floor rule and in HANDOFF. Not fixed. It matters for any platform (e.g. the RFSoC) that would feed samples as a steady slow stream.</li>
</ul>
""")

sec("capacity", "7. The rate limit and the pending fcap question", f"""
{fig("f6_capacity", "How many records per clock the gate can absorb (dashed lines) against how many arrive (dots).")}
<p><b>The arithmetic.</b> All 16 channels' records pass through the gate whatever the mask (unselected ones are
dropped, one per cycle). A packet of F frames brings 16F records, and the gate spends 16F + 5 cycles on it
(4 stall cycles at the start, 1 at the close). So its capacity is <b>16F / (16F + 5)</b> records per cycle:
0.762 at fcap 1, 0.928 at fcap 4, 0.962 at fcap 8, 0.986 at fcap 22.</p>
<ul>
 <li>At the core's maximum rate (1.0 record per cycle) no fcap keeps up: any finite buffer eventually fills. That is rounds 1-2.</li>
 <li>At real rates there is a wide margin: 200 kS/s is 0.002 records per cycle, the 1 GbE ceiling (14.8 MS/s) is 0.138, the 20 MHz roadmap target is 0.187.</li>
 <li><b>The catch:</b> hardware delivers samples in packet bursts at the core's full rate. During one 364-sample burst, the backlog is about 5 records per packet: about 15 at fcap 22, but about 225 at fcap 1, more than the 84 records of buffering (64 skid + 20 downselect).</li>
</ul>
<p><b>Options (HemP is reviewing; nothing will change until he decides):</b> (a) clamp fcap to at least 8 in RTL plus a
burst-mode simulation that feeds 364-sample packets at full rate; (b) redesign the gate so it never stalls (header
words written through their own small buffer), which removes the limit entirely.</p>
""")

sec("defects", "8. Defect and finding register", table(["ID", "What", "Evidence", "Status"], [
 ["C19", "exp_shifter left shift wraps on strong signals (no saturation), onset about 26% FS for one tone", "Step-1 sim 2026-09-24", "accepted (HemP H6); detector taps before it"],
 ["C20", "v3 core output depends on input cadence (3+ clocks per sample: 31.8 &rarr; 19.5 dB)", "cadence study, 8 runs", WARNP + " logged, not fixed"],
 ["R1", "Gate stalls reach circ_buffer at the core's max input rate", "full-core rounds 1-2", WARNP + " fcap decision pending"],
 ["R2", "Vivado ignores ram_style under the clock constraint for the original gate structure", "OOC + minimal case", OK + " worked around"],
 ["V1-V13", "Review findings (section 6.4)", "two review cycles", OK + " fixed or documented"],
]))

sec("notproven", "9. What is NOT proven yet", """
<ul>
 <li>Behaviour with <b>burst-shaped input</b> (packets at full rate with gaps), which is how hardware feeds the core. Needed before a build.</li>
 <li>That hardware really is immune to C20 (the packet-burst argument is an inference).</li>
 <li>Full-chip timing: only module-level (OOC) numbers exist. v3 had <code>bus_clk</code> at +0.055 ns, the tightest margin in this project.</li>
 <li>Host v4 (C++ with ZMQ control, header checks, zero-fill), the GRC control block and the viewer: not written.</li>
 <li>Anything on real RF with the v4 image.</li>
</ul>
""")

QA = [
 ("Why can't the host just decide which channels are active?",
  "Because a masked channel's samples never reach the host. Once masked, the host is blind to that channel becoming active. Only the FPGA sees all 16 channels continuously."),
 ("Why does the detector tap the FFT output and not the channelizer output?",
  "The FFT output plus its block exponent gives absolute power: p = (I x I + Q x Q) scaled by 4 to the power BLK_EXP. The channelizer output has passed exp_shifter, which wraps on strong signals (C19) and scales differently. Tapping earlier avoids both."),
 ("How is the noise floor estimated, and why a minimum instead of an average?",
  "The floor is the minimum smoothed power over the last one to two half windows (each 818 ticks = 1.0 s). A signal that is present only part of the time (DMR has gaps) cannot pull a minimum up, but it would pull an average up. Trade-off: a gap-free signal is absorbed after 1-2 s."),
 ("Why 9 dB on and 6 dB keep?",
  "Hysteresis: once on, a channel must fall 3 dB lower before it counts as quiet, which stops chattering near the threshold. The 350 ms hang then holds it through normal speech and DMR gaps. 350 ms is the value already proven in the GRC decoder."),
 ("What stops leakage and IQ images from opening false channels?",
  "Two guards that block turn-on only: a channel must have excess power above 1/512 of the strongest channel's (27 dB below), and above 1/16 of its mirror channel's (12 dB). The measured leakage is -31 dBc and the SBX image is -19.9 dB, both below the guards. Scenario H proves it: ch3/ch5 leakage and the ch12 image never switched on."),
 ("What is the quantisation-noise term for?",
  "When a strong signal raises the FFT block exponent, idle bins quantise to zero, so their power would collapse and the floor with it. Then, when the strong signal leaves, noise looks like a signal. Adding the expected rounding-error power, 2^(16 + 2e) / 6, keeps idle bins at their true floor. Scenario Q proves no false channel after strong bursts."),
 ("How does the host know which samples belong to which channel?",
  "W0 carries the mask. The payload holds F frames of the k active channels in ascending order, so word j belongs to channel number (j mod k) of the mask and to frame W1 + j div k. The host checks length = 3 + F x k."),
 ("What does the host receive when the band is empty?",
  "Nothing: zero packets, no heartbeat (HemP decision H3). The host polls FRAME_COUNT (RB 134) to know the link and the core are alive. The simulation proved zero packets in all three silence windows."),
 ("Can a reset ever put a broken packet on the wire?",
  "No. Packets are committed only when complete. A soft reset rewinds only the unfinished packet, and the reader is never cut. ce_rst also clears the FIFO and the framer, so the reader is cleared with them. Proven by the gate unit test (2 mid-packet resets) and the full-core sim (2 soft resets + 1 ce_rst): zero fragments."),
 ("Why is the gate buffer in BRAM, and what happened there?",
  "HemP chose BRAM over LUT memory for timing. Vivado silently ignored the BRAM attribute once the real clock constraint was applied. After restructuring the RAM ports: 1 RAMB36, 265 LUTs, WNS +1.158 ns, against 1,121 LUTs and +0.680 ns for LUT memory. Cost: 4 BRAM tiles for four instances (578 to 582)."),
 ("Does it meet timing?",
  "Each module does, out of context at 214.286 MHz: detector +0.294 ns, gate +1.158 ns. Full-chip timing is only known after a build, and v3's bus_clk margin was already +0.055 ns."),
 ("What did the full-core simulation prove?",
  "With a v3 reference core next to the gated core on identical samples: every packet valid, every payload word bit-exact, pure silence when quiet, the weak tone never streamed, no overflow, garbage on the tied-off ports ignored, resets clean. In round 3 the gated core's records matched the reference 52,481 of 52,481."),
 ("Then what failed?",
  "Two system-level things. (1) At the core's maximum input rate the gate's 5 stall cycles per packet accumulate and reach circ_buffer, which corrupts frames upstream. (2) C20: the v3 core itself degrades when samples arrive every 3 or more clocks."),
 ("Does that affect the hardware today?",
  "The average rates are far below the limit: 0.002 records per clock at 200 kS/s, 0.138 at the 1 GbE ceiling. The open risk is burst-shaped input combined with a small fcap. That is the pending decision, and a burst-mode simulation will settle it before any build."),
 ("Why did the checker skip 64 frames after each reset?",
  "The PFB's history RAM is not cleared by reset (true in v3 as well), and the two DUTs reach a reset with slightly different history, so the first frames differ for a reason unrelated to the gate. The detector ignores the first 256 frames anyway. Negative control: the relaxed checker still fails round 1 on the real corruption."),
 ("How do you know the checkers would catch a real fault?",
  "Negative controls: the gate test injects two record losses and two resets and checks they are detected; the full-core checker detected the round-1 and round-2 corruption; the round-1 data re-checked with the relaxed checker still fails."),
 ("Why two channelizers in one testbench?",
  "The reference turns every run into a bit-exact comparison. Any difference between the two on the same samples is caused by the new logic or by the input timing, never by the stimulus."),
 ("Why was ch4 still on at tick 908 when its tone ended at tick 600?",
  "The 286-tick hang (350 ms) plus the time the smoothed power takes to decay below KEEP. The checker's release model predicts tick 908.0; the RTL released at 908."),
 ("Is the frame counter aligned across antennas?",
  "Each antenna counts its own frames from its own reset, so W1 is comparable between antennas only with a common start. A timed common start is planned later for AoA (both X310 radios share the PPS and time sync)."),
 ("Has anything been shared outside this machine?",
  "No. All work is local. Nothing is upstreamed or published."),
 ("What is next?",
  "HemP's fcap decision; a burst-mode full-core sim; then the full build, flash the .bin, one power cycle, hardware regression; then host v4, the GRC control block and the viewer."),
]
qa_html = "".join(f"<details><summary>{html.escape(q)}</summary><p>{html.escape(a)}</p></details>" for q, a in QA)
sec("qa", "10. Questions your seniors may ask", qa_html)

sec("gloss", "11. Glossary", table(["Term", "Meaning"], [
 ["BLK_EXP", "Block floating-point exponent the FFT emits per frame; the true value is the mantissa x 2^BLK_EXP."],
 ["Frame", "One FFT output: 16 records, one per channel. 8 new input samples per frame (2x-oversampled PFB)."],
 ["Record", "One 32-bit IQ sample of one channel (16-bit I, 16-bit Q)."],
 ["Tick", "Detector time unit: 2^18 ce_clk cycles = 1.2233 ms."],
 ["fcap", "Host-set cap on frames per packet (1..22)."],
 ["k, F", "k = number of active channels in a packet; F = frames in that packet."],
 ["Back-pressure", "Downstream not ready, so upstream must hold its data."],
 ["circ_buffer defect", "Known theseus fault (2026-09-17): the commutator drops or repeats samples if its output is stalled with short stalls."],
 ["OOC", "Out-of-context synthesis: one module placed and routed alone at the target clock."],
 ["Skid buffer", "Small elastic FIFO that absorbs short stalls so the upstream never sees them."],
 ["Epoch", "Number of resets so far; carried in W2 so the host can tell streams across a reset apart."],
 ["WNS", "Worst negative slack: timing margin of the slowest path; must be at least 0."],
]))

sec("appendix", "12. Files, checksums and how to reproduce", f"""
{table(["File", "md5 (first 8)", "Role"], [
 ["theseus .../chan_activity_det.v", "ba4d70ad", "detector (master copy in v4_gating/)"],
 ["theseus .../chan_pkt_gate.v", "043cd627", "gate (master copy in v4_gating/)"],
 ["theseus .../chan_top_2x_2048M_16iw_16ow_32tps.v", "e41fd0fc", "core: detector, skid, gate, tie-offs"],
 ["theseus .../chan_top_2x_gated.v", "11a0a8fa", "soft reset to core only, room ready, input block"],
 ["theseus .../noc_block_channelizer.v", "b509b6dd", "registers, readbacks, INST_ID, GATING"],
 ["theseus .../exp_shifter_2048Mmax_16iw_256avg_len.v", "3b2851bc", "unchanged v3 baseline"],
 ["rfnoc_ce_auto_inst_x310_v4.v", "e78cc6f7", "top level with INST_ID 0..3"],
 ["v4_gating/tb_v4_core.v, chk_v4_core.py, gen_v4_core_stim.py", "466c4135, baada54e, 628286ec", "full-core testbench, checker, stimulus"],
 ["theseus_pre_v4_backup_20260925/", "MD5SUMS inside", "originals of every edited file"],
])}
<pre>Full-core run (from a compiled snapshot):
  xsim snap_v4 -R -testplusarg BP=&lt;0..4&gt; -testplusarg THR=&lt;cycles/sample&gt; -testplusarg DIR=&lt;out dir&gt;
  python3 optimization_scripts/v4_gating/chk_v4_core.py &lt;out dir&gt; v4_core_sched.json
Figures and this report:
  python3 reports/v4_gating_20260926/make_figs.py      # uses evidence/plot_data.json
  python3 reports/v4_gating_20260926/build_report.py</pre>
<p class="note">Local-only material of Avgarde Systems. Not for external distribution.</p>
""")

CARDS = [("Detector", "3 / 3", "scenario tests pass &middot; OOC WNS +0.294 ns", ""),
 ("Gate", "bit-exact", "413 packets, 22,994 words &middot; 1 RAMB36 &middot; WNS +1.158 ns", ""),
 ("Full-core sim", "12 runs", "every gate check passed; 2 system issues found", ""),
 ("New defect", "C20", "v3 core output depends on input cadence", " warnc")]
# ======================================================================= rendering
def svg_inline(name):
    s = open(os.path.join(FIG, name + ".svg")).read()
    s = s[s.find("<svg"):]
    s = re.sub(r'<svg([^>]*?)\swidth="[^"]*"', r'<svg\1', s, count=1)
    s = re.sub(r'<svg([^>]*?)\sheight="[^"]*"', r'<svg\1', s, count=1)
    return s.replace("<svg", '<svg role="img" preserveAspectRatio="xMidYMid meet"', 1)

def render(mode):
    body = []
    for sid, title, content in P:
        def rep(m):
            name, cap = m.group(1), m.group(2)
            if mode == "html":
                return (f'<figure class="fig"><div class="figbox">{svg_inline(name)}</div>'
                        f'<figcaption>{cap}</figcaption></figure>')
            return (f'<p align="center"><img src="figs/{name}.png" width="100%"></p>'
                    f'<p class="cap"><i>{cap}</i></p>')
        if mode == "html":
            cards = '<div class="cards">' + "".join(f'<div class="card{c}"><div class="k">{k}</div><div class="v">{v}</div><div class="s">{t}</div></div>' for k, v, t, c in CARDS) + '</div>'
        else:
            cards = "<table><tr>" + "".join(f"<td><b>{k}</b><br><font size='+2'>{v}</font><br>{t}</td>" for k, v, t, c in CARDS) + "</tr></table>"
        content = content.replace("@@CARDS@@", cards)
        body.append(f'<section id="{sid}"><h2>{title}</h2>{re.sub(r"@@FIG:(.*?)\|(.*?)@@", rep, content)}</section>')
    toc = "".join(f'<a href="#{sid}">{t.split(" ", 1)[1] if t[0].isdigit() else t}</a>' for sid, t, _ in P)
    return body, toc

CSS = """
:root{--bg:#f4f6f8;--surface:#ffffff;--ink:#16202c;--muted:#5b6675;--line:#dde2e8;--accent:#0f7c8c;
--ok:#2f8f4e;--bad:#c0392b;--warn:#a86c12;--chip:#eef2f5;--code:#eaf0f3}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#0e1318;--surface:#151c23;--ink:#e5eaf0;
--muted:#98a4b0;--line:#26313c;--accent:#3cb4c4;--ok:#55b877;--bad:#e2685b;--warn:#d9a441;--chip:#1c252e;--code:#1b252d}}
:root[data-theme="dark"]{--bg:#0e1318;--surface:#151c23;--ink:#e5eaf0;--muted:#98a4b0;--line:#26313c;
--accent:#3cb4c4;--ok:#55b877;--bad:#e2685b;--warn:#d9a441;--chip:#1c252e;--code:#1b252d}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15.5px/1.6 "IBM Plex Sans","Ubuntu","Segoe UI",system-ui,sans-serif}
header{background:var(--surface);border-bottom:1px solid var(--line);padding:28px 16px 18px}
header .in,main{max-width:1060px;margin:0 auto}
h1{font-size:1.75rem;line-height:1.25;margin:0 0 6px;text-wrap:balance}
.sub{color:var(--muted);font-size:.93rem}
nav{scrollbar-width:thin;position:sticky;top:0;z-index:5;background:var(--surface);border-bottom:1px solid var(--line);overflow-x:auto;white-space:nowrap;padding:8px 16px}
nav a{color:var(--muted);text-decoration:none;font-size:.85rem;margin-right:16px}
nav a:hover,nav a:focus-visible{color:var(--accent)}
main{padding:8px 16px 60px}
section{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:20px 22px;margin:18px 0}
h2{font-size:1.2rem;margin:0 0 12px;color:var(--accent);text-wrap:balance}
h4{margin:18px 0 6px;font-size:1rem}
p,li{max-width:78ch}
.lede{font-size:1.02rem}
code{font-family:"IBM Plex Mono","Ubuntu Mono",ui-monospace,monospace;font-size:.88em;background:var(--code);padding:1px 5px;border-radius:4px}
pre{font-family:"IBM Plex Mono","Ubuntu Mono",ui-monospace,monospace;font-size:.82rem;background:var(--code);padding:12px;border-radius:8px;overflow-x:auto}
table{border-collapse:collapse;width:100%;margin:12px 0;font-size:.9rem;font-variant-numeric:tabular-nums;display:block;overflow-x:auto}
th,td{text-align:left;vertical-align:top;padding:7px 10px;border-bottom:1px solid var(--line)}
th{font-size:.78rem;letter-spacing:.04em;text-transform:uppercase;color:var(--muted);font-weight:600}
.pill{display:inline-block;font-size:.72rem;font-weight:700;letter-spacing:.05em;padding:1px 8px;border-radius:999px;border:1px solid currentColor}
.ok{color:var(--ok)}.bad{color:var(--bad)}.warn{color:var(--warn)}.info{color:var(--accent)}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px;margin:14px 0}
.card{border:1px solid var(--line);border-radius:10px;padding:12px 14px;background:var(--chip)}
.card .k{font-size:.75rem;text-transform:uppercase;letter-spacing:.06em;color:var(--muted)}
.card .v{font-size:1.5rem;font-weight:700;margin:2px 0}
.card .s{font-size:.84rem;color:var(--muted)}
.warnc .v{color:var(--warn)}
.fig{margin:16px 0}
.figbox{background:#ffffff;border:1px solid var(--line);border-radius:8px;padding:8px;overflow-x:auto}
.figbox svg{width:100%;height:auto;display:block;min-width:640px}
figcaption{font-size:.86rem;color:var(--muted);margin-top:6px;max-width:90ch}
.note{font-size:.88rem;color:var(--muted);border-left:3px solid var(--accent);padding-left:10px}
details{border:1px solid var(--line);border-radius:8px;padding:10px 14px;margin:8px 0;background:var(--chip)}
summary{cursor:pointer;font-weight:600}
summary:focus-visible,nav a:focus-visible,button:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.tbtn{float:right;background:var(--chip);color:var(--ink);border:1px solid var(--line);border-radius:6px;padding:4px 10px;cursor:pointer;font:inherit;font-size:.82rem}
@media (max-width:640px){section{padding:16px 14px}h1{font-size:1.4rem}}
@media print{nav,.tbtn{display:none}section{break-inside:avoid-page}}
"""

JS = """<script>
(function(){var b=document.getElementById('tb');var r=document.documentElement;
function set(t){r.setAttribute('data-theme',t);try{localStorage.setItem('rpt-theme',t)}catch(e){}b.textContent=t==='dark'?'Light':'Dark';}
var s=null;try{s=localStorage.getItem('rpt-theme')}catch(e){}
if(s){set(s)}else{b.textContent=matchMedia('(prefers-color-scheme: dark)').matches?'Light':'Dark';}
b.addEventListener('click',function(){var cur=r.getAttribute('data-theme')||(matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light');set(cur==='dark'?'light':'dark');});
document.querySelectorAll('details').forEach(function(){});})();
</script>"""

body, toc = render("html")
page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Gated Streaming Verification</title>
<style>{CSS}</style></head><body>
<header><div class="in"><button class="tbtn" id="tb" type="button">Dark</button>
<h1>{TITLE}</h1><div class="sub">1:16 PFB channelizer, USRP-2942 (XC7K410T) &middot; work of 25 Sep 2026, report 26 Sep 2026 &middot; HemP / Avgarde Systems &middot; private, local only</div></div></header>
<nav>{toc}</nav><main>{''.join(body)}</main>{JS}</body></html>"""
open(os.path.join(HERE, "report.html"), "w").write(page)

PCSS = """body{font-family:'DejaVu Sans',sans-serif;font-size:10pt;color:#16202c}
h1{font-size:18pt;color:#0f7c8c}h2{font-size:13pt;color:#0f7c8c;border-bottom:1px solid #0f7c8c;margin-top:18pt}
h4{font-size:10.5pt}table{border-collapse:collapse;width:100%}th,td{border:1px solid #c9d0d8;padding:3pt 5pt;font-size:8.5pt;vertical-align:top}
th{background:#eef2f5}code,pre{font-family:'DejaVu Sans Mono',monospace;font-size:8.5pt}.cap{font-size:8.5pt;color:#5b6675}
.pill{font-weight:bold}.ok{color:#2f8f4e}.bad{color:#c0392b}.warn{color:#a86c12}.info{color:#0f7c8c}
.note{font-size:8.5pt;color:#5b6675}.card{border:1px solid #c9d0d8;padding:4pt}.lede{font-size:10.5pt}"""
pbody, _ = render("print")
pbody = [re.sub(r"<details><summary>(.*?)</summary><p>(.*?)</p></details>", r"<p><b>Q. \1</b><br>A. \2</p>", b) for b in pbody]
ppage = f"""<!doctype html><html><head><meta charset="utf-8"><title>Gated Streaming Verification</title><style>{PCSS}</style></head><body>
<h1>{TITLE}</h1><p>1:16 PFB channelizer, USRP-2942 (XC7K410T). Work of 25 Sep 2026, report 26 Sep 2026. HemP / Avgarde Systems. Private, local only.</p>
{''.join(pbody)}</body></html>"""
open(os.path.join(HERE, "report_print.html"), "w").write(ppage)
print("wrote report.html and report_print.html")

r = subprocess.run(["soffice", "--headless", "--convert-to", "pdf:writer_web_pdf_Export", "--outdir", HERE,
                    os.path.join(HERE, "report_print.html")], capture_output=True, text=True, timeout=300)
print(r.stdout.strip(), r.stderr.strip()[-300:])
src = os.path.join(HERE, "report_print.pdf")
if os.path.exists(src):
    os.replace(src, os.path.join(HERE, "report.pdf")); print("wrote report.pdf")

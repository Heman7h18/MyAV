#!/usr/bin/env python3
"""v4.5 report: how the system works after the build, what changed, every proof, the capture tool
and the first hardware session. Companion to reports/v4_gating_20260926 (which records v4.4 and is
left unchanged). Writes report.html (inline SVG), report_print.html and report.pdf. Local only.
Run make_figs_v45.py first."""
import hashlib, html, json, os, re, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
FIG = os.path.join(HERE, "figs")
MYAV = "/home/avgarde/MyAV"
T = MYAV + "/theseus-cores-master/theseus-cores-master"
TITLE = "Zero-Stall Gate v4.5 &mdash; How It Works, Proof and Build Readiness"

FAN = None
_fp = os.path.join(HERE, "evidence", "fanout.json")
if os.path.exists(_fp): FAN = json.load(open(_fp))
X3 = None
_xp = os.path.join(HERE, "evidence", "x3xx.json")
if os.path.exists(_xp): X3 = json.load(open(_xp))

def md5(p):
    try: return hashlib.md5(open(p, "rb").read()).hexdigest()[:8]
    except OSError: return "missing"

def fig(name, caption): return f"@@FIG:{name}|{caption}@@"
P = []
def sec(sid, title, body): P.append((sid, title, body))
def table(head, rows):
    h = "".join(f"<th>{c}</th>" for c in head)
    b = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table>"
OK = '<span class="pill ok">PASS</span>'; BAD = '<span class="pill bad">FAIL</span>'
OPEN = '<span class="pill warn">OPEN</span>'; DONE = '<span class="pill ok">DONE</span>'
NOTE = '<span class="pill info">NOTE</span>'

if FAN:
    fan_row = ["v4.5 whole channelizer + <code>(* max_fanout = 32 *)</code> on <code>ek</code> (scratch copy)", f"<b>+{FAN['wns']:.3f} ns</b>", FAN.get("lut", "?"), FAN.get("ff", "?"), "40.5", "81"]
    fan_txt = (f"Measured on a scratch copy of the sources (the tree is unchanged): WNS <b>+{FAN['wns']:.3f} ns</b>. "
               f"{FAN.get('note', '')} Applying it to the tree needs HemP's go-ahead.")
    fan_status = OPEN + " measured; apply needs HemP's yes"
    if X3:
        fan_status = DONE + " not needed: the X310 build strategy replicates the register itself"
else:
    fan_row = ["v4.5 whole channelizer + <code>(* max_fanout = 32 *)</code> on <code>ek</code>", "measuring", "", "", "", ""]
    fan_txt = "The fix is being measured on a scratch copy of the sources (the tree is unchanged); applying it needs HemP's go-ahead."
    fan_status = OPEN + " being measured"

# =================================================================================== content
sec("glance", "At a glance", """
<p class="lede">The v4.5 activity-gated channelizer is <b>verified in simulation</b>; <b>build 1 missed timing by 94 ps</b> in unused stock PCIe logic, so it is not flashable yet.
The gate no longer pauses its input, so nothing it does can reach the defective commutator. A lockstep full-core
simulation matched a v3 reference record for record in all five back-pressure modes. A new defect of the
<i>existing</i> core (C21) was found and characterised on the way. Nothing has been flashed; all work is local.</p>
@@CARDS@@
""" + table(["Question", "Answer", "Status"], [
 ["Does v4.5 corrupt the core at full input rate?", "No. Lockstep full-core: 55,265 records per mode identical to the v3 reference in all 5 back-pressure modes; downselect never stalled; forced-stall control fails as it must.", OK],
 ["What were the 1-2 odd frames on Saturday?", "C21, a property of the v3 core itself: every input hold alters about one frame. Reproduced with no gate at all.", NOTE],
 ["Does an ordinary packet gap do the same?", "Yes. Burst experiment: every stop-and-restart of the core's input alters exactly one frame, whatever the gap's position or length. On hardware that is about 550 of 25,000 frames per second in the working v3 image (inference). Parked by HemP; v4.5 neither causes nor fixes it.", NOTE],
 ["Did the build work?", "Build 1 failed timing: bus_clk -0.094 ns on 37 endpoints, all in the stock PCIe DMA logic we do not use; ce_clk met at +0.006 ns. The v4.5 logic is in the image and meets timing, but the rule is no flash. Build 2 needs HemP's choice of option (section 9.1).", BAD],
 ["Will the voice chain work after flashing?", "Not until host v4 exists: today's host treats every word as an IQ sample. The first hardware session uses the new capture tool instead.", OPEN],
]))

sec("how", "1. How the system works after the build (forensic walk-through)", fig("g1_architecture",
 "One antenna's path through the v4.5 image. The gate accepts every record (s_ready = 1); the only back-pressure is the input hold, which the 2026-09-17 work showed is safe for the commutator.") + """
<h4>1.1 Signal path and rates (one antenna, live 200 kS/s)</h4>
""" + table(["Stage", "What happens", "Exact numbers"], [
 ["Radio + DDC", "ADC at 200 MS/s, DDC decimates by 1000", "200 kS/s complex sc16, CHDR packets of 364 samples"],
 ["Channelizer input FIFO", "noc_shell buffers whole packets", "2^11 lines x 64 bit, about 4,000 samples (about 20 ms)"],
 ["Input gate (chan_top_2x_gated)", "blocks input during reset + 40 cycles, holds it when the output FIFO or the gate backlog fills", "hold at FIFO >= 256 or gate backlog_hold; release at <= 64 and no backlog_hold"],
 ["PFB (pfb_2x) + commutator (circ_buffer)", "512 taps = 16 phases x 32; 2x oversampled", "8 new samples per frame; 25,000 frames/s; 400,000 records/s (16 x 25 kS/s)"],
 ["FFT (xfft, 16 points)", "block floating point", "BLK_EXP in tuser[20:16]; the detector taps here"],
 ["exp_shifter", "unchanged v3 baseline, avg_len tied 0", "shift = BLK_EXP - 2 (wraps on strong signals, C19)"],
 ["downselect", "select mask tied to FFFF", "passes all 16 channels to the gate"],
 ["Gate", "packets of the detected channels only", "see 1.3"],
 ["Output FIFO 512 + CHDR framer", "whole packets only", "max 339 words = 1,364 B CHDR packet, under the 1,472 B frame"],
 ["Clock budget", "ce_clk 214.286 MHz", "about 535.7 cycles per record on average; inside a packet burst the core runs at 1 record per cycle (2 cycles per sample)"],
]) + """
<h4>1.2 The detector: how a channel becomes "active"</h4>
""" + table(["Step", "What the RTL does", "Number"], [
 ["Power", "p = (I x I + Q x Q) shifted left by 2 x BLK_EXP (clamped to 7), plus the expected rounding-error power 2^(16+2e)/6", "absolute power, pre-AGC, immune to C19"],
 ["Smoothing", "P += (p - P) / 64 per frame per channel", "time constant 64 frames = 2.56 ms"],
 ["Warm-up", "no decision, no floor update after any reset", "256 frames = 10.24 ms"],
 ["Noise floor", "minimum of P over the last 1-2 windows of 818 ticks (tick = 2^18 cycles = 1.2233 ms)", "adapts in 1-2 s"],
 ["ON / KEEP", "ON: P > Floor x T, T = 2033/256 = 7.94 (9.0 dB, SR 137, clamped >= 6 dB). KEEP: P > Floor x T / 2 (6 dB)", "hysteresis 3 dB"],
 ["Guards (turn-on only)", "leakage: excess > Emax / 512 (27 dB); image: excess > mirror / 16 (12 dB)", "blocks -31 dBc leakage and the -19.9 dB SBX image"],
 ["Debounce / hang", "2 consecutive ON evaluations to turn on; hang 286 ticks after the last KEEP", "350 ms: bridges DMR gaps"],
 ["Evaluation cycle", "pass 1 (17 cycles) excess + Emax, drain 6, pass 2 (17) decisions, drain 8, commit", "about 49 cycles, after every frame"],
]) + """
<p class="note">Onset: a strong signal is in the mask within a few frames (under 1 ms); a signal near threshold
within about one time constant (about 2.6 ms). Release: last KEEP + 350 ms + integrator decay (the unit test
predicted tick 908.0 and the RTL released at 908).</p>
<h4>1.3 The gate and the packet</h4>
""" + fig("g2_packet", "Every packet is self-describing. Example from the unit test: a5210010 00000029 00000400 = antenna 2, only ch4, first frame 41, seq 0, flag bit 2 (frames were dropped while the mask was 0).") + table(
 ["Active channels k", "Frames per packet F", "Packet period", "Words per second", "vs v3 (400,000)"], [
 ["0", "-", "no packets", "<b>0 (pure silence)</b>", "0%"],
 ["1", "22", "0.88 ms", "25,000 + 3,409 header = 28,409", "7.1%"],
 ["3", "22", "0.88 ms", "75,000 + 3,409 = 78,409", "19.6%"],
 ["16", "21", "0.84 ms", "400,000 + 3,571 = 403,571", "100.9%"],
]) + """
<ul>
 <li><b>Latency added:</b> a packet leaves only when complete, so up to F frames: 0.88 ms at F = 22.</li>
 <li><b>A mask change</b> takes effect at the next packet boundary; the packet's channel set is fixed for its F frames.</li>
 <li><b>Silence:</b> when the mask is 0 the gate still counts frames (RB 134 advances about 25,000 per second) but sends nothing. The host's <code>recv()</code> times out, which is normal.</li>
</ul>
<h4>1.4 Registers the host can use (by number; not in the UHD XML, numeric access works)</h4>
""" + table(["Register", "What", "Default / expected"], [
 ["SR 137 THRESH_T", "ON threshold, 8.8 linear", "2033 (9 dB)"],
 ["SR 138 FCAP", "frames per packet cap", "22. Never write >= 32 (5-bit register: 32 -> 0 -> F = 1)"],
 ["SR 139 SOFT_RESET", "any write resets core + detector + gate assembly, epoch +1", "only while stopped (H5)"],
 ["SR 140 WIN_HALF", "floor window, ticks", "818 (1.0 s)"],
 ["RB 131 STATUS", "{epoch[63:56], seq[55:48], flags[47:40], 0[39:37], occupancy[36:32], mask being sent[31:16], detector mask[15:0]}", "live view of the detector"],
 ["RB 134 FRAME_COUNT", "gate frame counter", "advances rate / 8 per second while samples flow"],
 ["RB 136 INST_ID", "antenna id", "0..3 (v3 returns 0BADC0DE here: the quickest v3-vs-v4.5 tell)"],
 ["RB 141", "any fault: FIFO overflow, packet discard, or up_stall", "must read 0"],
 ["RB 128 / 137 / 130", "NUM_TAPS / FFT_MAX / AVG_LEN", "512 / 16 / 0"],
]) + """
<h4>1.5 What does NOT work on the day the image is flashed</h4>
<ul>
 <li><b>The existing voice chain.</b> <code>rx_channelize_multi.cpp:260-268</code> treats every 32-bit word as one IQ sample of a continuous 16-channel interleave. With v4.5 the header words become fake samples and only k channels are present, so the GRC <code>deinterleave(16)</code> gets garbage. <b>Host v4</b> (FROZEN_DESIGN section E: one packet per recv, header checks, zero-fill back to the same 16-channel ZMQ format) is needed and not written yet.</li>
 <li><b>The first hardware session is therefore a register and raw-packet session</b> with the new capture tool (section 7).</li>
 <li><b>Instances 1 and 3 get no input on a 2942</b> (their radio ports have no RF frontend), so they cannot show pure silence or a frame count. The pure-silence test is a <i>real</i> antenna (0 or 2) with nothing keyed: FRAME_COUNT advances, zero packets arrive.</li>
 <li>Fallback: the v3 image <code>usrp_x310_1_16_4xddc_v3.bin</code> (md5 80b7b0c8...) is archived; the same sources build pure v3 with <code>GATING=0</code>.</li>
</ul>
""")

sec("why", "2. Why v4.5 exists", """
<p>The v4.4 gate wrote its 3 header words through the payload RAM's single write port, so it paused its input
4 cycles at every packet start and 1 at the close. Any pause that reaches <code>circ_buffer</code> triggers the
known theseus defect (2026-09-17): the commutator drops or repeats samples and whole frames are corrupted.</p>
<ul>
 <li>At the average live rate (0.002 records per cycle) that looked harmless, and the discussion was framed as an <code>fcap</code> question.</li>
 <li>A fresh-context review found the real trigger: after any host or Ethernet hiccup the wrapper holds the core's input; the channelizer input FIFO (about 4,000 samples) fills; on release it drains at the core's full rate, about 8,000 records back to back. The gate falls about 125 cycles behind against 84 slots of slack, <b>at any fcap, even 22</b>. The corruption would be silent.</li>
 <li>v3 was immune because nothing inside it ever paused. HemP chose option (b) on 2026-09-26: a gate that never pauses.</li>
</ul>
""" + table(["Option", "Normal packets", "After a host hiccup", "Cost"], [
 ["(c) do nothing, fcap 22", "safe", "corrupts silently", "0"],
 ["(a) clamp fcap >= 8", "safe", "still corrupts (about 315 backlog)", "1 line"],
 ["<b>(b) zero-stall gate (chosen)</b>", "safe", "<b>safe, same as v3</b>", "about half a day + re-verification"],
]))

sec("changes", "3. What changed in v4.5", table(["File", "Change", "md5 (first 8)"], [
 ["chan_pkt_gate.v", "s_ready = 1 always; only payload uses the RAM write port; headers in a 64-entry queue merged by the reader; seq at commit; commit delayed one edge; early close re-writes the last word with tlast; backlog_hold on committed occupancy; precomputed compares for timing", md5(T + "/fpga-src/axi_m2_channelizer/src/verilog/chan_pkt_gate.v")],
 ["chan_top_2x_2048M_16iw_16ow_32tps.v", "64-deep skid removed (downselect -> gate direct); sticky up_stall monitor (circ_buffer / xfft / downselect refused) = gate_flags[4]; gate_hold port", md5(T + "/fpga-src/axi_m2_channelizer/src/verilog/chan_top_2x_2048M_16iw_16ow_32tps.v")],
 ["chan_top_2x_gated.v", "input hold also on gate_hold", md5(T + "/fpga-src/axi_m2_channelizer/src/verilog/chan_top_2x_gated.v")],
 ["noc_block_channelizer.v", "RB 141 = FIFO overflow OR discard OR up_stall (still 0/1)", md5(T + "/fpga-rfnoc/m2_channelizer/noc_block_channelizer.v")],
 ["chan_activity_det.v", "unchanged since v4.4", md5(T + "/fpga-src/axi_m2_channelizer/src/verilog/chan_activity_det.v")],
 ["tb_v4_core.v / chk_v4_core.py", "now LOCKSTEP (reference fed exactly the accepted samples); flags OR-accumulated over the whole run; gate-empty end; forced-stall control; deadlock watchdog", md5(MYAV + "/optimization_scripts/v4_gating/tb_v4_core.v") + " / " + md5(MYAV + "/optimization_scripts/v4_gating/chk_v4_core.py")],
 ["tb_gate_unit.v / chk_gate_unit.py", "HOLD mode (hold obeyed 200 cycles late), BP=2 (1,500-cycle output stop), drain at end, timeout = FAIL, zero-stall and discard-flag checks", md5(MYAV + "/optimization_scripts/v4_gating/tb_gate_unit.v") + " / " + md5(MYAV + "/optimization_scripts/v4_gating/chk_gate_unit.py")],
]) + '<p class="note">Backups of every edited file: <code>theseus_pre_v45_backup_20260926/</code> (with MD5SUMS) and <code>*.bak_pre_lockstep_20260928</code>, <code>*.bak_pre_v45C_20260928</code>.</p>')

sec("reviews", "4. Adversarial reviews (fresh-context reviewer told to find faults)", table(["Review", "Most important findings", "Outcome"], [
 ["Design (before any RTL)", "11 findings: a discard right after a commit could rewind over a committed packet; flags lost on discard; seq gaps; pkt_bad never cleared; open + close in one cycle; power-up values; idle m_valid; loss at full rate never engaged the safe input hold", "9 fixed before coding, 2 resolved by design choices"],
 ["RTL, cycle 2", "<b>Real deadlock:</b> the backlog hold counted the unfinished packet, which can only finish with more input; the monitor watched a boundary that could no longer fail", "fixed (hold on committed words; monitor moved to circ_buffer); negative control proves the test catches it"],
 ["RTL + tests, cycle 3", "No RTL defect. Six test blind spots: flags cleared by the mid-run reset, timeout could pass, end before the gate emptied, residue under-modelled, header-queue arm untested, no proof the monitor can fire", "all fixed"],
 ["Build readiness", "Wrapper never compiled; thin timing; stale v3 .bin in the build folder and a builder that can report success on failure; host software cannot read v4.5; machine memory", "see section 6"],
]) + '<p class="note">Cross-model review was skipped on HemP\'s standing instruction.</p>')

sec("verif", "5. Verification", """
<h4>5.1 Gate unit suite (every packet parsed, every payload word bit-exact at its frame and channel)</h4>
""" + table(["Run", "Input", "Output", "Hold engaged", "Peak buffer / header queue", "Result"], [
 ["normal, BP=0", "62% duty", "always ready", "0", "339 / 1", OK],
 ["normal, BP=1", "62%", "400/2000 stall + 6% random", "735 cycles", "545 / 16", OK],
 ["HOLD, BP=0", "100%, hold obeyed 200 cycles late", "always ready", "0", "375 / 1", OK],
 ["HOLD, BP=1", "100%, 200 late", "400/2000 + random", "3,330", "780 / 24", OK],
 ["<b>HOLD, BP=2 (worst case)</b>", "100%, 200 late", "<b>stopped 1,500 of every 3,000</b>", "17,723", "<b>940 of 1,019 / 52 of 62</b>", OK + " 413 packets, 0 discards"],
 ["normal, BP=2 (hold ignored)", "62%, hold NOT obeyed", "stopped 1,500/3,000", "-", "1,020 (full)", "designed demonstration: whole packets discarded + flagged, no fragment, every delivered word bit-exact"],
 ["buggy v4.5 (hold on open packet)", "100%", "stopped", "stuck", "-", BAD + " DEADLOCK caught (negative control)"],
]) + """
<p class="note">The un-retimed and retimed gates produced byte-identical output files; the v4.5 output matched
v4.4 word for word for the first 11,214 words (until the testbench's random masks diverge with timing).</p>
<h4>5.2 Full-core simulation</h4>
<p>Two complete channelizers on the same samples at the core's maximum input rate (1 sample per 2 cycles,
continuously, harsher than any hardware burst), 3,500 frames, two soft resets and one ce_rst, output back-pressure
modes BP 0-4.</p>
""" + table(["Round", "What", "downselect almost_full", "Result"], [
 ["v4.4 rounds 1-2", "old gate, with and without skid", "132-362 cycles", BAD + " upstream corruption"],
 ["rounds 4-5", "<b>invalid</b>: compiled into <code>work</code>, elaboration read a stale v4.4 <code>xil_defaultlib</code>", "-", "discarded"],
 ["round 6", "v4.5, reference never held", "<b>0 in all 5 modes</b>", "BP0 " + OK + " (52,193 records); BP1-4: 16-32 records (1-2 whole frames) differ"],
 ["v3hold experiment", "<b>no gate at all</b>: v3 core under the same input hold vs v3 never held", "0", "848 / 704 / 704 / 944 records differ, runs of exactly 16 = C21"],
 ["<b>lockstep</b>", "v4.5 with the reference fed exactly the accepted samples, same cycles, same resets, no post-reset exclusion", "<b>0</b>", OK + " all 5 modes, 55,265 records each, lock_miss 0, flags 00"],
 ["forced-stall control", "circ_buffer's ready forced low for 8 cycles", "-", BAD + " as required: up_stall set, 3,579 records corrupted"],
]) + fig("g3_c21_lockstep", "Left: the altered records scale with the number of input-hold cycles in both the v3 core alone and the v4.5 core; they are a property of the core under input holds (C21). Right: with an identical input cadence the gate adds zero differences.") + """
<h4>5.3 C21, in one paragraph</h4>
<p>Each input hold changes about one (sometimes two consecutive) whole PFB frames at record level, then the output
returns to matching a never-held core exactly. It happens in the untouched v3 core. The 2026-09-17 result "input
stalls are safe" was proven at tone-bin level, which one altered frame does not move. To the core a hold is simply
its input going quiet: <code>chan_top_2x_gated.v:105</code> is
<code>core_s_tvalid = s_axis_tvalid &amp; ~hold &amp; ~in_block</code>, and with GATING=0 the core's output ready is 1.
So the real question was whether an ordinary gap between packets does the same. Section 5.4 answers it.</p>
<h4>5.4 Burst experiment: every input gap alters one frame</h4>
<p>Two ungated v3 cores, the same 12,000 samples (absolute stimulus path; X/Z and constant data make the checker
fail), no soft reset or ce_rst, no output back-pressure (hold cycles 0, verified). One core gets its input
continuously; the other gets bursts of BURST samples at full rate, then GAP idle cycles, as CHDR packets reach
the core on hardware. The plan was reviewed by a fresh-context adversarial reviewer before running; it caught a
possible false PASS (relative stimulus path) and that 364-sample bursts only test 2 of the 8 positions in the
8-sample block, hence the 365 runs.</p>
""" + table(["Run", "Burst / gap", "Gaps", "Records different", "Shape", "Meaning"], [
 ["P, positive control", "1 sample / 2 cycles", "12,000", "23,719 of 23,952", "persistent from frame 11", OK + " differences found, as required (the C20 regime); the gap path and checker work"],
 ["A, packet grid", "364 / 2,000", "32", "512", "32 runs of exactly 16", BAD + " one whole frame per gap"],
 ["B, all 8 positions", "365 / 2,000", "32", "512", "32 runs of exactly 16", BAD + " same at every position in the block"],
 ["C, short gap", "365 / 300", "32", "512", "same frames; output bit-identical to B", BAD + " gap length does not matter from 300 cycles"],
]) + """
<p><b>Size.</b> In run A the altered frame's difference energy is a median 5.4 dB below that frame's own signal
(range 2.0 to 14.7 dB below); in frames carrying the ch3 tone, 6.7 to 10.2 dB below. It is not a copy of any
neighbouring frame: the samples are wrong. Record counts are equal (23,952 each), the channel order never breaks,
and the streams never desynchronise.</p>
<p><b>What it means on hardware (inference).</b> If each 364-sample CHDR packet reaches the core as one burst from
the input FIFO, the working v3 image corrupts about 550 of 25,000 frames per second (2.2%): one bad sample in every
45.5 or so per channel, an impulse-like disturbance repeating at about 549 Hz. DMR voice survived it because its
FEC is strong; SNR measurement, direction finding and AI on the IQ would see it. <b>Not proven:</b> which output is
correct (the continuous reference is not a golden model), and the real gap of about 389,000 cycles, which cannot be
simulated (no free-running counter was found in the data path, and 300 = 2,000 exactly). <b>Lead, unverified:</b>
<code>exp_shifter_2048Mmax_16iw_256avg_len.v:147</code> reads the CIC output bus on clock time without its valid.
<b>Decision (HemP, 2026-09-28):</b> parked; v4.5 neither causes nor fixes it; the build goes ahead.</p>
""")

sec("timing", "6. Synthesis, timing and build readiness", table(["Out-of-context, 214.286 MHz, xc7k410t-2", "WNS", "LUT", "FF", "BRAM", "DSP"], [
 ["v3 channelizer (2026-09-18)", "+1.321 ns", "2,787", "6,283", "40", "75"],
 ["v4.5 gate alone (retimed)", "+0.552 ns", "543", "538", "1", "0"],
 ["detector alone", "+0.294 ns", "3,715", "6,647", "0", "6"],
 ["<b>v4.5 whole channelizer (as in the tree)</b>", "<b>+0.176 ns</b>", "6,711", "13,052", "40.5", "81"],
 fan_row,
] + ([["<b>v4.5 whole channelizer, tree sources, exact X310 build strategy</b>", f"<b>+{X3['wns']:.3f} ns</b> (hold +{X3['whs']:.3f})", X3["lut"], X3["ff"], "40.5", "81"]] if X3 else [])) + fig("g4_timing", "Every whole-channelizer run closes at about +0.17 to +0.21 ns; the worst paths are high-fanout wires, most of them in the unchanged pfb_2x.") + f"""
<p><b>Cause, exactly:</b> <code>u_det/ek_reg[2]</code> (the channel index of an evaluation pass) drives
<b>776 loads</b>: it selects one entry from every 16-deep per-channel array at once. 4.046 ns of the 4.477 ns path
is routing (90%). The fix is a synthesis attribute that duplicates the register; it changes no logic.
{fan_txt}</p>""" + (f"""
<p><b>With the real build settings</b> ({X3['strategy']}), on the unmodified tree sources: WNS <b>+{X3['wns']:.3f} ns</b>,
hold +{X3['whs']:.3f} ns, 0 failing of {X3['endpoints']} endpoints. The placer's own physical synthesis {X3['replicated']},
which is what the attribute would have done, so <b>the one-line fix is not needed and the tree stays as it is</b>.
The worst path is now {X3['worst']}: stock pfb_2x code, a single register fanning out to 128 BRAM write enables.
Next: {X3['second']}. Note: {X3['physopt']}; in the full chip they run again and act only if a path fails.</p>
<p><b>What this does and does not say about the full chip.</b> Out of context, the v3 channelizer closed at +1.321 ns, and in
the full chip, with four of them plus the crossbar, ce_clk closed at +0.120 ns. v4.5 adds about 3,900 LUT and 6,800 FF per
instance, which spreads the channelizer and lengthens the stock PFB's high-fanout nets. The full-chip ce_clk margin will be lower than
v3's and cannot be predicted from these numbers. The build itself is the test: the report must say
"All user specified timing constraints are met" or the image is not flashed.</p>""" if X3 else "") + f"""
<h4>6.1 Build readiness</h4>
""" + table(["#", "Item", "Status"], [
 ["1", "<code>noc_block_channelizer.v</code> compiled and elaborated against the UHD 3.15 library (noc_shell, axi_wrapper, cvita_hdr_encoder, the build's FIFO IP netlists); SR 137-140 present with widths 16/5/1/12; only warning is inside stock noc_shell.v:230", DONE],
 ["2", "Timing margin per channelizer: +0.176 ns default settings" + (f", +{X3['wns']:.3f} ns with the exact X310 build strategy; full-chip ce_clk (v3 +0.120 ns) is decided by the build" if X3 else " (v3 chip ce_clk was +0.120 ns)"), fan_status],
 ["3", "Move the v3 outputs out of <code>top/x300/build/</code> before launch (the builder can exit 0 on failure); after the build check md5 changed, 'timing met' in the report, RB 136 on hardware", OPEN + " at launch"],
 ["4", "Machine to itself: the v3 build peaked at 9.9 GB of 15.9 GB (free memory fell to 200 MB)", OPEN + " scheduling"],
 ["5", "Burst-mode experiment (does a packet gap trigger C21?)", DONE + " yes, one frame per gap (section 5.4); parked, not a blocker"],
]) + """
<p><b>Build time:</b> the v3 8-CE image took 2 h 15 min (2026-09-23 13:18 to 15:33). v4.5 adds about 10% logic:
expect about 2.5 h, up to 3 h. <b>Do not run Vivado work during the build</b>; a second Vivado session plus a
simulation exceeds the RAM and freezes the machine, which loses the build.</p>
""")

sec("tool", "7. The capture tool and the first hardware session", """
<p><code>rx_v45_capture</code> (C++ against libuhd 3.15, source <code>rx_v45_capture.cpp</code> in MyAV) reads the
v4.5 registers, captures packets one per <code>recv()</code>, checks every header and prints a line per second.
It does not rebuild the 16-channel stream for GNU Radio (that is host v4).</p>
""" + table(["Mode", "Command", "What it checks"], [
 ["registers only", "<code>./rx_v45_capture --inst 0 --regs-only</code>", "NUM_TAPS 512, FFT_MAX 16, INST_ID == inst, AVG_LEN 0, RB 141 0, STATUS decoded"],
 ["live capture", "<code>./rx_v45_capture --inst 0 --secs 20 --out cap0.bin</code>", "every packet: A5 marker, antenna, mode 0, version 1, length = 3 + F x k, seq +1, W1 continuity with flags; per second: packets, words, frames/s (expect rate/8), RB 131, RB 141"],
 ["settings", "<code>--thresh-db 9 --fcap 22 --win-half 818 --soft-reset</code>", "written before streaming; fcap limited to 1..22, threshold to 6..24 dB"],
 ["offline", "<code>--decode cap0.bin</code>, <code>--selftest &lt;sim gd_out.txt&gt;</code>", "the same checker on a saved capture or on simulation output"],
]) + """
<p><b>Self-test evidence (before any hardware):</b> on the five lockstep simulation outputs the tool reports
63 / 78 / 77 / 79 / 78 packets, exactly what the Python checker reports, all PASS. Three negative controls fail
as they must: a corrupted A5 marker, a sequence gap, and the wrong antenna id (78 header errors).</p>
<h4>First hardware session (after one flash of the .bin and one power cycle)</h4>
""" + table(["Step", "Do", "Expect (pass)"], [
 ["1", "<code>uhd_usrp_probe</code> (rfnoc3 env)", "8 CEs: DDC_0..3, pfbchannelizer_0..3, same as v3"],
 ["2", "<code>--regs-only</code> for inst 0..3", "INST_ID reads 0, 1, 2, 3 (v3 would read 0BADC0DE); RB 141 = 0"],
 ["3", "inst 0, antenna 0, nothing keyed, 20 s", "<b>0 packets</b>, frames/s about 25,000 at 200 kS/s, detector mask 0000: pure silence on real hardware"],
 ["4", "key the walkie on one PMR446 channel", "RB 131 detector mask shows that channel's bit; packets with k = 1, 25 words, W1 steps of 22; PACKET VERDICT PASS"],
 ["5", "release PTT", "packets continue about 350 ms (hang), then silence; mask back to 0000"],
 ["6", "repeat on inst 2 / antenna 2", "same, antenna id 2 in W0"],
 ["7", "end of session", "RB 141 = 0 on every instance; any 1 = stop and investigate (RB 131 flags say which)"],
]))

sec("notproven", "8. What is NOT proven yet", """
<ul>
 <li>Full-chip timing that passes: build 1 failed on bus_clk (section 9.1); no v4.5 image is flashable yet.</li>
 <li>C21 on real hardware: the burst experiment shows it in simulation; the hardware effect is inferred from how packets reach the core. Which output is correct is not proven (no golden model).</li>
 <li>The gate's own backlog hold under the real core: it fired only in unit tests (the output FIFO's hold always engaged first in the full-core runs).</li>
 <li>Long real-time behaviour with production parameters in the integrated core (the full-core runs use a compressed tick; the detector unit tests use the production thresholds, hang and window).</li>
 <li>Host v4, the GRC control block and the viewer: not written.</li>
 <li>Anything on real RF with the v4.5 image.</li>
</ul>
""")

sec("defects", "9. Defect and finding register", table(["ID", "What", "Status"], [
 ["C19", "exp_shifter left shift wraps on strong signals", "accepted (H6); detector taps before it"],
 ["C20", "core output depends on a steady input cadence of 3+ cycles per sample", OPEN + " logged, not fixed"],
 ["C21", "every stop-and-restart of the core's input (hold or plain packet gap) alters exactly one whole PFB frame (v3 core)", OPEN + " characterised 2026-09-28 (burst experiment); PARKED by HemP"],
 ["R1", "v4.4 gate stalls reach circ_buffer at full rate / after a host hiccup", DONE + " removed by v4.5"],
 ["D1", "v4.5 draft: backlog hold on the open packet could deadlock", DONE + " fixed, negative control"],
 ["D2", "v4.5 draft: stall monitor blind (watched a boundary that could no longer fail)", DONE + " moved to circ_buffer; forced-stall control proves it"],
 ["T1", "detector index register fanout 776 -> +0.176 ns" + ("; replicated automatically under the X310 strategy" if X3 else ""), fan_status],
 ["P1", "rounds 4-5 simulated stale v4.4 libraries", DONE + " always compile with -work xil_defaultlib; the rebuild script enforces it"],
]) + """
<h4>9.1 Build 1 result (2026-09-28 20:46 to 23:53): timing failed, not flashable</h4>
<p>Launched after a second adversarial readiness review. That review found that the v3 image also sat in
<code>build-X310_RFNOC_HG/</code>, the folder the builder copies from even after a failure; both folders were archived
first, so any image could only come from this build. Vivado reported <b>"The design did not satisfy timing
constraints"</b> and <code>Status: Failure</code>; the copy step did not run, <code>build/</code> is empty, and the generated
<code>x300.bin</code> was renamed <code>x300.bin.TIMING_FAILED_DO_NOT_FLASH</code>.</p>
""" + table(["Clock / item", "v3 (built 2026-09-23)", "v4.5 build 1"], [
 ["bus_clk 187.5 MHz", "+0.055 ns", BAD + " -0.094 ns, 37 endpoints, TNS -1.283 ns"],
 ["ce_clk 214.286 MHz", "+0.120 ns", OK + " +0.006 ns"],
 ["hold, all clocks", "met", OK + " met (WHS +0.003 ns)"],
 ["where the 37 failures are", "-", "all in stock Ettus PCIe DMA receive logic: <code>x300_pcie_int/rx_pipeline_reg</code> to <code>rx_dma_clock_crossing_fifo</code>, 12 logic levels, 71% routing; PCIe is not used here (1 GbE)"],
 ["channelizer's own worst path", "-", "<code>u_det/mask_reg[2]</code> to <code>g_gate.u_gate/f_r2_reg</code> +0.012 ns (met)"],
 ["v4.5 really in the image", "-", OK + " 4 x chan_activity_det (about 3,700 LUT, 6 DSP) and 4 x chan_pkt_gate (1 RAMB36) in the routed hierarchy"],
 ["chip", "166,455 LUT / 246,385 FF / 578 BRAM / 715 DSP", "182,404 LUT (71.8%) / 272,926 FF / 578 BRAM / 739 DSP; memory peak 11.3 GB"],
]) + """
<p><b>Reading.</b> Nothing in the v4.5 RTL fails. Adding about 16k LUT and 27k FF crowded the whole chip, and the first
victim is stock infrastructure on bus_clk, which already had the thinnest margin in v3. The rule is unchanged: timing
not met, no flash. <b>Options for build 2 (HemP decides):</b> A, a 2942-sized image without the two channelizers on the
radio chains that carry no RF on a 2942 (largest relief; the 4-antenna 2945 image becomes a later build);
B, RAM_STYLE distributed on the shallow PFB RAMs (frees about 128 BRAM tiles; changes the core, so re-simulate);
C, the same sources with different implementation directives (cheap, no guarantee); D, flash anyway, only with an
explicit written exception (not recommended). Evidence: <code>v45_work_20260926/build_record_20260928/</code>.</p>
""")

QA = [
 ("What exactly does 'zero-stall' mean?", "The gate's s_ready is wired to the constant 1, so it accepts a record on every cycle one is offered. Header words never use the payload RAM's write port; they wait in a 64-entry queue and the reader adds them in front of each packet when it reads out, where back-pressure is harmless."),
 ("Then where does back-pressure go when the host is slow?", "To the input hold, the same mechanism v3 always used: the output FIFO (at 256 words) or the gate's committed backlog (at 448 words) makes the wrapper stop accepting input samples. The commutator never sees a stall."),
 ("Can the buffer overflow?", "Only if the hold is ignored. Committed words below 448 plus an open packet of at most 349 plus about 140 in-flight records stays under 937 of 1,019. The unit worst case (hold obeyed 200 cycles late, output stopped half the time) peaked at 940. With the hold deliberately ignored the gate discards whole packets and flags them; it never sends a broken one."),
 ("What was the deadlock?", "In the first v4.5 draft the backlog hold counted the packet still being built. That packet can only finish with more input, which the hold was blocking; if it exceeded the release threshold the datapath froze. Counting only committed packets fixes it, because committed data drains without any input. A copy of the buggy version is kept as a negative control and still deadlocks in the test."),
 ("Why a lockstep reference?", "C21 shows the core's own output changes when its input is held. A reference that is never held therefore differs from the gated core even when the gate is perfect. Feeding the reference exactly the samples the gated core accepted, on the same cycles, removes that effect; any remaining difference can only be the gate. It is stricter: nothing after a reset is excluded any more."),
 ("Doesn't lockstep hide problems?", "It cannot see a fault both cores share, by design; those are core issues (C20, C21) tracked separately. It can see anything the gate does: the forced-stall control, which stalls only the gated core, fails with 3,579 corrupted records."),
 ("Is C21 a problem on hardware?", "Very likely yes, and it always has been. The burst experiment shows that every stop-and-restart of the core's input alters exactly one frame, and on hardware the input stops after every 364-sample packet: about 550 of 25,000 frames per second (2.2%) in the working v3 image. Each altered frame is only about 5 dB cleaner than its own signal. DMR survived it; SNR, direction finding and AI on the IQ would see it. It is parked for after the v4.5 build."),
 ("How do you know the new stall flag works?", "The forced-stall control holds circ_buffer's output ready low for 8 cycles in simulation: the flag goes to 1 and the checker fails. In normal runs it stays 0 in both the gated and the reference core."),
 ("Why is timing tighter than in v3?", "The detector's channel-index register drives 776 loads; 90% of that path is wire delay. The real build's placer duplicates that register by itself (8 copies), so no source change is needed. With the exact X310 build settings the whole channelizer closes at +0.168 ns out of context; the worst paths left are single registers in the unchanged pfb_2x that fan out to 128-228 loads. The detector and gate add area, which stretches those wires."),
 ("What will I see on the host after flashing?", "With nothing keyed: no packets at all, while RB 134 counts about 25,000 frames per second. With the walkie keyed: 25-word packets (k = 1) every 0.88 ms with the channel's bit in the mask. The capture tool checks every header."),
 ("Why can't I use GNU Radio straight away?", "The current host program treats every word as a sample of a full 16-channel stream. It needs host v4 to strip headers, place channels and zero-fill silence back into the old format."),
 ("How long is the build, and can I work in Vivado meanwhile?", "About 3 hours: v4.5 build 1 took 3h07m and peaked at 11.3 GB of 15.5 GB. No: a second Vivado session can exhaust memory, freeze the machine and lose the build."),
 ("Is anything shared outside this laptop?", "No. All work, reports and tools are local only."),
]
qa_html = "".join(f"<details><summary>{html.escape(q)}</summary><p>{html.escape(a)}</p></details>" for q, a in QA)
sec("qa", "10. Questions your seniors may ask (v4.5)", qa_html)

files = [("rx_v45_capture.cpp", MYAV + "/rx_v45_capture.cpp", "capture tool source"),
         ("rx_v45_capture", MYAV + "/rx_v45_capture", "capture tool binary (UHD 3.15)"),
         ("v45_work_20260926/run_v45_sims.sh", MYAV + "/optimization_scripts/v4_gating/v45_work_20260926/run_v45_sims.sh", "rebuild + run every simulation"),
         ("v45_work_20260926/tb_v3burst.v", MYAV + "/optimization_scripts/v4_gating/v45_work_20260926/tb_v3burst.v", "burst-mode experiment (run 2026-09-28)"),
         ("v45_work_20260926/chk_v3burst.py", MYAV + "/optimization_scripts/v4_gating/v45_work_20260926/chk_v3burst.py", "burst-mode checker"),
         ("v45_work_20260926/ooc_core_v45.tcl", MYAV + "/optimization_scripts/v4_gating/v45_work_20260926/ooc_core_v45.tcl", "whole-channelizer OOC"),
         ("v45_work_20260926/ooc_core_v45_x3xx.tcl", MYAV + "/optimization_scripts/v4_gating/v45_work_20260926/ooc_core_v45_x3xx.tcl", "whole-channelizer OOC, exact X310 build strategy"),
         ("FROZEN_DESIGN_v4.md", MYAV + "/optimization_scripts/v4_gating/FROZEN_DESIGN_v4.md", "spec, section C = v4.5"),
         ("CONSTRAINTS.md", MYAV + "/CONSTRAINTS.md", "rules: lockstep row, C21, E4"),
         ("xfft.xci", T + "/fpga-src/axi_m2_channelizer/ip/xfft/xfft.xci", "FFT IP, unchanged")]
sec("appendix", "11. Files, checksums and how to reproduce", table(["File", "md5 (first 8, computed when this report was built)", "Role"],
    [[f"<code>{n}</code>", md5(p), r] for n, p, r in files]) + """
<pre>Simulations (from MyAV/optimization_scripts/v4_gating/v45_work_20260926):
  bash run_v45_sims.sh unit        # gate unit suite + negative control
  bash run_v45_sims.sh build       # compile + elaborate full-core snapshots (-work xil_defaultlib)
  bash run_v45_sims.sh fullcore    # lockstep full-core, BP 0-4 + forced-stall control
Report:
  python3 reports/v45_20260928/make_figs_v45.py [fanout_wns] [x3_wns]   # 0.210 0.168
  python3 reports/v45_20260928/build_report_v45.py</pre>
<p class="note">Companion to reports/v4_gating_20260926 (v4.4, unchanged). Local-only material of Avgarde Systems.</p>
""")

CARDS = [("Lockstep full-core", "5 / 5", "55,265 records each, 0 different", ""),
         ("Gate unit suite", "PASS", "worst case peak 940 / 1,019, 0 discards", ""),
         ("New defect", "C21", "input holds alter ~1 frame (v3 core)", " warnc"),
         ("Build 1", "-0.094 ns", "bus_clk, stock PCIe logic; not flashable", " warnc")]

# =================================================================================== rendering
def svg_inline(name):
    s = open(os.path.join(FIG, name + ".svg")).read(); s = s[s.find("<svg"):]
    s = re.sub(r'<svg([^>]*?)\swidth="[^"]*"', r'<svg\1', s, count=1)
    s = re.sub(r'<svg([^>]*?)\sheight="[^"]*"', r'<svg\1', s, count=1)
    return s.replace("<svg", '<svg role="img" preserveAspectRatio="xMidYMid meet"', 1)

def render(mode):
    body = []
    for sid, title, content in P:
        def rep(m):
            name, cap = m.group(1), m.group(2)
            if mode == "html":
                return f'<figure class="fig"><div class="figbox">{svg_inline(name)}</div><figcaption>{cap}</figcaption></figure>'
            return f'<p align="center"><img src="figs/{name}.png" width="100%"></p><p class="cap"><i>{cap}</i></p>'
        if mode == "html":
            cards = '<div class="cards">' + "".join(f'<div class="card{c}"><div class="k">{k}</div><div class="v">{v}</div><div class="s">{t}</div></div>' for k, v, t, c in CARDS) + '</div>'
        else:
            cards = "<table><tr>" + "".join(f"<td><b>{k}</b><br><font size='+2'>{v}</font><br>{t}</td>" for k, v, t, c in CARDS) + "</tr></table>"
        content = content.replace("@@CARDS@@", cards)
        body.append(f'<section id="{sid}"><h2>{title}</h2>{re.sub(r"@@FIG:(.*?)[|](.*?)@@", rep, content)}</section>')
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
function set(t){r.setAttribute('data-theme',t);try{localStorage.setItem('rpt45-theme',t)}catch(e){}b.textContent=t==='dark'?'Light':'Dark';}
var s=null;try{s=localStorage.getItem('rpt45-theme')}catch(e){}
if(s){set(s)}else{b.textContent=matchMedia('(prefers-color-scheme: dark)').matches?'Light':'Dark';}
b.addEventListener('click',function(){var cur=r.getAttribute('data-theme')||(matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light');set(cur==='dark'?'light':'dark');});})();
</script>"""

body, toc = render("html")
SUB = "1:16 PFB channelizer, USRP-2942 (XC7K410T) &middot; v4.5 work of 26-28 Sep 2026 &middot; HemP / Avgarde Systems &middot; private, local only"
page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Zero-Stall Gate v4.5</title>
<style>{CSS}</style></head><body>
<header><div class="in"><button class="tbtn" id="tb" type="button">Dark</button>
<h1>{TITLE}</h1><div class="sub">{SUB}</div></div></header>
<nav>{toc}</nav><main>{''.join(body)}</main>{JS}</body></html>"""
open(os.path.join(HERE, "report.html"), "w").write(page)

PCSS = """body{font-family:'DejaVu Sans',sans-serif;font-size:10pt;color:#16202c}
h1{font-size:18pt;color:#0f7c8c}h2{font-size:13pt;color:#0f7c8c;border-bottom:1px solid #0f7c8c;margin-top:18pt}
h4{font-size:10.5pt}table{border-collapse:collapse;width:100%}th,td{border:1px solid #c9d0d8;padding:3pt 5pt;font-size:8.5pt;vertical-align:top}
th{background:#eef2f5}code,pre{font-family:'DejaVu Sans Mono',monospace;font-size:8.5pt}.cap{font-size:8.5pt;color:#5b6675}
.pill{font-weight:bold}.ok{color:#2f8f4e}.bad{color:#c0392b}.warn{color:#a86c12}.info{color:#0f7c8c}
.note{font-size:8.5pt;color:#5b6675}.lede{font-size:10.5pt}"""
pbody, _ = render("print")
pbody = [re.sub(r"<details><summary>(.*?)</summary><p>(.*?)</p></details>", r"<p><b>Q. \1</b><br>A. \2</p>", b) for b in pbody]
ppage = f"""<!doctype html><html><head><meta charset="utf-8"><title>Zero-Stall Gate v4.5</title><style>{PCSS}</style></head><body>
<h1>{TITLE}</h1><p>{SUB}</p>{''.join(pbody)}</body></html>"""
open(os.path.join(HERE, "report_print.html"), "w").write(ppage)
print("wrote report.html and report_print.html")
r = subprocess.run(["soffice", "--headless", "--convert-to", "pdf:writer_web_pdf_Export", "--outdir", HERE,
                    os.path.join(HERE, "report_print.html")], capture_output=True, text=True, timeout=300)
print(r.stdout.strip(), r.stderr.strip()[-300:])
src = os.path.join(HERE, "report_print.pdf")
if os.path.exists(src): os.replace(src, os.path.join(HERE, "report.pdf")); print("wrote report.pdf")

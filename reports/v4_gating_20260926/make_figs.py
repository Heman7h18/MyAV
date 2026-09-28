#!/usr/bin/env python3
"""Builds every figure of the v4.4 report from the simulation outputs (local only).

Stage 1 extracts the numbers that are plotted into evidence/plot_data.json, so the figures
stay reproducible after the scratchpad is gone. Stage 2 draws each figure as SVG (HTML report)
and PNG (PDF report). Run:  python3 make_figs.py [scratchpad_dir]
"""
import json, math, os, sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle

HERE = os.path.dirname(os.path.abspath(__file__))
FIG = os.path.join(HERE, "figs"); os.makedirs(FIG, exist_ok=True)
DATA = os.path.join(HERE, "evidence", "plot_data.json")
SP = next((a for a in sys.argv[1:] if not a.startswith("--")), None) or \
    "/tmp/claude-1000/-home-avgarde-MyAV/b2ee2713-345a-4e98-bdf8-c632a5721474/scratchpad"

INK, MUTED, GRID = "#16202c", "#5b6675", "#d9dee5"
ACC, PASS, FAIL, WARN, REF = "#0f7c8c", "#2f8f4e", "#c0392b", "#b7791f", "#6d5bd0"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.edgecolor": MUTED,
                     "axes.labelcolor": INK, "xtick.color": MUTED, "ytick.color": MUTED,
                     "axes.spines.top": False, "axes.spines.right": False,
                     "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
                     "svg.fonttype": "none"})

def mag(w):
    i, q = (w >> 16) & 0xFFFF, w & 0xFFFF
    i -= (i >> 15) << 16; q -= (q >> 15) << 16
    return math.hypot(i, q)

def load_ds(fn, epoch=None):
    out = {}
    for ln in open(fn):
        a, c, e = ln.split()
        out.setdefault(int(e), []).append((int(a, 16), int(c)))
    return out if epoch is None else out.get(epoch, [])

# ------------------------------------------------------------------ stage 1: extract
def extract():
    W = os.path.join(SP, "v4core"); d = {}
    # detector scenario H: mask per tick (last frame of each tick)
    mk = {}
    for ln in open(os.path.join(SP, "det44", "out_H.txt")):
        t, m, _ = ln.split(); mk[int(t)] = int(m, 16)
    d["detH_mask"] = [mk.get(t, 0) for t in range(max(mk) + 1)]
    # full-core round 1 bp0: which channels were streamed at which absolute frame
    sched = json.load(open(os.path.join(W, "v4_core_sched.json")))
    ev = [l.split() for l in open(os.path.join(W, "round1", "run_bp0", "ev.txt"))]
    starts = [0] + [int(r[2]) for r in ev if r[0] in "RH"]
    opened, cur = {}, []
    for ln in open(os.path.join(W, "round1", "run_bp0", "gd_out.txt")):
        t = ln.split()
        if t[0] == "H": cur = []; continue
        cur.append(int(t[0], 16))
        if t[1] == "1":
            p = cur; cur = []
            m, w1, ep = p[0] & 0xFFFF, p[1], (p[2] >> 16) & 255
            k = bin(m).count("1"); F = (len(p) - 3) // k
            for f in range(F):
                a = starts[ep] // 8 + w1 + f
                opened[a] = opened.get(a, 0) | m
    d["fc_opened"] = sorted(opened.items()); d["sched"] = sched; d["starts"] = starts
    # corrupted frame (round 1 bp0, epoch 3, frames 641..647): gated vs reference
    g = load_ds(os.path.join(W, "round1", "run_bp0", "gd_ds.txt"), 3)
    r = load_ds(os.path.join(W, "round1", "run_bp0", "ref_ds.txt"), 3)
    d["corrupt"] = {str(f): {"gd": [round(mag(g[f * 16 + c][0])) for c in range(16)],
                             "ref": [round(mag(r[f * 16 + c][0])) for c in range(16)]}
                    for f in range(641, 648)}
    bad = sorted({i // 16 for i in range(min(len(g), len(r))) if g[i] != r[i]})
    d["corrupt_frames_ep3"] = bad
    # C20 cadence: reference core, epoch 0, isolation of the ch3 tone at frames 640..700
    base = load_ds(os.path.join(W, "cadence", "thr1", "ref_ds.txt"), 0)
    cad = []
    for name, thr, go in [("thr1", 1, 40), ("thr2", 2, 40), ("thr3", 3, 40), ("thr4", 4, 40),
                          ("thr6", 6, 40), ("go2k_thr1", 1, 2000), ("go2k_thr3", 3, 2000),
                          ("go2k_thr4", 4, 2000)]:
        R = load_ds(os.path.join(W, "cadence", name, "ref_ds.txt"), 0)
        n = min(len(R), len(base)); same = sum(1 for i in range(n) if R[i] == base[i])
        fr = range(640, 700)
        sig = sum(mag(R[f * 16 + 3][0]) ** 2 for f in fr)
        oth = sum(mag(R[f * 16 + c][0]) ** 2 for f in fr for c in range(16) if c != 3) / 15
        cad.append({"run": name, "thr": thr, "go": go, "iso_db": round(10 * math.log10(sig / oth), 1),
                    "same_as_thr1": same, "compared": n})
        if name == "thr4":
            d["c20_frame650"] = {"max": [round(mag(base[650 * 16 + c][0])) for c in range(16)],
                                 "thr4": [round(mag(R[650 * 16 + c][0])) for c in range(16)]}
    d["cadence"] = cad
    json.dump(d, open(DATA, "w"))
    with open(os.path.join(HERE, "evidence", "c20_cadence.txt"), "w") as fh:
        fh.write("C20 cadence study -- reference (GATING=0, untouched v3) core, epoch 0, same samples\n")
        fh.write("isolation = ch3 tone power / mean power of the other 15 channels, frames 640-699\n\n")
        for c in cad:
            fh.write(f"{c['run']:10s} cycles/sample={c['thr']}  input starts cycle {c['go']:4d}  "
                     f"isolation {c['iso_db']:5.1f} dB  records identical to 1-cycle run: "
                     f"{c['same_as_thr1']}/{c['compared']}\n")
    with open(os.path.join(HERE, "evidence", "round1_corrupted_frame.txt"), "w") as fh:
        fh.write("Round 1, BP=0, epoch 3: per-channel magnitude |I+jQ| at the downselect output\n")
        fh.write(f"mismatching frames (gated vs reference): {bad}\n\n")
        for f, v in d["corrupt"].items():
            fh.write(f"frame {f} gated     {v['gd']}\nframe {f} reference {v['ref']}\n")

if not os.path.exists(DATA) or "--extract" in sys.argv:
    extract()
D = json.load(open(DATA))

def save(fig, name):
    fig.savefig(os.path.join(FIG, name + ".svg"), bbox_inches="tight")
    fig.savefig(os.path.join(FIG, name + ".png"), dpi=170, bbox_inches="tight")
    plt.close(fig)

def box(ax, x, y, w, h, text, fc="#ffffff", ec=INK, tc=INK, fs=9, bold=False, ls="-"):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.08",
                                fc=fc, ec=ec, lw=1.2, ls=ls))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs, color=tc,
            fontweight="bold" if bold else "normal")

def arrow(ax, x0, y0, x1, y1, color=INK, text=None, ls="-", ty=0.12, fs=8):
    ax.annotate("", xy=(x1, y1), xytext=(x0, y0),
                arrowprops=dict(arrowstyle="-|>", color=color, lw=1.3, ls=ls, shrinkA=0, shrinkB=0))
    if text:
        ax.text((x0 + x1) / 2, (y0 + y1) / 2 + ty, text, ha="center", va="bottom", fontsize=fs, color=color)

# ------------------------------------------------------------------ F1 architecture
def f1():
    fig, ax = plt.subplots(figsize=(13, 5.6)); ax.set_xlim(0, 13); ax.set_ylim(0, 5.6); ax.axis("off")
    ax.add_patch(Rectangle((1.55, 0.35), 10.1, 4.55, fc="none", ec=MUTED, lw=1, ls="--"))
    ax.text(1.65, 4.72, "noc_block_channelizer  (one per antenna, INST_ID 0..3, all on ce_clk 214.286 MHz)",
            fontsize=9, color=MUTED)
    ax.add_patch(Rectangle((2.05, 1.25), 7.55, 3.1, fc="#f4f8f9", ec=ACC, lw=1))
    ax.text(2.15, 4.17, "chan_top_2x_gated", fontsize=9, color=ACC)
    ax.add_patch(Rectangle((2.55, 1.45), 6.0, 2.55, fc="#ffffff", ec=ACC, lw=0.8, ls=":"))
    ax.text(2.62, 3.83, "chan_top (core)", fontsize=8.5, color=ACC)
    box(ax, 0.05, 2.35, 1.2, 0.7, "DDC\n(per antenna)", fc="#eef1f5")
    box(ax, 1.62, 2.35, 0.75, 0.7, "input\nhold", fs=8)
    y = 2.35
    xs = [2.7, 3.45, 4.2, 4.95, 5.7]
    names = ["input\nbuffer", "pfb_2x", "circ\nbuffer", "xfft\n(16)", "exp_\nshifter"]
    for x, n in zip(xs, names):
        box(ax, x, y, 0.65, 0.7, n, fs=7.5, ec=FAIL if n.startswith("circ") else INK)
    box(ax, 6.45, y, 0.75, 0.7, "down-\nselect\nFIFO 32", fs=7)
    box(ax, 7.35, y, 0.55, 0.7, "skid\n64", fs=7.5, fc="#fff7e6", ec=WARN)
    box(ax, 8.02, y, 0.48, 0.7, "gate", fs=8, fc="#e8f5ee", ec=PASS, bold=True)
    box(ax, 8.7, y, 0.8, 0.7, "out FIFO\n512", fs=7.5)
    box(ax, 9.95, y, 0.95, 0.7, "CHDR\nframer", fs=8, fc="#eef1f5")
    box(ax, 11.95, y, 0.95, 0.7, "host\n(C++ v4)", fs=8, fc="#eef1f5")
    for x0, x1 in [(1.25, 1.62), (2.37, 2.7), (3.35, 3.45), (4.1, 4.2), (4.85, 4.95), (5.6, 5.7),
                   (6.35, 6.45), (7.2, 7.35), (7.9, 8.02), (8.5, 8.7), (9.5, 9.95), (10.9, 11.95)]:
        arrow(ax, x0, y + 0.35, x1, y + 0.35)
    ax.text(11.42, y + 0.45, "1 GbE", fontsize=8, color=MUTED, ha="center")
    # detector tap
    box(ax, 5.05, 3.25, 1.35, 0.5, "chan_activity_det", fs=8, fc="#e8f5ee", ec=PASS, bold=True)
    arrow(ax, 5.3, y + 0.7, 5.3, 3.25, color=PASS)
    ax.text(5.22, 3.12, "observes every accepted FFT beat", fontsize=6.8, color=PASS, va="bottom", ha="right")
    arrow(ax, 6.4, 3.5, 8.26, 3.5, color=PASS); arrow(ax, 8.26, 3.5, 8.26, y + 0.7, color=PASS)
    ax.text(7.35, 3.56, "mask[15:0]", fontsize=8, color=PASS, ha="center")
    # registers
    box(ax, 9.75, 3.45, 1.8, 1.25, "SR 137 THRESH_T\nSR 138 FCAP\nSR 139 SOFT_RESET\nSR 140 WIN_HALF\nRB 131 / 134 / 136",
        fs=6.8, fc="#eef1f5", ec=MUTED)
    arrow(ax, 9.75, 3.95, 6.4, 3.62, color=MUTED, ls="--")
    # backpressure notes
    ax.annotate("", xy=(4.52, 1.75), xytext=(7.6, 1.75),
                arrowprops=dict(arrowstyle="-|>", color=FAIL, lw=1.3, ls="--"))
    ax.text(6.05, 1.52, "must NEVER happen: back-pressure reaching circ_buffer corrupts frames (known defect)",
            fontsize=7.5, color=FAIL, ha="center")
    ax.annotate("", xy=(8.3, 2.3), xytext=(9.1, 2.3),
                arrowprops=dict(arrowstyle="-|>", color=ACC, lw=1.1))
    ax.text(8.7, 2.05, "'room' ready\n(gate reader only)", fontsize=6.8, color=ACC, ha="center", va="top")
    ax.text(0.05, 0.1, "Green = new v4.4 RTL.  Amber = skid added after full-core round 1.  "
            "Red outline = circ_buffer, the block that must never see an output stall.",
            fontsize=8, color=MUTED)
    save(fig, "f1_architecture")

# ------------------------------------------------------------------ F2 packet format
def f2():
    fig, ax = plt.subplots(figsize=(12, 3.3)); ax.set_xlim(0, 32); ax.set_ylim(0, 5); ax.axis("off")
    rows = [("W0", [(8, "8'hA5 marker", "#e8f5ee"), (4, "ant_id", "#fff7e6"), (2, "mode=0", "#eef1f5"),
                    (2, "ver=1", "#eef1f5"), (16, "mask[15:0]  (1 bit per channel streamed)", "#e6f2f4")]),
            ("W1", [(32, "frame counter of the packet's first frame (+1 per ch0, zero at reset)", "#e6f2f4")]),
            ("W2", [(8, "seq", "#eef1f5"), (8, "epoch", "#fff7e6"), (8, "flags", "#fbeaea"), (8, "8'd0", "#eef1f5")])]
    for r, (name, fields) in enumerate(rows):
        yy = 3.9 - r * 1.15; x = 0
        ax.text(-0.3, yy + 0.4, name, ha="right", va="center", fontsize=10, fontweight="bold", color=INK)
        for w, t, c in fields:
            ax.add_patch(Rectangle((x, yy), w, 0.8, fc=c, ec=INK, lw=1))
            ax.text(x + w / 2, yy + 0.4, t, ha="center", va="center", fontsize=8.5, color=INK)
            x += w
    for b in (31, 24, 23, 16, 15, 0):
        ax.text(31 - b + 0.5, 4.8, str(b), ha="center", fontsize=7.5, color=MUTED)
    ax.text(0, 0.35, "then payload: F frames x k records (active channels ascending), tlast on the last word.\n"
            "k = popcount(mask),  F = min(clamp(fcap,1,22), floor(349/k))  ->  <= 352 words per packet.\n"
            "flags: [0] cap hit  [1] channel-order error  [2] frames dropped while mask = 0",
            fontsize=8.2, color=INK, va="center")
    save(fig, "f2_packet")

# ------------------------------------------------------------------ F3 detector scenario H raster (real)
def f3():
    m = D["detH_mask"]; T = len(m)
    fig, ax = plt.subplots(figsize=(12, 4.4))
    for ch in range(16):
        on = [t for t in range(T) if m[t] >> ch & 1]
        if on:
            # merge into runs
            runs, s0, p = [], on[0], on[0]
            for t in on[1:]:
                if t != p + 1: runs.append((s0, p)); s0 = t
                p = t
            runs.append((s0, p))
            for a, b in runs:
                ax.add_patch(Rectangle((a, ch - 0.35), b - a + 1, 0.7, fc=PASS, ec="none"))
    ann = [(4, 200, 600, "ch4 +50 dB tone (200-600)"), (9, 1000, 1800, "ch9 DMR-like 25-on/25-off bursts"),
           (2, 1000, 1800, "ch2 +25 dB tone"), (11, 1000, 1800, "ch11 +5 dB weak: must stay OFF"),
           (7, 0, T, "ch7 carrier present from reset: absorbed by design"), (0, 0, T, "ch0 DC spur: must stay OFF"),
           (3, 200, 600, "ch3/ch5 leakage -31 dBc: must stay OFF"), (12, 200, 600, "ch12 image: must stay OFF")]
    for ch, a, b, t in ann:
        ax.add_patch(Rectangle((a, ch - 0.45), b - a, 0.9, fc="none", ec=MUTED, lw=0.8, ls=":"))
        ax.text(T + 40, ch, t, va="center", fontsize=7.5, color=MUTED)
    ax.set_xlim(0, T + 1150); ax.set_ylim(-0.8, 15.8); ax.set_yticks(range(16))
    ax.set_xlabel("detector tick (1 tick = 2^18 ce_clk = 1.223 ms)"); ax.set_ylabel("channel")
    ax.set_title("Detector unit test, scenario H (real RTL output): green = channel in the mask",
                 fontsize=10, loc="left", color=INK)
    save(fig, "f3_detector_H")

# ------------------------------------------------------------------ F4 full-core timeline (real)
def f4():
    op = dict((int(k), v) for k, v in D["fc_opened"]); S = D["sched"]
    fig, ax = plt.subplots(figsize=(12, 4.6))
    for f0, f1_ in S["silence"]:
        ax.axvspan(f0, f1_, color="#e6f2f4", zorder=0)
        ax.text((f0 + f1_) / 2, 16.25, "pure silence\nchecked", ha="center", fontsize=7, color=ACC)
    for ch in range(16):
        fr = sorted(f for f, mm in op.items() if mm >> ch & 1)
        for f in fr:
            ax.add_patch(Rectangle((f, ch - 0.35), 1, 0.7, fc=PASS, ec="none"))
    for k, a, f0, f1_ in S["tones"]:
        ax.add_patch(Rectangle((f0, k - 0.45), f1_ - f0, 0.9, fc="none", ec=WARN if a < 500 else MUTED,
                               lw=0.9, ls=":"))
    for nm, x, c in [("soft reset 1", S["RST1"] // 8, INK), ("ce_rst", S["HRST"] // 8, FAIL),
                     ("soft reset 2", S["RST2"] // 8, INK)]:
        ax.axvline(x, color=c, lw=1, ls="--"); ax.text(x + 8, -1.3, nm, fontsize=7.5, color=c)
    ax.set_xlim(0, 3500); ax.set_ylim(-1.6, 17.2); ax.set_yticks(range(16))
    ax.set_xlabel("frame (8 input samples per frame)"); ax.set_ylabel("channel")
    ax.set_title("Full-core sim (round 1, BP=0): frames actually streamed per channel. Dotted = where a tone "
                 "was on (amber = weak tone, must never stream)", fontsize=9.5, loc="left", color=INK)
    save(fig, "f4_fullcore_timeline")

# ------------------------------------------------------------------ F5 corrupted frame
def f5():
    c = D["corrupt"]["644"]
    fig, axs = plt.subplots(1, 2, figsize=(12, 3.6), gridspec_kw={"width_ratios": [2.2, 1]})
    x = range(16); ax = axs[0]
    ax.bar([i - 0.2 for i in x], c["ref"], 0.4, color=REF, label="reference core (GATING=0)")
    ax.bar([i + 0.2 for i in x], c["gd"], 0.4, color=FAIL, label="gated core, round 1")
    ax.set_yscale("log"); ax.set_xticks(list(x)); ax.set_xlabel("channel")
    ax.set_ylabel("|I + jQ| at downselect output")
    ax.set_title("Same input samples, epoch 3 frame 644: the gated core's frame is smeared", fontsize=9.5,
                 loc="left", color=INK)
    ax.legend(fontsize=8, frameon=False)
    ax = axs[1]
    fr = D["corrupt_frames_ep3"]
    ax.stem(fr, [1] * len(fr), linefmt=FAIL, markerfmt="o", basefmt=" ")
    ax.set_yticks([]); ax.set_xlabel("frame (epoch 3)")
    ax.set_title("Corrupted frames recur every 44 frames", fontsize=9.5, loc="left", color=INK)
    save(fig, "f5_corruption")

# ------------------------------------------------------------------ F6 capacity vs rate
def f6():
    fig, ax = plt.subplots(figsize=(12, 3.9))
    pts = [("200 kS/s (today's lab rate)", 2 * 0.2 / 214.286), ("1 GbE ceiling, 14.8 MS/s", 2 * 14.8 / 214.286),
           ("20 MHz roadmap", 2 * 20 / 214.286), ("sim round 3 (1 sample / 4 cycles)", 0.5),
           ("sim rounds 1-2 (core max)", 1.0)]
    for i, (n, r) in enumerate(pts):
        col = FAIL if r >= 1.0 else (WARN if r > 0.3 else PASS)
        ax.plot([r], [0], "o", color=col, ms=9)
        ha = "right" if r >= 1.0 else "center"
        ax.annotate(n + f"\n{r:.3f} rec/cycle", (r, 0), xytext=(r - (0.02 if r >= 1.0 else 0), -0.55 if r >= 1.0 else 0.55 + 0.42 * (i % 2)),
                    ha=ha, fontsize=8, color=col, arrowprops=dict(arrowstyle="-", color=col, lw=0.8),
                    bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="none"))
    for F, lab in [(1, "fcap 1"), (4, "fcap 4"), (8, "fcap 8"), (22, "fcap 22")]:
        cap = 16 * F / (16 * F + 5)
        ax.axvline(cap, color=ACC, lw=1.2, ls="--")
        ax.text(cap + 0.004, 1.25, f"{lab} = {cap:.3f}", fontsize=7.5, color=ACC, rotation=90,
                ha="left", va="top")
    ax.set_xlim(0, 1.05); ax.set_ylim(-1.1, 1.3); ax.set_yticks([])
    ax.set_xlabel("records per ce_clk cycle arriving at the gate (long-run average; bursts can reach 1.0)")
    ax.set_title("Gate capacity (dashed) = 16F / (16F + 5) records per cycle vs arrival rate. "
                 "Below the line: keeps up. At 1.0 (core max) no fcap keeps up.", fontsize=9.5, loc="left",
                 color=INK)
    ax.grid(False)
    save(fig, "f6_capacity")

# ------------------------------------------------------------------ F7 C20 cadence
def f7():
    cad = D["cadence"]
    fig, axs = plt.subplots(1, 2, figsize=(12, 3.8), gridspec_kw={"width_ratios": [1.1, 1.6]})
    ax = axs[0]
    lab = [f"{c['thr']}\n@{c['go']}" for c in cad]
    col = [PASS if c["iso_db"] > 25 else FAIL for c in cad]
    ax.bar(range(len(cad)), [c["iso_db"] for c in cad], color=col)
    for i, c in enumerate(cad):
        ax.text(i, c["iso_db"] + 0.6, f"{c['iso_db']}", ha="center", fontsize=8, color=INK)
    ax.set_xticks(range(len(cad))); ax.set_xticklabels(lab, fontsize=8)
    ax.set_xlabel("cycles per input sample  (@ = cycle input starts)", fontsize=8.5)
    ax.set_ylabel("ch3 tone vs other channels (dB)"); ax.set_ylim(0, 38)
    ax.set_title("C20: reference core isolation vs input cadence", fontsize=9.5, loc="left", color=INK)
    ax = axs[1]; v = D["c20_frame650"]; x = range(16)
    ax.bar([i - 0.2 for i in x], v["max"], 0.4, color=PASS, label="1 sample / cycle offered")
    ax.bar([i + 0.2 for i in x], v["thr4"], 0.4, color=FAIL, label="1 sample / 4 cycles")
    ax.set_yscale("log"); ax.set_xticks(list(x)); ax.set_xlabel("channel"); ax.legend(fontsize=8, frameon=False)
    ax.set_title("Same samples, frame 650, reference (untouched v3) core", fontsize=9.5, loc="left", color=INK)
    save(fig, "f7_c20")

# ------------------------------------------------------------------ F8 gate LUTRAM vs BRAM
def f8():
    fig, axs = plt.subplots(1, 3, figsize=(12, 2.9))
    data = [("Slice LUTs", 1121, 265, ""), ("LUT as memory", 704, 0, ""), ("WNS at 214.286 MHz (ns)", 0.680, 1.158, "")]
    for ax, (t, a, b, _) in zip(axs, data):
        ax.bar([0, 1], [a, b], color=[MUTED, PASS], width=0.55)
        ax.set_xticks([0, 1]); ax.set_xticklabels(["LUT memory\n(Vivado default)", "1 x RAMB36\n(HemP, E3)"], fontsize=8)
        for i, v in enumerate((a, b)):
            ax.text(i, v, f"{v}", ha="center", va="bottom", fontsize=9, color=INK)
        ax.set_title(t, fontsize=9.5, loc="left", color=INK)
    save(fig, "f8_bram")

# ------------------------------------------------------------------ F9 detector concept (illustration)
def f9():
    import numpy as np
    rng = np.random.default_rng(3); n = 700; t = np.arange(n)
    noise = 1 + 0.12 * rng.standard_normal(n)
    sig = np.where((t > 150) & (t < 420), 25, 0.0)
    P = np.zeros(n); P[0] = 1
    for i in range(1, n): P[i] = P[i - 1] + (noise[i] + sig[i] - P[i - 1]) / 12
    floor = np.full(n, 0.85)
    on = floor * 10 ** 0.9; keep = floor * 10 ** 0.6
    act = np.zeros(n, bool); hang = 0; a = False
    for i in range(n):
        if not a and P[i] > on[i]: a = True; hang = 90
        elif a:
            if P[i] > keep[i]: hang = 90
            else:
                hang -= 1
                if hang <= 0: a = False
        act[i] = a
    fig, ax = plt.subplots(figsize=(12, 3.6))
    ax.plot(t, 10 * np.log10(P), color=INK, lw=1.4, label="P = smoothed channel power")
    ax.plot(t, 10 * np.log10(floor), color=ACC, lw=1.2, label="floor = windowed minimum")
    ax.plot(t, 10 * np.log10(on), color=PASS, lw=1, ls="--", label="ON threshold = floor + 9 dB (THRESH_T)")
    ax.plot(t, 10 * np.log10(keep), color=WARN, lw=1, ls="--", label="KEEP = ON - 3 dB")
    ax.fill_between(t, -3, 16, where=act, color=PASS, alpha=0.12, label="channel in mask (streamed)")
    ax.annotate("hang: stays on 350 ms after\ndropping below KEEP", (430, 3), xytext=(470, 9), fontsize=8,
                color=MUTED, arrowprops=dict(arrowstyle="-", color=MUTED))
    ax.set_ylim(-3, 16); ax.set_xlabel("time (illustration, not simulation data)"); ax.set_ylabel("dB")
    ax.legend(fontsize=7.5, frameon=False, ncol=3, loc="upper right")
    ax.set_title("How one channel is judged (concept)", fontsize=9.5, loc="left", color=INK)
    save(fig, "f9_detector_concept")

for fn in (f1, f2, f3, f4, f5, f6, f7, f8, f9):
    fn(); print("drew", fn.__name__)

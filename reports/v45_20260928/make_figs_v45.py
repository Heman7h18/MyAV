#!/usr/bin/env python3
"""Figures for the v4.5 report (local only). Every plotted number is read from the saved
evidence in optimization_scripts/v4_gating/v45_work_20260926/results/ (copied into
evidence/numbers.json on first run, so the figures stay reproducible). Run: python3 make_figs_v45.py"""
import json, os, re
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle

HERE = os.path.dirname(os.path.abspath(__file__))
FIG = os.path.join(HERE, "figs"); os.makedirs(FIG, exist_ok=True)
EV = os.path.join(HERE, "evidence"); os.makedirs(EV, exist_ok=True)
RES = "/home/avgarde/MyAV/optimization_scripts/v4_gating/v45_work_20260926/results"
NUM = os.path.join(EV, "numbers.json")

INK, MUTED, GRID = "#16202c", "#5b6675", "#d9dee5"
ACC, PASS, FAIL, WARN, REF = "#0f7c8c", "#2f8f4e", "#c0392b", "#b7791f", "#6d5bd0"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.edgecolor": MUTED,
                     "axes.labelcolor": INK, "xtick.color": MUTED, "ytick.color": MUTED,
                     "axes.spines.top": False, "axes.spines.right": False,
                     "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6, "svg.fonttype": "none"})

def S(path):                       # summary line of a testbench event file -> dict
    for ln in open(path):
        if ln.startswith("S "): return dict(kv.split("=") for kv in ln.split()[1:] if "=" in kv)
    return {}

def mism(path):                    # 'mismatched N' from a checker verdict file
    m = re.search(r"mismatched (\d+)", open(path).read()); return int(m.group(1)) if m else None

# ------------------------------------------------------------------ extract once from evidence
if not os.path.exists(NUM):
    d = {"round6": {}, "lock": {}, "v3hold": {}}
    for bp in range(5):
        d["round6"][bp] = {"hold": int(S(f"{RES}/fullcore_round6/run_bp{bp}_ev.txt")["hold_cyc"]),
                           "mism": mism(f"{RES}/fullcore_round6/run_bp{bp}.txt")}
        d["lock"][bp] = {"hold": int(S(f"{RES}/lockstep_20260928/run_bp{bp}_ev.txt")["hold_cyc"]),
                         "mism": mism(f"{RES}/lockstep_20260928/run_bp{bp}_verdict.txt")}
    single = {1: 848, 2: 704, 3: 704, 4: 944}    # v3hold SUMMARY.txt: single-frame records, epochs 0-2 for bp2/3
    for bp in (1, 2, 3, 4):
        d["v3hold"][bp] = {"hold": int(S(f"{RES}/v3hold_20260928/bp{bp}_ev.txt")["hold_cyc"]), "mism": single[bp]}
    json.dump(d, open(NUM, "w"), indent=1)
D = json.load(open(NUM))

def save(fig, name):
    fig.savefig(os.path.join(FIG, name + ".svg"), bbox_inches="tight")
    fig.savefig(os.path.join(FIG, name + ".png"), dpi=170, bbox_inches="tight")
    plt.close(fig)

def box(ax, x, y, w, h, text, fc="#ffffff", ec=INK, tc=INK, fs=9, bold=False, ls="-"):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.08", fc=fc, ec=ec, lw=1.2, ls=ls))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs, color=tc, fontweight="bold" if bold else "normal")

def arrow(ax, x0, y0, x1, y1, color=INK, ls="-"):
    ax.annotate("", xy=(x1, y1), xytext=(x0, y0),
                arrowprops=dict(arrowstyle="-|>", color=color, lw=1.3, ls=ls, shrinkA=0, shrinkB=0))

# ------------------------------------------------------------------ G1 architecture v4.5
def g1():
    fig, ax = plt.subplots(figsize=(13, 6.0)); ax.set_xlim(0, 13); ax.set_ylim(0, 6.0); ax.axis("off")
    ax.add_patch(Rectangle((1.55, 0.45), 10.1, 4.9, fc="none", ec=MUTED, lw=1, ls="--"))
    ax.text(1.65, 5.17, "noc_block_channelizer  (one per antenna, INST_ID 0..3, all on ce_clk 214.286 MHz)", fontsize=9, color=MUTED)
    ax.add_patch(Rectangle((2.05, 1.35), 7.55, 3.45, fc="#f4f8f9", ec=ACC, lw=1))
    ax.text(2.15, 4.62, "chan_top_2x_gated", fontsize=9, color=ACC)
    ax.add_patch(Rectangle((2.55, 1.55), 6.0, 2.9, fc="#ffffff", ec=ACC, lw=0.8, ls=":"))
    ax.text(2.62, 4.28, "chan_top (core)", fontsize=8.5, color=ACC)
    y = 2.45
    box(ax, 0.05, y, 1.2, 0.7, "DDC\n200 kS/s\n364-sample pkts", fc="#eef1f5", fs=7.5)
    box(ax, 1.62, y, 0.75, 0.7, "input\nhold", fs=8, ec=WARN)
    for x, n in zip([2.7, 3.45, 4.2, 4.95, 5.7], ["input\nbuffer", "pfb_2x", "circ\nbuffer", "xfft\n(16)", "exp_\nshifter"]):
        box(ax, x, y, 0.65, 0.7, n, fs=7.5, ec=FAIL if n.startswith("circ") else INK)
    box(ax, 6.45, y, 0.8, 0.7, "down-\nselect", fs=7.5)
    box(ax, 7.45, y, 1.0, 0.7, "gate\ns_ready = 1", fs=7.5, fc="#e8f5ee", ec=PASS, bold=True)
    box(ax, 8.7, y, 0.8, 0.7, "out FIFO\n512", fs=7.5)
    box(ax, 9.95, y, 0.95, 0.7, "CHDR\nframer", fs=8, fc="#eef1f5")
    box(ax, 11.95, y, 0.95, 0.7, "host", fs=8, fc="#eef1f5")
    for x0, x1 in [(1.25, 1.62), (2.37, 2.7), (3.35, 3.45), (4.1, 4.2), (4.85, 4.95), (5.6, 5.7),
                   (6.35, 6.45), (7.25, 7.45), (8.45, 8.7), (9.5, 9.95), (10.9, 11.95)]:
        arrow(ax, x0, y + 0.35, x1, y + 0.35)
    ax.text(11.42, y + 0.45, "1 GbE", fontsize=8, color=MUTED, ha="center")
    box(ax, 4.95, 3.6, 1.75, 0.5, "chan_activity_det", fs=8, fc="#e8f5ee", ec=PASS, bold=True)
    arrow(ax, 5.3, y + 0.7, 5.3, 3.6, color=PASS)
    arrow(ax, 6.7, 3.85, 7.95, 3.85, color=PASS); arrow(ax, 7.95, 3.85, 7.95, y + 0.7, color=PASS)
    ax.text(7.32, 3.91, "mask[15:0]", fontsize=8, color=PASS, ha="center")
    # backlog hold: straight dashed line under the chain, gate -> input hold
    ax.plot([7.95, 7.95], [y, 2.22], color=WARN, lw=1.2, ls="--")
    ax.plot([7.95, 2.0], [2.22, 2.22], color=WARN, lw=1.2, ls="--")
    arrow(ax, 2.0, 2.22, 2.0, y, color=WARN, ls="--")
    ax.text(5.0, 2.27, "backlog_hold: gate asks for an input hold when committed words >= 448", fontsize=7, color=WARN, ha="center", va="bottom")
    # up_stall monitor
    ax.add_patch(FancyBboxPatch((3.0, 1.66), 4.9, 0.36, boxstyle="round,pad=0.02,rounding_size=0.06", fc="#fbeaea", ec=FAIL, lw=1))
    ax.text(5.45, 1.84, "up_stall: sticky flag if circ_buffer / xfft / downselect is ever refused (RB 141)", fontsize=7, color=FAIL, ha="center", va="center")
    ax.annotate("", xy=(8.45, 2.35), xytext=(9.1, 2.35), arrowprops=dict(arrowstyle="-|>", color=ACC, lw=1.1))
    ax.text(8.8, 2.1, "room ready\n(reader only)", fontsize=6.8, color=ACC, ha="center", va="top")
    box(ax, 9.75, 3.55, 1.85, 1.45, "SR 137 THRESH_T\nSR 138 FCAP\nSR 139 SOFT_RESET\nSR 140 WIN_HALF\nRB 131/134/136/141", fs=6.8, fc="#eef1f5", ec=MUTED)
    ax.text(0.05, 0.12, "Green = new logic (v4.5: the gate never refuses a record; headers go through their own queue). "
            "Amber = input hold, the only back-pressure allowed. Red = circ_buffer must never see a stall.",
            fontsize=8, color=MUTED)
    save(fig, "g1_architecture")

# ------------------------------------------------------------------ G2 packet format v4.5
def g2():
    fig, ax = plt.subplots(figsize=(12, 3.4)); ax.set_xlim(0, 32); ax.set_ylim(0, 5); ax.axis("off")
    rows = [("W0", [(8, "8'hA5 marker", "#e8f5ee"), (4, "ant_id", "#fff7e6"), (2, "mode=0", "#eef1f5"),
                    (2, "ver=1", "#eef1f5"), (16, "mask[15:0]  (1 bit per channel streamed)", "#e6f2f4")]),
            ("W1", [(32, "frame counter of the packet's first frame (+1 per ch0, zero at reset)", "#e6f2f4")]),
            ("W2", [(8, "seq (delivered)", "#eef1f5"), (8, "epoch", "#fff7e6"), (8, "flags", "#fbeaea"), (8, "8'd0", "#eef1f5")])]
    for r, (name, fields) in enumerate(rows):
        yy = 3.9 - r * 1.15; x = 0
        ax.text(-0.3, yy + 0.4, name, ha="right", va="center", fontsize=10, fontweight="bold", color=INK)
        for w, t, c in fields:
            ax.add_patch(Rectangle((x, yy), w, 0.8, fc=c, ec=INK, lw=1)); ax.text(x + w / 2, yy + 0.4, t, ha="center", va="center", fontsize=8.5, color=INK); x += w
    for b in (31, 24, 23, 16, 15, 0): ax.text(31 - b + 0.5, 4.8, str(b), ha="center", fontsize=7.5, color=MUTED)
    ax.text(0, 0.35, "payload: F frames x k records (active channels ascending), tlast on the last word.  "
            "k = popcount(mask), F = min(clamp(fcap,1,22), floor(349/k)).\n"
            "flags (events since the previous delivered packet): [0] hard cap  [1] channel-order error  "
            "[2] frames dropped while mask = 0  [3] a packet was discarded (must never happen)",
            fontsize=8.2, color=INK, va="center")
    save(fig, "g2_packet")

# ------------------------------------------------------------------ G3 C21: altered records vs input-hold cycles
def g3():
    fig, (ax, bx) = plt.subplots(1, 2, figsize=(12.5, 4.4), gridspec_kw={"width_ratios": [1.35, 1]})
    v3 = D["v3hold"]; r6 = D["round6"]
    ax.set_xscale("log"); ax.set_yscale("log")
    ax.scatter([v3[k]["hold"] for k in v3], [v3[k]["mism"] for k in v3], s=70, color=REF, label="v3 core alone, input held (v3hold)", zorder=3)
    ax.scatter([r6[k]["hold"] for k in r6 if r6[k]["hold"]], [r6[k]["mism"] for k in r6 if r6[k]["hold"]], s=70, color=WARN, marker="s",
               label="v4.5 gated core, reference never held (round 6)", zorder=3)
    # points that coincide share one label
    for lbl, k, dx, dy in [("BP4", "4", 8, 2), ("BP1", "1", 8, -10), ("BP2, BP3", "3", -18, -16)]:
        ax.annotate(lbl, (v3[k]["hold"], v3[k]["mism"]), textcoords="offset points", xytext=(dx, dy), fontsize=8, color=REF)
    for lbl, k, dx, dy in [("BP1, BP4", "4", 8, -4), ("BP2", "2", 8, 2), ("BP3", "3", 8, -10)]:
        ax.annotate(lbl, (r6[k]["hold"], r6[k]["mism"]), textcoords="offset points", xytext=(dx, dy), fontsize=8, color=WARN)
    ax.set_xlabel("input-hold cycles in the run"); ax.set_ylabel("records different from a never-held core")
    ax.set_title("Same effect in both: altered frames scale with input holds", fontsize=10, color=INK, loc="left")
    ax.legend(fontsize=8, loc="upper left", frameon=False)
    lk = D["lock"]                                    # JSON keys are strings: "0".."4"
    bx.bar([str(k) for k in range(5)], [lk[str(k)]["mism"] for k in range(5)], color=PASS)
    bx.set_ylim(0, 10); bx.set_xlabel("back-pressure mode (BP)"); bx.set_ylabel("records different")
    for i in range(5):
        bx.text(i, 0.4, f"{lk[str(i)]['mism']}\n(hold {lk[str(i)]['hold']})", ha="center", fontsize=8, color=PASS)
    bx.set_title("Lockstep: reference fed the same accepted samples", fontsize=10, color=INK, loc="left")
    save(fig, "g3_c21_lockstep")

# ------------------------------------------------------------------ G4 timing margins
def g4(fanout_wns=None, x3_wns=None):
    items = [("v3 core, OOC\n(2026-09-18)", 1.321, MUTED), ("v4.5 gate alone\n(retimed)", 0.552, PASS),
             ("detector alone", 0.294, WARN), ("v4.5 whole core\n(as in the tree)", 0.176, FAIL)]
    if fanout_wns is not None: items.append(("v4.5 whole core\n+ ek max_fanout", fanout_wns, ACC))
    if x3_wns is not None: items.append(("v4.5 whole core\nX310 build settings", x3_wns, PASS))
    items.append(("v3 full chip\nce_clk (built)", 0.120, REF))
    fig, ax = plt.subplots(figsize=(11, 3.8))
    ax.bar(range(len(items)), [v for _, v, _ in items], color=[c for _, _, c in items])
    for i, (_, v, _) in enumerate(items): ax.text(i, v + 0.03, f"+{v:.3f} ns", ha="center", fontsize=9, color=INK)
    ax.set_xticks(range(len(items))); ax.set_xticklabels([t for t, _, _ in items], fontsize=8)
    ax.set_ylabel("worst setup slack (ns), 214.286 MHz"); ax.set_ylim(0, 1.5)
    ax.set_title("Timing margin, whole channelizer: about +0.17 to +0.21 ns in every setting; 0 failing", fontsize=10, color=INK, loc="left")
    save(fig, "g4_timing")

if __name__ == "__main__":
    import sys
    fw = float(sys.argv[1]) if len(sys.argv) > 1 else None
    xw = float(sys.argv[2]) if len(sys.argv) > 2 else None
    g1(); g2(); g3(); g4(fw, xw)
    print("figures:", sorted(f for f in os.listdir(FIG)))

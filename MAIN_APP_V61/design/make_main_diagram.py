#!/usr/bin/env python3
"""Main application (MAIN_APP) block diagram: monitoring + DF + AoA on one USRP-2945.

Writes main_app_block_diagram.svg / .html next to this script. PNG:
  google-chrome --headless=new --hide-scrollbars --window-size=2800,<H> --screenshot=main_app_block_diagram.png \
      main_app_block_diagram.svg
Every number here was read from the code / a run on 2026-11-25 (plan from the core's own feed, ports from protocol.hpp
and the configs). Status colours: green = verified on the X310, blue = tested without hardware, orange = open.
"""
import os

W = 2800
FONT = "DejaVu Sans, Arial, sans-serif"
INK, MUTED, LINE = "#2C2C2A", "#5F5E5A", "#B4B2A9"
# roles
HW, HW_F = "#3B6D11", "#EAF3DE"          # hardware
CORE, CORE_F = "#A32D2D", "#FCEBEB"      # mon_scheduler process
MON, MON_F = "#185FA5", "#E6F1FB"        # monitoring parts
DFC, DFC_F = "#854F0B", "#FAEEDA"        # DF parts
AOA, AOA_F = "#993C1D", "#FAECE7"        # AoA
MOD, MOD_F = "#0F6E56", "#E1F5EE"        # modules
UI, UI_F = "#534AB7", "#EEEDFE"          # dashboard
SUP, SUP_F = "#444441", "#F1EFE8"        # supervisor / tools
OK, TST, OPEN = "#3B6D11", "#185FA5", "#BA7517"
body = []
a = body.append


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def text(x, y, s, size=17, color=INK, anchor="middle", weight=400, italic=False):
    st = ' font-style="italic"' if italic else ""
    a(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" text-anchor="{anchor}" font-weight="{weight}"{st} '
      f'dominant-baseline="central">{esc(s)}</text>')


def lines(x, y, rows, size=15, color=INK, anchor="start", gap=None, weight=400):
    gap = gap or size * 1.35
    for i, r in enumerate(rows):
        text(x, y + i * gap, r, size, color, anchor, weight)


def box(x, y, w, h, stroke, fill="#FFFFFF", rx=12, sw=2, dash=None):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    a(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}/>')


MARKERS = {}


def marker(color):
    if color not in MARKERS:
        MARKERS[color] = f"m{len(MARKERS)}"
    return MARKERS[color]


def arrow(pts, color, sw=3, dash=None, both=False):
    d = "M" + " L".join(f"{x} {y}" for x, y in pts)
    m = marker(color)
    ds = f' stroke-dasharray="{dash}"' if dash else ""
    st = f' marker-start="url(#{m}s)"' if both else ""
    a(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{sw}"{ds} marker-end="url(#{m})"{st}/>')


def label(x, y, s, color, size=14, anchor="middle", bg=True):
    if bg:
        w = len(s) * size * 0.6 + 12
        x0 = x - w / 2 if anchor == "middle" else (x - 6 if anchor == "start" else x - w + 6)
        a(f'<rect x="{x0}" y="{y - size * 0.75}" width="{w}" height="{size * 1.5}" rx="5" fill="#FFFFFF" opacity="0.92"/>')
    text(x, y, s, size, color, anchor, 700)


def chip(x, y, s, color, fill, size=14):
    w = len(s) * size * 0.62 + 18
    box(x, y - size, w, size * 2, color, fill, rx=8, sw=1.5)
    text(x + w / 2, y, s, size, color, weight=700)
    return w


def section(y, title, sub=None):
    text(40, y, title, 26, INK, "start", 700)
    if sub:
        text(40 + len(title) * 26 * 0.78 + 24, y + 2, sub, 17, MUTED, "start")
    a(f'<line x1="40" y1="{y + 22}" x2="{W - 40}" y2="{y + 22}" stroke="{LINE}" stroke-width="1.5"/>')


def table(x, y, cols, rows, head_fill, stroke, row_h=34, size=15, colors=None):
    """cols = [(title, width)], rows = [[cell...]]; returns the bottom y."""
    tw_ = sum(w for _, w in cols)
    box(x, y, tw_, row_h, stroke, head_fill, rx=0, sw=1.5)
    cx = x
    for t, w in cols:
        text(cx + 10, y + row_h / 2, t, size, stroke, "start", 700)
        cx += w
    for r, row in enumerate(rows):
        ry = y + row_h * (r + 1)
        box(x, ry, tw_, row_h, LINE, "#FFFFFF" if r % 2 == 0 else "#FAFAF8", rx=0, sw=1)
        cx = x
        for c, (cell, (_, w)) in enumerate(zip(row, cols)):
            col = (colors or {}).get((r, c), INK)
            text(cx + 10, ry + row_h / 2, cell, size, col, "start", 700 if c == 0 else 400)
            cx += w
    return y + row_h * (len(rows) + 1)


# =====================================================================================================================
# A. Title
# =====================================================================================================================
text(W / 2, 50, "Main application (MAIN_APP) - monitoring + direction finding on one USRP-2945", 36, weight=700)
text(W / 2, 92, "MON_final (core + modules + dashboard) with the DF Freq Scheduler and the AoA module integrated, 2026-11-25. "
     "DF runs inside the core; monitoring stops while DF has the radio.", 18, MUTED)
x = 560
for s, col, f in (("verified on the X310", OK, HW_F), ("tested without hardware (DF + AoA)", TST, MON_F),
                  ("open / not on hardware yet", OPEN, DFC_F)):
    x += chip(x, 132, s, col, f, 15) + 24

# =====================================================================================================================
# B. System view
# =====================================================================================================================
Y = 190
section(Y, "SYSTEM VIEW", "processes, threads, ports - every arrow is a real connection")
top = Y + 60

# --- antennas + radio --------------------------------------------------------------------------------------------
box(40, top + 40, 250, 580, HW, HW_F, rx=14)
text(165, top + 72, "Antennas", 22, HW, weight=700)
ants = [("Lane 0  A/RX1", "drone / Wi-Fi band"), ("Lane 1  A/RX2", "terrestrial / air-maritime"),
        ("Lane 2  B/RX1", "radar bands"), ("Lane 3  B/RX2", "cellular downlink (IMSI)")]
for i, (n, d) in enumerate(ants):
    yy = top + 130 + i * 110
    text(60, yy, n, 18, HW, "start", 700)
    text(60, yy + 26, d, 14, MUTED, "start")
    a(f'<line x1="250" y1="{yy + 10}" x2="330" y2="{yy + 10}" stroke="{HW}" stroke-width="3"/>')
lines(165, top + 528, ["DF array (AoA):", "4-element circle,", "r 1.85 cm, 3-6 GHz;", "RF switch? (open)"], 13, OPEN, "middle",
      weight=700)

box(330, top, 330, 600, HW, HW_F, rx=14, sw=2.5)
text(495, top + 34, "USRP-2945", 26, HW, weight=700)
lines(495, top + 66, ["X310 + 2 x TwinRX", "192.168.10.2, 1 GbE", "UHD 3.15, stock FPGA image"], 15, INK, "middle")
for i, (b, chs) in enumerate((("TwinRX A", "lane 0 RX1 / lane 1 RX2"), ("TwinRX B", "lane 2 RX1 / lane 3 RX2"))):
    yy = top + 160 + i * 190
    box(360, yy, 270, 150, HW, "#FFFFFF", rx=10)
    text(495, yy + 28, b, 19, HW, weight=700)
    text(495, yy + 56, chs, 14, MUTED)
    text(495, yy + 88, "monitoring: own LO per lane", 13, MON)
    text(495, yy + 112, "DF: " + ("LO from board B (external)" if i == 0 else "lane 2 exports LO, lane 3 companion"), 13, DFC)
a(f'<path d="M 630 {top + 410} C 690 {top + 380}, 690 {top + 270}, 630 {top + 250}" fill="none" stroke="{DFC}" stroke-width="2.5" stroke-dasharray="7 5" marker-end="url(#{marker(DFC)})"/>')
text(642, top + 334, "LO", 13, DFC, "start", 700)
text(495, top + 548, "LO cables B J3 -> A J4 (LO1),", 13, MUTED)
text(495, top + 568, "B J1 -> A J2 (LO2)", 13, MUTED)

# --- core process ----------------------------------------------------------------------------------------------------
cx0, cx1 = 740, 1840
box(cx0, top - 20, cx1 - cx0, 1080, CORE, CORE_F, rx=18, sw=3)
text((cx0 + cx1) / 2, top + 12, "mon_scheduler  -  the core: ONE process, the only owner of the radio", 23, CORE, weight=700)
text((cx0 + cx1) / 2, top + 40, "mon_scheduler [--gain 25] [--lane1-gain 10] [--bands ...] --df DF/config/df_scheduler.cfg "
     "[--lane0-rate 1e6 --lane3-rate 22.2e6 --lane3-module-rate 0]", 14, MUTED)

# UhdRadio
ux, uy, uw, uh = cx0 + 24, top + 66, cx1 - cx0 - 48, 270
box(ux, uy, uw, uh, CORE, "#FFFFFF", rx=12)
text(ux + 20, uy + 26, "UhdRadio  (src/sched/uhd_radio.cpp)", 19, CORE, "start", 700)
text(ux + uw - 20, uy + 26, "every radio command under ONE radio lock", 14, MUTED, "end")
mw = (uw - 110) / 2
box(ux + 20, uy + 50, mw, uh - 70, MON, MON_F, rx=10)
text(ux + 20 + mw / 2, uy + 76, "MONITORING mode", 18, MON, weight=700)
lines(ux + 36, uy + 106, ["own LO per lane, untimed tune per look",
                          "4 single-lane streams, rate per lane (sc16 wire):",
                          "  1 GbE IMSI test, lanes 0-3: 1, 2, 1, 20 MS/s",
                          "  (TwinRX: 100 MHz / N; 10 GbE: lane 0 20, lane 3 25 MS/s)",
                          "lane = UHD channel: lane 2 = B/RX1, lane 3 = B/RX2",
                          "24 MS/s ~ 96 MB/s on 1 GbE, 0 overflows"], 14)
dx = ux + 20 + mw + 70
box(dx, uy + 50, mw, uh - 70, DFC, DFC_F, rx=10)
text(dx + mw / 2, uy + 76, "DF mode", 18, DFC, weight=700)
lines(dx + 16, uy + 106, ["shared LO: lanes 0/1 external, lane 2 internal + export,",
                          "lane 3 companion; routing untimed; DDC pinned at 0 Hz",
                          "timed tune: gains T, lane l at T + l*0.4 ms, again T + 3 ms;",
                          "lo_locked on lane 2 after T + 7 ms; 5.00-5.14 GHz fallback",
                          "capture: timed bursts at ONE radio time on the same 3",
                          "streamers, 4 lanes same rate (5 MS/s @ 5 MHz, max 6.25)"], 13.5)
arrow([(ux + 20 + mw + 8, uy + 150), (dx - 8, uy + 150)], DFC, 3, both=True)
text(ux + 20 + mw + 35, uy + 128, "df_enter", 12, DFC, weight=700)
text(ux + 20 + mw + 35, uy + 174, "df_exit", 12, MON, weight=700)

# MonScheduler
my = uy + uh + 44
mw2 = 560
box(ux, my, mw2, 400, MON, MON_F, rx=12)
text(ux + 20, my + 26, "MonScheduler  (monitoring)", 19, MON, "start", 700)
lines(ux + 20, my + 60, ["4 scan threads, one per lane: walk the frame,",
                         "  CF + BW + gain per look, 10 ms switch, dwell",
                         "4 stream threads: read S0-S3 (2 ms chunks)",
                         "DC removal, decimation per lane",
                         "detector: floor + 2.5 dB, narrowband line >= 10 dB,",
                         "  lane 1 sustained 5 ms rule  ->  ACTIVE / idle",
                         "module holds (H/U) and dashboard locks (PIN)",
                         "status thread: modules, gains, df_active (1 s)",
                         "activity CSV (results/activity_*.csv)"], 14)
box(ux + 14, my + 300, mw2 - 28, 86, DFC, "#FFFFFF", rx=8, sw=1.5)
text(ux + 28, my + 320, "pause_mon(): park 4 scan + 4 stream threads, stop streams", 13.5, DFC, "start", 700)
text(ux + 28, my + 344, "resume_mon(): restart streams, retune every lane", 13.5, DFC, "start", 700)
text(ux + 28, my + 368, "parked threads keep their tick fresh (watchdog safe)", 13.5, DFC, "start")

# DfLink
lx = ux + mw2 + 30
lw = uw - mw2 - 30
box(lx, my, lw, 120, DFC, DFC_F, rx=12)
text(lx + 20, my + 26, "DfLink  (src/dflink/df_link.cpp)", 18, DFC, "start", 700)
lines(lx + 20, my + 56, ["df::Radio on top of the core's radio: first DF use ->",
                         "pause_mon + df_enter; DF idle -> df_exit + resume_mon;",
                         "retunes itself when the CF is unchanged after MON"], 13.5)
# DF scheduler
fy = my + 140
box(lx, fy, lw, 260, DFC, DFC_F, rx=12)
text(lx + 20, fy + 26, "DF Freq Scheduler  (a thread)", 18, DFC, "start", 700)
lines(lx + 20, fy + 58, ["requests: CF, SRC, velocity (m/s); same CF = one slot;",
                         "  up to 4 frequencies per cycle, 10 cycles per request",
                         "CYCLE (AoA guide rules 1-6):",
                         "  CycleStart -> 3 scan frames interleaved over the CFs",
                         "  -> P3 per CF -> track each ID ONCE (S1s first)",
                         "P1 defaults: BW 5 MHz, gain 30 dB, threshold 10 dB",
                         "scan 262144 / track 65536 samples per antenna",
                         "timeouts: P3 10 s, P4 5 s; on_activity -> DfLink",
                         "file: DF/src/df_scheduler.cpp"], 13)
arrow([(lx + lw / 2, fy), (lx + lw / 2, my + 120)], DFC, 2.5)
arrow([(lx, my + 100), (ux + mw2, my + 100)], DFC, 2.5)
text(ux + mw2 - 12, my + 84, "pause / resume", 12.5, DFC, "end", 700)
arrow([(lx + lw / 2 + 120, my), (lx + lw / 2 + 120, uy + uh)], DFC, 2.5)
text(lx + lw / 2 + 130, my - 22, "df_tune / df_capture", 12.5, DFC, "start", 700)
arrow([(ux + 200, my), (ux + 200, uy + uh)], MON, 2.5, both=True)
text(ux + 210, my - 22, "tune / gain / IQ", 12.5, MON, "start", 700)

# ports strip inside the core (bottom)
py_ = top + 1000
for i, (p, s, col) in enumerate((("5301", "lane 0 buffer", MON), ("5302", "lane 1 buffer", MON), ("5303", "lane 3 buffer", MON),
                                 ("5304", "lane 2 buffer", MON), ("5802", "AoA", AOA), ("5310", "feed + control", UI),
                                 ("5803", "DF results (sub)", DFC), ("5801", "DF requests", DFC))):
    bx = cx0 + 22 + i * 133
    box(bx, py_ - 26, 125, 52, col, "#FFFFFF", rx=8, sw=2)
    text(bx + 62, py_ - 8, p, 16, col, weight=700)
    text(bx + 62, py_ + 12, s, 11.5, MUTED)
arrow([(ux + 280, my + 400), (ux + 280, py_ - 30)], MON, 2.5)
text(ux + 290, my + 418, "serves 5301-5304 (IQ + CF per look) and 5310", 12.5, MON, "start", 700)
arrow([(lx + lw / 2, fy + 260), (lx + lw / 2, py_ - 30)], DFC, 2.5)
text(lx + lw / 2 + 10, fy + 278, "serves 5801, 5802, 5803", 12.5, DFC, "start", 700)

# radio <-> core
arrow([(660, top + 200), (ux - 4, uy + 150)], HW, 3.5, both=True)
label(700, top + 145, "1 GbE", HW, 14)

# --- modules column ----------------------------------------------------------------------------------------------------
mx = 1930
box(mx, top - 20, 830, 1080, MOD, "#FBFEFC", rx=18, sw=2.5)
text(mx + 415, top + 12, "Modules (separate programs; no UHD inside; read their lane's buffer)", 19, MOD, weight=700)
mods = [
    ("Lane 0", "5301", "drone  -  rf_monitor_gui (ImGui)", ["Wi-Fi 2.4/5 GHz, LoRa, DJI DroneID, BLE/Zigbee", "1 MS/s in the 1 GbE IMSI test (BLE needs 8/20);",
                                                         "BLE: 13 devices / 188 packets at 55 dB gain"], OK),
    ("Lane 1", "5302", "terrestrial  -  Ingest -> bridge -> decoders -> terr_ui", ["DMR, NXDN, NXDN48, P25, TETRA, D-STAR, X2-TDMA,",
                                                                               "ProVoice; 200 kS/s; ZMQ PUB 5560 / REP 5561",
                                                                               "DMR decoded live; holds active bands"], OK),
    ("Lane 1", "5302", "air_maritime  -  Ingest -> decoders -> air_ui (map)", ["AIS 162 MHz (200 kS/s), ADS-B 1090 (2 MS/s)",
                                                                             "ZMQ PUB 5565 / REP 5566; holds on decoded targets",
                                                                             "live AIS / ADS-B not seen yet"], OPEN),
    ("Lane 1", "5302", "gnss  -  gnss_desktop (Qt6)", ["module kept and connected; GNSS bands NOT scanned",
                                                    "(user 2026-11-26: lane 1 = terrestrial + air-maritime only)",
                                                    "a GNSS hold is refused"], OPEN),
    ("Lane 2", "5304", "(no module)", ["core detector only: L, S, C radar bands", "", ""], OK),
    ("Lane 3", "5303", "imsi  -  cellular: buffer_streamer -> list_monitor", ["GSM (gr-gsm) / LTE (LTESniffer, exact rate resampling)",
                                                                              "20 MS/s: GSM 78 + LTE 875-2144 MHz decode (15 MHz cells too)",
                                                                              "module holds each GSM / LTE channel, dwell 40 s"], OK),
]
for i, (lane, port, name, rows, st) in enumerate(mods):
    yy = top + 40 + i * 165
    box(mx + 20, yy, 790, 150, MOD, MOD_F, rx=10)
    chw = chip(mx + 34, yy + 26, lane, MOD, "#FFFFFF", 14)
    text(mx + 34 + chw + 14, yy + 26, name, 16, MOD, "start", 700)
    lines(mx + 34, yy + 60, rows, 13.5)
    a(f'<circle cx="{mx + 790}" cy="{yy + 22}" r="8" fill="{st}"/>')
    arrow([(cx1 + 2, yy + 75), (mx + 18, yy + 75)], MOD, 2.2, both=True)
    label((cx1 + mx) / 2, yy + 58, port, MOD, 13)

# --- bottom row: AoA bridge (under 5802), dashboard (under 5310 / 5803 / 5801), supervisor + tools ----------------------
pxs = {p: cx0 + 22 + i * 133 + 62 for i, p in enumerate(("5301", "5302", "5303", "5304", "5802", "5310", "5803", "5801"))}
by = top + 1160
ax = 40
box(ax, by, 1020, 340, AOA, AOA_F, rx=16, sw=2.5)
text(ax + 20, by + 30, "aoa_bridge  (AOA/aoa_bridge, separate process)", 21, AOA, "start", 700)
lines(ax + 20, by + 66, ["client of 5802 (our packets); waits for / reconnects to the core",
                         "CycleStart -> startCycle();   P2 frames 1-3 -> scanPacket()",
                         "after frame 3 -> P3 (source numbers);   P4 null -> trackPacket()",
                         "  -> the same P4 with AZ / EL (NaN if not found), no IQ back",
                         "packet time = the radio time stamp;  lane -> antenna map (config)",
                         "PHASE CALIBRATION (over the air): CAL / VERIFY / cabling finder, port 5805",
                         "  corrects the IQ before their logic; no angles until calibrated"], 14)
box(ax + 20, by + 226, 980, 96, AOA, "#FFFFFF", rx=10)
text(ax + 40, by + 252, "AoA team's logic (AOA/original, unchanged): DfScanTrack + DfMusic", 15, AOA, "start", 700)
text(ax + 40, by + 284, "MUSIC on 3-4 antennas, AR 9.9 deg, IDs S1..Sn per frequency and cycle, sector search by elevation", 13.5,
     INK, "start")
text(ax + 40, by + 306, "angles: az 0-360 clockwise from antenna 0, el 90 = horizon, 180 = up", 13.5, INK, "start")
arrow([(pxs["5802"], py_ + 28), (pxs["5802"], top + 1105), (ax + 640, top + 1105), (ax + 640, by - 2)], AOA, 3, both=True)
label(ax + 800, top + 1105, "CycleStart, P2, P4 null  /  P3, P4 with AZ-EL", AOA, 13.5)

dx0 = 1100
box(dx0, by, 780, 340, UI, UI_F, rx=16, sw=2.5)
text(dx0 + 20, by + 30, "mon_dashboard  (Qt5)", 21, UI, "start", 700)
lines(dx0 + 20, by + 62, ["4 lane cards from the feed (JSON lines):",
                          "  spectrum, bands (peak/floor/ACTIVE/age/gain),",
                          "  modules sent/drops, RX gain + Auto, band Lock",
                          "activity log of ACTIVE detections"], 13.5)
box(dx0 + 16, by + 156, 748, 168, DFC, "#FFFFFF", rx=10)
text(dx0 + 32, by + 180, "DF panel  (src/dash/df_panel.cpp)", 16, DFC, "start", 700)
lines(dx0 + 32, by + 210, ["results from 5803: CF, SRC, source, AZ, EL, velocity, req_id, age + DF log",
                           "operator: CF + velocity -> Request DF / Stop DF (request to 5801, SRC 0)",
                           "\"Monitoring PAUSED: DF has the radio\" from df_active in the core status",
                           "options: --df-sub-port, --df-module-port, --df-request MHz"], 13.5)
arrow([(pxs["5310"], py_ + 28), (pxs["5310"], by - 2)], UI, 2.8, both=True)
label(pxs["5310"] - 8, top + 1105, "feed / control", UI, 12.5, "end")
arrow([(pxs["5803"], py_ + 28), (pxs["5803"], by + 154)], DFC, 2.8)
label(pxs["5803"] + 8, top + 1085, "results", DFC, 12.5, "start")
arrow([(pxs["5801"], by + 154), (pxs["5801"], py_ + 28)], DFC, 2.8)
label(pxs["5801"] + 8, top + 1125, "operator request", DFC, 12.5, "start")
# modules -> 5801 (DF requests on detection: mechanism ready, spec open)
arrow([(mx + 18, py_), (pxs["5801"] + 64, py_)], OPEN, 2.5, dash="7 5")
text(mx + 30, top + 1040, "<- modules ask for DF on 5801 when they detect something (which module / detection: spec open)", 13,
     OPEN, "start", 700)

sx = 1920
box(sx, by, 840, 160, SUP, SUP_F, rx=16, sw=2.5)
text(sx + 20, by + 30, "mon_supervisor  (watchdog)", 19, SUP, "start", 700)
lines(sx + 20, by + 64, ["starts and restarts mon_scheduler + mon_dashboard; reads [hb] every 5 s",
                         "stall 20 s or exit 3 -> SIGTERM, restart after 2-10 s back-off",
                         "a DF pause is not a stall: parked threads keep their tick fresh"], 13.5)
box(sx, by + 180, 840, 160, SUP, SUP_F, rx=16, sw=2)
text(sx + 20, by + 210, "Test / helper tools", 19, SUP, "start", 700)
lines(sx + 20, by + 244, ["df_send_request.py: a module's DF request (CF, SRC, velocity)",
                          "df_listen.py: prints / records any DF port",
                          "mon_scheduler_testradio: the core on a TEST RADIO (tests only)"], 13.5)

Y = by + 390

# =====================================================================================================================
# C. MON <-> DF switch
# =====================================================================================================================
section(Y, "MONITORING <-> DF SWITCH", "user decision: DF inside the core, monitoring STOPS while DF is active")
steps = [
    ("1", "DF needs the radio", "requests active + AoA connected", DFC),
    ("2", "pause_mon()", "4 scan + 4 stream threads park", MON),
    ("3", "streams stop", "STOP_CONTINUOUS on S0-S3", MON),
    ("4", "df_enter()", "drain, save gains, shared LO, DDC 0 Hz", DFC),
    ("5", "DF cycles", "df_tune + df_capture (timed)", DFC),
    ("6", "df_exit()", "own LOs, MON rates + gains back", DFC),
    ("7", "resume_mon()", "timed stream start, every lane retunes", MON),
]
sy = Y + 70
bw, gap = 360, 30
for i, (n, t, s, col) in enumerate(steps):
    bx = 40 + i * (bw + gap) if i < 4 else 40 + (i - 4) * (bw + gap) + (bw + gap) * 0.5
    yy = sy if i < 4 else sy + 150
    box(bx, yy, bw, 110, col, MON_F if col == MON else DFC_F, rx=12)
    a(f'<circle cx="{bx + 32}" cy="{yy + 36}" r="20" fill="{col}"/>')
    text(bx + 32, yy + 37, n, 18, "#FFFFFF", weight=700)
    text(bx + 64, yy + 36, t, 19, col, "start", 700)
    text(bx + 22, yy + 78, s, 14, INK, "start")
    if i < 3:
        arrow([(bx + bw + 2, yy + 55), (bx + bw + gap - 4, yy + 55)], LINE, 3)
    if 4 <= i < 6:
        arrow([(bx + bw + 2, yy + 55), (bx + bw + gap - 4, yy + 55)], LINE, 3)
arrow([(40 + 3 * (bw + gap) + bw / 2, sy + 110), (40 + 3 * (bw + gap) + bw / 2, sy + 130), (40 + (bw + gap) * 0.5 + bw / 2, sy + 130),
       (40 + (bw + gap) * 0.5 + bw / 2, sy + 148)], LINE, 3)
nx = 1610
box(nx, sy, W - 40 - nx, 260, LINE, "#FFFFFF", rx=12, sw=1.5)
text(nx + 20, sy + 28, "Rules kept from the hardware work", 17, INK, "start", 700)
lines(nx + 20, sy + 62, ["never a command time on a DDC (wedges the X310 after ~72)",
                         "LO routing only while nothing streams (untimed)",
                         "one radio lock for every control command (both boards share LOs)",
                         "a DF burst must start exactly at its time and be complete, else refused",
                         "stop with SIGTERM only - SIGKILL while streaming wedges the X310",
                         "same CF after a MON interval: DfLink retunes (LOs moved)"], 14)
Y = sy + 300

# =====================================================================================================================
# D. DF cycle
# =====================================================================================================================
section(Y, "ONE DF CYCLE", "AoA team's guide (SCHEDULER_INTEGRATION.md) rules 1-6; two frequencies F1, F2 as an example")
cy = Y + 70
cells = [("CycleStart", "-> AoA: clear IDs", AOA), ("F1 frame 1", "P2 -> AoA", DFC), ("F2 frame 1", "P2", DFC),
         ("F1 frame 2", "P2", DFC), ("F2 frame 2", "P2", DFC), ("F1 frame 3", "P2 -> P3(F1)", DFC), ("F2 frame 3", "P2 -> P3(F2)", DFC),
         ("track S1@F1", "P4 null -> AZ/EL", AOA), ("track S1@F2", "P4 -> AZ/EL", AOA), ("track S2@F1", "P4 -> AZ/EL", AOA),
         ("results", "modules + sub + UI", UI)]
cw = (W - 80 - 10 * 14) / 11
for i, (t, s, col) in enumerate(cells):
    bx = 40 + i * (cw + 14)
    box(bx, cy, cw, 96, col, "#FFFFFF", rx=10)
    text(bx + cw / 2, cy + 32, t, 15.5, col, weight=700)
    text(bx + cw / 2, cy + 64, s, 12.5, INK)
    if i < len(cells) - 1:
        arrow([(bx + cw + 1, cy + 48), (bx + cw + 12, cy + 48)], LINE, 2.5)
text(40, cy + 130, "scan period: exactly 3 P2 per frequency, frames evenly spaced; the radio is retuned only when the CF changes.   "
     "track period: each ID once, rank by rank (all S1s, then S2s).   Next cycle starts fresh.", 15, MUTED, "start")
text(40, cy + 156, "Packets (DF_design/packets_v0.md): 32-byte header 'DFPK' + payload; 0x01 module request (CF, SRC, velocity), "
     "0x12 P2 (IQ), 0x13 P3 (sources), 0x14 P4 (AZ/EL, NaN = null), 0x15 CycleStart.", 15, MUTED, "start")
Y = cy + 200

# =====================================================================================================================
# E. Lane table
# =====================================================================================================================
section(Y, "LANES", "plan as the core announces it on the feed (with runtime/air_gain.csv), 10 ms switch per look")
cols = [("Lane", 90), ("Port", 120), ("Radio stream", 200), ("To module", 200), ("Looks / frame", 220), ("Bands", 980),
        ("Gain", 200), ("Module(s)", 670)]
rows = [
    ["0", "A/RX1", "S2: 1 MS/s (20 on 10 GbE)", "1 MS/s", "70 / 20.4 s", "31: Wi-Fi 2.4 + 5.2 + 5.8, Wi-Fi ch 1-13 / 36-165, LoRa, DroneID, 433, FPV, video",
     "25 / 55 dB", "drone (rf_monitor_gui)"],
    ["1", "A/RX2", "S1: 2 MS/s", "200 kS/s, 2 MS/s", "80 / 152.8 s", "10: D-STAR, TETRA, DMR, P25, NXDN, NXDN48, X2-TDMA, ProVoice, AIS, ADS-B (no GNSS)",
     "10 / 30 / 35 dB", "terrestrial, air_maritime, gnss"],
    ["2", "B/RX1", "S0: 1 MS/s", "1 MS/s", "5 / 0.8 s", "5: L 1200-1400, S 2700-3100, S 3000-3500, C 5140-5900, C 5400-5900", "25 dB",
     "(core detector only)"],
    ["3", "B/RX2", "S3: 20 MS/s", "20 MS/s", "16 / 0.32 s", "16: LTE 875-2362 MHz, GSM 945.8-950.6 MHz (module holds each, 40 s)",
     "25 dB", "imsi (cellular: list_monitor + decoders)"],
    ["DF", "all 4", "S0-S3 bursts", "P2 / P4 to AoA", "per request", "any CF 10 MHz - 6 GHz (AoA array: 3-6 GHz); 4 lanes coherent, shared LO",
     "30 dB (P1)", "AoA via aoa_bridge"],
]
Y = table(40, Y + 50, cols, rows, MON_F, MON, 38, 14.5, {(4, 0): DFC}) + 40

# =====================================================================================================================
# F. Ports table
# =====================================================================================================================
section(Y, "PORTS AND MESSAGES", "all on 127.0.0.1")
cols = [("Port", 130), ("Server", 260), ("Clients", 420), ("Into the server", 820), ("Out of the server", 1050)]
rows = [
    ["5301-5304", "core (lanes 0-3)", "the lane's module(s)", "MODH name, R = ready credit, H CF ms = hold, U = release",
     "MONS hello, MONB entries: IQ + CF per look (<= 250 ms), drops counted"],
    ["5310", "core", "mon_dashboard", "GAIN lane dB | GAIN lane AUTO | PIN lane band | UNPIN lane", "JSON lines: hello, plan, look (spectrum), modules, status (+ df_active)"],
    ["5801", "DF scheduler (in core)", "modules, dashboard DF panel, df_send_request", "0x01 module request (CF, SRC, velocity)",
     "0x14 P4 with AZ/EL for its own request (no IQ)"],
    ["5802", "DF scheduler (in core)", "aoa_bridge (one AoA at a time)", "0x13 P3 (sources), 0x14 P4 with AZ/EL",
     "0x15 CycleStart, 0x12 P2 (IQ, frames 1-3), 0x14 P4 AZ/EL null (IQ)"],
    ["5803", "DF scheduler (in core)", "dashboard DF panel, any listener", "nothing", "every 0x14 P4 with AZ/EL (no IQ)"],
    ["5805", "aoa_bridge", "tools/aoa_calibrate.py", "CAL az el cf | VERIFY az el cf | STATUS | CLEAR",
     "RESULT / VERIFY / CABLING lines; results/aoa_cal_*.txt"],
    ["5560 / 5561", "terrestrial module", "terr_ui", "REP commands", "ZMQ PUB results, spectra, recordings, TETRA events"],
    ["5565 / 5566", "air_maritime module", "air_ui", "REP commands", "ZMQ PUB AIS / ADS-B targets"],
]
Y = table(40, Y + 50, cols, rows, UI_F, UI, 38, 14.5) + 40

# =====================================================================================================================
# G. Status
# =====================================================================================================================
section(Y, "STATUS ON 2026-11-26")
sy = Y + 50
cw3 = (W - 80 - 40) / 3
for i, (title, col, fill, items) in enumerate((
        ("Verified on the X310", OK, HW_F,
         ["core: 4 single-lane streams, 24 MS/s, 0 overflows", "DF inside the core: hardware tests I1-I5 passed",
          "lane 3 IMSI: GSM 78 + 5 LTE cells decode, 40 s dwell", "lane 1 DMR live; lane 0 BLE at 20 MS/s (11-05)",
          "module buffers 0 drops; holds + locks work"]),
        ("Tested without hardware (DF + AoA)", TST, MON_F,
         ["10 integration tests: core code on a strict TEST RADIO", "monitoring stops during DF, resumes after",
          "OTA phase calibration, VERIFY, cabling finder", "calibrate + accuracy tools end to end through the core",
          "deliberate breaks caught (7 DF + 5 calibration)"]),
        ("Open", OPEN, DFC_F,
         ["calibrate + VERIFY + I6 accuracy with a real transmitter", "antennas: same 4 inputs for MON + DF, or an RF switch?",
          "module DF triggers (which module, which detection)", "10 GbE: lane 0 back to 20 MS/s, lane 3 25 MS/s",
          "AIS / ADS-B / 6 terrestrial protocols live"]))):
    bx = 40 + i * (cw3 + 20)
    box(bx, sy, cw3, 230, col, fill, rx=14, sw=2)
    text(bx + 20, sy + 30, title, 18, col, "start", 700)
    lines(bx + 24, sy + 70, ["- " + t for t in items], 14.5)
H = sy + 270

defs = "".join(
    f'<marker id="{m}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
    f'<path d="M0,0 L10,5 L0,10 z" fill="{c}"/></marker>'
    f'<marker id="{m}s" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
    f'<path d="M0,0 L10,5 L0,10 z" fill="{c}"/></marker>' for c, m in MARKERS.items())
svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="{FONT}">'
       f'<defs>{defs}</defs><rect width="{W}" height="{H}" fill="#FFFFFF"/>' + "".join(body) + "</svg>")
here = os.path.dirname(os.path.abspath(__file__))
open(os.path.join(here, "main_app_block_diagram.svg"), "w").write(svg)
html = ('<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>Main application block diagram</title><style>body{margin:0;background:#fff}svg{width:100%;height:auto;display:block}</style>'
        '</head><body>' + svg.replace(f'width="{W}" height="{H}" ', '') + '</body></html>')
open(os.path.join(here, "main_app_block_diagram.html"), "w").write(html)
print(W, H)

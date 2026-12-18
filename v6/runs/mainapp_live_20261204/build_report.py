#!/usr/bin/env python3
"""Builds report.html for the 2026-12-04 MAIN_APP_V6 live run from the run folder (screenshots, summary.json, minute.csv)."""
import base64, csv, html, io, json, os
from PIL import Image

R = os.path.dirname(os.path.abspath(__file__))
S = json.load(open(os.path.join(R, "summary.json")))


def img(path, width=1400, q=74):
    im = Image.open(path).convert("RGB")
    if im.width > width:
        im = im.resize((width, round(im.height * width / im.width)))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=q, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()


def fig(path, cap, alt):
    return ('<figure><img src="%s" alt="%s" loading="lazy"><figcaption>%s</figcaption></figure>'
            % (img(path), html.escape(alt), cap))


# ---- overflow per minute chart (inline SVG, one series, theme tokens)
rows = [r for r in csv.DictReader(open(os.path.join(R, "minute.csv"))) if r["ovf"] != ""]
W, H, L, B, T = 760, 220, 44, 30, 14
vals = [int(r["ovf"]) for r in rows]
ymax = 70
bw = (W - L - 8) / len(vals)
bars = "".join('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="1.5" class="bar"><title>minute %s: %d overflows</title></rect>'
               % (L + i * bw + 1, H - B - v / ymax * (H - B - T), bw - 2, v / ymax * (H - B - T), rows[i]["min"], v)
               for i, v in enumerate(vals))
grid = "".join('<line x1="%d" x2="%d" y1="%.1f" y2="%.1f" class="grid"/><text x="%d" y="%.1f" class="ax" text-anchor="end">%d</text>'
               % (L, W - 8, H - B - g / ymax * (H - B - T), H - B - g / ymax * (H - B - T), L - 6, H - B - g / ymax * (H - B - T) + 4, g)
               for g in range(0, ymax + 1, 10))
xt = "".join('<text x="%.1f" y="%d" class="ax" text-anchor="middle">%d</text>' % (L + (m + 0.5) * bw, H - B + 16, m)
             for m in range(0, len(vals), 5))
mean = sum(vals) / len(vals)
my = H - B - mean / ymax * (H - B - T)
chart = ('<svg viewBox="0 0 %d %d" role="img" aria-label="Core overflows per minute: %.0f per minute on average over %d minutes, never below %d">'
         '%s%s<line x1="%d" x2="%d" y1="%.1f" y2="%.1f" class="mean"/><text x="%d" y="%.1f" class="ax meanl" text-anchor="end">mean %.1f / min</text>'
         '%s<text x="%d" y="%d" class="ax" text-anchor="middle">minutes since the core started (10:17:10)</text></svg>'
         % (W, H, mean, len(vals), min(vals), grid, bars, L, W - 8, my, my, W - 10, my - 5, mean, xt, (W + L) // 2, H - 2))

shot = lambda n: os.path.join(R, "shots", n)
F = {
    "start": fig(shot("101749_mainui.png"), "10:17:49, first minute. Operations tab inside the main UI. The console's own module table "
                 "already says <b>Cellular / IMSI: partly: missing imsi_dashboard</b> (finding F5). The dark-green OK / running texts are "
                 "almost unreadable on the main UI's dark theme (F6).", "Operations console in the main UI at the start"),
    "grc0": fig(shot("101749_grc.png"), "10:17:49, GRC GUI (v6 4-lane operator) at its default 706 x 478 size: lane rows, links 41 % / 37 %, "
                "start proofs PASS, and the LO / BW alerts it raises in MON mode (F6).", "GRC GUI at the start"),
    "dash": fig(shot("102811_dash.png"), "10:28:11, MON dashboard on the live feed at the main UI's tab size (1682 x 1003): all four lanes, DF and "
                "the activity log fit with no scrolling. Lane 3 (cellular) shows no spectrum: no channel 0 samples at 2362.5 MHz (F2).",
                "MON dashboard live"),
    "drone_err": fig(shot("102811_mainui.png"), "10:28:11, Drone tab: the warnings explained in F3 (data folder of another PC, ML worker cannot "
                     "start) and F2 / F1 (receiver overflows and empty captures).", "Drone tab with warnings"),
    "grc_l3": fig(shot("103833_grc.png"), "10:38:33, GRC GUI: lane 3 held on 2347.5 MHz by the IMSI module with every channel closed "
                  "(open 0,0,0,0) and 0.00 Gb/s: the module receives nothing for that EARFCN (F2).", "GRC GUI lane 3 closed"),
    "terr": fig(shot("104353_mainui.png"), "10:43:53, Terrestrial tab: decoder RUNNING, 17,846 messages, no sequence gaps, but every band idle at "
                "-120 dBFS and the DMR message counter frozen at 317: only 12 of 1,468 lane 1 looks carried samples in the whole run (F2).",
                "Terrestrial console"),
    "imsi": fig(shot("104854_mainui.png"), "10:48:54, Cellular / IMSI tab (dashboard started by hand at 10:19, F5): scanning, every "
                "channel NO DATA; LTE 40 / 39125 shows -3231.1 dBm (F2).", "IMSI dashboard"),
    "drone_det": fig(shot("105415_mainui.png"), "10:54:15, Drone tab, history: <b>DJI OcuSync 1/2, O3 or O4, 5 GHz video link, first seen "
                     "10:49:28, 45 s, Gone</b>. Matched to the core's own looks in section 4.", "Drone detection in the history"),
    "user": fig("/tmp/claude-1000/-home-avgarde-imsi-2-MyAV/cf5f0b90-f12a-443f-a035-f3d5cb2f5258/images/6.png",
                "~11:06, the operator's screenshot: the advisory for the 10:49:28 drone, and the drone module could not write "
                "its detection, track or carrier-offset log (F3). Receiver overflows in 9 visits, 324 empty captures.",
                "Operator's screenshot of the drone tab"),
}

lanes = S["lanes"]


def pct(a, b):
    return "%.1f %%" % (100.0 * a / b) if b else "—"


lane_rows = [
    ("0", "Drone", "A / RX1, link A", "80 MHz (20 MS/s)", "578.0 M / 854.4 GB", "<span class='bad'>3 seq gaps</span>",
     lanes["0"]["looks"], lanes["0"]["with_samples"], S["core"]["ovf_by_stream"].get("0", 0), "drone 324 / 0"),
    ("1", "Terrestrial + air", "A / RX2, link B", "0.8 MHz (200 kS/s)", "0.24 M / 0.35 GB", "<span class='bad'>1 dead (gate_closed), 1 proof fail, auto-restart</span>",
     lanes["1"]["looks"], lanes["1"]["with_samples"], S["core"]["ovf_by_stream"].get("1", 0), "terrestrial 376 / 0, air 376 / 0"),
    ("2", "Radar", "B / RX1, link A", "4 MHz (1 MS/s)", "0.05 M / 0.08 GB", "<span class='ok'>PASS</span>",
     lanes["2"]["looks"], lanes["2"]["with_samples"], S["core"]["ovf_by_stream"].get("2", 0), "no module"),
    ("3", "Cellular / IMSI", "B / RX2, link B", "80 MHz (20 MS/s)", "1101.4 M / 1628.0 GB", "<span class='ok'>PASS</span>",
     lanes["3"]["looks"], lanes["3"]["with_samples"], S["core"]["ovf_by_stream"].get("3", 0), "cellular 52 / 0"),
]
lane_html = "".join(
    "<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td class='n'>%s</td><td>%s</td><td class='n'>%d</td><td class='n'>%d (%s)</td>"
    "<td class='n'>%d</td><td>%s</td></tr>" % (l, m, p, bw, w, h, lk, ws, pct(ws, lk), o, mo)
    for l, m, p, bw, w, h, lk, ws, o, mo in lane_rows)

RERUN = open(os.path.join(R, "rerun_commands.txt")).read()

page = open(os.path.join(R, "report_template.html")).read()
for k, v in {"CHART": chart, "LANES": lane_html, "RERUN": html.escape(RERUN),
             "OVF_TOTAL": str(S["overflows_last"]), "OVF_MEAN": "%.1f" % mean, "MINUTES": str(S["minutes"]),
             "ACTIVE": str(S["core"]["ACTIVE"]), "OPEN": str(S["core"]["OPEN_no_samples"])}.items():
    page = page.replace("{{%s}}" % k, v)
for k, v in F.items():
    page = page.replace("{{F_%s}}" % k, v)
open(os.path.join(R, "report.html"), "w").write(page)
print("report.html", os.path.getsize(os.path.join(R, "report.html")) // 1024, "kB")

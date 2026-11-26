#!/usr/bin/env python3
"""build_quad_v6_operator.py -- generates quad_v6_operator.grc, the v6 operator window for 4 lanes on 2 links (2026-11-25).

For rx_channelize_v6 on the NI 2945 (two TwinRX: lanes 0,1 on Radio_0, lanes 2,3 on Radio_1) with two 10 GbE links
(host --addr + --addr2). 4 lanes x 4 channels (1:4 PFB per lane); ONE channel viewer (lane + channel selectable).
The 2-lane window (build_chan4_v6_operator.py -> chan4_v6_operator.grc) is untouched; this one reuses its patterns
and its channel source block (v6_chan_src_epy.py, read unchanged). Block templates come from
v5/grc/chan16_v5_operator_indiv.grc (saved by HemP in system GRC 3.10.12).
Run with the SYSTEM python (GR 3.10.12), no conda:
    /usr/bin/python3 v6/grc/build_quad_v6_operator.py
    /usr/bin/grcc v6/grc/quad_v6_operator.grc -o v6/grc
"""
import copy, os, yaml

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
T5 = yaml.safe_load(open(os.path.join(ROOT, "v5", "grc", "chan16_v5_operator_indiv.grc")))
EPY_LINK = open(os.path.join(HERE, "v6_link4_epy.py")).read()
EPY_SRC = open(os.path.join(HERE, "v6_chan_src_epy.py")).read()
NL = 4


def tmpl(bid):
    for b in T5["blocks"]:
        if b["id"] == bid:
            return copy.deepcopy(b)
    raise KeyError(bid)


STATES = {"bus_sink": False, "bus_source": False, "bus_structure": None, "rotation": 0, "state": "enabled"}
blocks, conns = [], []


def add(name, bid, params, xy, base=None):
    b = base if base is not None else {"name": name, "id": bid, "parameters": {}, "states": dict(STATES)}
    b["name"] = name; b["id"] = bid
    b["parameters"].update({k: str(v) for k, v in params.items()})
    b["states"] = dict(STATES); b["states"]["coordinate"] = [float(xy[0]), float(xy[1])]
    blocks.append(b)


def conn(a, ap, b, bp):
    conns.append([a, str(ap), b, str(bp)])


opt = copy.deepcopy(T5["options"])
opt["parameters"].update({
    "id": "quad_v6_operator", "title": "v6 operator -- 1:4 PFB x 4 lanes, 2 links (rx_channelize_v6)",
    "description": "v6 operator window, 4 lanes / 2 x 10 GbE: status per lane, link load, start proof, controls, one channel viewer",
    "author": "Avgarde Systems", "window_size": "1800,1050",
    "comment": ("v6 4-LANE OPERATOR WINDOW (GR 3.10.12, system python, no conda). README_quad.md.\n"
                "1. host FIRST (terminal 1, rfnoc3 env):\n"
                "   ./v6/host/rx_channelize_v6 --lanes 0,1,2,3 --addr 192.168.40.2 --addr2 192.168.30.2 --bw 1e6 ...\n"
                "2. GUI (terminal 2, NO conda):\n"
                "   /usr/bin/python3 v6/grc/quad_v6_operator.py --lanes 0,1,2,3 --lo-mhz <host --freq/1e6> --bw-msps <host --bw/1e6>\n"
                "   MON host (--mode mon) -> add --mode mon here; per-lane start values as comma lists in --lanes order.\n"
                "   Tick 'View' to see the selected channel's samples (the host then sends that channel: leave OFF in throughput tests).\n"
                "Channels per lane: ch0 = LO, ch1 = LO + BW/4, ch2 = LO +/- BW/2 (band edge), ch3 = LO - BW/4; "
                "each channel BW/4 wide, sampled at BW/2.")})

# ------------------------------------------------------------------ command-line parameters
y = 20
for nm, lab, typ, v in [("meta", "host metadata (S/T/G/E lines)", "str", "tcp://127.0.0.1:5591"),
                        ("ctl", "host control", "str", "tcp://127.0.0.1:5590"),
                        ("zhost", "host of the channel streams", "str", "127.0.0.1"),
                        ("zbase", "first channel port (--zbase)", "intx", "5600"),
                        ("zfmt", "channel sample format (--zfmt)", "str", "fc32"),
                        ("lanes", "lanes the host runs (= host --lanes)", "str", "0,1,2,3"),
                        ("mode", "host mode: df or mon (--mode)", "str", "df"),
                        ("lo_mhz", "start LO MHz (= host --freq; MON: list in --lanes order)", "str", "446.10625"),
                        ("bw_msps", "start BW MS/s (= host --bw; MON: list in --lanes order)", "str", "1.0"),
                        ("gain_db", "start gain dB (= host --gain)", "str", "30"),
                        ("thr_db", "start threshold dB (= host --thr-db)", "str", "9"),
                        ("max_rate", "GUI channel rate cap S/s", "str", "4e6")]:
    add(nm, "parameter", {"label": lab, "type": typ, "value": v, "short_id": "", "hide": "none"}, (20, y)); y += 80

# start values: one value = every lane, a list = one per lane in --lanes order (like the host's --freq / --bw)
add("lane_list", "variable", {"value": "[int(x) for x in str(lanes).replace(' ', '').split(',') if x.strip() in ('0', '1', '2', '3')]",
    "comment": "lanes the host runs, in --lanes order"}, (240, 1000))
add("start_lo", "variable", {"value": "[float(x) for x in str(lo_mhz).split(',')]"}, (240, 1080))
add("start_bw", "variable", {"value": "[float(x) for x in str(bw_msps).split(',')]"}, (240, 1160))


def per_lane(lst, l):
    return "%s[lane_list.index(%d)] if (%d in lane_list and len(%s) == len(lane_list)) else %s[0]" % (lst, l, l, lst, lst)


# ------------------------------------------------------------------ status lines (full width)
lbl = tmpl("variable_qtgui_label")
ROWS = [("st%d" % l, "status_lane", str(l), "Lane %d:" % l, "'waiting for the host...'") for l in range(NL)] + [
    ("lk", "links_line", "", "Links:", "''"), ("sp", "start_line", "", "Start:", "''"),
    ("al", "alerts", "", "Alerts:", "''"), ("ev", "last_msg", "", "Last:", "''")]
for r, (nm, fn, args, lab, init) in enumerate(ROWS):
    add(nm, "variable_function_probe", {"block_id": "v6link", "function_name": fn, "function_args": args,
        "poll_rate": "4", "value": init}, (440, 20 + 90 * r))
    add("lbl_" + nm, "variable_qtgui_label", {"label": lab, "type": "string", "value": nm, "formatter": "None",
        "gui_hint": "%d,0,1,8" % r}, (640, 20 + 90 * r), copy.deepcopy(lbl))
R = len(ROWS)                                                    # (captions end with ':' -- the label template adds no gap)                                                    # 8: viewer line

# ------------------------------------------------------------------ the one channel viewer: line + lane / channel / View
add("pl", "variable_function_probe", {"block_id": "src", "function_name": "line", "function_args": "",
    "poll_rate": "2", "value": "''"}, (440, 20 + 90 * R))
add("lbl_pl", "variable_qtgui_label", {"label": "Viewer:", "type": "string", "value": "pl", "formatter": "None",
    "gui_hint": "%d,0,1,8" % R}, (640, 20 + 90 * R), copy.deepcopy(lbl))
CHL = ["ch0 centre", "ch1 +BW/4", "ch2 band edge", "ch3 -BW/4"]
p = {"label": "Viewer lane", "type": "int", "value": "lane_list[0] if lane_list else 0", "num_opts": "4",
     "widget": "radio_buttons", "orient": "Qt.QHBoxLayout", "gui_hint": "%d,0,1,3" % (R + 1)}
for k in range(4):
    p["option%d" % k] = str(k); p["label%d" % k] = "lane %d" % k
add("vlane", "variable_qtgui_chooser", p, (1040, 20))
p = {"label": "Viewer channel", "type": "int", "value": "0", "num_opts": "4", "widget": "radio_buttons",
     "orient": "Qt.QHBoxLayout", "gui_hint": "%d,3,1,4" % (R + 1)}
for k in range(4):
    p["option%d" % k] = str(k); p["label%d" % k] = CHL[k]
add("vsel", "variable_qtgui_chooser", p, (1040, 110))
add("view", "variable_qtgui_check_box", {"label": "View", "type": "int", "value": "0", "true": "1", "false": "0",
    "gui_hint": "%d,7,1,1" % (R + 1),
    "comment": "ticked = subscribe the selected channel: the host then converts + sends it at full rate (BW/2). "
               "Leave OFF during throughput tests."}, (1040, 200), tmpl("variable_qtgui_check_box"))

# ------------------------------------------------------------------ controls
rng, btn, ent = tmpl("variable_qtgui_range"), tmpl("variable_qtgui_push_button"), tmpl("variable_qtgui_entry")
RC = R + 2
add("lo_mhz_all", "variable_qtgui_entry", {"label": "LO MHz all lanes (DF)", "type": "real", "value": "float(start_lo[0])",
    "gui_hint": "%d,0,1,2" % RC}, (840, 20), copy.deepcopy(ent))
add("bw_msps_all", "variable_qtgui_entry", {"label": "BW MS/s all lanes (DF)", "type": "real", "value": "float(start_bw[0])",
    "gui_hint": "%d,2,1,2" % RC}, (840, 110), copy.deepcopy(ent))
add("gain", "variable_qtgui_range", {"label": "RX gain dB", "rangeType": "float", "value": "float(gain_db)", "start": "0",
    "stop": "93", "step": "0.5", "widget": "counter_slider", "orient": "QtCore.Qt.Horizontal", "min_len": "110",
    "gui_hint": "%d,4,1,2" % RC, "comment": "every lane; TwinRX 0 .. 93 dB (UBX stops at 31.5: the board clips)"},
    (840, 200), copy.deepcopy(rng))
add("thr", "variable_qtgui_range", {"label": "Threshold dB", "rangeType": "float", "value": "float(thr_db)", "start": "0",
    "stop": "24.0", "step": "0.5", "widget": "counter_slider", "orient": "QtCore.Qt.Horizontal", "min_len": "110",
    "gui_hint": "%d,6,1,2" % RC}, (840, 290), copy.deepcopy(rng))
for j, (b, lab) in enumerate((("start", "START / RESTART (coherent)"), ("stop", "STOP"))):
    add("btn_" + b, "variable_qtgui_push_button", {"label": lab, "type": "int", "value": "0", "pressed": "1", "released": "0",
        "gui_hint": "%d,%d,1,4" % (RC + 1, 4 * j)}, (840, 380 + 90 * j), copy.deepcopy(btn))
for l in range(NL):                                              # MON only: each lane its own LO / BW
    r, c = RC + 2 + l // 2, 4 * (l % 2)
    add("lo_mhz_l%d" % l, "variable_qtgui_entry", {"label": "LO lane%d MHz (MON)" % l, "type": "real",
        "value": "float(%s)" % per_lane("start_lo", l), "gui_hint": "%d,%d,1,2" % (r, c)}, (1240, 20 + 90 * l), copy.deepcopy(ent))
    add("bw_msps_l%d" % l, "variable_qtgui_entry", {"label": "BW lane%d MS/s (MON)" % l, "type": "real",
        "value": "float(%s)" % per_lane("start_bw", l), "gui_hint": "%d,%d,1,2" % (r, c + 2)}, (1440, 20 + 90 * l), copy.deepcopy(ent))
# mode switch (2026-11-26, HemP): the chooser selects, APPLY MODE sends "mode df <LO all> <BW all>" or "mode mon"; the host
# halts every lane, changes mode and restarts them (DF: one group on the 'all lanes' LO / BW). The line shows the host's mode.
p = {"label": "Mode", "type": "string", "value": "mode", "num_opts": "2", "widget": "radio_buttons",
     "orient": "Qt.QHBoxLayout", "gui_hint": "%d,0,1,2" % (RC + 4),
     "option0": "df", "label0": "DF (one LO / BW, one start)", "option1": "mon", "label1": "MON (per lane)"}
add("mode_sel", "variable_qtgui_chooser", p, (1040, 290))
add("btn_mode", "variable_qtgui_push_button", {"label": "APPLY MODE", "type": "int", "value": "0", "pressed": "1",
    "released": "0", "gui_hint": "%d,2,1,1" % (RC + 4)}, (1040, 380), copy.deepcopy(btn))
add("pm", "variable_function_probe", {"block_id": "v6link", "function_name": "mode_now", "function_args": "",
    "poll_rate": "2", "value": "''"}, (1240, 380))
add("lbl_pm", "variable_qtgui_label", {"label": "Mode now:", "type": "string", "value": "pm", "formatter": "None",
    "gui_hint": "%d,3,1,5" % (RC + 4)}, (1240, 470), copy.deepcopy(lbl))
RT = RC + 5

# ------------------------------------------------------------------ viewer axes: the host's LO / BW of the selected lane
add("hlo_v", "variable", {"value": "float(start_lo[0]) * 1e6",
    "comment": "the LO the host uses on the viewed lane (S line); updated by the follow_host snippet in the Qt thread"}, (1640, 20))
add("hbw_v", "variable", {"value": "float(start_bw[0]) * 1e6",
    "comment": "the BW the host uses on the viewed lane (S line); updated by the follow_host snippet in the Qt thread"}, (1640, 110))
add("rate_v", "variable", {"value": "hbw_v / 2.0", "comment": "channel sample rate = BW / 2 (1:4, 2x oversampled)"}, (1640, 200))
add("fc_v", "variable", {"value": "hlo_v + [0.0, 1.0, 2.0, -1.0][vsel] * hbw_v / 4.0",
    "comment": "ch2 is centred on +/- BW/2 (both band edges), shown at + BW/2"}, (1640, 290))

add("tabs", "qtgui_tab_widget", {"num_tabs": "2", "label0": "Activity (open % per lane x channel from the FPGA detector; link load)",
    "label1": "Channel (one viewer: spectrum, waterfall, I/Q)", "gui_hint": "%d,0,10,8" % RT}, (1840, 20), tmpl("qtgui_tab_widget"))

# ------------------------------------------------------------------ host link (no sample stream: S lines only)
ep = tmpl("epy_block")
ep["parameters"] = {"_source_code": EPY_LINK, "affinity": "", "alias": "", "maxoutbuf": "0", "minoutbuf": "0",
    "comment": "host link: metadata SUB + control REQ; outputs open % of lane 0..3 and link A / B load",
    "meta_addr": "meta", "ctl_addr": "ctl", "lanes": "lanes", "mode": "mode", "thr": "thr", "gain": "gain",
    "lo_mhz_all": "lo_mhz_all", "bw_msps_all": "bw_msps_all", "btn_start": "btn_start", "btn_stop": "btn_stop",
    "timeout_s": "20.0", "armed": "1", "mode_sel": "mode_sel", "btn_mode": "btn_mode"}
for l in range(NL):
    ep["parameters"]["lo_mhz_l%d" % l] = "lo_mhz_l%d" % l; ep["parameters"]["bw_msps_l%d" % l] = "bw_msps_l%d" % l
add("v6link", "epy_block", {}, (20, 1300), ep)

vs, ras = tmpl("qtgui_vector_sink_f"), tmpl("qtgui_time_raster_sink_x")
for l in range(NL):
    A = "Lane %d" % l; Y = 1400 + 260 * l; s = str(l)
    nb = {"name": "'%s: open %% (last s)'" % A, "type": "float", "nconnections": "4",
          "graph_type": "qtgui.NUM_GRAPH_HORIZ", "autoscale": "False", "avg": "0", "update_time": "0.25", "min": "0", "max": "100",
          "gui_hint": "tabs@0: 0,%d,1,1" % l}
    for k in range(4):
        nb.update({"label%d" % (k + 1): "'%s'" % CHL[k], "unit%d" % (k + 1): "'%'", "factor%d" % (k + 1): "1",
                   "color%d" % (k + 1): '("black", "black")'})
    add("bars_" + s, "qtgui_number_sink", nb, (640, Y))
    add("vs_" + s, "blocks_vector_to_streams", {"type": "float", "num_streams": "4", "vlen": "1"}, (440, Y))
    add("keep_" + s, "blocks_keep_one_in_n", {"type": "float", "n": "1000", "vlen": "4",
        "comment": "the link repeats each S value 4000 / s (Qt sinks need it); the raster takes 4 rows / s"}, (440, Y + 100))
    add("v2s_" + s, "blocks_vector_to_stream", {"type": "float", "num_items": "4", "vlen": "1"}, (640, Y + 100))
    add("raster_" + s, "qtgui_time_raster_sink_x", {"type": "float", "name": "'%s: open %%, last 30 s, newest at the bottom'" % A,
        "samp_rate": "16", "nrows": "120", "ncols": "4", "zmin": "0", "zmax": "100", "x_label": "'channel'",
        "x_start_value": "0", "x_end_value": "4", "y_label": "'s ago'", "y_start_value": "0", "y_end_value": "30",
        "grid": "False", "update_time": "0.25", "nconnections": "1", "gui_hint": "tabs@0: 1,%d,1,1" % l}, (840, Y + 100),
        copy.deepcopy(ras))
    conn("v6link", l, "vs_" + s, 0)
    for k in range(4):
        conn("vs_" + s, k, "bars_" + s, k)
    conn("v6link", l, "keep_" + s, 0); conn("keep_" + s, 0, "v2s_" + s, 0); conn("v2s_" + s, 0, "raster_" + s, 0)

# link load: output 4 of the host link = [link A %, link B %] of 10 Gb/s, summed from the lanes' fresh S lines
nb = {"name": "'Link load, % of 10 Gb/s (sum of the lanes on each link, host S lines)'", "type": "float", "nconnections": "2",
      "graph_type": "qtgui.NUM_GRAPH_HORIZ", "autoscale": "False", "avg": "0", "update_time": "0.25", "min": "0", "max": "100",
      "gui_hint": "tabs@0: 2,0,1,4"}
for k, nm in enumerate(("link A (--addr)", "link B (--addr2)")):
    nb.update({"label%d" % (k + 1): "'%s'" % nm, "unit%d" % (k + 1): "'%'", "factor%d" % (k + 1): "1",
               "color%d" % (k + 1): '("black", "black")'})
add("bars_link", "qtgui_number_sink", nb, (640, 2500))
add("vs_link", "blocks_vector_to_streams", {"type": "float", "num_streams": "2", "vlen": "1"}, (440, 2500))
conn("v6link", NL, "vs_link", 0)
for k in range(2):
    conn("vs_link", k, "bars_link", k)

# ------------------------------------------------------------------ the one channel viewer
fs, wf, ts = tmpl("qtgui_freq_sink_x"), tmpl("qtgui_waterfall_sink_x"), tmpl("qtgui_time_sink_x")
sp = tmpl("epy_block")
sp["parameters"] = {"_source_code": EPY_SRC, "affinity": "", "alias": "", "maxoutbuf": "0", "minoutbuf": "0",
    "comment": "ONLY the selected (lane, channel) is subscribed, only while View is ticked (the host converts only subscribed "
               "channels); a lane not in --lanes is never subscribed",
    "host": "zhost", "zbase": "zbase", "lane": "vlane if vlane in lane_list else -1", "ch": "vsel", "on": "view", "zfmt": "zfmt",
    "max_rate": "float(max_rate)", "expect": "rate_v", "armed": "1"}
add("src", "epy_block", {}, (20, 2700), sp)
add("spec", "qtgui_freq_sink_x", {"name": "'viewer: selected channel spectrum'", "fc": "fc_v", "bw": "rate_v",
    "type": "complex", "nconnections": "1", "autoscale": "False", "ymin": "-140", "ymax": "10",
    "gui_hint": "tabs@1: 0,0,1,2"}, (440, 2700), copy.deepcopy(fs))
add("wf", "qtgui_waterfall_sink_x", {"type": "complex", "name": "'viewer: waterfall'", "fftsize": "512",
    "fc": "fc_v", "bw": "rate_v", "int_min": "-130", "int_max": "-20", "update_time": "0.05", "nconnections": "1",
    "gui_hint": "tabs@1: 1,0,1,1"}, (640, 2700), copy.deepcopy(wf))
add("iq", "qtgui_time_sink_x", {"type": "complex", "name": "'viewer: I/Q'", "size": "1024",
    "srate": "rate_v", "autoscale": "True", "ymin": "-1", "ymax": "1", "nconnections": "1", "update_time": "0.10",
    "entags": "False", "label1": "'I'", "label2": "'Q'", "ylabel": "'I / Q (full scale 1)'", "yunit": "''",
    "gui_hint": "tabs@1: 1,1,1,1"}, (840, 2700), copy.deepcopy(ts))
for b in ("spec", "wf", "iq"):
    conn("src", 0, b, 0)

add("raster_width", "snippet", {"section": "main_after_init", "priority": "0",
    "code": "\n".join("self._raster_%d_win.setMinimumWidth(1)\nself._bars_%d_win.setMinimumWidth(1)" % (l, l) for l in range(NL))
            + "\nself._bars_link_win.setMinimumWidth(1)",
    "comment": "allow rasters and bars to shrink (no horizontal scroll at 1366 px)"}, (20, 3000), tmpl("snippet"))

# The viewer's frequency axes follow the host's LO / BW of the SELECTED lane (S lines). A Qt timer does it IN THE GUI
# THREAD: a variable_function_probe would call the sinks' set_frequency_range from its own thread (segfault, 2026-11-17).
add("follow_host", "snippet", {"section": "main_after_init", "priority": "1",
    "code": ("self._v6_follow = Qt.QTimer()\n"
             "def _v6_follow_host():\n"
             "    lo, bw = self.v6link.lo_of(self.vlane), self.v6link.bw_of(self.vlane)\n"
             "    if lo != self.hlo_v:\n"
             "        self.set_hlo_v(lo)\n"
             "    if bw != self.hbw_v:\n"
             "        self.set_hbw_v(bw)\n"
             "    for k, v in self.v6link.take_adopt().items():\n"
             "        getattr(self, 'set_' + k)(v)\n"
             "self._v6_follow.timeout.connect(_v6_follow_host)\n"
             "self._v6_follow.start(500)"),
    "comment": "viewer axes follow the host LO / BW of the viewed lane, in the Qt thread"}, (20, 3100), tmpl("snippet"))

doc = {"options": opt, "blocks": blocks, "connections": conns, "metadata": T5.get("metadata", {"file_format": 1})}
out = os.path.join(HERE, "quad_v6_operator.grc")
if os.path.exists(out) and os.environ.get("V6_GRC_OVERWRITE") != "1":
    raise SystemExit("%s exists: HemP may have edited it in GRC. Set V6_GRC_OVERWRITE=1 to replace it." % out)
with open(out, "w") as fh:
    yaml.safe_dump(doc, fh, default_flow_style=False, sort_keys=False, width=100)
print("wrote %s: %d blocks, %d connections" % (out, len(blocks), len(conns)))

#!/usr/bin/env python3
"""build_chan4_v6_operator.py -- generates chan4_v6_operator.grc, the v6 operator window (2026-11-17).

Like v5's chan16_v5_operator_indiv, for rx_channelize_v6: 2 lanes (A, B) x 4 channels (1:4 PFB per lane).
Block templates come from v5/grc/chan16_v5_operator_indiv.grc (saved by HemP in system GRC 3.10.12).
Run with the SYSTEM python (GR 3.10.12), no conda:
    /usr/bin/python3 v6/grc/build_chan4_v6_operator.py
    /usr/bin/grcc v6/grc/chan4_v6_operator.grc -o v6/grc
"""
import copy, os, yaml

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
T5 = yaml.safe_load(open(os.path.join(ROOT, "v5", "grc", "chan16_v5_operator_indiv.grc")))
EPY_LINK = open(os.path.join(HERE, "v6_link_epy.py")).read()
EPY_SRC = open(os.path.join(HERE, "v6_chan_src_epy.py")).read()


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
    "id": "chan4_v6_operator", "title": "v6 operator -- 1:4 PFB x 2 lanes (rx_channelize_v6)",
    "description": "v6 operator window: status, start proof, LO / BW / gain / threshold, per-lane channel view",
    "author": "Avgarde Systems", "window_size": "1800,1050",
    "comment": ("v6 OPERATOR WINDOW (GR 3.10.12, system python, no conda).\n"
                "1. host FIRST (terminal 1, rfnoc3 env):\n"
                "   ./v6/host/rx_channelize_v6 --lanes 0,2 --bw 1e6 ...\n"
                "2. GUI (terminal 2, NO conda):\n"
                "   /usr/bin/python3 v6/grc/chan4_v6_operator.py --lo-mhz <same as --freq/1e6> --bw-msps <same as --bw/1e6>\n"
                "   MON host (--mode mon) -> add --mode mon here too; host --lanes 0 -> --lane-b -1 here.\n"
                "   Tick 'View A/B' to see a channel's samples (the host then sends that channel: leave OFF in throughput tests).\n"
                "Channels per lane: ch0 = LO, ch1 = LO + BW/4, ch2 = LO +/- BW/2 (band edge), ch3 = LO - BW/4; "
                "each channel BW/4 wide, sampled at BW/2.")})

# ------------------------------------------------------------------ command-line parameters
y = 20
for nm, lab, typ, v in [("meta", "host metadata (S/T/G/E lines)", "str", "tcp://127.0.0.1:5591"),
                        ("ctl", "host control", "str", "tcp://127.0.0.1:5590"),
                        ("zhost", "host of the channel streams", "str", "127.0.0.1"),
                        ("zbase", "first channel port (--zbase)", "intx", "5600"),
                        ("zfmt", "channel sample format (--zfmt)", "str", "fc32"),
                        ("lane_a", "lane shown as A (first of --lanes)", "intx", "0"),
                        ("lane_b", "lane shown as B (second of --lanes; -1 = one lane only)", "intx", "2"),
                        ("mode", "host mode: df or mon (--mode)", "str", "df"),
                        ("lo_mhz", "start LO MHz (= host --freq)", "str", "446.10625"),
                        ("bw_msps", "start BW MS/s (= host --bw)", "str", "1.0"),
                        ("gain_db", "start gain dB (= host --gain)", "str", "30"),
                        ("thr_db", "start threshold dB (= host --thr-db)", "str", "9"),
                        ("max_rate", "GUI channel rate cap S/s", "str", "4e6")]:
    add(nm, "parameter", {"label": lab, "type": typ, "value": v, "short_id": "", "hide": "none"}, (20, y)); y += 80

# ------------------------------------------------------------------ status lines (rows 0..3, full width)
lbl = tmpl("variable_qtgui_label")
for r, (nm, fn, lab, init) in enumerate([("st", "status", "Host", "'waiting for the host...'"),
                                         ("sp", "start_line", "Start", "''"),
                                         ("al", "alerts", "Alerts", "''"),
                                         ("ev", "last_msg", "Last", "''")]):
    add(nm, "variable_function_probe", {"block_id": "v6link", "function_name": fn, "function_args": "",
        "poll_rate": "4", "value": init}, (240, 20 + 90 * r))
    add("lbl_" + nm, "variable_qtgui_label", {"label": lab, "type": "string", "value": nm, "formatter": "None",
        "gui_hint": "%d,0,1,8" % r}, (440, 20 + 90 * r), copy.deepcopy(lbl))

# ------------------------------------------------------------------ controls
rng, btn, ent = tmpl("variable_qtgui_range"), tmpl("variable_qtgui_push_button"), tmpl("variable_qtgui_entry")
for j, (nm, lab, v) in enumerate((("lo_mhz_a", "LO A MHz (Enter)", "lo_mhz"), ("bw_msps_a", "BW A MS/s (Enter)", "bw_msps"),
                                  ("lo_mhz_b", "LO B MHz (Enter, MON only)", "lo_mhz"), ("bw_msps_b", "BW B MS/s (Enter, MON only)", "bw_msps"))):
    add(nm, "variable_qtgui_entry", {"label": lab, "type": "real", "value": "float(%s)" % v, "gui_hint": "5,%d,1,2" % (2 * j)},
        (640, 20 + 90 * j), copy.deepcopy(ent))
add("gain", "variable_qtgui_range", {"label": "RX gain dB", "rangeType": "float", "value": "float(gain_db)", "start": "0",
    "stop": "31.5", "step": "0.5", "widget": "counter_slider", "orient": "QtCore.Qt.Horizontal", "min_len": "110",
    "gui_hint": "6,0,1,2"}, (840, 20), copy.deepcopy(rng))
add("thr", "variable_qtgui_range", {"label": "Threshold dB", "rangeType": "float", "value": "float(thr_db)", "start": "0",
    "stop": "24.0", "step": "0.5", "widget": "counter_slider", "orient": "QtCore.Qt.Horizontal", "min_len": "110",
    "gui_hint": "6,2,1,2"}, (840, 110), copy.deepcopy(rng))
for j, (b, lab) in enumerate((("start", "START / RESTART (coherent)"), ("stop", "STOP"))):
    add("btn_" + b, "variable_qtgui_push_button", {"label": lab, "type": "int", "value": "0", "pressed": "1", "released": "0",
        "gui_hint": "6,%d,1,2" % (4 + 2 * j)}, (840, 200 + 90 * j), copy.deepcopy(btn))
CHL = ["ch0 centre", "ch1 +BW/4", "ch2 band edge", "ch3 -BW/4"]
for j, s in enumerate("ab"):
    p = {"label": "Lane %s channel" % s.upper(), "type": "int", "value": "0", "num_opts": "4", "widget": "radio_buttons",
         "orient": "Qt.QHBoxLayout", "gui_hint": "7,%d,1,3" % (4 * j)}
    for k in range(4):
        p["option%d" % k] = str(k); p["label%d" % k] = CHL[k]
    add("sel_" + s, "variable_qtgui_chooser", p, (1040, 20 + 90 * j))
    add("view_" + s, "variable_qtgui_check_box", {"label": "View %s" % s.upper(), "type": "int", "value": "0",
        "true": "1", "false": "0", "gui_hint": "7,%d,1,1" % (4 * j + 3),
        "comment": "ticked = subscribe the selected channel: the host then converts + sends it at full rate (BW/2). "
                   "Leave OFF during throughput tests."}, (1040, 200 + 90 * j), tmpl("variable_qtgui_check_box"))

# ------------------------------------------------------------------ derived variables per lane (host values first)
for j, s in enumerate("ab"):
    X = 1240 + 200 * j
    add("hlo_" + s, "variable", {"value": "float(lo_mhz) * 1e6",
        "comment": "the LO the host uses (S line); updated by the follow_host snippet in the Qt thread"}, (X, 20))
    add("hbw_" + s, "variable", {"value": "float(bw_msps) * 1e6",
        "comment": "the BW the host uses (S line); updated by the follow_host snippet in the Qt thread"}, (X, 110))
    add("rate_" + s, "variable", {"value": "hbw_%s / 2.0" % s, "comment": "channel sample rate = BW / 2 (1:4, 2x oversampled)"}, (X, 200))
    add("fc_" + s, "variable", {"value": "hlo_%s + [0.0, 1.0, 2.0, -1.0][sel_%s] * hbw_%s / 4.0" % (s, s, s),
        "comment": "ch2 is centred on +/- BW/2 (both band edges), shown at + BW/2"}, (X, 260))

add("tabs", "qtgui_tab_widget", {"num_tabs": "2", "label0": "Activity (open % per channel, from the FPGA detector)",
    "label1": "Channel (spectrum, waterfall, I/Q)", "gui_hint": "8,0,10,8"}, (1680, 20), tmpl("qtgui_tab_widget"))

# ------------------------------------------------------------------ host link (no sample stream: S lines only)
ep = tmpl("epy_block")
ep["parameters"] = {"_source_code": EPY_LINK, "affinity": "", "alias": "", "maxoutbuf": "0", "minoutbuf": "0",
    "comment": "host link: metadata SUB + control REQ, outputs open % of lane A / B",
    "meta_addr": "meta", "ctl_addr": "ctl", "lane_a": "lane_a", "lane_b": "lane_b", "mode": "mode", "thr": "thr",
    "gain": "gain", "lo_mhz_a": "lo_mhz_a", "lo_mhz_b": "lo_mhz_b", "bw_msps_a": "bw_msps_a", "bw_msps_b": "bw_msps_b",
    "btn_start": "btn_start", "btn_stop": "btn_stop", "timeout_s": "20.0", "armed": "1"}
add("v6link", "epy_block", {}, (20, 1000), ep)

vs, ras, fs, wf, ts = (tmpl("qtgui_vector_sink_f"), tmpl("qtgui_time_raster_sink_x"), tmpl("qtgui_freq_sink_x"),
                       tmpl("qtgui_waterfall_sink_x"), tmpl("qtgui_time_sink_x"))
for col, s in enumerate("ab"):
    A = "Lane %s" % s.upper(); Y = 1100 + 450 * col; ln = "lane_" + s
    nb = {"name": "'%s: open %% (last s)'" % A, "type": "float", "nconnections": "4",
          "graph_type": "qtgui.NUM_GRAPH_HORIZ", "autoscale": "False", "avg": "0", "update_time": "0.25", "min": "0", "max": "100",
          "gui_hint": "tabs@0: 0,%d,1,1" % col}
    for k in range(4):
        nb.update({"label%d" % (k + 1): "'%s'" % CHL[k], "unit%d" % (k + 1): "'%'", "factor%d" % (k + 1): "1",
                   "color%d" % (k + 1): '("black", "black")'})
    add("bars_" + s, "qtgui_number_sink", nb, (440, Y))
    add("vs_" + s, "blocks_vector_to_streams", {"type": "float", "num_streams": "4", "vlen": "1"}, (240, Y))
    add("keep_" + s, "blocks_keep_one_in_n", {"type": "float", "n": "1000", "vlen": "4",
        "comment": "the link repeats each S value 4000 / s (Qt sinks need it); the raster takes 4 rows / s"}, (240, Y + 100))
    add("v2s_" + s, "blocks_vector_to_stream", {"type": "float", "num_items": "4", "vlen": "1"}, (440, Y + 100))
    add("raster_" + s, "qtgui_time_raster_sink_x", {"type": "float", "name": "'%s: open %%, last 30 s, newest row at the bottom'" % A,
        "samp_rate": "16", "nrows": "120", "ncols": "4", "zmin": "0", "zmax": "100", "x_label": "'channel'",
        "x_start_value": "0", "x_end_value": "4", "y_label": "'seconds ago (0 = now)'", "y_start_value": "0", "y_end_value": "30",
        "grid": "False", "update_time": "0.25", "nconnections": "1", "gui_hint": "tabs@0: 1,%d,1,1" % col}, (640, Y + 100),
        copy.deepcopy(ras))
    conn("v6link", col, "vs_" + s, 0)
    for k in range(4):
        conn("vs_" + s, k, "bars_" + s, k)
    conn("v6link", col, "keep_" + s, 0); conn("keep_" + s, 0, "v2s_" + s, 0); conn("v2s_" + s, 0, "raster_" + s, 0)

    sp = tmpl("epy_block")
    sp["parameters"] = {"_source_code": EPY_SRC, "affinity": "", "alias": "", "maxoutbuf": "0", "minoutbuf": "0",
        "comment": "%s: ONLY the selected channel is subscribed (the host converts only subscribed channels)" % A,
        "host": "zhost", "zbase": "zbase", "lane": ln, "ch": "sel_" + s, "on": "view_" + s, "zfmt": "zfmt",
        "max_rate": "float(max_rate)", "expect": "rate_" + s, "armed": "1"}
    add("src_" + s, "epy_block", {}, (20, Y + 250), sp)
    add("spec_" + s, "qtgui_freq_sink_x", {"name": "'%s: selected channel spectrum'" % A, "fc": "fc_" + s, "bw": "rate_" + s,
        "type": "complex", "nconnections": "1", "autoscale": "False", "ymin": "-140", "ymax": "10",
        "gui_hint": "tabs@1: 0,%d,1,1" % col}, (440, Y + 250), copy.deepcopy(fs))
    add("wf_" + s, "qtgui_waterfall_sink_x", {"type": "complex", "name": "'%s: selected channel waterfall'" % A, "fftsize": "512",
        "fc": "fc_" + s, "bw": "rate_" + s, "int_min": "-130", "int_max": "-20", "update_time": "0.05", "nconnections": "1",
        "gui_hint": "tabs@1: 1,%d,1,1" % col}, (640, Y + 250), copy.deepcopy(wf))
    add("iq_" + s, "qtgui_time_sink_x", {"type": "complex", "name": "'%s: selected channel I/Q'" % A, "size": "1024",
        "srate": "rate_" + s, "autoscale": "True", "ymin": "-1", "ymax": "1", "nconnections": "1", "update_time": "0.10",
        "entags": "False", "gui_hint": "tabs@1: 2,%d,1,1" % col}, (840, Y + 250), copy.deepcopy(ts))
    for b in ("spec_", "wf_", "iq_"):
        conn("src_" + s, 0, b + s, 0)
    add("pl_" + s, "variable_function_probe", {"block_id": "src_" + s, "function_name": "line", "function_args": "",
        "poll_rate": "2", "value": "''"}, (240, Y + 350))
    add("lbl_pl_" + s, "variable_qtgui_label", {"label": A, "type": "string", "value": "pl_" + s, "formatter": "None",
        "gui_hint": "4,%d,1,4" % (4 * col)}, (240, Y + 430), copy.deepcopy(lbl))

add("raster_width", "snippet", {"section": "main_after_init", "priority": "0",
    "code": ("self._raster_a_win.setMinimumWidth(1)\nself._raster_b_win.setMinimumWidth(1)\n"
             "self._bars_a_win.setMinimumWidth(1)\nself._bars_b_win.setMinimumWidth(1)"),
    "comment": "allow rasters and bars to shrink (no horizontal scroll at 1366 px)"}, (20, 2000), tmpl("snippet"))

# The displays' frequency axes follow the host's LO / BW (S lines). A Qt timer does it IN THE GUI THREAD: a
# variable_function_probe would call the sinks' set_frequency_range from its own thread (Qt: "Cannot send posted
# events for objects in another thread", then a segfault -- seen in the offline test 2026-11-17).
add("follow_host", "snippet", {"section": "main_after_init", "priority": "1",
    "code": ("self._v6_follow = Qt.QTimer()\n"
             "def _v6_follow_host():\n"
             "    for s in 'ab':\n"
             "        for k in ('lo', 'bw'):\n"
             "            v = getattr(self.v6link, '%s_%s' % (k, s))()\n"
             "            if v != getattr(self, 'h%s_%s' % (k, s)):\n"
             "                getattr(self, 'set_h%s_%s' % (k, s))(v)\n"
             "self._v6_follow.timeout.connect(_v6_follow_host)\n"
             "self._v6_follow.start(500)"),
    "comment": "displays follow the host LO / BW, in the Qt thread"}, (20, 2100), tmpl("snippet"))

doc = {"options": opt, "blocks": blocks, "connections": conns, "metadata": T5.get("metadata", {"file_format": 1})}
out = os.path.join(HERE, "chan4_v6_operator.grc")
if os.path.exists(out) and os.environ.get("V6_GRC_OVERWRITE") != "1":
    raise SystemExit("%s exists: HemP may have edited it in GRC. Set V6_GRC_OVERWRITE=1 to replace it." % out)
with open(out, "w") as fh:
    yaml.safe_dump(doc, fh, default_flow_style=False, sort_keys=False, width=100)
print("wrote %s: %d blocks, %d connections" % (out, len(blocks), len(conns)))

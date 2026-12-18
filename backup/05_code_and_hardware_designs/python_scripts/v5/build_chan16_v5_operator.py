#!/usr/bin/env python3
"""build_chan16_v5_operator.py -- generates chan16_v5_operator.grc (GNU Radio 3.10.1.1, conda sdr_env).
Local only (HemP / Avgarde Systems), 2026-10-14. Run with the sdr_env python (needs PyYAML):
    /home/avgarde/miniconda3/envs/sdr_env/bin/python v5/grc/build_chan16_v5_operator.py
then compile:  grcc v5/grc/chan16_v5_operator.grc -o v5/grc

The ONE operator window for the v5 host (rx_channelize_v5, two RX chains, coherent start):
  top      five status lines from the host: state + open channels per chain + LO/bw/gain/thr; last coherent
           restart (command -> T, slack, LO lock, antenna-switch time, chain offset); antenna switch
           (host byte vs the check boxes, MISMATCH first); alerts; last command
  controls LO frequency (MHz), bandwidth, RX gain, detector threshold, channel to inspect, Start /
           Stop / Resync, antennas 1..8 of the SN74LV8153 switch (any combination)
  tab 1    Activity: per-channel power bars per chain + a channel-vs-time activity raster (10 s)
  tab 2    Channel: spectrum, waterfall and I/Q of the selected channel, per chain
  tab 3    A vs B, from the host's FRAME-ALIGNED A-B pair stream (:5559): lag scan (where A and B match
           best: lag 0 = same frame = coherent start; narrowband carriers read UNDETERMINED), phase difference and
           coherence of the selected channel
Block templates come from chan16_v45_validate.grc (compiled here); the other blocks give only the
parameters that differ from their GRC defaults. Addresses and chains are `parameter` blocks (options).
2026-10-15 (HemP's first hardware run): (1) the LO and bandwidth controls were hidden (Qt toolbar overflow
">>": label + widget wider than their 2 grid columns) -> short labels, and test_v5_gui.py now checks that every
control is visible at 1366 and 1920 px; (2) two blocks took one input from EACH chain (host link, A-vs-B
multiplier), so a pause in one chain's stream stalled the other chain's displays -> every display path is now
one chain only; (3) A vs B was computed from two separately subscribed streams, which start at unrelated frames
-> it now uses the host's pair stream; (4) gain slider 0..31.5 dB (the SBX range; the host refuses < 0).
"""
import copy, os, yaml

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
val = yaml.safe_load(open(os.path.join(ROOT, "chan16_v45_validate.grc")))
soak = yaml.safe_load(open(os.path.join(ROOT, "soak_2stream.grc")))
EPY = open(os.path.join(HERE, "v5_link_epy.py")).read()
EPY_PROBE = open(os.path.join(HERE, "v5_chain_probe_epy.py")).read()
EPY_XCORR = open(os.path.join(HERE, "v5_xcorr_epy.py")).read()


def tmpl(doc, bid):
    for b in doc["blocks"]:
        if b["id"] == bid:
            return copy.deepcopy(b)
    raise KeyError(bid)


STATES = {"bus_sink": False, "bus_source": False, "bus_structure": None, "rotation": 0, "state": "enabled"}
blocks, conns = [], []


def add(name, bid, params, xy, base=None):
    b = base if base is not None else {"name": name, "id": bid, "parameters": {}, "states": dict(STATES)}
    b["name"] = name
    b["parameters"].update({k: str(v) for k, v in params.items()})
    b["states"] = dict(STATES); b["states"]["coordinate"] = [float(xy[0]), float(xy[1])]
    blocks.append(b)


def conn(a, ap, b, bp):
    conns.append([a, str(ap), b, str(bp)])


opt = copy.deepcopy(val["options"])
opt["parameters"].update({
    "id": "chan16_v5_operator", "title": "v5 operator -- 16-channel PFB x 2 chains, coherent start, antenna switch",
    "description": "Operator window for rx_channelize_v5", "author": "HemP", "window_size": "1800,1050",
    "comment": ("OPERATOR WINDOW for the v5 image. Start the host FIRST (terminal 1, no env needed):\n"
                "  ./v5/host/rx_channelize_v5 --ant 0,2\n"
                "then (terminal 2) conda activate sdr_env; python3 v5/grc/chan16_v5_operator.py\n"
                "Data :5555/:5556, A-B pairs :5559, metadata :5561, control :5560. Start/bw/LO/antenna changes are COHERENT\n"
                "restarts (both chains start on one device tick); threshold and gain are live.")})

# ------------------------------------------------------------------ command-line parameters
y = 20
for nm, lab, typ, v in [("data_a", "data stream of chain A (first --ant)", "str", "tcp://127.0.0.1:5555"),
                        ("data_b", "data stream of chain B (second --ant)", "str", "tcp://127.0.0.1:5556"),
                        ("pairs", "host A-B pair stream (frame-aligned)", "str", "tcp://127.0.0.1:5559"),
                        ("meta", "host metadata", "str", "tcp://127.0.0.1:5561"),
                        ("ctl", "host control", "str", "tcp://127.0.0.1:5560"),
                        ("rx_a", "RX chain of A (the host's first --ant)", "intx", "0"),
                        ("rx_b", "RX chain of B (the host's second --ant)", "intx", "2")]:
    add(nm, "parameter", {"label": lab, "type": typ, "value": v, "short_id": "", "hide": "none"}, (20, y)); y += 90

# ------------------------------------------------------------------ status lines (rows 0..4, full width)
for r, (nm, fn, lab, init) in enumerate([("st", "status", "Host", "'waiting for the host...'"),
                                         ("rs", "restart", "Restart", "''"),
                                         ("sw", "switch", "Switch", "''"),
                                         ("al", "alerts", "Alerts", "''"),
                                         ("ev", "last_msg", "Last", "''")]):
    add(nm, "variable_function_probe", {"block_id": "v5link", "function_name": fn, "function_args": "",
        "poll_rate": "4", "value": init}, (240, 20 + 90 * r))
    add("lbl_" + nm, "variable_qtgui_label", {"label": lab, "type": "string", "value": nm, "formatter": "None",
        "gui_hint": "%d,0,1,8" % r}, (440, 20 + 90 * r), tmpl(val, "variable_qtgui_label"))

# ------------------------------------------------------------------ controls (rows 5..7)
rng, chooser, btn = tmpl(val, "variable_qtgui_range"), tmpl(val, "variable_qtgui_chooser"), tmpl(val, "variable_qtgui_push_button")
add("freq_mhz", "variable_qtgui_entry", {"label": "LO MHz (Enter)", "type": "real",
    "value": "446.10625", "gui_hint": "5,0,1,2"}, (640, 20))
add("bw", "variable_qtgui_chooser", {"label": "Bandwidth", "type": "real", "value": "200e3", "num_opts": "0",
    "options": "[100e3, 200e3, 400e3, 1e6, 2e6, 5e6]",
    "labels": "['100k (6.25k ch)', '200k (12.5k ch)', '400k (25k ch)', '1M (62.5k ch)', '2M (125k ch)', '5M (312.5k ch)']",
    "widget": "combo_box", "orient": "Qt.QHBoxLayout", "gui_hint": "5,2,1,2"}, (640, 110), copy.deepcopy(chooser))
add("gain", "variable_qtgui_range", {"label": "RX gain dB", "rangeType": "float", "value": "30", "start": "0",
    "stop": "31.5", "step": "0.5", "widget": "counter_slider", "orient": "QtCore.Qt.Horizontal", "min_len": "110",
    "gui_hint": "5,4,1,2"}, (640, 200), copy.deepcopy(rng))
add("thr", "variable_qtgui_range", {"label": "Threshold dB", "rangeType": "float", "value": "9.0",
    "start": "6.0", "stop": "24.0", "step": "0.5", "widget": "counter_slider", "orient": "QtCore.Qt.Horizontal",
    "min_len": "110", "gui_hint": "5,6,1,2"}, (640, 290), copy.deepcopy(rng))
add("sel", "variable_qtgui_range", {"label": "Channel", "rangeType": "int", "value": "0", "start": "0",
    "stop": "15", "step": "1", "widget": "counter_slider", "orient": "QtCore.Qt.Horizontal", "min_len": "110",
    "gui_hint": "6,0,1,2"}, (640, 380), copy.deepcopy(rng))
for j, (b, lab) in enumerate((("start", "START (coherent)"), ("stop", "STOP"), ("resync", "RESYNC (coherent restart)"))):
    add("btn_" + b, "variable_qtgui_push_button", {"label": lab, "type": "int", "value": "0", "pressed": "1", "released": "0",
        "gui_hint": "6,%d,1,2" % (2 + 2 * j)}, (840, 20 + 90 * j), copy.deepcopy(btn))
for a in range(1, 9):
    add("a%d" % a, "variable_qtgui_check_box", {"label": "Ant %d (Y%d)" % (a, a - 1), "type": "int", "value": "0",
        "true": "1", "false": "0", "gui_hint": "7,%d,1,1" % (a - 1)}, (1040 + 120 * ((a - 1) // 4), 20 + 90 * ((a - 1) % 4)))
add("sw_mask", "variable", {"value": " + ".join("a%d * %d" % (a, 1 << (a - 1)) for a in range(1, 9)),
    "comment": "SN74LV8153 byte: Y0 = antenna 1 ... Y7 = antenna 8, any combination"}, (1040, 380))
add("spacing", "variable", {"value": "bw / 16.0"}, (1280, 20))
add("ch_rate", "variable", {"value": "2.0 * bw / 16.0", "comment": "M/2-oversampled: per-channel rate = 2 x spacing"}, (1280, 90))
add("lo", "variable", {"value": "freq_mhz * 1e6"}, (1280, 160))
add("fc_sel", "variable", {"value": "lo + (sel if sel < 8 else sel - 16) * spacing"}, (1280, 230))
add("keep_n", "variable", {"value": "max(1, int(bw / 8.0 / 10.0))", "comment": "frames/s = bw/8 -> 10 power vectors/s"}, (1280, 300))
add("avg_n", "variable", {"value": "max(8, int(ch_rate * 0.01))", "comment": "10 ms average for the A-vs-B view"}, (1280, 370))
add("x_win", "variable", {"value": "2048", "comment": "pairs per lag scan (82 ms at 200 kS/s)"}, (1280, 440))

add("tabs", "qtgui_tab_widget", {"num_tabs": "3", "label0": "Activity (power + raster)", "label1": "Channel (spectrum, waterfall, I/Q)",
    "label2": "A vs B (phase, coherence)", "gui_hint": "8,0,10,8"}, (1480, 20))

# ------------------------------------------------------------------ per-chain signal paths
zmq = tmpl(val, "zeromq_sub_source"); deint = tmpl(val, "blocks_deinterleave"); sel = tmpl(val, "blocks_selector")
keep = tmpl(val, "blocks_keep_one_in_n"); nlog = tmpl(val, "blocks_nlog10_ff"); msq = tmpl(val, "blocks_complex_to_mag_squared")
fsink = tmpl(val, "qtgui_freq_sink_x"); vsink = tmpl(val, "qtgui_vector_sink_f"); s2v = tmpl(val, "blocks_stream_to_vector")
iir = tmpl(val, "single_pole_iir_filter_xx"); addc = tmpl(val, "blocks_add_const_vxx"); tsink = tmpl(soak, "qtgui_time_sink_x")
mavg = tmpl(soak, "blocks_moving_average_xx")
for s, col in (("a", 0), ("b", 1)):
    A = "Chain %s" % s.upper(); Y = 1000 + 500 * col
    add("zmq_" + s, "zeromq_sub_source", {"address": "data_" + s, "type": "complex", "vlen": "1", "timeout": "100", "hwm": "64",
        "pass_tags": "False", "comment": A + ": the host's rebuilt 16-channel stream"}, (20, Y), copy.deepcopy(zmq))
    add("s2v_" + s, "blocks_stream_to_vector", {"type": "complex", "num_items": "16", "vlen": "1"}, (240, Y), copy.deepcopy(s2v))
    add("msq_" + s, "blocks_complex_to_mag_squared", {"vlen": "16"}, (440, Y), copy.deepcopy(msq))
    add("iir_" + s, "single_pole_iir_filter_xx", {"type": "float", "alpha": "0.002", "vlen": "16"}, (640, Y), copy.deepcopy(iir))
    add("keep_" + s, "blocks_keep_one_in_n", {"type": "float", "n": "keep_n", "vlen": "16"}, (840, Y), copy.deepcopy(keep))
    add("floor_" + s, "blocks_add_const_vxx", {"type": "float", "const": "[1e-13] * 16", "vlen": "16",
        "comment": "silent (zero-filled) channels read -130 dBFS instead of -inf"}, (1040, Y), copy.deepcopy(addc))
    add("db_" + s, "blocks_nlog10_ff", {"n": "10", "vlen": "16", "k": "0"}, (1240, Y), copy.deepcopy(nlog))
    add("pow_" + s, "qtgui_vector_sink_f", {"name": "'%s: power per channel (silent = -130 dBFS)'" % A, "vlen": "16",
        "x_start": "0", "x_step": "1", "x_axis_label": "'channel'", "y_axis_label": "'power'", "x_units": "''", "y_units": "'dBFS'",
        "ref_level": "0", "grid": "True", "autoscale": "False", "ymin": "-130", "ymax": "0", "nconnections": "1",
        "update_time": "0.10", "gui_hint": "tabs@0: 0,%d,1,1" % col, "label1": "'%s'" % A}, (1440, Y), copy.deepcopy(vsink))
    add("v2s_" + s, "blocks_vector_to_stream", {"type": "float", "num_items": "16", "vlen": "1"}, (1440, Y + 100))
    add("raster_" + s, "qtgui_time_raster_sink_x", {"type": "float", "name": "'%s: channel activity, last 10 s, newest row at the bottom'" % A,
        "samp_rate": "160", "nrows": "100", "ncols": "16", "zmin": "-130", "zmax": "0", "x_label": "'channel'",
        "x_start_value": "0", "x_end_value": "16", "y_label": "'seconds ago (0 = now)'", "y_start_value": "0", "y_end_value": "10",
        "grid": "False", "update_time": "0.10", "nconnections": "1", "gui_hint": "tabs@0: 1,%d,1,1" % col}, (1640, Y + 100))
    add("deint_" + s, "blocks_deinterleave", {"type": "complex", "num_streams": "16", "blocksize": "1", "vlen": "1"},
        (240, Y + 200), copy.deepcopy(deint))
    add("chsel_" + s, "blocks_selector", {"type": "complex", "num_inputs": "16", "num_outputs": "1", "input_index": "sel",
        "output_index": "0", "enabled": "True", "vlen": "1"}, (440, Y + 200), copy.deepcopy(sel))
    add("spec_" + s, "qtgui_freq_sink_x", {"name": "'%s: selected channel spectrum'" % A, "fc": "fc_sel", "bw": "ch_rate",
        "type": "complex", "nconnections": "1", "autoscale": "False", "ymin": "-140", "ymax": "10",
        "gui_hint": "tabs@1: 0,%d,1,1" % col}, (640, Y + 200), copy.deepcopy(fsink))
    add("wf_" + s, "qtgui_waterfall_sink_x", {"type": "complex", "name": "'%s: selected channel waterfall'" % A, "fftsize": "512",
        "fc": "fc_sel", "bw": "ch_rate", "int_min": "-130", "int_max": "-20", "update_time": "0.05", "nconnections": "1",
        "gui_hint": "tabs@1: 1,%d,1,1" % col}, (640, Y + 300))
    add("iq_" + s, "qtgui_time_sink_x", {"type": "complex", "name": "'%s: selected channel I/Q'" % A, "size": "1024",
        "srate": "ch_rate", "autoscale": "True", "ymin": "-1", "ymax": "1", "nconnections": "1", "update_time": "0.10",
        "entags": "False", "gui_hint": "tabs@1: 2,%d,1,1" % col}, (840, Y + 300), copy.deepcopy(tsink))
    for a_, b_ in (("zmq_", "s2v_"), ("s2v_", "msq_"), ("msq_", "iir_"), ("iir_", "keep_"), ("keep_", "floor_"), ("floor_", "db_"),
                   ("db_", "pow_"), ("db_", "v2s_"), ("v2s_", "raster_"), ("zmq_", "deint_"), ("chsel_", "spec_"), ("chsel_", "wf_"),
                   ("chsel_", "iq_")):
        conn(a_ + s, 0, b_ + s, 0)
    for k in range(16):
        conn("deint_" + s, k, "chsel_" + s, k)
    conn("db_" + s, 0, "probe_" + s, 0)
    pr = tmpl(val, "epy_block")
    pr["parameters"] = {"_source_code": EPY_PROBE, "affinity": "", "alias": "", "maxoutbuf": "0", "minoutbuf": "0",
        "comment": "chain probe: loudest channel + GUI receive rate (source v5/grc/v5_chain_probe_epy.py)",
        "name": "'rx%d' % rx_" + s, "bw": "bw", "keep_n": "keep_n"}
    add("probe_" + s, "epy_block", {}, (1640, Y + 200), pr)
    add("pl_" + s, "variable_function_probe", {"block_id": "probe_" + s, "function_name": "line", "function_args": "",
        "poll_rate": "2", "value": "''"}, (1840, Y + 200))
    add("lbl_pl_" + s, "variable_qtgui_label", {"label": "Chain " + s.upper(), "type": "string", "value": "pl_" + s,
        "formatter": "None", "gui_hint": "tabs@0: 2,%d,1,1" % col}, (1840, Y + 290), tmpl(val, "variable_qtgui_label"))

# ------------------------------------------------------------------ A vs B: the host's frame-aligned pair stream
# One ZMQ message = whole [A,B] pairs of the SAME output frame (paired inside the host), so A and B below are
# aligned by construction. Every block here is fed by this one stream: nothing couples the two chain displays.
Y = 2100
add("zmq_x", "zeromq_sub_source", {"address": "pairs", "type": "complex", "vlen": "1", "timeout": "100", "hwm": "64",
    "pass_tags": "False", "comment": "A-B pairs [A0,B0,A1,B1,...] of the selected channel (host command xch)"}, (20, Y), copy.deepcopy(zmq))
add("deint_x", "blocks_deinterleave", {"type": "complex", "num_streams": "2", "blocksize": "1", "vlen": "1",
    "comment": "output 0 = chain A, output 1 = chain B (same frame)"}, (240, Y), copy.deepcopy(deint))
xc = tmpl(val, "epy_block")
xc["parameters"] = {"_source_code": EPY_XCORR, "affinity": "", "alias": "", "maxoutbuf": "0", "minoutbuf": "0",
    "comment": "lag scan: normalised |cross-correlation| for lags -16..+16 frames (source v5/grc/v5_xcorr_epy.py)",
    "window": "x_win", "max_lag": "16"}
add("xcorr", "epy_block", {}, (440, Y - 120), xc)
add("lag_view", "qtgui_vector_sink_f", {"name": "'Lag scan: where A and B match best (peak at lag 0 = same frame = coherent start)'",
    "vlen": "33", "x_start": "-16", "x_step": "1", "x_axis_label": "'lag [frames] (+k: chain B is k frames early)'",
    "y_axis_label": "'match'", "x_units": "''", "y_units": "'dB'", "ref_level": "0", "grid": "True", "autoscale": "False",
    "ymin": "-40", "ymax": "3", "nconnections": "1", "update_time": "0.10", "gui_hint": "tabs@2: 1,0,1,2",
    "label1": "'A vs B'"}, (640, Y - 120), copy.deepcopy(vsink))
add("xs", "variable_function_probe", {"block_id": "xcorr", "function_name": "summary", "function_args": "",
    "poll_rate": "4", "value": "''"}, (840, Y - 220))
add("lbl_xs", "variable_qtgui_label", {"label": "Lag scan", "type": "string", "value": "xs", "formatter": "None",
    "gui_hint": "tabs@2: 0,0,1,2"}, (840, Y - 130), tmpl(val, "variable_qtgui_label"))
add("xab", "blocks_multiply_conjugate_cc", {"vlen": "1"}, (640, Y))
add("avg_ab", "blocks_moving_average_xx", {"type": "complex", "length": "avg_n", "scale": "1.0 / avg_n", "max_iter": "4000", "vlen": "1"},
    (840, Y), copy.deepcopy(mavg))
add("dec_ab", "blocks_keep_one_in_n", {"type": "complex", "n": "avg_n", "vlen": "1"}, (1040, Y), copy.deepcopy(keep))
add("arg_ab", "blocks_complex_to_arg", {"vlen": "1"}, (1240, Y))
add("deg_ab", "blocks_multiply_const_vxx", {"type": "float", "const": "57.29578", "vlen": "1"}, (1440, Y))
add("mag_ab", "blocks_complex_to_mag", {"vlen": "1"}, (1240, Y + 100))
add("fl_ab", "blocks_add_const_vxx", {"type": "float", "const": "1e-12", "vlen": "1"}, (1340, Y + 100), copy.deepcopy(addc))
add("db_ab", "blocks_nlog10_ff", {"n": "20", "vlen": "1", "k": "0"}, (1440, Y + 100), copy.deepcopy(nlog))
for s_, port, yy in (("a", 0, Y + 200), ("b", 1, Y + 300)):
    add("p_" + s_, "blocks_complex_to_mag_squared", {"vlen": "1"}, (640, yy), copy.deepcopy(msq))
    add("avgp_" + s_, "blocks_moving_average_xx", {"type": "float", "length": "avg_n", "scale": "1.0 / avg_n", "max_iter": "4000",
        "vlen": "1"}, (840, yy), copy.deepcopy(mavg))
    add("decp_" + s_, "blocks_keep_one_in_n", {"type": "float", "n": "avg_n", "vlen": "1"}, (1040, yy), copy.deepcopy(keep))
    add("flp_" + s_, "blocks_add_const_vxx", {"type": "float", "const": "1e-24", "vlen": "1"}, (1140, yy), copy.deepcopy(addc))
    add("dbp_" + s_, "blocks_nlog10_ff", {"n": "-10", "vlen": "1", "k": "0"}, (1240, yy), copy.deepcopy(nlog))
    conn("deint_x", port, "p_" + s_, 0); conn("p_" + s_, 0, "avgp_" + s_, 0); conn("avgp_" + s_, 0, "decp_" + s_, 0)
    conn("decp_" + s_, 0, "flp_" + s_, 0); conn("flp_" + s_, 0, "dbp_" + s_, 0)
add("coh", "blocks_add_xx", {"type": "float", "num_inputs": "3", "vlen": "1",
    "comment": "coherence [dB] = 20 log|<A B*>| - 10 log<|A|2> - 10 log<|B|2>  (0 dB = fully coherent)"}, (1640, Y + 200))
add("phase_view", "qtgui_time_sink_x", {"type": "float", "name": "'Phase A - B, selected channel, 10 ms average [deg] (stable line = fixed phase relation)'",
    "size": "500", "srate": "ch_rate / avg_n", "autoscale": "False", "ymin": "-180", "ymax": "180", "nconnections": "1",
    "update_time": "0.10", "entags": "False", "ylabel": "'phase'", "yunit": "'deg'", "gui_hint": "tabs@2: 2,0,1,1",
    "label1": "'A - B'"}, (1840, Y), copy.deepcopy(tsink))
add("coh_view", "qtgui_time_sink_x", {"type": "float", "name": "'Coherence A-B, selected channel, 10 ms average [dB] (0 = fully coherent)'",
    "size": "500", "srate": "ch_rate / avg_n", "autoscale": "False", "ymin": "-40", "ymax": "3", "nconnections": "1",
    "update_time": "0.10", "entags": "False", "ylabel": "'coherence'", "yunit": "'dB'", "gui_hint": "tabs@2: 2,1,1,1",
    "label1": "'A vs B'"}, (1840, Y + 200), copy.deepcopy(tsink))
conn("zmq_x", 0, "deint_x", 0)
conn("deint_x", 0, "xcorr", 0); conn("deint_x", 1, "xcorr", 1); conn("xcorr", 0, "lag_view", 0)
conn("deint_x", 0, "xab", 0); conn("deint_x", 1, "xab", 1)
conn("xab", 0, "avg_ab", 0); conn("avg_ab", 0, "dec_ab", 0); conn("dec_ab", 0, "arg_ab", 0); conn("arg_ab", 0, "deg_ab", 0)
conn("deg_ab", 0, "phase_view", 0); conn("dec_ab", 0, "mag_ab", 0); conn("mag_ab", 0, "fl_ab", 0); conn("fl_ab", 0, "db_ab", 0)
conn("db_ab", 0, "coh", 0); conn("dbp_a", 0, "coh", 1); conn("dbp_b", 0, "coh", 2); conn("coh", 0, "coh_view", 0)
conn("deint_x", 0, "v5link", 0)

# ------------------------------------------------------------------ layout fix (Python snippet, runs after the window is built)
# The QT time raster asks for >= 653 px; two side by side make tab 1 wider than a 1366 px screen (22 px horizontal
# scroll, the threshold control's edge cut off). Allow them to shrink.
add("raster_width", "snippet", {"section": "main_after_init", "priority": "0",
    "code": "self._raster_a_win.setMinimumWidth(1)\nself._raster_b_win.setMinimumWidth(1)",
    "comment": "let the two activity rasters shrink below their 653 px minimum (no horizontal scroll at 1366 px)"}, (20, 700))

# ------------------------------------------------------------------ host link (embedded python)
epy = tmpl(val, "epy_block")
epy["parameters"] = {"_source_code": EPY, "affinity": "", "alias": "", "maxoutbuf": "0", "minoutbuf": "0",
    "comment": "host link: controls -> host control :5560, metadata :5561 -> status lines (source v5/grc/v5_link_epy.py)",
    "meta_addr": "meta", "ctl_addr": "ctl", "rx_a": "rx_a", "rx_b": "rx_b", "thr": "thr", "gain": "gain", "bw": "bw",
    "freq_mhz": "freq_mhz", "sw_mask": "sw_mask", "xch": "sel", "btn_start": "btn_start", "btn_stop": "btn_stop", "btn_resync": "btn_resync",
    "timeout_s": "20.0", "armed": "1"}
add("v5link", "epy_block", {}, (1640, 1800), epy)

doc = {"options": opt, "blocks": blocks, "connections": conns, "metadata": {"file_format": 1}}
out = os.path.join(HERE, "chan16_v5_operator.grc")
with open(out, "w") as fh:
    yaml.safe_dump(doc, fh, default_flow_style=False, sort_keys=False, width=100)
print("wrote %s: %d blocks, %d connections" % (out, len(blocks), len(conns)))

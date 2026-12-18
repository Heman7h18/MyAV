#!/usr/bin/env python3
"""build_chan16_v5_operator_indiv.py -- generates chan16_v5_operator_indiv.grc.
Provides individual LO and typed Bandwidth controls for each SBX daughterboard.
Run with:
    /home/avgarde/miniconda3/envs/sdr_env/bin/python v5/grc/build_chan16_v5_operator_indiv.py
then compile:
    /home/avgarde/miniconda3/envs/sdr_env/bin/grcc v5/grc/chan16_v5_operator_indiv.grc -o v5/grc
"""
import copy, os, yaml

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
val = yaml.safe_load(open(os.path.join(ROOT, "chan16_v45_validate.grc")))
soak = yaml.safe_load(open(os.path.join(ROOT, "soak_2stream.grc")))
EPY = open(os.path.join(HERE, "v5_link_indiv_epy.py")).read()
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
    "id": "chan16_v5_operator_indiv", "title": "v5 operator (Individual LO & BW) -- 16-channel PFB x 2 chains",
    "description": "Operator window with independent LO and typed BW per SBX board", "author": "Avgarde Systems", "window_size": "1800,1050",
    "comment": ("OPERATOR WINDOW with INDEPENDENT LO & BW per SBX board.\n"
                "Start the host FIRST (terminal 1):\n"
                "  ./v5/host/rx_channelize_v5 --ant 0,2\n"
                "then (terminal 2) conda activate sdr_env; python3 v5/grc/chan16_v5_operator_indiv.py\n")})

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

# ------------------------------------------------------------------ controls (rows 5..8)
rng, btn = tmpl(val, "variable_qtgui_range"), tmpl(val, "variable_qtgui_push_button")

# Row 5: Individual LO and Typed Bandwidth for A and B
add("freq_mhz_a", "variable_qtgui_entry", {"label": "LO A MHz (Enter)", "type": "real",
    "value": "446.10625", "gui_hint": "5,0,1,2"}, (640, 20))
add("bw_khz_a", "variable_qtgui_entry", {"label": "BW A kHz (Enter)", "type": "real",
    "value": "200", "gui_hint": "5,2,1,2"}, (640, 110))
add("freq_mhz_b", "variable_qtgui_entry", {"label": "LO B MHz (Enter)", "type": "real",
    "value": "446.10625", "gui_hint": "5,4,1,2"}, (640, 200))
add("bw_khz_b", "variable_qtgui_entry", {"label": "BW B kHz (Enter)", "type": "real",
    "value": "200", "gui_hint": "5,6,1,2"}, (640, 290))

# Row 6: Gain, Threshold, Channel
add("gain", "variable_qtgui_range", {"label": "RX gain dB", "rangeType": "float", "value": "30", "start": "0",
    "stop": "31.5", "step": "0.5", "widget": "counter_slider", "orient": "QtCore.Qt.Horizontal", "min_len": "110",
    "gui_hint": "6,0,1,2"}, (840, 20), copy.deepcopy(rng))
add("thr", "variable_qtgui_range", {"label": "Threshold dB", "rangeType": "float", "value": "9.0",
    "start": "6.0", "stop": "24.0", "step": "0.5", "widget": "counter_slider", "orient": "QtCore.Qt.Horizontal",
    "min_len": "110", "gui_hint": "6,2,1,2"}, (840, 110), copy.deepcopy(rng))
add("sel", "variable_qtgui_range", {"label": "Channel", "rangeType": "int", "value": "0", "start": "0",
    "stop": "15", "step": "1", "widget": "counter_slider", "orient": "QtCore.Qt.Horizontal", "min_len": "110",
    "gui_hint": "6,4,1,2"}, (840, 200), copy.deepcopy(rng))

# Row 7: Action Buttons
for j, (b, lab) in enumerate((("start", "START (coherent)"), ("stop", "STOP"), ("resync", "RESYNC (restart)"))):
    add("btn_" + b, "variable_qtgui_push_button", {"label": lab, "type": "int", "value": "0", "pressed": "1", "released": "0",
        "gui_hint": "7,%d,1,2" % (2 * j)}, (840, 290 + 90 * j), copy.deepcopy(btn))

# Row 8: Antennas 1..8
for a in range(1, 9):
    add("a%d" % a, "variable_qtgui_check_box", {"label": "Ant %d (Y%d)" % (a, a - 1), "type": "int", "value": "0",
        "true": "1", "false": "0", "gui_hint": "8,%d,1,1" % (a - 1)}, (1040 + 120 * ((a - 1) // 4), 20 + 90 * ((a - 1) % 4)))

add("sw_mask", "variable", {"value": " + ".join("a%d * %d" % (a, 1 << (a - 1)) for a in range(1, 9)),
    "comment": "SN74LV8153 byte: Y0 = antenna 1 ... Y7 = antenna 8"}, (1040, 380))

# ------------------------------------------------------------------ derived variables per chain
# Chain A
add("bw_a", "variable", {"value": "bw_khz_a * 1e3 if bw_khz_a < 10000 else bw_khz_a", "comment": "accepts kHz or raw Hz"}, (1280, 20))
add("spacing_a", "variable", {"value": "bw_a / 16.0"}, (1280, 80))
add("ch_rate_a", "variable", {"value": "2.0 * bw_a / 16.0"}, (1280, 140))
add("lo_a", "variable", {"value": "freq_mhz_a * 1e6"}, (1280, 200))
add("fc_sel_a", "variable", {"value": "lo_a + (sel if sel < 8 else sel - 16) * spacing_a"}, (1280, 260))
add("keep_n_a", "variable", {"value": "max(1, int(bw_a / 8.0 / 10.0))"}, (1280, 320))

# Chain B
add("bw_b", "variable", {"value": "bw_khz_b * 1e3 if bw_khz_b < 10000 else bw_khz_b", "comment": "accepts kHz or raw Hz"}, (1480, 20))
add("spacing_b", "variable", {"value": "bw_b / 16.0"}, (1480, 80))
add("ch_rate_b", "variable", {"value": "2.0 * bw_b / 16.0"}, (1480, 140))
add("lo_b", "variable", {"value": "freq_mhz_b * 1e6"}, (1480, 200))
add("fc_sel_b", "variable", {"value": "lo_b + (sel if sel < 8 else sel - 16) * spacing_b"}, (1480, 260))
add("keep_n_b", "variable", {"value": "max(1, int(bw_b / 8.0 / 10.0))"}, (1480, 320))

# Shared correlation parameters
add("avg_n", "variable", {"value": "max(8, int(ch_rate_a * 0.01))"}, (1680, 20))
add("x_win", "variable", {"value": "2048"}, (1680, 80))

add("tabs", "qtgui_tab_widget", {"num_tabs": "3", "label0": "Activity (power + raster)", "label1": "Channel (spectrum, waterfall, I/Q)",
    "label2": "A vs B (phase, coherence)", "gui_hint": "9,0,10,8"}, (1680, 140))

# ------------------------------------------------------------------ per-chain signal paths
zmq = tmpl(val, "zeromq_sub_source"); deint = tmpl(val, "blocks_deinterleave"); sel_block = tmpl(val, "blocks_selector")
keep = tmpl(val, "blocks_keep_one_in_n"); nlog = tmpl(val, "blocks_nlog10_ff"); msq = tmpl(val, "blocks_complex_to_mag_squared")
fsink = tmpl(val, "qtgui_freq_sink_x"); vsink = tmpl(val, "qtgui_vector_sink_f"); s2v = tmpl(val, "blocks_stream_to_vector")
iir = tmpl(val, "single_pole_iir_filter_xx"); addc = tmpl(val, "blocks_add_const_vxx"); tsink = tmpl(soak, "qtgui_time_sink_x")
mavg = tmpl(soak, "blocks_moving_average_xx")

for s, col in (("a", 0), ("b", 1)):
    A = "Chain %s" % s.upper(); Y = 1000 + 500 * col
    kn = "keep_n_" + s; cr = "ch_rate_" + s; fcs = "fc_sel_" + s; bw_var = "bw_" + s
    add("zmq_" + s, "zeromq_sub_source", {"address": "data_" + s, "type": "complex", "vlen": "1", "timeout": "100", "hwm": "64",
        "pass_tags": "False", "comment": A + ": the host's rebuilt 16-channel stream"}, (20, Y), copy.deepcopy(zmq))
    add("s2v_" + s, "blocks_stream_to_vector", {"type": "complex", "num_items": "16", "vlen": "1"}, (240, Y), copy.deepcopy(s2v))
    add("msq_" + s, "blocks_complex_to_mag_squared", {"vlen": "16"}, (440, Y), copy.deepcopy(msq))
    add("iir_" + s, "single_pole_iir_filter_xx", {"type": "float", "alpha": "0.002", "vlen": "16"}, (640, Y), copy.deepcopy(iir))
    add("keep_" + s, "blocks_keep_one_in_n", {"type": "float", "n": kn, "vlen": "16"}, (840, Y), copy.deepcopy(keep))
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
        "output_index": "0", "enabled": "True", "vlen": "1"}, (440, Y + 200), copy.deepcopy(sel_block))
    add("spec_" + s, "qtgui_freq_sink_x", {"name": "'%s: selected channel spectrum'" % A, "fc": fcs, "bw": cr,
        "type": "complex", "nconnections": "1", "autoscale": "False", "ymin": "-140", "ymax": "10",
        "gui_hint": "tabs@1: 0,%d,1,1" % col}, (640, Y + 200), copy.deepcopy(fsink))
    add("wf_" + s, "qtgui_waterfall_sink_x", {"type": "complex", "name": "'%s: selected channel waterfall'" % A, "fftsize": "512",
        "fc": fcs, "bw": cr, "int_min": "-130", "int_max": "-20", "update_time": "0.05", "nconnections": "1",
        "gui_hint": "tabs@1: 1,%d,1,1" % col}, (640, Y + 300))
    add("iq_" + s, "qtgui_time_sink_x", {"type": "complex", "name": "'%s: selected channel I/Q'" % A, "size": "1024",
        "srate": cr, "autoscale": "True", "ymin": "-1", "ymax": "1", "nconnections": "1", "update_time": "0.10",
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
        "comment": "chain probe: loudest channel + GUI receive rate",
        "name": "'rx%d' % rx_" + s, "bw": bw_var, "keep_n": kn}
    add("probe_" + s, "epy_block", {}, (1640, Y + 200), pr)
    add("pl_" + s, "variable_function_probe", {"block_id": "probe_" + s, "function_name": "line", "function_args": "",
        "poll_rate": "2", "value": "''"}, (1840, Y + 200))
    add("lbl_pl_" + s, "variable_qtgui_label", {"label": "Chain " + s.upper(), "type": "string", "value": "pl_" + s,
        "formatter": "None", "gui_hint": "tabs@0: 2,%d,1,1" % col}, (1840, Y + 290), tmpl(val, "variable_qtgui_label"))

# ------------------------------------------------------------------ A vs B: pair stream
Y = 2100
add("zmq_x", "zeromq_sub_source", {"address": "pairs", "type": "complex", "vlen": "1", "timeout": "100", "hwm": "64",
    "pass_tags": "False", "comment": "A-B pairs of selected channel"}, (20, Y), copy.deepcopy(zmq))
add("deint_x", "blocks_deinterleave", {"type": "complex", "num_streams": "2", "blocksize": "1", "vlen": "1"}, (240, Y), copy.deepcopy(deint))
xc = tmpl(val, "epy_block")
xc["parameters"] = {"_source_code": EPY_XCORR, "affinity": "", "alias": "", "maxoutbuf": "0", "minoutbuf": "0",
    "comment": "lag scan: normalised cross-correlation", "window": "x_win", "max_lag": "16"}
add("xcorr", "epy_block", {}, (440, Y - 120), xc)
add("lag_view", "qtgui_vector_sink_f", {"name": "'Lag scan: where A and B match best'",
    "vlen": "33", "x_start": "-16", "x_step": "1", "x_axis_label": "'lag [frames]'",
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
add("coh", "blocks_add_xx", {"type": "float", "num_inputs": "3", "vlen": "1"}, (1640, Y + 200))
add("phase_view", "qtgui_time_sink_x", {"type": "float", "name": "'Phase A - B, selected channel [deg]'",
    "size": "500", "srate": "ch_rate_a / avg_n", "autoscale": "False", "ymin": "-180", "ymax": "180", "nconnections": "1",
    "update_time": "0.10", "entags": "False", "ylabel": "'phase'", "yunit": "'deg'", "gui_hint": "tabs@2: 2,0,1,1",
    "label1": "'A - B'"}, (1840, Y), copy.deepcopy(tsink))
add("coh_view", "qtgui_time_sink_x", {"type": "float", "name": "'Coherence A - B, selected channel [dB]'",
    "size": "500", "srate": "ch_rate_a / avg_n", "autoscale": "False", "ymin": "-40", "ymax": "3", "nconnections": "1",
    "update_time": "0.10", "entags": "False", "ylabel": "'coherence'", "yunit": "'dB'", "gui_hint": "tabs@2: 2,1,1,1",
    "label1": "'A vs B'"}, (1840, Y + 200), copy.deepcopy(tsink))

conn("zmq_x", 0, "deint_x", 0)
conn("deint_x", 0, "xcorr", 0); conn("deint_x", 1, "xcorr", 1); conn("xcorr", 0, "lag_view", 0)
conn("deint_x", 0, "xab", 0); conn("deint_x", 1, "xab", 1)
conn("xab", 0, "avg_ab", 0); conn("avg_ab", 0, "dec_ab", 0); conn("dec_ab", 0, "arg_ab", 0); conn("arg_ab", 0, "deg_ab", 0)
conn("deg_ab", 0, "phase_view", 0); conn("dec_ab", 0, "mag_ab", 0); conn("mag_ab", 0, "fl_ab", 0); conn("fl_ab", 0, "db_ab", 0)
conn("db_ab", 0, "coh", 0); conn("dbp_a", 0, "coh", 1); conn("dbp_b", 0, "coh", 2); conn("coh", 0, "coh_view", 0)
conn("deint_x", 0, "v5link", 0)

add("raster_width", "snippet", {"section": "main_after_init", "priority": "0",
    "code": "self._raster_a_win.setMinimumWidth(1)\nself._raster_b_win.setMinimumWidth(1)",
    "comment": "allow rasters to shrink"}, (20, 700))

# ------------------------------------------------------------------ host link (embedded python)
epy_indiv = tmpl(val, "epy_block")
epy_indiv["parameters"] = {
    "_source_code": EPY, "affinity": "", "alias": "", "maxoutbuf": "0", "minoutbuf": "0",
    "comment": "host link with independent LO and BW per chain",
    "meta_addr": "meta", "ctl_addr": "ctl", "rx_a": "rx_a", "rx_b": "rx_b", "thr": "thr", "gain": "gain",
    "bw_a": "bw_a", "bw_b": "bw_b", "freq_mhz_a": "freq_mhz_a", "freq_mhz_b": "freq_mhz_b",
    "sw_mask": "sw_mask", "xch": "sel", "btn_start": "btn_start", "btn_stop": "btn_stop", "btn_resync": "btn_resync",
    "timeout_s": "20.0", "armed": "1"
}
add("v5link", "epy_block", {}, (1640, 1800), epy_indiv)

doc = {"options": opt, "blocks": blocks, "connections": conns, "metadata": {"file_format": 1}}
out = os.path.join(HERE, "chan16_v5_operator_indiv.grc")
with open(out, "w") as fh:
    yaml.safe_dump(doc, fh, default_flow_style=False, sort_keys=False, width=100)
print("wrote %s: %d blocks, %d connections" % (out, len(blocks), len(conns)))

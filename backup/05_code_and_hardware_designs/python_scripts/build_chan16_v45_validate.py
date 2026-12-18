#!/usr/bin/env python3
"""build_chan16_v45_validate.py -- generates chan16_v45_validate.grc (GNU Radio 3.10.1.1).
Local only (HemP / Avgarde Systems), 2026-10-01. Run with the sdr_env python (needs PyYAML):
    /home/avgarde/miniconda3/envs/sdr_env/bin/python build_chan16_v45_validate.py
then compile:  grcc chan16_v45_validate.grc -o .

The validation flowgraph for the v4.5 gated image, fed by `rx_channelize_multi_v4 --v4 --ant 0,2`:
  per antenna  ZMQ SUB (the rebuilt v3 stream) -> per-channel power vector (16 bars, dBFS)
               ZMQ SUB -> deinterleave 16 -> selector -> spectrum of the selected channel
  host link    embedded block (source host_v4/v45_link_epy.py): status line per antenna from the
               host metadata socket (open channels, rec/s, frames/s, packets/s, errors) and the
               controls -> host control socket: threshold slider, bandwidth chooser, Start / Stop /
               Reset buttons per antenna (Reset is refused by the host while streaming).
Block templates are copied from soak_2stream.grc and the certified decoder, so every parameter
set is one that already compiles here. Addresses are `parameter` blocks (command-line options),
so the flowgraph can be pointed at a test host. The certified decoder GRC is not touched; both can
run at once (ZMQ PUB fans out), but a bandwidth change breaks the decoder (it assumes 200 kS/s).
"""
import copy, os, yaml

HERE = os.path.dirname(os.path.abspath(__file__))
soak = yaml.safe_load(open(os.path.join(HERE, "soak_2stream.grc")))
dec = yaml.safe_load(open(os.path.join(HERE, "chan16_voice_decoder_dsd.grc")))
EPY = open(os.path.join(HERE, "host_v4", "v45_link_epy.py")).read()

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

# ------------------------------------------------------------------ options
opt = copy.deepcopy(soak["options"])
opt["parameters"].update({
    "id": "chan16_v45_validate", "title": "v4.5 gated channelizer -- validation (2 antennas). Start/Stop/bandwidth also affect a running DMR decoder",
    "description": "Per-channel power, selected-channel spectrum, host status and live controls",
    "author": "HemP", "window_size": "1700,1000",
    "comment": ("VALIDATION VIEWER for the v4.5 activity-gated image. Start the host FIRST:\n"
                "  ./rx_channelize_multi_v4 --v4 --ant 0,2 --secs 0\n"
                "Data: tcp 5555 (ant0) / 5556 (ant2), the rebuilt v3 stream (silent channels are 0).\n"
                "Status: host metadata :5561. Controls: host control :5560 (threshold, bandwidth,\n"
                "Start = stop+drain+reset+start, Stop, Reset only while stopped).\n"
                "A bandwidth change also changes what the certified DMR decoder sees: keep 200 kS/s there.")})

y = 20
# ------------------------------------------------------------------ command-line parameters
for nm, lab, val in [("data_a", "data stream, first --ant", "tcp://127.0.0.1:5555"),
                     ("data_b", "data stream, second --ant", "tcp://127.0.0.1:5556"),
                     ("meta", "host metadata", "tcp://127.0.0.1:5561"),
                     ("ctl", "host control", "tcp://127.0.0.1:5560")]:
    add(nm, "parameter", {"label": lab, "type": "str", "value": val, "short_id": "", "hide": "none"}, (20, y)); y += 90
for nm, lab, typ, val in [("ant_a", "antenna of the first --ant", "intx", "0"),
                          ("ant_b", "antenna of the second --ant", "intx", "2"),
                          ("lo", "RX LO in Hz for the frequency axis (the host publishes its achieved LO)", "intx", "446105006")]:
    add(nm, "parameter", {"label": lab, "type": typ, "value": val, "short_id": "", "hide": "none"}, (20, y)); y += 90

# ------------------------------------------------------------------ variables + controls

rng = tmpl(dec, "variable_qtgui_range")
chooser = tmpl(soak, "variable_qtgui_chooser")
for s, ant, col in (("a", "ant_a", 0), ("b", "ant_b", 1)):
    A = "A (1st --ant)" if s == "a" else "B (2nd --ant)"
    AL = s.upper()                           # short label prefix: the text needs the width
    add("thr_" + s, "variable_qtgui_range", {"label": A + " threshold [dB over floor]", "rangeType": "float",
        "value": "9.0", "start": "6.0", "stop": "24.0", "step": "0.5", "widget": "counter_slider",
        "orient": "QtCore.Qt.Horizontal", "min_len": "150", "gui_hint": "9,%d,1,1" % col,
        "comment": "SR 137 THRESH_T via host control (RTL clamps >= 6 dB)"}, (480, 20 + 360 * col), copy.deepcopy(rng))
    add("bw_" + s, "variable_qtgui_chooser", {"label": A + " bandwidth (DDC rate) [S/s]", "type": "real",
        "value": "200e3", "num_opts": "0", "options": "[100e3, 200e3, 400e3, 1e6, 2e6]",
        "labels": "['100 kS/s', '200 kS/s (PMR446, decoder)', '400 kS/s', '1 MS/s', '2 MS/s']",
        "widget": "combo_box", "orient": "Qt.QHBoxLayout", "gui_hint": "10,%d,1,1" % col,
        "comment": "live DDC rate change via host control (H2); the GUI axes follow"}, (480, 110 + 360 * col), copy.deepcopy(chooser))
    add("sel_" + s, "variable_qtgui_range", {"label": A + " channel to inspect", "rangeType": "int",
        "value": "0", "start": "0", "stop": "15", "step": "1", "widget": "counter_slider",
        "orient": "QtCore.Qt.Horizontal", "min_len": "150", "gui_hint": "11,%d,1,1" % col}, (480, 200 + 360 * col), copy.deepcopy(rng))
    for j, (b, lab) in enumerate((("start", "Start (stop, drain, reset, start)"), ("stop", "Stop"),
                                  ("reset", "Reset (only while stopped)"),
                                  ("resend", "Resend threshold + bandwidth"))):
        add("%s_%s" % (b, s), "variable_qtgui_push_button", {"label": "%s %s" % (A, lab), "type": "int",
            "value": "0", "pressed": "1", "released": "0", "gui_hint": "%d,%d,1,1" % (12 + j, col)},
            (700, 20 + 90 * j + 360 * col))
    add("spacing_" + s, "variable", {"value": "bw_%s / 16.0" % s}, (920, 20 + 360 * col))
    add("ch_rate_" + s, "variable", {"value": "2.0 * bw_%s / 16.0" % s,
        "comment": "M/2-oversampled: per-channel rate = 2 x spacing"}, (920, 90 + 360 * col))
    add("fc_" + s, "variable", {"value": "lo + (sel_%s if sel_%s < 8 else sel_%s - 16) * spacing_%s" % (s, s, s, s)}, (920, 160 + 360 * col))
    add("keep_n_" + s, "variable", {"value": "max(1, int(bw_%s / 8.0 / 10.0))" % s,
        "comment": "frames/s = bw/8 -> 10 power updates per second"}, (920, 230 + 360 * col))
    add("st_" + s, "variable_function_probe", {"block_id": "v45_" + s, "function_name": "status",
        "function_args": "", "poll_rate": "4", "value": "'waiting for the host...'"}, (1120, 20 + 360 * col))
    # three short full-width lines per antenna (a toolbar label wider than its bar would be hidden)
    add("lbl_" + s, "variable_qtgui_label", {"label": AL, "type": "string", "value": "st_" + s,
        "formatter": "None", "gui_hint": "%d,0,1,2" % (3 * col)}, (1120, 110 + 360 * col))
    add("al_" + s, "variable_function_probe", {"block_id": "v45_" + s, "function_name": "alerts",
        "function_args": "", "poll_rate": "4", "value": "''"}, (1320, 20 + 360 * col))
    add("lbl_al_" + s, "variable_qtgui_label", {"label": AL + " alerts", "type": "string", "value": "al_" + s,
        "formatter": "None", "gui_hint": "%d,0,1,2" % (3 * col + 1)}, (1320, 110 + 360 * col))
    add("ev_" + s, "variable_function_probe", {"block_id": "v45_" + s, "function_name": "last_msg",
        "function_args": "", "poll_rate": "4", "value": "''"}, (1120, 200 + 360 * col))
    add("lbl_ev_" + s, "variable_qtgui_label", {"label": AL + " last", "type": "string", "value": "ev_" + s,
        "formatter": "None", "gui_hint": "%d,0,1,2" % (3 * col + 2)}, (1120, 290 + 360 * col))

# ------------------------------------------------------------------ signal path, per antenna
zmq = tmpl(soak, "zeromq_sub_source"); deint = tmpl(soak, "blocks_deinterleave"); sel = tmpl(soak, "blocks_selector")
keep = tmpl(soak, "blocks_keep_one_in_n"); nlog = tmpl(soak, "blocks_nlog10_ff"); msq = tmpl(soak, "blocks_complex_to_mag_squared")
fsink = tmpl(soak, "qtgui_freq_sink_x")
for s, col in (("a", 0), ("b", 1)):
    A = "A (1st --ant)" if s == "a" else "B (2nd --ant)"; Y = 1000 + 400 * col
    add("zmq_" + s, "zeromq_sub_source", {"address": "data_" + s, "comment": A + ": rebuilt v3 stream from host v4",
        "type": "complex", "vlen": "1", "timeout": "100", "hwm": "64", "pass_tags": "False"}, (20, Y), copy.deepcopy(zmq))
    add("s2v_" + s, "blocks_stream_to_vector", {"type": "complex", "num_items": "16", "vlen": "1",
        "comment": "one frame = channels 0..15 (the host publishes whole frames only)"}, (240, Y))
    add("msq_" + s, "blocks_complex_to_mag_squared", {"vlen": "16", "comment": ""}, (440, Y), copy.deepcopy(msq))
    add("iir_" + s, "single_pole_iir_filter_xx", {"type": "float", "alpha": "0.002", "vlen": "16",
        "comment": "about 500 frames = 20 ms at 200 kS/s"}, (640, Y))
    add("keep_" + s, "blocks_keep_one_in_n", {"type": "float", "n": "keep_n_" + s, "vlen": "16", "comment": ""}, (840, Y), copy.deepcopy(keep))
    add("floor_" + s, "blocks_add_const_vxx", {"type": "float", "const": "[1e-13] * 16", "vlen": "16",
        "comment": "silent (zero-filled) channels read -130 dBFS instead of -inf"}, (1040, Y))
    add("db_" + s, "blocks_nlog10_ff", {"n": "10", "vlen": "16", "k": "0", "comment": ""}, (1240, Y), copy.deepcopy(nlog))
    add("pow_" + s, "qtgui_vector_sink_f", {"name": "'%s per-channel power (gated: silent channels sit at -130)'" % A,
        "vlen": "16", "x_start": "0", "x_step": "1", "x_axis_label": "'channel'", "y_axis_label": "'power'",
        "x_units": "''", "y_units": "'dBFS'", "ref_level": "0", "grid": "True", "autoscale": "False",
        "average": "1.0", "ymin": "-130", "ymax": "0", "nconnections": "1", "update_time": "0.10",
        "gui_hint": "6,%d,1,1" % col, "showports": "False", "label1": "'%s'" % A, "width1": "2",
        "color1": '"blue"', "alpha1": "1.0"}, (1440, Y))
    add("deint_" + s, "blocks_deinterleave", {"type": "complex", "num_streams": "16", "blocksize": "1", "vlen": "1",
        "comment": "output k = channel k"}, (240, Y + 160), copy.deepcopy(deint))
    add("chsel_" + s, "blocks_selector", {"type": "complex", "num_inputs": "16", "num_outputs": "1",
        "input_index": "sel_" + s, "output_index": "0", "enabled": "True", "vlen": "1",
        "comment": "drains all 16, forwards one"}, (440, Y + 160), copy.deepcopy(sel))
    f = copy.deepcopy(fsink)
    add("spec_" + s, "qtgui_freq_sink_x", {"name": "'%s selected channel'" % A, "fc": "fc_" + s, "bw": "ch_rate_" + s,
        "type": "complex", "nconnections": "1", "gui_hint": "7,%d,2,1" % col, "autoscale": "False",
        "ymin": "-140", "ymax": "10",
        "comment": "fixed y-range: a zero-filled (silent) channel would drag autoscale to about -380 dB"}, (640, Y + 160), f)
    conn("zmq_" + s, 0, "s2v_" + s, 0); conn("s2v_" + s, 0, "msq_" + s, 0); conn("msq_" + s, 0, "iir_" + s, 0)
    conn("iir_" + s, 0, "keep_" + s, 0); conn("keep_" + s, 0, "floor_" + s, 0); conn("floor_" + s, 0, "db_" + s, 0)
    conn("db_" + s, 0, "pow_" + s, 0); conn("db_" + s, 0, "v45_" + s, 0)
    conn("zmq_" + s, 0, "deint_" + s, 0)
    for k in range(16):
        conn("deint_" + s, k, "chsel_" + s, k)
    conn("chsel_" + s, 0, "spec_" + s, 0)

# ------------------------------------------------------------------ host link per antenna (embedded python)
# One block per antenna, each fed only by its own power path: a stopped antenna cannot stall the other.
for s, col in (("a", 0), ("b", 1)):
    epy = tmpl(dec, "epy_block")
    epy["parameters"] = {"_source_code": EPY, "affinity": "", "alias": "", "maxoutbuf": "0", "minoutbuf": "0",
        "comment": "host link: status <- metadata, controls -> control (source host_v4/v45_link_epy.py)",
        "meta_addr": "meta", "ctl_addr": "ctl", "data_addr": "data_" + s, "ant": "ant_" + s, "lo": "lo",
        "thr": "thr_" + s, "bw": "bw_" + s,
        "btn_start": "start_" + s, "btn_stop": "stop_" + s, "btn_reset": "reset_" + s, "btn_resend": "resend_" + s,
        "timeout_s": "20.0"}
    add("v45_" + s, "epy_block", {}, (1640, 1100 + 400 * col), epy)

doc = {"options": opt, "blocks": blocks, "connections": conns, "metadata": {"file_format": 1}}
out = os.path.join(HERE, "chan16_v45_validate.grc")
with open(out, "w") as fh:
    yaml.safe_dump(doc, fh, default_flow_style=False, sort_keys=False, width=100)
print("wrote %s: %d blocks, %d connections" % (out, len(blocks), len(conns)))

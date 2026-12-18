#!/usr/bin/env python3
# build_antenna_select.py -- writes antenna_select.grc (GNU Radio 3.8, conda env rfnoc3) with
# antsw_client.py embedded as a Python Module, so the .grc is self-contained.
#   /home/avgarde/miniconda3/envs/rfnoc3/bin/python fp_uart/grc/build_antenna_select.py
#   /home/avgarde/miniconda3/envs/rfnoc3/bin/grcc fp_uart/grc/antenna_select.grc -o fp_uart/grc
# Local work, never published.
import os

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(HERE, "antsw_client.py")).read()


def st(x, y):
    return {"bus_sink": False, "bus_source": False, "bus_structure": None,
            "coordinate": [x, y], "rotation": 0, "state": "enabled"}


blocks = [
    {"name": "antsw", "id": "epy_module", "parameters": {"alias": "", "comment": "", "source_code": src},
     "states": st(16, 120)},
    {"name": "host_addr", "id": "parameter",
     "parameters": {"alias": "", "comment": "", "hide": "none", "label": "antsw_host control address",
                    "short_id": "", "type": "str", "value": "tcp://127.0.0.1:5570"},
     "states": st(200, 16)},
    {"name": "client", "id": "variable",
     "parameters": {"comment": "the ZMQ client (one per process; armed by the probes)", "value": "antsw.connect(host_addr)"},
     "states": st(200, 120)},
    {"name": "ant", "id": "variable_qtgui_chooser",
     "parameters": {"comment": "", "gui_hint": "0,0,1,2", "label": "Antenna (LV8153 Y0 = ant 1 ... Y7 = ant 8)",
                    "label0": "", "label1": "", "label2": "", "label3": "", "label4": "",
                    "labels": str(["none"] + ["ant %d" % n for n in range(1, 9)]),
                    "num_opts": "0", "option0": "0", "option1": "1", "option2": "2", "option3": "3",
                    "option4": "4", "options": str(list(range(9))), "orient": "Qt.QHBoxLayout",
                    "type": "int", "value": "0", "widget": "radio_buttons"},
     "states": st(360, 16)},
    {"name": "sent", "id": "variable",
     "parameters": {"comment": "evaluated on every chooser change: hands the wish to the client",
                    "value": "antsw.select(ant)"},
     "states": st(360, 120)},
    {"name": "host_status", "id": "variable_function_probe",
     "parameters": {"block_id": "client", "comment": "", "function_args": "", "function_name": "status",
                    "poll_rate": "2", "value": "'waiting for antsw_host'"},
     "states": st(560, 16)},
    {"name": "last_cmd", "id": "variable_function_probe",
     "parameters": {"block_id": "client", "comment": "", "function_args": "", "function_name": "last",
                    "poll_rate": "2", "value": "'no command sent yet'"},
     "states": st(560, 120)},
    {"name": "lbl_status", "id": "variable_qtgui_label",
     "parameters": {"comment": "", "formatter": "None", "gui_hint": "1,0,1,2", "label": "Host",
                    "type": "string", "value": "host_status"},
     "states": st(760, 16)},
    {"name": "lbl_last", "id": "variable_qtgui_label",
     "parameters": {"comment": "", "formatter": "None", "gui_hint": "2,0,1,2", "label": "Last command",
                    "type": "string", "value": "last_cmd"},
     "states": st(760, 120)},
    {"name": "lbl_sent", "id": "variable_qtgui_label",
     "parameters": {"comment": "", "formatter": "None", "gui_hint": "3,0,1,2", "label": "GUI",
                    "type": "string", "value": "sent"},
     "states": st(760, 224)},
    # a minimal stream so the flowgraph has a block to run (1 kS/s of zeros, nothing else)
    {"name": "keepalive_src", "id": "blocks_null_source",
     "parameters": {"affinity": "", "alias": "", "bus_structure_source": "[[0,],]", "comment": "",
                    "maxoutbuf": "0", "minoutbuf": "0", "num_outputs": "1", "type": "byte", "vlen": "1"},
     "states": st(16, 320)},
    {"name": "keepalive_thr", "id": "blocks_throttle",
     "parameters": {"affinity": "", "alias": "", "comment": "", "ignoretag": "True", "maxoutbuf": "0",
                    "minoutbuf": "0", "samples_per_second": "1000", "type": "byte", "vlen": "1"},
     "states": st(200, 320)},
    {"name": "keepalive_sink", "id": "blocks_null_sink",
     "parameters": {"affinity": "", "alias": "", "bus_structure_sink": "[[0,],]", "comment": "",
                    "num_inputs": "1", "type": "byte", "vlen": "1"},
     "states": st(400, 320)},
]

doc = {
    "options": {
        "parameters": {
            "author": "HemP", "category": "[GRC Hier Blocks]", "cmake_opt": "", "comment": "",
            "copyright": "", "gen_cmake": "On", "gen_linking": "dynamic", "generate_options": "qt_gui",
            "description": "Live antenna selection: SN74LV8153 via the X310 front-panel UART (antsw_host)",
            "hier_block_src_path": ".:", "id": "antenna_select", "max_nouts": "0",
            "output_language": "python", "placement": "(0,0)", "qt_qss_theme": "",
            "realtime_scheduling": "", "run": "True", "run_command": "{python} -u {filename}",
            "run_options": "prompt", "sizing_mode": "fixed", "thread_safe_setters": "",
            "title": "Antenna select (start antsw_host first)", "window_size": "900,320"},
        "states": st(8, 8)},
    "blocks": blocks,
    "connections": [["keepalive_src", "0", "keepalive_thr", "0"], ["keepalive_thr", "0", "keepalive_sink", "0"]],
    "metadata": {"file_format": 1},
}


class Lit(str):
    pass


def lit_rep(d, data):
    return d.represent_scalar("tag:yaml.org,2002:str", data, style="|")


yaml.add_representer(Lit, lit_rep)
blocks[0]["parameters"]["source_code"] = Lit(src)
out = os.path.join(HERE, "antenna_select.grc")
with open(out, "w") as f:
    yaml.dump(doc, f, default_flow_style=False, sort_keys=False, width=1000)
print("wrote", out)

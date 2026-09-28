#!/usr/bin/env python3
"""
Generate a 16-channel PFB channelizer GRC file with correct freq/time displays.

Key design points:
  - PFB channelizer ALWAYS downconverts each channel to baseband (0 Hz)
  - Each channel output has sample rate = samp_rate / nchans
  - To display the ORIGINAL frequency, set fc (center frequency) on each freq sink
  - Test tones are offset +300 Hz from channel center so baseband output is a
    clean 300 Hz sinusoid (visible in both freq and time domain)
"""

import yaml
import sys

# ──────────────────────────────────────────────────────────────────────────────
# Configuration
# ──────────────────────────────────────────────────────────────────────────────
SAMP_RATE = 32000.0     # Input sample rate (Hz)
NCHANS    = 16          # Number of PFB channels
CHAN_RATE  = SAMP_RATE / NCHANS   # = 2000 Hz per channel
TONE_OFFSET = 300       # Hz offset from channel center (so output is 300 Hz baseband)
TONE_AMP  = 0.8
NOISE_AMP = 0.04
OUTPUT_FILE = "/home/avgarde/MyAV/16ch_pfb_channelizer.grc"

# Channel center frequencies:
# ch[k] center = k * chan_rate  for k = 0..7  (positive freq)
# ch[k] center = (k-16) * chan_rate for k = 8..15 (negative freq)
CHAN_CENTERS = {}
for k in range(NCHANS):
    if k <= NCHANS // 2:
        CHAN_CENTERS[k] = k * CHAN_RATE
    else:
        CHAN_CENTERS[k] = (k - NCHANS) * CHAN_RATE

# Channels to place test tones in (with offset)
TONE_CHANNELS = [1, 3, 5, 7, 10, 13]

COLORS_8 = [
    "blue", "red", "green", "black",
    "cyan", "magenta", "yellow", "dark red"
]

# ──────────────────────────────────────────────────────────────────────────────
# Helper: generate a block dict
# ──────────────────────────────────────────────────────────────────────────────

def make_states(coord, rotation=0, state="enabled"):
    return {
        "bus_sink": False,
        "bus_source": False,
        "bus_structure": None,
        "coordinate": coord,
        "rotation": rotation,
        "state": state,
    }


def make_variable(name, value, comment="", coord=[200, 8.0]):
    return {
        "name": name,
        "id": "variable",
        "parameters": {"comment": comment, "value": value},
        "states": make_states(coord),
    }


def make_sig_source(name, freq, amp="tone_amp", comment="", coord=[8, 300.0]):
    return {
        "name": name,
        "id": "analog_sig_source_x",
        "parameters": {
            "affinity": "", "alias": "",
            "amp": amp,
            "comment": comment,
            "freq": str(freq),
            "maxoutbuf": "0", "minoutbuf": "0",
            "offset": "0", "phase": "0",
            "samp_rate": "samp_rate",
            "type": "complex",
            "waveform": "analog.GR_COS_WAVE",
        },
        "states": make_states(coord),
    }


def make_freq_sink(name, ch_idx, fc, gui_hint, coord):
    """Create a single-channel frequency sink with correct fc."""
    ch_center = int(fc)
    if ch_center >= 0:
        ch_label = f"Ch {ch_idx} ({ch_center/1000:.0f} kHz)"
    else:
        ch_label = f"Ch {ch_idx} ({ch_center/1000:.0f} kHz)"

    return {
        "name": name,
        "id": "qtgui_freq_sink_x",
        "parameters": {
            "affinity": "", "alias": "",
            "alpha1": "1.0", "alpha2": "1.0", "alpha3": "1.0", "alpha4": "1.0",
            "alpha5": "1.0", "alpha6": "1.0", "alpha7": "1.0", "alpha8": "1.0",
            "alpha9": "1.0", "alpha10": "1.0",
            "autoscale": "False",
            "average": "1.0",
            "axislabels": "True",
            "bw": "chan_rate",
            "color1": '"blue"',
            "color2": '"red"', "color3": '"green"', "color4": '"black"',
            "color5": '"cyan"', "color6": '"magenta"', "color7": '"yellow"',
            "color8": '"dark red"', "color9": '"dark green"', "color10": '"dark blue"',
            "comment": f"Channel {ch_idx} spectrum, fc={ch_center} Hz",
            "ctrlpanel": "False",
            "fc": str(ch_center),
            "fftsize": "512",
            "freqhalf": "True",
            "grid": "True",
            "gui_hint": gui_hint,
            "label": "Relative Gain",
            "label1": ch_label,
            "label2": "", "label3": "", "label4": "", "label5": "",
            "label6": "", "label7": "", "label8": "", "label9": "", "label10": "",
            "legend": "True",
            "maxoutbuf": "0", "minoutbuf": "0",
            "name": f'"Ch {ch_idx}"',
            "nconnections": "1",
            "norm_window": "False",
            "showports": "True",
            "tr_chan": "0",
            "tr_level": "0.0",
            "tr_mode": "qtgui.TRIG_MODE_FREE",
            "tr_tag": '""',
            "type": "complex",
            "units": "dB",
            "update_time": "0.10",
            "width1": "2",
            "width2": "1", "width3": "1", "width4": "1", "width5": "1",
            "width6": "1", "width7": "1", "width8": "1", "width9": "1", "width10": "1",
            "wintype": "window.WIN_BLACKMAN_hARRIS",
            "ymax": "10",
            "ymin": "-80",
        },
        "states": make_states(coord),
    }


def make_time_sink(name, nconn, labels, gui_hint, coord):
    """Create a time sink with correct chan_rate sample rate."""
    params = {
        "affinity": "", "alias": "",
        "alpha1": "1.0", "alpha2": "1.0", "alpha3": "1.0", "alpha4": "1.0",
        "alpha5": "1.0", "alpha6": "1.0", "alpha7": "1.0", "alpha8": "1.0",
        "alpha9": "1.0", "alpha10": "1.0",
        "autoscale": "False",
        "axislabels": "True",
        "color1": "blue", "color2": "red", "color3": "green", "color4": "black",
        "color5": "cyan", "color6": "magenta", "color7": "yellow",
        "color8": "dark red", "color9": "dark green", "color10": "dark blue",
        "comment": "",
        "ctrlpanel": "False",
        "entags": "True",
        "grid": "True",
        "gui_hint": gui_hint,
        "legend": "True",
        "marker1": "-1", "marker2": "-1", "marker3": "-1", "marker4": "-1",
        "marker5": "-1", "marker6": "-1", "marker7": "-1", "marker8": "-1",
        "marker9": "-1", "marker10": "-1",
        "name": f'"{name}"',
        "nconnections": str(nconn),
        "size": "1024",
        "srate": "chan_rate",       # CRITICAL: must be chan_rate, NOT samp_rate
        "stemplot": "False",
        "style1": "1", "style2": "1", "style3": "1", "style4": "1",
        "style5": "1", "style6": "1", "style7": "1", "style8": "1",
        "style9": "1", "style10": "1",
        "tr_chan": "0",
        "tr_delay": "0",
        "tr_level": "0.0",
        "tr_mode": "qtgui.TRIG_MODE_FREE",
        "tr_slope": "qtgui.TRIG_SLOPE_POS",
        "tr_tag": '""',
        "type": "complex",
        "update_time": "0.10",
        "width1": "2", "width2": "2", "width3": "2", "width4": "2",
        "width5": "1", "width6": "1", "width7": "1", "width8": "1",
        "width9": "1", "width10": "1",
        "ylabel": "Amplitude",
        "ymax": "1.5",
        "ymin": "-1.5",
        "yunit": '""',
    }
    # Set labels
    for i in range(10):
        key = f"label{i+1}"
        if i < len(labels):
            params[key] = labels[i]
        else:
            params[key] = ""

    return {
        "name": name.lower().replace(" ", "_").replace(":", "").replace("-", "_"),
        "id": "qtgui_time_sink_x",
        "parameters": params,
        "states": make_states(coord),
    }


# ──────────────────────────────────────────────────────────────────────────────
# Build the GRC structure
# ──────────────────────────────────────────────────────────────────────────────

def build_grc():
    blocks = []
    connections = []

    # ── Variables ──────────────────────────────────────────────────────────────
    blocks.append(make_variable("samp_rate", "32000e0",
                                "Input sample rate (Hz): 32 kHz complex band",
                                [200, 8.0]))
    blocks.append(make_variable("nchans", "16",
                                "Number of PFB channels",
                                [320, 8.0]))
    blocks.append(make_variable("chan_rate", "samp_rate/nchans",
                                "Output rate per channel: 32000/16 = 2000 Hz",
                                [440, 8.0]))
    blocks.append(make_variable("chan_taps",
        "firdes.low_pass_2(1, samp_rate, samp_rate/(2.0*nchans)*0.9,"
        " samp_rate/(2.0*nchans)*0.1, 100, window.WIN_BLACKMAN_hARRIS)",
        "Prototype LPF for PFB channelizer",
        [600, 8.0]))
    blocks.append(make_variable("tone_amp", str(TONE_AMP),
                                "Test tone amplitude", [800, 8.0]))
    blocks.append(make_variable("noise_amp", str(NOISE_AMP),
                                "Noise floor amplitude", [920, 8.0]))

    # ── Tab Widget (9 tabs) ───────────────────────────────────────────────────
    tab_labels = {
        "label0": "Freq: Ch 0-3",
        "label1": "Freq: Ch 4-7",
        "label2": "Freq: Ch 8-11",
        "label3": "Freq: Ch 12-15",
        "label4": "Time: Ch 0-3",
        "label5": "Time: Ch 4-7",
        "label6": "Time: Ch 8-11",
        "label7": "Time: Ch 12-15",
        "label8": "Full Spectrum",
    }
    # Fill remaining labels
    for i in range(9, 20):
        tab_labels[f"label{i}"] = f"Tab {i}"
    tab_params = {
        "alias": "", "comment": "", "gui_hint": "",
        "num_tabs": "9",
    }
    tab_params.update(tab_labels)
    blocks.append({
        "name": "tabs",
        "id": "qtgui_tab_widget",
        "parameters": tab_params,
        "states": make_states([8, 120.0]),
    })

    # ── Signal Sources (tones offset +300 Hz from channel centers) ────────────
    y_pos = 280
    sig_names = []
    for ch in TONE_CHANNELS:
        center = CHAN_CENTERS[ch]
        tone_freq = center + TONE_OFFSET     # offset so baseband output = 300 Hz
        sig_name = f"sig_ch{ch}"
        sig_names.append(sig_name)
        blocks.append(make_sig_source(
            sig_name, int(tone_freq),
            comment=f"Tone @ {int(tone_freq)} Hz -> Ch {ch} (center {int(center)} Hz, +{TONE_OFFSET}Hz offset)",
            coord=[8, float(y_pos)],
        ))
        y_pos += 96

    # ── Noise Source ──────────────────────────────────────────────────────────
    blocks.append({
        "name": "noise_src",
        "id": "analog_noise_source_x",
        "parameters": {
            "affinity": "", "alias": "",
            "amp": "noise_amp",
            "comment": "Wideband Gaussian noise floor",
            "maxoutbuf": "0", "minoutbuf": "0",
            "noise_type": "analog.GR_GAUSSIAN",
            "seed": "0",
            "type": "complex",
        },
        "states": make_states([8, float(y_pos)]),
    })

    # ── Adder ─────────────────────────────────────────────────────────────────
    num_inputs = len(TONE_CHANNELS) + 1   # tones + noise
    blocks.append({
        "name": "blocks_add_xx_0",
        "id": "blocks_add_xx",
        "parameters": {
            "affinity": "", "alias": "",
            "comment": f"Combine {len(TONE_CHANNELS)} test tones + noise",
            "maxoutbuf": "0", "minoutbuf": "0",
            "num_inputs": str(num_inputs),
            "type": "complex", "vlen": "1",
        },
        "states": make_states([280, 440.0]),
    })

    # Connect sources → adder
    for i, sig_name in enumerate(sig_names):
        connections.append([sig_name, "0", "blocks_add_xx_0", str(i)])
    connections.append(["noise_src", "0", "blocks_add_xx_0", str(len(sig_names))])

    # ── Throttle ──────────────────────────────────────────────────────────────
    blocks.append({
        "name": "blocks_throttle_0",
        "id": "blocks_throttle",
        "parameters": {
            "affinity": "", "alias": "",
            "comment": "Rate limiter for simulation",
            "ignoretag": "True",
            "maxoutbuf": "0", "minoutbuf": "0",
            "samples_per_second": "samp_rate",
            "type": "complex", "vlen": "1",
        },
        "states": make_states([448, 440.0]),
    })
    connections.append(["blocks_add_xx_0", "0", "blocks_throttle_0", "0"])

    # ── PFB Channelizer ───────────────────────────────────────────────────────
    bus_struct = str([[i] for i in range(NCHANS)])
    ch_map = str(list(range(NCHANS)))
    blocks.append({
        "name": "pfb_channelizer",
        "id": "pfb_channelizer_ccf",
        "parameters": {
            "affinity": "", "alias": "",
            "atten": "100",
            "bus_structure_source": bus_struct,
            "ch_map": ch_map,
            "comment": "16-ch PFB channelizer. Each output is at BASEBAND (0 Hz).",
            "maxoutbuf": "0", "minoutbuf": "0",
            "nchans": "nchans",
            "osr": "1.0",
            "samp_delay": "0",
            "taps": "chan_taps",
        },
        "states": make_states([640, 400.0]),
    })
    connections.append(["blocks_throttle_0", "0", "pfb_channelizer", "0"])

    # ── Full-spectrum input display (Tab 8) ───────────────────────────────────
    blocks.append({
        "name": "qtgui_freq_input",
        "id": "qtgui_freq_sink_x",
        "parameters": {
            "affinity": "", "alias": "",
            "alpha1": "1.0", "alpha2": "1.0", "alpha3": "1.0", "alpha4": "1.0",
            "alpha5": "1.0", "alpha6": "1.0", "alpha7": "1.0", "alpha8": "1.0",
            "alpha9": "1.0", "alpha10": "1.0",
            "autoscale": "False",
            "average": "1.0",
            "axislabels": "True",
            "bw": "samp_rate",
            "color1": '"blue"', "color2": '"red"', "color3": '"green"',
            "color4": '"black"', "color5": '"cyan"', "color6": '"magenta"',
            "color7": '"yellow"', "color8": '"dark red"',
            "color9": '"dark green"', "color10": '"dark blue"',
            "comment": "Full wideband input spectrum",
            "ctrlpanel": "False",
            "fc": "0",
            "fftsize": "2048",
            "freqhalf": "True",
            "grid": "True",
            "gui_hint": "tabs@8:0,0,1,1",
            "label": "Relative Gain",
            "label1": "Wideband Input",
            "label2": "", "label3": "", "label4": "", "label5": "",
            "label6": "", "label7": "", "label8": "", "label9": "", "label10": "",
            "legend": "True",
            "maxoutbuf": "0", "minoutbuf": "0",
            "name": '"Full Input Spectrum (32 kHz)"',
            "nconnections": "1",
            "norm_window": "False",
            "showports": "True",
            "tr_chan": "0", "tr_level": "0.0",
            "tr_mode": "qtgui.TRIG_MODE_FREE",
            "tr_tag": '""',
            "type": "complex",
            "units": "dB",
            "update_time": "0.10",
            "width1": "2",
            "width2": "1", "width3": "1", "width4": "1", "width5": "1",
            "width6": "1", "width7": "1", "width8": "1", "width9": "1", "width10": "1",
            "wintype": "window.WIN_BLACKMAN_hARRIS",
            "ymax": "10",
            "ymin": "-80",
        },
        "states": make_states([900, 100.0]),
    })
    connections.append(["blocks_throttle_0", "0", "qtgui_freq_input", "0"])

    # ── 16 Individual Freq Sinks (tabs 0-3, 2x2 grid per tab) ────────────────
    # Tab 0: ch 0-3, Tab 1: ch 4-7, Tab 2: ch 8-11, Tab 3: ch 12-15
    grid_positions = [(0, 0), (0, 1), (1, 0), (1, 1)]   # 2x2 grid
    for tab_idx in range(4):
        for sub_idx in range(4):
            ch = tab_idx * 4 + sub_idx
            row, col = grid_positions[sub_idx]
            gui_hint = f"tabs@{tab_idx}:{row},{col},1,1"
            sink_name = f"qtgui_freq_ch{ch}"
            x_coord = 900 + col * 200
            y_coord = 250 + tab_idx * 300 + row * 140

            blocks.append(make_freq_sink(
                sink_name, ch, CHAN_CENTERS[ch], gui_hint,
                [float(x_coord), float(y_coord)],
            ))
            connections.append(["pfb_channelizer", str(ch), sink_name, "0"])

    # ── 4 Time Sinks (tabs 4-7, 4 channels each) ─────────────────────────────
    time_groups = [
        (4, range(0, 4),   "Time: Ch 0-3"),
        (5, range(4, 8),   "Time: Ch 4-7"),
        (6, range(8, 12),  "Time: Ch 8-11"),
        (7, range(12, 16), "Time: Ch 12-15"),
    ]
    for tab_idx, ch_range, title in time_groups:
        ch_list = list(ch_range)
        labels = []
        for ch in ch_list:
            center = int(CHAN_CENTERS[ch])
            if center >= 0:
                labels.append(f"Ch {ch} ({center/1000:.0f} kHz)")
            else:
                labels.append(f"Ch {ch} ({center/1000:.0f} kHz)")

        gui_hint = f"tabs@{tab_idx}:0,0,1,1"
        y_coord = 250 + (tab_idx - 4) * 150
        sink_block = make_time_sink(title, len(ch_list), labels, gui_hint,
                                     [1300.0, float(y_coord)])
        blocks.append(sink_block)

        sink_name = sink_block["name"]
        for i, ch in enumerate(ch_list):
            connections.append(["pfb_channelizer", str(ch), sink_name, str(i)])

    # ── Assemble full GRC ─────────────────────────────────────────────────────
    grc = {
        "options": {
            "parameters": {
                "author": "",
                "catch_exceptions": "True",
                "category": "[GRC Hier Blocks]",
                "cmake_opt": "",
                "comment": "",
                "copyright": "",
                "description": (
                    "16-Channel PFB Channelizer with per-channel frequency display "
                    "and time domain view. Test tones are offset +300 Hz from channel "
                    "centers so baseband output shows clean 300 Hz sinusoids."
                ),
                "gen_cmake": "On",
                "gen_linking": "dynamic",
                "generate_options": "qt_gui",
                "hier_block_src_path": ".:",
                "id": "pfb_16ch_channelizer",
                "max_nouts": "0",
                "output_language": "python",
                "placement": "(0,0)",
                "qt_qss_theme": "",
                "realtime_scheduling": "",
                "run": "True",
                "run_command": "{python} -u {filename}",
                "run_options": "prompt",
                "sizing_mode": "fixed",
                "thread_safe_setters": "",
                "title": "16-Channel PFB Channelizer",
                "window_size": "(1800,1000)",
            },
            "states": make_states([8, 8]),
        },
        "blocks": blocks,
        "connections": connections,
        "metadata": {"file_format": 1},
    }

    return grc


# ──────────────────────────────────────────────────────────────────────────────
# Custom YAML dumper (preserves GRC-compatible formatting)
# ──────────────────────────────────────────────────────────────────────────────

class GrcDumper(yaml.SafeDumper):
    pass

# Represent lists as flow style (inline) for connections and short lists
def represent_list(dumper, data):
    # Connections and coordinates should be flow-style
    if all(isinstance(item, (str, int, float)) for item in data):
        return dumper.represent_sequence('tag:yaml.org,2002:seq', data, flow_style=True)
    return dumper.represent_sequence('tag:yaml.org,2002:seq', data, flow_style=False)

# Represent booleans as lowercase
def represent_bool(dumper, data):
    return dumper.represent_scalar('tag:yaml.org,2002:bool', 'true' if data else 'false')

GrcDumper.add_representer(list, represent_list)
GrcDumper.add_representer(bool, represent_bool)


def main():
    grc = build_grc()

    with open(OUTPUT_FILE, 'w') as f:
        yaml.dump(grc, f, Dumper=GrcDumper, default_flow_style=False,
                  sort_keys=False, allow_unicode=True, width=120)

    print(f"✓ Generated {OUTPUT_FILE}")
    print(f"  - {NCHANS} channels, chan_rate = {CHAN_RATE} Hz")
    print(f"  - {len(TONE_CHANNELS)} test tones offset +{TONE_OFFSET} Hz from channel centers")
    print(f"  - Channel centers: {CHAN_CENTERS}")
    print(f"  - 16 individual freq sinks (one per channel) with correct fc")
    print(f"  - 4 time sinks with srate = chan_rate = {CHAN_RATE} Hz")
    print(f"\nCompile with: grcc -o /tmp/grc_test {OUTPUT_FILE}")


if __name__ == "__main__":
    main()

import yaml
import os

# Define the Embedded Python Block source code
epy_code = """import numpy as np
from gnuradio import gr
from PyQt5 import Qt, QtCore, QtWidgets

class blk(gr.sync_block):
    def __init__(self, fft_len=1024, chan_rate=1e6):
        gr.sync_block.__init__(
            self,
            name='Dynamic Channel Router',
            in_sig=[np.complex64] * 16,
            out_sig=[np.complex64] * 16
        )
        self.fft_len = fft_len
        self.chan_rate = chan_rate
        self.selected_channel = 0
        
        # Initialize QT GUI
        self.app = QtWidgets.QApplication.instance()
        if not self.app:
            self.app = QtWidgets.QApplication([])
        
        self.win = QtWidgets.QWidget()
        self.layout = QtWidgets.QVBoxLayout()
        
        self.title_label = QtWidgets.QLabel("Dynamic Channel Router")
        self.title_label.setStyleSheet("font-size: 20px; font-weight: bold; color: #FFFFFF; background-color: #333333; padding: 5px; border-radius: 5px;")
        self.title_label.setAlignment(QtCore.Qt.AlignCenter)
        self.layout.addWidget(self.title_label)
        
        self.status_label = QtWidgets.QLabel("Initializing...")
        self.status_label.setStyleSheet("font-size: 18px; color: #00FF00; background-color: #000000; padding: 15px; border: 2px solid #333333; border-radius: 5px; font-family: monospace;")
        self.status_label.setMinimumWidth(400)
        self.layout.addWidget(self.status_label)
        
        self.win.setLayout(self.layout)
        self.win.setWindowTitle("Dynamic Channel Router")
        self.win.show()

    def work(self, input_items, output_items):
        n = min([len(x) for x in input_items])
        if n < self.fft_len:
            return 0
            
        # Find the strongest peak across all 16 channels
        best_channel = -1
        best_freq = 0.0
        best_val = -1.0
        best_ratio_db = 0.0
        
        for k in range(16):
            data = input_items[k][:self.fft_len]
            # Run FFT
            fft_data = np.fft.fftshift(np.fft.fft(data, n=self.fft_len))
            mag_sq = np.abs(fft_data) ** 2
            
            # Find peak in this channel
            val = np.max(mag_sq)
            idx = np.argmax(mag_sq)
            
            # Calculate SNR/ratio against noise floor
            mean_val = np.mean(mag_sq)
            if mean_val > 0:
                ratio_db = 10 * np.log10(val / mean_val)
            else:
                ratio_db = 0.0
                
            # Threshold check (15 dB)
            if ratio_db > 15.0 and val > best_val:
                best_val = val
                best_channel = k
                best_ratio_db = ratio_db
                
                # Calculate absolute frequency
                f_center = k * 1.0e6  # 1 MHz per channel for 16 MHz sample rate
                f_offset = (idx - self.fft_len/2) * (self.chan_rate / self.fft_len)
                f_abs = f_center + f_offset
                # Wrap to 0 - 16 MHz range
                f_abs = f_abs % 16.0e6
                best_freq = f_abs
                
        # Update selection
        if best_channel != -1:
            self.selected_channel = best_channel
            band_start = best_channel * 1.0
            band_end = (best_channel + 1) * 1.0
            text = (
                f"ACTIVE CHANNEL DETECTED!\\n\\n"
                f"Channel: {best_channel} ({band_start:.1f}-{band_end:.1f} MHz)\\n"
                f"Peak Freq: {best_freq / 1e6:.3f} MHz\\n"
                f"SNR: {best_ratio_db:.1f} dB"
            )
        else:
            text = f"Scanning...\\n\\nNo peak detected. Routing Channel {self.selected_channel}."
            
        QtCore.QMetaObject.invokeMethod(
            self.status_label, "setText",
            QtCore.Qt.QueuedConnection,
            QtCore.Q_ARG(str, text)
        )
        
        # Route the selected channel's time-domain signal to its output, and zero out others
        for k in range(16):
            if k == self.selected_channel:
                output_items[k][:n] = input_items[k][:n]
            else:
                output_items[k][:n] = 0
                
        return n

    def stop(self):
        self.win.close()
        return True
"""

# Load existing GRC file
grc_path = '/home/avgarde/MyAV/channelizer_trails.grc'
with open(grc_path, 'r') as f:
    grc_data = yaml.safe_load(f)

# Define new blocks
epy_block = {
    'name': 'epy_block_dynamic_router',
    'id': 'epy_block',
    'parameters': {
        '_source_code': epy_code,
        'fft_len': 'fft_len',
        'chan_rate': 'chan_rate'
    },
    'states': {
        'bus_sink': False,
        'bus_source': False,
        'bus_structure': None,
        'coordinate': [1000, 1000],
        'rotation': 0,
        'state': True
    }
}

pfb_synthesizer = {
    'name': 'pfb_synthesizer_ccf_0',
    'id': 'pfb_synthesizer_ccf',
    'parameters': {
        'numchans': 'nchans',
        'connections': '16',
        'taps': '[16 * x for x in chan_taps]',
        'twox': 'False',
        'ch_map': '[]',
        'samp_delay': '0',
        'bus_structure_sink': '[[0,],]'
    },
    'states': {
        'bus_sink': False,
        'bus_source': False,
        'bus_structure': None,
        'coordinate': [1250, 1000],
        'rotation': 0,
        'state': True
    }
}

time_sink = {
    'name': 'qtgui_time_sink_x_dynamic',
    'id': 'qtgui_time_sink_x',
    'parameters': {
        'affinity': '',
        'alias': '',
        'alpha1': '1.0',
        'alpha10': '1.0',
        'alpha2': '1.0',
        'alpha3': '1.0',
        'alpha4': '1.0',
        'alpha5': '1.0',
        'alpha6': '1.0',
        'alpha7': '1.0',
        'alpha8': '1.0',
        'alpha9': '1.0',
        'autoscale': 'False',
        'axislabels': 'True',
        'color1': 'blue',
        'color10': 'dark blue',
        'color2': 'red',
        'color3': 'green',
        'color4': 'black',
        'color5': 'cyan',
        'color6': 'magenta',
        'color7': 'yellow',
        'color8': 'dark red',
        'color9': 'dark green',
        'comment': '',
        'ctrlpanel': 'False',
        'entags': 'True',
        'grid': 'False',
        'gui_hint': '',
        'label1': 'Real',
        'label10': 'Signal 10',
        'label2': 'Imag',
        'label3': 'Signal 3',
        'label4': 'Signal 4',
        'label5': 'Signal 5',
        'label6': 'Signal 6',
        'label7': 'Signal 7',
        'label8': 'Signal 8',
        'label9': 'Signal 9',
        'legend': 'True',
        'marker1': '-1',
        'marker10': '-1',
        'marker2': '-1',
        'marker3': '-1',
        'marker4': '-1',
        'marker5': '-1',
        'marker6': '-1',
        'marker7': '-1',
        'marker8': '-1',
        'marker9': '-1',
        'name': '"Selected Channel Time Domain (16 MS/s)"',
        'nconnections': '1',
        'size': '1024',
        'srate': 'samp_rate',
        'stemplot': 'False',
        'style1': '1',
        'style10': '1',
        'style2': '1',
        'style3': '1',
        'style4': '1',
        'style5': '1',
        'style6': '1',
        'style7': '1',
        'style8': '1',
        'style9': '1',
        'tr_chan': '0',
        'tr_delay': '0',
        'tr_level': '0.0',
        'tr_mode': 'qtgui.TRIG_MODE_FREE',
        'tr_slope': 'qtgui.TRIG_SLOPE_POS',
        'tr_tag': '""',
        'type': 'complex',
        'update_time': '0.10',
        'width1': '1',
        'width10': '1',
        'width2': '1',
        'width3': '1',
        'width4': '1',
        'width5': '1',
        'width6': '1',
        'width7': '1',
        'width8': '1',
        'width9': '1',
        'ylabel': 'Amplitude',
        'ymax': '1',
        'ymin': '-1',
        'yunit': '""'
    },
    'states': {
        'bus_sink': False,
        'bus_source': False,
        'bus_structure': None,
        'coordinate': [1500, 950],
        'rotation': 0,
        'state': True
    }
}

freq_sink = {
    'name': 'qtgui_freq_sink_x_dynamic',
    'id': 'qtgui_freq_sink_x',
    'parameters': {
        'affinity': '',
        'alias': '',
        'alpha1': '1.0',
        'alpha10': '1.0',
        'alpha2': '1.0',
        'alpha3': '1.0',
        'alpha4': '1.0',
        'alpha5': '1.0',
        'alpha6': '1.0',
        'alpha7': '1.0',
        'alpha8': '1.0',
        'alpha9': '1.0',
        'autoscale': 'False',
        'average': '1.0',
        'axislabels': 'True',
        'bw': 'samp_rate',
        'color1': '"blue"',
        'color10': '"dark blue"',
        'color2': '"red"',
        'color3': '"green"',
        'color4': '"black"',
        'color5': '"cyan"',
        'color6': '"magenta"',
        'color7': '"yellow"',
        'color8': '"dark red"',
        'color9': '"dark green"',
        'comment': '',
        'ctrlpanel': 'False',
        'fc': '0',
        'fftsize': '1024',
        'freqhalf': 'True',
        'grid': 'False',
        'gui_hint': '',
        'label1': '""',
        'label10': '""',
        'label2': '""',
        'label3': '""',
        'label4': '""',
        'label5': '""',
        'label6': '""',
        'label7': '""',
        'label8': '""',
        'label9': '""',
        'legend': 'True',
        'maxoutbuf': '0',
        'minoutbuf': '0',
        'name': '"Selected Channel Spectrum (16 MS/s)"',
        'nconnections': '1',
        'showports': 'False',
        'type': 'complex',
        'update_time': '0.10',
        'wintype': 'window.WIN_BLACKMAN_hARRIS',
        'ymax': '10',
        'ymin': '-140'
    },
    'states': {
        'bus_sink': False,
        'bus_source': False,
        'bus_structure': None,
        'coordinate': [1500, 1080],
        'rotation': 0,
        'state': True
    }
}

# Remove any previously added selector/sinks to avoid duplicates
grc_data['blocks'] = [b for b in grc_data['blocks'] if b['name'] not in [
    'epy_block_dynamic_selector', 'epy_block_dynamic_router',
    'pfb_synthesizer_ccf_0', 'qtgui_time_sink_x_dynamic', 'qtgui_freq_sink_x_dynamic'
]]

# Add blocks to grc_data
grc_data['blocks'].append(epy_block)
grc_data['blocks'].append(pfb_synthesizer)
grc_data['blocks'].append(time_sink)
grc_data['blocks'].append(freq_sink)

# Clean up any previous connections to selector/sinks
grc_data['connections'] = [c for c in grc_data['connections'] if c[2] not in [
    'epy_block_dynamic_selector', 'epy_block_dynamic_router',
    'pfb_synthesizer_ccf_0', 'qtgui_time_sink_x_dynamic', 'qtgui_freq_sink_x_dynamic'
] and c[0] not in [
    'epy_block_dynamic_selector', 'epy_block_dynamic_router',
    'pfb_synthesizer_ccf_0'
]]

# Add connections
# Connect pfb_channelizer_ccf_0 outputs to epy_block_dynamic_router inputs
for port in range(16):
    grc_data['connections'].append(
        ['pfb_channelizer_ccf_0', str(port), 'epy_block_dynamic_router', str(port)]
    )

# Connect epy_block_dynamic_router outputs to pfb_synthesizer_ccf_0 inputs
for port in range(16):
    grc_data['connections'].append(
        ['epy_block_dynamic_router', str(port), 'pfb_synthesizer_ccf_0', str(port)]
    )

# Connect pfb_synthesizer_ccf_0 output to time and freq sinks
grc_data['connections'].append(
    ['pfb_synthesizer_ccf_0', '0', 'qtgui_time_sink_x_dynamic', '0']
)
grc_data['connections'].append(
    ['pfb_synthesizer_ccf_0', '0', 'qtgui_freq_sink_x_dynamic', '0']
)

# Save updated GRC file
with open(grc_path, 'w') as f:
    yaml.dump(grc_data, f, default_flow_style=False, sort_keys=False)

print("Successfully injected router, synthesizer, and sinks into channelizer_trails.grc")

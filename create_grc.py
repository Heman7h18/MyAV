import yaml
import os

# Define the Embedded Python Block source code
epy_code = """import numpy as np
from gnuradio import gr
from PyQt5 import Qt, QtCore, QtWidgets

class blk(gr.sync_block):
    def __init__(self, fft_len=1024, chan_rate=10e6):
        gr.sync_block.__init__(
            self,
            name='Multi-Channel Peak Detector',
            in_sig=[np.complex64] * 16,
            out_sig=None
        )
        self.fft_len = fft_len
        self.chan_rate = chan_rate
        
        # Initialize QT GUI
        self.app = QtWidgets.QApplication.instance()
        if not self.app:
            self.app = QtWidgets.QApplication([])
        
        self.win = QtWidgets.QWidget()
        self.layout = QtWidgets.QVBoxLayout()
        
        self.title_label = QtWidgets.QLabel("Passive Detector Output")
        self.title_label.setStyleSheet("font-size: 20px; font-weight: bold; color: #FFFFFF; background-color: #333333; padding: 5px; border-radius: 5px;")
        self.title_label.setAlignment(QtCore.Qt.AlignCenter)
        self.layout.addWidget(self.title_label)
        
        self.status_label = QtWidgets.QLabel("Initializing...")
        self.status_label.setStyleSheet("font-size: 18px; color: #00FF00; background-color: #000000; padding: 15px; border: 2px solid #333333; border-radius: 5px; font-family: monospace;")
        self.status_label.setMinimumWidth(400)
        self.layout.addWidget(self.status_label)
        
        self.win.setLayout(self.layout)
        self.win.setWindowTitle("Passive Detector Output")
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
                f_center = k * 10e6
                f_offset = (idx - self.fft_len/2) * (self.chan_rate / self.fft_len)
                f_abs = f_center + f_offset
                # Wrap to 0 - 160 MHz range
                f_abs = f_abs % 160e6
                best_freq = f_abs
                
        # Update GUI
        if best_channel != -1:
            band_start = best_channel * 10
            band_end = (best_channel + 1) * 10
            text = (
                f"SIGNAL DETECTED!\\n\\n"
                f"Channel: {best_channel} ({band_start}-{band_end} MHz)\\n"
                f"Frequency: {best_freq / 1e6:.3f} MHz\\n"
                f"SNR: {best_ratio_db:.1f} dB"
            )
        else:
            text = "Scanning...\\n\\nNo signal detected above threshold."
            
        QtCore.QMetaObject.invokeMethod(
            self.status_label, "setText",
            QtCore.Qt.QueuedConnection,
            QtCore.Q_ARG(str, text)
        )
        
        return n

    def stop(self):
        self.win.close()
        return True
"""

grc_data = {
    'options': {
        'parameters': {
            'author': '',
            'catch_exceptions': 'True',
            'category': '[GRC Hier Blocks]',
            'cmake_opt': '',
            'comment': '',
            'copyright': '',
            'description': '',
            'gen_cmake': 'On',
            'gen_linking': 'dynamic',
            'generate_options': 'qt_gui',
            'hier_block_src_path': '.:',
            'id': 'sim_detector',
            'max_nouts': '0',
            'output_language': 'python',
            'placement': '(0,0)',
            'qt_qss_theme': '',
            'realtime_scheduling': '',
            'run': 'True',
            'run_command': '{python} -u {filename}',
            'run_options': 'prompt',
            'sizing_mode': 'fixed',
            'thread_safe_setters': '',
            'title': 'Passive_Detector_Sim',
            'window_size': '(1000,1000)'
        },
        'states': {
            'bus_sink': False,
            'bus_source': False,
            'bus_structure': None,
            'coordinate': [8, 12.0],
            'rotation': 0,
            'state': 'enabled'
        }
    },
    'blocks': [
        {
            'name': 'samp_rate',
            'id': 'variable',
            'parameters': {
                'comment': '',
                'value': '160e6'
            },
            'states': {
                'bus_sink': False,
                'bus_source': False,
                'bus_structure': None,
                'coordinate': [184, 12.0],
                'rotation': 0,
                'state': True
            }
        },
        {
            'name': 'nchans',
            'id': 'variable',
            'parameters': {
                'comment': '',
                'value': '16'
            },
            'states': {
                'bus_sink': False,
                'bus_source': False,
                'bus_structure': None,
                'coordinate': [288, 12.0],
                'rotation': 0,
                'state': True
            }
        },
        {
            'name': 'interp',
            'id': 'variable',
            'parameters': {
                'comment': '',
                'value': '1'
            },
            'states': {
                'bus_sink': False,
                'bus_source': False,
                'bus_structure': None,
                'coordinate': [392, 12.0],
                'rotation': 0,
                'state': True
            }
        },
        {
            'name': 'decim',
            'id': 'variable',
            'parameters': {
                'comment': '',
                'value': '1'
            },
            'states': {
                'bus_sink': False,
                'bus_source': False,
                'bus_structure': None,
                'coordinate': [496, 12.0],
                'rotation': 0,
                'state': True
            }
        },
        {
            'name': 'chan_rate',
            'id': 'variable',
            'parameters': {
                'comment': '',
                'value': 'samp_rate*interp/decim/nchans'
            },
            'states': {
                'bus_sink': False,
                'bus_source': False,
                'bus_structure': None,
                'coordinate': [600, 12.0],
                'rotation': 0,
                'state': True
            }
        },
        {
            'name': 'fft_len',
            'id': 'variable',
            'parameters': {
                'comment': '',
                'value': '1024'
            },
            'states': {
                'bus_sink': False,
                'bus_source': False,
                'bus_structure': None,
                'coordinate': [704, 12.0],
                'rotation': 0,
                'state': True
            }
        },
        {
            'name': 'tone_freq',
            'id': 'variable_qtgui_range',
            'parameters': {
                'comment': '',
                'gui_hint': '',
                'label': '"Tone Frequency (Hz)"',
                'min_len': '200',
                'orient': 'QtCore.Qt.Horizontal',
                'rangeType': 'float',
                'start': '0',
                'step': '1e5',
                'stop': '160e6',
                'value': '22.5e6',
                'widget': 'counter_slider'
            },
            'states': {
                'bus_sink': False,
                'bus_source': False,
                'bus_structure': None,
                'coordinate': [808, 12.0],
                'rotation': 0,
                'state': True
            }
        },
        {
            'name': 'tone_amp',
            'id': 'variable',
            'parameters': {
                'comment': '',
                'value': '0.25'
            },
            'states': {
                'bus_sink': False,
                'bus_source': False,
                'bus_structure': None,
                'coordinate': [968, 12.0],
                'rotation': 0,
                'state': True
            }
        },
        {
            'name': 'noise_amp',
            'id': 'variable',
            'parameters': {
                'comment': '',
                'value': '0.02'
            },
            'states': {
                'bus_sink': False,
                'bus_source': False,
                'bus_structure': None,
                'coordinate': [1072, 12.0],
                'rotation': 0,
                'state': True
            }
        },
        {
            'name': 'chan_taps',
            'id': 'variable',
            'parameters': {
                'comment': '',
                'value': 'firdes.low_pass(1.0, samp_rate*interp/decim, 4e6, 1e6, window.WIN_HAMMING)'
            },
            'states': {
                'bus_sink': False,
                'bus_source': False,
                'bus_structure': None,
                'coordinate': [1176, 12.0],
                'rotation': 0,
                'state': True
            }
        },
        {
            'name': 'import_0',
            'id': 'import_',
            'parameters': {
                'comment': '',
                'imports': 'from gnuradio.filter import firdes\nfrom gnuradio.fft import window'
            },
            'states': {
                'bus_sink': False,
                'bus_source': False,
                'bus_structure': None,
                'coordinate': [8, 120.0],
                'rotation': 0,
                'state': True
            }
        },
        {
            'name': 'analog_sig_source_x_0',
            'id': 'analog_sig_source_x',
            'parameters': {
                'affinity': '',
                'alias': '',
                'amp': 'tone_amp',
                'comment': '',
                'freq': 'tone_freq if tone_freq <= 80e6 else tone_freq - 160e6',
                'maxoutbuf': '0',
                'minoutbuf': '0',
                'offset': '0',
                'phase': '0',
                'samp_rate': 'samp_rate',
                'type': 'complex',
                'waveform': 'analog.GR_COS_WAVE'
            },
            'states': {
                'bus_sink': False,
                'bus_source': False,
                'bus_structure': None,
                'coordinate': [24, 230.0],
                'rotation': 0,
                'state': True
            }
        },
        {
            'name': 'analog_noise_source_x_0',
            'id': 'analog_noise_source_x',
            'parameters': {
                'affinity': '',
                'alias': '',
                'amp': 'noise_amp',
                'comment': '',
                'maxoutbuf': '0',
                'minoutbuf': '0',
                'noise_type': 'analog.GR_GAUSSIAN',
                'seed': '12345',
                'type': 'complex'
            },
            'states': {
                'bus_sink': False,
                'bus_source': False,
                'bus_structure': None,
                'coordinate': [24, 380.0],
                'rotation': 0,
                'state': True
            }
        },
        {
            'name': 'blocks_add_xx_0',
            'id': 'blocks_add_xx',
            'parameters': {
                'affinity': '',
                'alias': '',
                'comment': '',
                'maxoutbuf': '0',
                'minoutbuf': '0',
                'num_inputs': '2',
                'type': 'complex',
                'vlen': '1'
            },
            'states': {
                'bus_sink': False,
                'bus_source': False,
                'bus_structure': None,
                'coordinate': [240, 310.0],
                'rotation': 0,
                'state': True
            }
        },
        {
            'name': 'blocks_throttle_0',
            'id': 'blocks_throttle',
            'parameters': {
                'affinity': '',
                'alias': '',
                'comment': '',
                'ignoretag': 'True',
                'maxoutbuf': '0',
                'minoutbuf': '0',
                'samples_per_second': 'samp_rate',
                'type': 'complex',
                'vlen': '1'
            },
            'states': {
                'bus_sink': False,
                'bus_source': False,
                'bus_structure': None,
                'coordinate': [380, 310.0],
                'rotation': 0,
                'state': True
            }
        },
        {
            'name': 'rational_resampler_xxx_0',
            'id': 'rational_resampler_xxx',
            'parameters': {
                'affinity': '',
                'alias': '',
                'comment': '',
                'decim': 'decim',
                'fbw': '0.4',
                'interp': 'interp',
                'maxoutbuf': '0',
                'minoutbuf': '0',
                'taps': '[]',
                'type': 'ccc'
            },
            'states': {
                'bus_sink': False,
                'bus_source': False,
                'bus_structure': None,
                'coordinate': [540, 310.0],
                'rotation': 0,
                'state': True
            }
        },
        {
            'name': 'pfb_channelizer_ccf_0',
            'id': 'pfb_channelizer_ccf',
            'parameters': {
                'affinity': '',
                'alias': '',
                'atten': '100',
                'bus_structure_source': '[[0,],]',
                'ch_map': '[]',
                'comment': '',
                'maxoutbuf': '0',
                'minoutbuf': '0',
                'nchans': 'nchans',
                'osr': '1.0',
                'samp_delay': '0',
                'taps': 'chan_taps'
            },
            'states': {
                'bus_sink': False,
                'bus_source': False,
                'bus_structure': None,
                'coordinate': [720, 310.0],
                'rotation': 0,
                'state': True
            }
        },
        {
            'name': 'epy_block_0',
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
                'coordinate': [960, 310.0],
                'rotation': 0,
                'state': True
            }
        }
    ],
    'connections': [
        ['analog_sig_source_x_0', '0', 'blocks_add_xx_0', '0'],
        ['analog_noise_source_x_0', '0', 'blocks_add_xx_0', '1'],
        ['blocks_add_xx_0', '0', 'blocks_throttle_0', '0'],
        ['blocks_throttle_0', '0', 'rational_resampler_xxx_0', '0'],
        ['rational_resampler_xxx_0', '0', 'pfb_channelizer_ccf_0', '0']
    ],
    'metadata': {
        'file_format': 1
    }
}

# Connect all 16 outputs of the Polyphase Channelizer to the 16 inputs of the Embedded Python Block
for port in range(16):
    grc_data['connections'].append(
        ['pfb_channelizer_ccf_0', str(port), 'epy_block_0', str(port)]
    )

os.makedirs('/home/avgarde/passive_detector/grc', exist_ok=True)
with open('/home/avgarde/passive_detector/grc/01_sim_detector.grc', 'w') as f:
    yaml.dump(grc_data, f, default_flow_style=False, sort_keys=False)

print("Generated upgraded .grc file successfully.")

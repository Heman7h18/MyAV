#!/usr/bin/env python3
import yaml
import copy

def build_voice_decoder():
    with open('/home/avgarde/MyAV/chan16_view.grc', 'r') as f:
        grc = yaml.safe_load(f)

    # Update top-level info
    grc['options']['parameters']['id'] = 'chan16_voice_decoder'
    grc['options']['parameters']['title'] = '1:16 PFB Channelizer & Voice Decoder'
    grc['options']['parameters']['description'] = 'Live 16-channel spectrum with real-time audio voice demodulation and decoding'

    blocks = grc['blocks']
    connections = grc['connections']

    # 1. Add GUI Variable: Channel Selector Chooser
    channel_choices = list(range(16))
    channel_labels = [
        'Ch 0 (446.105 MHz)', 'Ch 1 (446.117 MHz)', 'Ch 2 (446.130 MHz)', 'Ch 3 (446.142 MHz)',
        'Ch 4 (446.156 MHz - Walkie)', 'Ch 5 (446.168 MHz)', 'Ch 6 (446.181 MHz)', 'Ch 7 (446.193 MHz)',
        'Ch 8 (446.005 MHz)', 'Ch 9 (446.017 MHz)', 'Ch 10 (446.030 MHz)', 'Ch 11 (446.042 MHz)',
        'Ch 12 (446.055 MHz)', 'Ch 13 (446.067 MHz)', 'Ch 14 (446.080 MHz)', 'Ch 15 (446.092 MHz)'
    ]

    blocks.append({
        'name': 'selected_ch',
        'id': 'variable_qtgui_chooser',
        'parameters': {
            'comment': 'Select which channel to route to the voice decoder',
            'gui_hint': '4,0,1,2',
            'label': 'Listen Channel (0-15)',
            'label0': '',
            'label1': '',
            'label2': '',
            'label3': '',
            'label4': '',
            'labels': str(channel_labels),
            'num_opts': '0',
            'option0': '0',
            'option1': '1',
            'option2': '2',
            'option3': '3',
            'option4': '4',
            'options': str(channel_choices),
            'orient': 'Qt.QHBoxLayout',
            'type': 'int',
            'value': '4',
            'widget': 'combo_box'
        },
        'states': {'bus_sink': False, 'bus_source': False, 'bus_structure': None, 'coordinate': [20, 480], 'rotation': 0, 'state': 'enabled'}
    })

    # 2. Add Squelch Threshold Range
    blocks.append({
        'name': 'squelch_thresh',
        'id': 'variable_qtgui_range',
        'parameters': {
            'comment': 'Squelch Gate Threshold',
            'gui_hint': '4,2,1,1',
            'label': 'Squelch (dB)',
            'min_len': '150',
            'orient': 'QtCore.Qt.Horizontal',
            'rangeType': 'float',
            'start': '-100.0',
            'step': '1.0',
            'stop': '0.0',
            'value': '-50.0'
        },
        'states': {'bus_sink': False, 'bus_source': False, 'bus_structure': None, 'coordinate': [220, 480], 'rotation': 0, 'state': 'enabled'}
    })

    # 3. Add FM Demod Gain Range
    blocks.append({
        'name': 'gain_demod',
        'id': 'variable_qtgui_range',
        'parameters': {
            'comment': 'FM Demodulator Sensitivity Gain',
            'gui_hint': '4,3,1,1',
            'label': 'Demod Gain',
            'min_len': '150',
            'orient': 'QtCore.Qt.Horizontal',
            'rangeType': 'float',
            'start': '0.05',
            'step': '0.05',
            'stop': '2.0',
            'value': '0.2'
        },
        'states': {'bus_sink': False, 'bus_source': False, 'bus_structure': None, 'coordinate': [380, 480], 'rotation': 0, 'state': 'enabled'}
    })

    # 4. Add Volume Range
    blocks.append({
        'name': 'volume',
        'id': 'variable_qtgui_range',
        'parameters': {
            'comment': 'Audio Output Volume',
            'gui_hint': '4,4,1,1',
            'label': 'Audio Volume',
            'min_len': '150',
            'orient': 'QtCore.Qt.Horizontal',
            'rangeType': 'float',
            'start': '0.0',
            'step': '0.1',
            'stop': '5.0',
            'value': '1.0'
        },
        'states': {'bus_sink': False, 'bus_source': False, 'bus_structure': None, 'coordinate': [540, 480], 'rotation': 0, 'state': 'enabled'}
    })

    # 5. Add Selector Block (16 complex inputs -> 1 complex output)
    blocks.append({
        'name': 'blocks_selector_0',
        'id': 'blocks_selector',
        'parameters': {
            'affinity': '',
            'alias': '',
            'comment': 'Routes selected channel to voice decoder',
            'enabled': 'True',
            'input_index': 'selected_ch',
            'maxoutbuf': '0',
            'minoutbuf': '0',
            'num_inputs': '16',
            'num_outputs': '1',
            'output_index': '0',
            'showports': 'True',
            'type': 'complex',
            'vlen': '1'
        },
        'states': {'bus_sink': False, 'bus_source': False, 'bus_structure': None, 'coordinate': [720, 520], 'rotation': 0, 'state': 'enabled'}
    })

    # 6. Add Rational Resampler (25 kS/s -> 48 kS/s)
    # 25000 * 48 / 25 = 48000
    blocks.append({
        'name': 'rational_resampler_xxx_0',
        'id': 'rational_resampler_xxx',
        'parameters': {
            'affinity': '',
            'alias': '',
            'comment': 'Resample 25 kS/s channel to 48 kS/s audio rate',
            'decim': '25',
            'fbw': '0.4',
            'interp': '48',
            'maxoutbuf': '0',
            'minoutbuf': '0',
            'taps': '[]',
            'type': 'ccc'
        },
        'states': {'bus_sink': False, 'bus_source': False, 'bus_structure': None, 'coordinate': [980, 580], 'rotation': 0, 'state': 'enabled'}
    })

    # 7. Add Low Pass Filter (Channel pre-filter)
    blocks.append({
        'name': 'low_pass_filter_0',
        'id': 'low_pass_filter',
        'parameters': {
            'affinity': '',
            'alias': '',
            'beta': '6.76',
            'comment': 'Channel 6.25 kHz Bandwidth Filter',
            'cutoff_freq': '6250',
            'decim': '1',
            'gain': '1.0',
            'interp': '1',
            'maxoutbuf': '0',
            'minoutbuf': '0',
            'samp_rate': '48000',
            'type': 'fir_filter_ccf',
            'width': '1500',
            'win': 'window.WIN_HAMMING'
        },
        'states': {'bus_sink': False, 'bus_source': False, 'bus_structure': None, 'coordinate': [1200, 556], 'rotation': 0, 'state': 'enabled'}
    })

    # 8. Add Simple Squelch
    blocks.append({
        'name': 'analog_simple_squelch_cc_0',
        'id': 'analog_simple_squelch_cc',
        'parameters': {
            'affinity': '',
            'alias': '',
            'alpha': '0.05',
            'comment': 'Noise Squelch Gate',
            'maxoutbuf': '0',
            'minoutbuf': '0',
            'threshold': 'squelch_thresh'
        },
        'states': {'bus_sink': False, 'bus_source': False, 'bus_structure': None, 'coordinate': [1420, 588], 'rotation': 0, 'state': 'enabled'}
    })

    # 9. Add Quadrature Demod
    blocks.append({
        'name': 'analog_quadrature_demod_cf_0',
        'id': 'analog_quadrature_demod_cf',
        'parameters': {
            'affinity': '',
            'alias': '',
            'comment': 'FM Quadrature Demodulator',
            'gain': 'gain_demod',
            'maxoutbuf': '0',
            'minoutbuf': '0'
        },
        'states': {'bus_sink': False, 'bus_source': False, 'bus_structure': None, 'coordinate': [1640, 596], 'rotation': 0, 'state': 'enabled'}
    })

    # 10. Add Audio Low Pass Filter (Speech band 300 - 3500 Hz)
    blocks.append({
        'name': 'low_pass_filter_audio_0',
        'id': 'low_pass_filter',
        'parameters': {
            'affinity': '',
            'alias': '',
            'beta': '6.76',
            'comment': 'Audio Speech Bandpass Filter (3.5 kHz)',
            'cutoff_freq': '3500',
            'decim': '1',
            'gain': '1.0',
            'interp': '1',
            'maxoutbuf': '0',
            'minoutbuf': '0',
            'samp_rate': '48000',
            'type': 'fir_filter_fff',
            'width': '500',
            'win': 'window.WIN_HAMMING'
        },
        'states': {'bus_sink': False, 'bus_source': False, 'bus_structure': None, 'coordinate': [1860, 556], 'rotation': 0, 'state': 'enabled'}
    })

    # 11. Add Volume Multiplier
    blocks.append({
        'name': 'blocks_multiply_const_vxx_0',
        'id': 'blocks_multiply_const_vxx',
        'parameters': {
            'affinity': '',
            'alias': '',
            'comment': 'Volume Boost / Mute',
            'const': 'volume',
            'maxoutbuf': '0',
            'minoutbuf': '0',
            'type': 'float',
            'vlen': '1'
        },
        'states': {'bus_sink': False, 'bus_source': False, 'bus_structure': None, 'coordinate': [2080, 596], 'rotation': 0, 'state': 'enabled'}
    })

    # 12. Add Audio Sink (Default PC speakers / headphones)
    blocks.append({
        'name': 'audio_sink_0',
        'id': 'audio_sink',
        'parameters': {
            'affinity': '',
            'alias': '',
            'comment': 'Speaker / Headphone Audio Output',
            'device_name': '',
            'num_inputs': '1',
            'ok_to_block': 'True',
            'samp_rate': '48000'
        },
        'states': {'bus_sink': False, 'bus_source': False, 'bus_structure': None, 'coordinate': [2280, 580], 'rotation': 0, 'state': 'enabled'}
    })

    # 13. Add QT GUI Audio Time Sink (Visual Waveform Display of voice!)
    blocks.append({
        'name': 'qtgui_time_sink_x_voice',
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
            'comment': 'Visual Live Voice Waveform',
            'ctrlpanel': 'False',
            'entags': 'True',
            'grid': 'True',
            'gui_hint': '5,0,1,5',
            'label1': 'Decoded Audio Waveform',
            'label10': '',
            'label2': '',
            'label3': '',
            'label4': '',
            'label5': '',
            'label6': '',
            'label7': '',
            'label8': '',
            'label9': '',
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
            'name': '"Decoded Voice Audio Waveform"',
            'nconnections': '1',
            'size': '1024',
            'srate': '48000',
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
            'type': 'float',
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
            'ymax': '1.0',
            'ymin': '-1.0'
        },
        'states': {'bus_sink': False, 'bus_source': False, 'bus_structure': None, 'coordinate': [2280, 680], 'rotation': 0, 'state': 'enabled'}
    })

    # Connections for Selector: deinterleave ports 0..15 -> selector ports 0..15
    for i in range(16):
        connections.append(['blocks_deinterleave_0', str(i), 'blocks_selector_0', str(i)])

    # Connections for Voice Decoder Chain:
    connections.append(['blocks_selector_0', '0', 'rational_resampler_xxx_0', '0'])
    connections.append(['rational_resampler_xxx_0', '0', 'low_pass_filter_0', '0'])
    connections.append(['low_pass_filter_0', '0', 'analog_simple_squelch_cc_0', '0'])
    connections.append(['analog_simple_squelch_cc_0', '0', 'analog_quadrature_demod_cf_0', '0'])
    connections.append(['analog_quadrature_demod_cf_0', '0', 'low_pass_filter_audio_0', '0'])
    connections.append(['low_pass_filter_audio_0', '0', 'blocks_multiply_const_vxx_0', '0'])
    connections.append(['blocks_multiply_const_vxx_0', '0', 'audio_sink_0', '0'])
    connections.append(['blocks_multiply_const_vxx_0', '0', 'qtgui_time_sink_x_voice', '0'])

    output_path = '/home/avgarde/MyAV/chan16_voice_decoder.grc'
    with open(output_path, 'w') as f:
        yaml.dump(grc, f, default_flow_style=False, sort_keys=False)
    print(f'Successfully built {output_path}!')

if __name__ == '__main__':
    build_voice_decoder()

import xml.etree.ElementTree as ET

# Load the GRC XML file
grc_path = '/home/avgarde/MyAV/rfnoc_pfb_channelizer_host.grc'
tree = ET.parse(grc_path)
root = tree.getroot()

# Blocks to remove
blocks_to_remove = {
    'analog_fastnoise_source_x_0',
    'analog_fastnoise_source_x_0_0',
    'analog_sig_source_x_0',
    'analog_sig_source_x_0_0',
    'analog_sig_source_x_0_1',
    'blocks_add_xx_0',
    'blocks_multiply_xx_0',
    'low_pass_filter_0_0',
    'blocks_throttle_0'
}

# Remove old blocks
for block in list(root.findall('block')):
    block_id = None
    for param in block.findall('param'):
        if param.find('key').text == 'id':
            block_id = param.find('value').text
            break
    if block_id in blocks_to_remove:
        root.remove(block)

# Remove old connections
for conn in list(root.findall('connection')):
    src = conn.find('source_block_id').text
    sink = conn.find('sink_block_id').text
    if src in blocks_to_remove or sink in blocks_to_remove:
        root.remove(conn)

# Update samp_rate variable value to 3.2e6
for block in root.findall('block'):
    key = block.find('key').text
    if key == 'variable':
        block_id = None
        for param in block.findall('param'):
            if param.find('key').text == 'id':
                block_id = param.find('value').text
                break
        if block_id == 'samp_rate':
            for param in block.findall('param'):
                if param.find('key').text == 'value':
                    param.find('value').text = '3.200e6'
                    break

# Helper to create a block element
def create_block(key, params):
    block = ET.Element('block')
    k = ET.SubElement(block, 'key')
    k.text = key
    for pk, pv in params.items():
        param = ET.SubElement(block, 'param')
        key_el = ET.SubElement(param, 'key')
        key_el.text = pk
        val_el = ET.SubElement(param, 'value')
        val_el.text = str(pv)
    return block

# Helper to create a connection element
def create_connection(src, src_key, sink, sink_key):
    conn = ET.Element('connection')
    s_id = ET.SubElement(conn, 'source_block_id')
    s_id.text = src
    d_id = ET.SubElement(conn, 'sink_block_id')
    d_id.text = sink
    s_k = ET.SubElement(conn, 'source_key')
    s_k.text = str(src_key)
    d_k = ET.SubElement(conn, 'sink_key')
    d_k.text = str(sink_key)
    return conn

# New blocks to add
new_blocks = [
    # BB variable range
    create_block('variable_qtgui_range', {
        'id': 'BB',
        'value': '5e3',
        'start': '-100e3',
        'stop': '100e3',
        'step': '1',
        'label': 'BB',
        'min_len': '200',
        'orient': 'QtCore.Qt.Horizontal',
        'rangeType': 'float',
        'widget': 'counter_slider',
        '_coordinate': '(8, 252)',
        '_rotation': '0',
        '_enabled': 'True'
    }),
    # freq_shift variable range
    create_block('variable_qtgui_range', {
        'id': 'freq_shift',
        'value': '200e3',
        'start': '0',
        'stop': '3e6',
        'step': '1',
        'label': 'freq_shift',
        'min_len': '200',
        'orient': 'QtCore.Qt.Horizontal',
        'rangeType': 'float',
        'widget': 'counter_slider',
        '_coordinate': '(152, 252)',
        '_rotation': '0',
        '_enabled': 'True'
    }),
    # analog_sig_source_x_0
    create_block('analog_sig_source_x', {
        'id': 'analog_sig_source_x_0',
        'samp_rate': '9.6e6',
        'freq': 'BB',
        'waveform': 'analog.GR_COS_WAVE',
        'amp': '1',
        'type': 'complex',
        'offset': '0',
        'phase': '0',
        '_coordinate': '(8, 364)',
        '_rotation': '0',
        '_enabled': 'True'
    }),
    # rational_resampler_xxx_0
    create_block('rational_resampler_xxx', {
        'id': 'rational_resampler_xxx_0',
        'decim': '3',
        'interp': '1',
        'type': 'ccc',
        'fbw': '0',
        'taps': '[]',
        '_coordinate': '(200, 364)',
        '_rotation': '0',
        '_enabled': 'True'
    }),
    # blocks_freqshift_cc_0
    create_block('blocks_freqshift_cc', {
        'id': 'blocks_freqshift_cc_0',
        'freq': 'freq_shift',
        'sample_rate': 'samp_rate',
        '_coordinate': '(400, 364)',
        '_rotation': '0',
        '_enabled': 'True'
    }),
    # blocks_throttle_0
    create_block('blocks_throttle', {
        'id': 'blocks_throttle_0',
        'samples_per_second': 'samp_rate',
        'type': 'complex',
        'vlen': '1',
        'ignoretag': 'True',
        '_coordinate': '(600, 364)',
        '_rotation': '0',
        '_enabled': 'True'
    })
]

# Add new blocks to root
for block in new_blocks:
    root.append(block)

# New connections to add
new_connections = [
    create_connection('analog_sig_source_x_0', 0, 'rational_resampler_xxx_0', 0),
    create_connection('rational_resampler_xxx_0', 0, 'blocks_freqshift_cc_0', 0),
    create_connection('blocks_freqshift_cc_0', 0, 'blocks_throttle_0', 0),
    create_connection('blocks_throttle_0', 0, 'blocks_stream_to_vector_0', 0),
    create_connection('blocks_throttle_0', 0, 'qtgui_sink_x_2', 0)
]

# Add new connections to root
for conn in new_connections:
    root.append(conn)

# Save the modified XML file
tree.write(grc_path, encoding='utf-8', xml_declaration=True)
print("Successfully updated GRC file input signal generation!")

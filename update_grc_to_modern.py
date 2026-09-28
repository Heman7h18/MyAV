import xml.etree.ElementTree as ET

# Load the GRC XML file
grc_path = '/home/avgarde/MyAV/rfnoc_pfb_channelizer_host.grc'
tree = ET.parse(grc_path)
root = tree.getroot()

# Helper to create a param element
def create_param(key, value):
    param = ET.Element('param')
    k = ET.SubElement(param, 'key')
    k.text = key
    v = ET.SubElement(param, 'value')
    v.text = str(value)
    return param

# 1. Update variable_uhd_device3 to uhd_rfnoc_graph
for block in root.findall('block'):
    key = block.find('key').text
    if key == 'variable_uhd_device3':
        block.find('key').text = 'uhd_rfnoc_graph'
        # Remove old params
        for param in list(block.findall('param')):
            block.remove(param)
        # Add new params
        block.append(create_param('id', 'uhd_rfnoc_graph_0'))
        block.append(create_param('dev_addr', '""'))
        block.append(create_param('dev_args', '""'))
        block.append(create_param('num_mboards', '1'))
        block.append(create_param('_coordinate', '(184, 12)'))
        block.append(create_param('_rotation', '0'))
        block.append(create_param('_enabled', 'True'))

# 2. Update uhd_rfnoc_streamer_fifo to uhd_rfnoc_tx_streamer
for block in root.findall('block'):
    key = block.find('key').text
    if key == 'uhd_rfnoc_streamer_fifo':
        block.find('key').text = 'uhd_rfnoc_tx_streamer'
        # Remove old params
        for param in list(block.findall('param')):
            block.remove(param)
        # Add new params
        block.append(create_param('id', 'uhd_rfnoc_tx_streamer_0'))
        block.append(create_param('num_chans', '1'))
        block.append(create_param('input_type', 'fc32'))
        block.append(create_param('otw', 'sc16'))
        block.append(create_param('_coordinate', '(312, 650)'))
        block.append(create_param('_rotation', '0'))
        block.append(create_param('_enabled', 'True'))

# 3. Update connections
for conn in root.findall('connection'):
    src = conn.find('source_block_id')
    sink = conn.find('sink_block_id')
    
    if src.text == 'uhd_rfnoc_streamer_fifo_0':
        src.text = 'uhd_rfnoc_tx_streamer_0'
    if sink.text == 'uhd_rfnoc_streamer_fifo_0':
        sink.text = 'uhd_rfnoc_tx_streamer_0'

# Save the modified XML file
tree.write(grc_path, encoding='utf-8', xml_declaration=True)
print("Successfully updated GRC file to use modern UHD 4.x blocks!")

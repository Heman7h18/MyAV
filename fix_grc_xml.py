import xml.etree.ElementTree as ET

# Load the GRC XML file
grc_path = '/home/avgarde/MyAV/rfnoc_pfb_channelizer_host.grc'
tree = ET.parse(grc_path)
root = tree.getroot()

# 1. Fix the device parameter value to have quotes
for block in root.findall('block'):
    key = block.find('key').text
    if key == 'parameter':
        block_id = None
        for param in block.findall('param'):
            if param.find('key').text == 'id':
                block_id = param.find('value').text
                break
        if block_id == 'device':
            for param in block.findall('param'):
                if param.find('key').text == 'value':
                    param.find('value').text = '"x300"'
                    break

# 2. Update vec_len_in parameter of theseus_rfnoc_pfbchan_0 to 1
for block in root.findall('block'):
    key = block.find('key').text
    if key == 'theseus_rfnoc_pfbchan':
        for param in block.findall('param'):
            if param.find('key').text == 'vec_len_in':
                param.find('value').text = '1'
                break

# 3. Remove blocks_stream_to_vector_0 block
for block in list(root.findall('block')):
    key = block.find('key').text
    if key == 'blocks_stream_to_vector':
        root.remove(block)

# 4. Remove old connections involving blocks_stream_to_vector_0
for conn in list(root.findall('connection')):
    src = conn.find('source_block_id').text
    sink = conn.find('sink_block_id').text
    if src == 'blocks_stream_to_vector_0' or sink == 'blocks_stream_to_vector_0':
        root.remove(conn)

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

# 5. Add connection from blocks_throttle_0 to uhd_rfnoc_tx_streamer_0
root.append(create_connection('blocks_throttle_0', 0, 'uhd_rfnoc_tx_streamer_0', 0))

# Save the modified XML file
tree.write(grc_path, encoding='utf-8', xml_declaration=True)
print("Successfully fixed GRC file parameters and connections!")

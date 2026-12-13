"""v6 block 7 gate item 13: the block XML parses, its id == the RTL's NOC_ID, every SR_* / RB_* name and address ==
the RTL's localparams (both directions), blockname has no trailing digit, no <arg> with a register action."""
import re, sys, os
import xml.etree.ElementTree as ET
F = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
src = open(sys.argv[1] if len(sys.argv) > 1 else os.path.join(F, '..', 'src', 'noc_block_channelizer_v6.v')).read()   # v6.1 copy
t = ET.parse(os.path.join(F, 'uhd', 'pfb_quad_v61.xml')).getroot()
ok = True
def rep(n, c, s):
    global ok
    ok &= bool(c); print('%s %s %s' % ('PASS' if c else 'FAIL', n, s))
nid = re.search(r"parameter NOC_ID = 64'h([0-9A-Fa-f_]+)", src).group(1).replace('_', '').upper()
rep('id', t.find('ids/id').text.upper() == nid, 'XML id %s, RTL NOC_ID %s' % (t.find('ids/id').text, nid))
bn = t.find('blockname').text
rep('blockname', not bn[-1].isdigit(), 'blockname %s (UHD appends _<n>)' % bn)
rtl = {n: int(a) for n, a in re.findall(r'localparam ((?:SR|RB)_\w+)\s*=\s*(\d+);', src)}
xml = {}
for k in ('setreg', 'readback'):
    for r in t.iter(k):
        xml[r.find('name').text] = int(r.find('address').text)
rep('registers', rtl == xml, '%d RTL registers, %d in the XML, differences %s' % (len(rtl), len(xml),
    sorted(set(rtl.items()) ^ set(xml.items()))[:6]))
rep('no_args', t.find('args') is None, 'no <args> (no register writes by UHD at block init)')
print('RESULT', 'PASS' if ok else 'FAIL')
sys.exit(0 if ok else 1)

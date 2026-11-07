"""v6 block diagrams: one source, two outputs.
  file mode -> v6_system.svg / v6_lane.svg (fixed colours, white ground; open anywhere)
  page mode -> SVG fragments with classes, themed by the page CSS (build_plan.html)
Run: python3 -I mk_diagrams.py   (writes the two .svg files next to this script)"""
import os

COL = {  # kind: (fill, stroke, title, subtitle)
    'n': ('#FAECE7', '#993C1D', '#712B13', '#993C1D'),   # new in v6
    'e': ('#EEEDFE', '#534AB7', '#3C3489', '#534AB7'),   # edited copy
    'u': ('#F1EFE8', '#5F5E5A', '#2C2C2A', '#5F5E5A'),   # unchanged
}
INK = '#5F5E5A'
FONT = "font-family:'IBM Plex Sans',Arial,sans-serif"

SYSTEM = dict(h=600, title='v6 system block diagram',
  desc='Four RF lanes, each Radio to DDC to a v6 channelizer block; a shared sync controller on a '
       'ready/release bus; outputs through the RFNoC crossbar to 10 GbE and the host.',
  boxes=[(40+120*i, 40, 100, 56, 'u', 'Lane %d' % i, 'Radio_%d ch%d' % (i//2, i % 2)) for i in range(4)]
       +[(40+120*i, 130, 100, 56, 'u', 'DDC_%d' % i, '200/N MS/s') for i in range(4)]
       +[(40+120*i, 220, 100, 56, 'n', 'Chan_v6 %d' % i, 'block 7') for i in range(4)]
       +[(520, 220, 120, 56, 'n', 'Sync control', 'block 6'),
         (40, 344, 600, 44, 'u', 'RFNoC crossbar (bus_clk 187.5 MHz)', None),
         (40, 418, 600, 44, 'u', '10 GbE SFP+ port: UDP / CHDR / W0 W1 W2 / IQ', None),
         (40, 492, 600, 56, 'n', 'Host: rx_channelize_v6 + GUI v6 (blocks 11, 12)',
          'parses packets; writes LO, BW (N, r, taps), lane mask')],
  arrows=[(90+120*i, y0, 90+120*i, y1) for i in range(4) for (y0, y1) in ((96, 128), (186, 218), (276, 342))]
        +[(340, 388, 340, 416), (340, 462, 340, 490)],
  dashed=[(120+120*i, 276, 120+120*i, 304) for i in range(4)] + [(580, 276, 580, 304), (120, 304, 580, 304)],
  paths=[], texts=[(580, 322, 'middle', 'ready / release')],
  legend=(578, [('n', 'new in v6'), ('u', 'unchanged Ettus / v5')], 'dashed = sync bus on ce_clk'))

st = ['From DDC (crossbar)', 'Resampler × r', 'Sync gate + hold FIFO', 'input_buffer', 'pfb_2x, M = 4',
      'circ_buffer', 'fft4 (replaces xfft)', 'exp_shifter', 'downselect', 'Packet gate', 'Output FIFO → noc_shell']
sb = ['sc16, 200/N MS/s', '32-bit phase step · block 5', 'waits for release · block 6', 'unchanged',
      '128 taps, gap fix · blocks 2, 3', 'unchanged', 'BFP, tuser bin + BLK_EXP · block 1', 'unchanged',
      'unchanged', 'W0 W1 W2 + ≤349 IQ · block 4', 'to crossbar, 10 GbE']
kd = ['u', 'n', 'n', 'u', 'e', 'u', 'n', 'u', 'u', 'e', 'u']
LANE = dict(h=870, title='Inside one v6 channelizer lane',
  desc='DDC output, resampler, sync gate, input_buffer, pfb_2x M=4, circ_buffer, fft4, exp_shifter, '
       'downselect, packet gate, output FIFO. The sync controller talks to the sync gate; the detector '
       'taps the fft4 output and sends the open-channel mask to the packet gate.',
  boxes=[(180, 40+72*i, 260, 52, kd[i], st[i], sb[i]) for i in range(11)]
       +[(490, 184, 150, 52, 'n', 'Sync controller', 'shared by 4 lanes'),
         (490, 544, 150, 52, 'e', 'Detector', '4 ch · block 4')],
  arrows=[(310, 92+72*i, 310, 110+72*i) for i in range(10)],
  biarrows=[(442, 210, 488, 210)],
  dashed=[], paths=['M442 498 L565 498 L565 542', 'M565 596 L565 714 L442 714'],
  texts=[(575, 660, 'start', 'open mask')],
  legend=(846, [('n', 'new'), ('e', 'edited copy'), ('u', 'unchanged')], None))

def svg(d, mode):
    f = mode == 'file'
    o = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 680 %d" role="img" aria-label="%s"%s>'
         % (d['h'], d['title'], ' style="%s"' % FONT if f else ' class="dg"'),
         '<title>%s</title><desc>%s</desc>' % (d['title'], d['desc']),
         '<defs><marker id="ar-%s" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" '
         'orient="auto-start-reverse"><path d="M2 1L8 5L2 9" fill="none" stroke="context-stroke" '
         'stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></marker></defs>' % d['h']]
    mk = 'url(#ar-%d)' % d['h']
    if f:
        o.append('<rect width="680" height="%d" fill="#FFFFFF"/>' % d['h'])
    ink = 'stroke="%s"' % INK if f else 'class="ln"'
    tink = 'fill="%s"' % INK if f else 'class="tx"'
    for (x, y, w, h, k, t, s) in d['boxes']:
        fl, sk, tc, sc = COL[k]
        cx = x + w / 2
        ty, sy = (y + h / 2, None) if s is None else (y + 18, y + 37 if h < 56 else y + 38)
        if f:
            o.append('<rect x="%d" y="%d" width="%d" height="%d" rx="8" fill="%s" stroke="%s" stroke-width="0.75"/>'
                     % (x, y, w, h, fl, sk))
            o.append('<text x="%g" y="%g" text-anchor="middle" dominant-baseline="central" font-size="14" '
                     'font-weight="500" fill="%s">%s</text>' % (cx, ty, tc, t))
            if s:
                o.append('<text x="%g" y="%g" text-anchor="middle" dominant-baseline="central" font-size="12" '
                         'fill="%s">%s</text>' % (cx, sy, sc, s))
        else:
            o.append('<g class="b%s"><rect x="%d" y="%d" width="%d" height="%d" rx="8"/>' % (k, x, y, w, h))
            o.append('<text class="t1" x="%g" y="%g" text-anchor="middle" dominant-baseline="central">%s</text>'
                     % (cx, ty, t))
            if s:
                o.append('<text class="t2" x="%g" y="%g" text-anchor="middle" dominant-baseline="central">%s</text>'
                         % (cx, sy, s))
            o.append('</g>')
    for (x0, y0, x1, y1) in d['arrows']:
        o.append('<line x1="%g" y1="%g" x2="%g" y2="%g" %s stroke-width="1.25" marker-end="%s"/>'
                 % (x0, y0, x1, y1, ink, mk))
    for (x0, y0, x1, y1) in d.get('biarrows', []):
        o.append('<line x1="%g" y1="%g" x2="%g" y2="%g" %s stroke-width="1.25" marker-start="%s" marker-end="%s"/>'
                 % (x0, y0, x1, y1, ink, mk, mk))
    for p in d['paths']:
        o.append('<path d="%s" fill="none" %s stroke-width="1.25" marker-end="%s"/>' % (p, ink, mk))
    for (x0, y0, x1, y1) in d['dashed']:
        o.append('<line x1="%g" y1="%g" x2="%g" y2="%g" %s stroke-width="1" stroke-dasharray="4 3"/>'
                 % (x0, y0, x1, y1, ink))
    for (x, y, a, t) in d['texts']:
        o.append('<text x="%g" y="%g" text-anchor="%s" font-size="12" %s>%s</text>' % (x, y, a, tink, t))
    ly, items, note = d['legend']
    x = 40 if d is SYSTEM else 180
    for k, t in items:
        fl, sk, tc, sc = COL[k]
        if f:
            o.append('<rect x="%d" y="%d" width="12" height="12" rx="2" fill="%s" stroke="%s" stroke-width="0.75"/>'
                     % (x, ly - 10, fl, sk))
        else:
            o.append('<g class="b%s"><rect x="%d" y="%d" width="12" height="12" rx="2"/></g>' % (k, x, ly - 10))
        o.append('<text x="%d" y="%d" font-size="12" %s>%s</text>' % (x + 20, ly, tink, t))
        x += 40 + 8 * len(t)
    if note:
        o.append('<text x="%d" y="%d" font-size="12" %s>%s</text>' % (x, ly, tink, note))
    o.append('</svg>')
    return '\n'.join(o)

if __name__ == '__main__':
    here = os.path.dirname(os.path.abspath(__file__))
    for name, d in (('v6_system.svg', SYSTEM), ('v6_lane.svg', LANE)):
        with open(os.path.join(here, name), 'w') as fh:
            fh.write(svg(d, 'file') + '\n')
        print('wrote', name)

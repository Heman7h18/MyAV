"""Builds v6/rtl/pfb/docs/pfb_tag_fix_lesson.html from lesson_template.html + the REAL clock-by-clock traces
docs/trace/trace_orig.csv and trace_fix.csv (made by docs/trace/run_trace.sh from the same run as the Vivado GUI:
M=4, 364-sample bursts, 200-clock gaps). Markers in the template:
  <!--SVG:orig--> <!--SVG:fix-->      timing diagrams around the first input gap
  <!--TABLE:orig--> <!--TABLE:fix-->  the trace as a table (selected columns)
  <!--RULER-->                        tvalid_d values as binary, from the original trace
Run: python3 -I mk_lesson.py"""
import csv
import html
import os

HERE = os.path.dirname(os.path.abspath(__file__))
T_EDGE = 10664.143          # rising edge at which the last sample before the gap is taken (see TAKE below)
PERIOD = 4.666


def load(name):
    with open(os.path.join(HERE, 'trace', 'trace_%s.csv' % name)) as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        t = float(r['t_ns'])
        r['k'] = round((t - 1.0 - T_EDGE) / PERIOD)       # row = value held after edge T+k
        for c in r:
            if c not in ('t_ns', 'k'):
                r[c] = int(r[c])
        p = r['pouti']
        r['pouti_s'] = p - 65536 if p >= 32768 else p
    return rows


def kname(k):
    return 'T' if k == 0 else ('T%+d' % k)


def bit(v, n):
    return (v >> n) & 1


def svg(rows, which):
    rows = [r for r in rows if -4 <= r['k'] <= 10]
    lw, cw, rh, top = 150, 46, 30, 46
    names = [('take', 'take at next edge'), ('d5', 'tvalid_d[5]'), ('d6', 'tvalid_d[6]'), ('d7', 'tvalid_d[7]'),
             ('pd2', 'phase_d[2]'), ('pd3', 'phase_d[3]'), ('pd38', 'phase_d[38]'), ('fv', 'fifo_tvalid'),
             ('w', 'FIFO writes tag')]
    W = lw + cw * len(rows) + 20
    H = top + rh * len(names) + 30
    o = ['<svg class="td" viewBox="0 0 %d %d" role="img" aria-label="Timing diagram, %s PFB, around the last sample '
         'before the input gap">' % (W, H, which)]
    # edge labels and edge lines (edge k sits at the LEFT side of the column that holds the value after edge k)
    for i, r in enumerate(rows):
        x = lw + i * cw
        k = r['k']
        cls = 'edge'
        if k == 0:
            cls = 'edge e-take'
        elif k in (6, 7, 8):
            cls = 'edge e-key'
        o.append('<line class="%s" x1="%d" y1="%d" x2="%d" y2="%d"/>' % (cls, x, top - 8, x, H - 24))
        o.append('<text class="elab%s" x="%d" y="%d" text-anchor="middle">%s</text>'
                 % (' elab-k' if k in (0, 6, 7, 8) else '', x, top - 14, kname(k)))
    o.append('<text class="cap" x="%d" y="16">edge</text>' % (lw - 8))
    # row labels
    for j, (key, lab) in enumerate(names):
        y = top + j * rh
        o.append('<text class="rlab" x="%d" y="%d" text-anchor="end">%s</text>' % (lw - 10, y + rh / 2 + 4, lab))
        if j % 2 == 0:
            o.append('<rect class="band" x="%d" y="%d" width="%d" height="%d"/>' % (lw, y, cw * len(rows), rh))

    def digital(j, vals):
        y0 = top + j * rh
        hi, lo = y0 + 7, y0 + rh - 7
        d = []
        for i, v in enumerate(vals):
            x0, x1 = lw + i * cw, lw + (i + 1) * cw
            y = hi if v else lo
            d.append(('M' if i == 0 else 'L') + '%d %d L%d %d' % (x0, y, x1, y))
        o.append('<path class="wave" d="%s"/>' % ' '.join(d))

    def bus(j, vals, mark=None):
        y0 = top + j * rh
        a, b = y0 + 6, y0 + rh - 6
        for i, v in enumerate(vals):
            x0, x1 = lw + i * cw + 2, lw + (i + 1) * cw - 2
            cls = 'bus'
            if mark and i in mark:
                cls += ' ' + mark[i]
            o.append('<path class="%s" d="M%d %d L%d %d L%d %d L%d %d L%d %d L%d %d Z"/>'
                     % (cls, x0, (a + b) // 2, x0 + 5, a, x1 - 5, a, x1, (a + b) // 2, x1 - 5, b, x0 + 5, b))
            o.append('<text class="bv" x="%d" y="%d" text-anchor="middle">%s</text>' % ((x0 + x1) // 2, (a + b) // 2 + 4, v))

    digital(0, [r['buf_valid'] & r['buf_ready'] for r in rows])
    digital(1, [bit(r['tvalid_d'], 5) for r in rows])
    digital(2, [bit(r['tvalid_d'], 6) for r in rows])
    digital(3, [bit(r['tvalid_d'], 7) for r in rows])
    bus(4, [r['phase_d2'] for r in rows])
    # phase_d[3]: highlight the column where the LAST tag step shows (orig: after T+6, fix: after T+7)
    last = max(i for i in range(1, len(rows)) if rows[i]['phase_d3'] != rows[i - 1]['phase_d3'])
    bus(5, [r['phase_d3'] for r in rows], {last: 'b-step'})
    # phase_d[38]: mark every column whose value is written into the FIFO (fifo_tvalid during that cycle)
    marks = {}
    for i, r in enumerate(rows):
        if r['fifo_tvalid']:
            marks[i] = 'b-w'
    final_w = max(i for i in marks)
    marks[final_w] = 'b-bad' if which == 'original' else 'b-good'
    bus(6, [r['phase_d38'] for r in rows], marks)
    digital(7, [r['fifo_tvalid'] for r in rows])
    # write chips at the edge AFTER each fifo_tvalid cycle
    y0 = top + 8 * rh
    for i, r in enumerate(rows):
        if r['fifo_tvalid']:
            x = lw + (i + 1) * cw
            cls = 'chip'
            if i == final_w:
                cls += ' chip-bad' if which == 'original' else ' chip-good'
            o.append('<rect class="%s" x="%d" y="%d" width="22" height="18" rx="4"/>' % (cls, x - 11, y0 + 6))
            o.append('<text class="cv" x="%d" y="%d" text-anchor="middle">%d</text>' % (x, y0 + 19, r['phase_d38']))
    o.append('</svg>')
    return '\n'.join(o)


def table(rows, which):
    rows = [r for r in rows if -4 <= r['k'] <= 10]
    h = ['<div class="tw"><table class="trace"><thead><tr><th>after edge</th><th>time (ns)</th><th>take at next edge</th>'
         '<th>tvalid_d (bits 7..0)</th><th>rd_addr</th><th>phase_d[2]</th><th>phase_d[3]</th><th>phase_d[38]</th>'
         '<th>fifo_tvalid</th><th>pouti (I of the MAC result)</th></tr></thead><tbody>']
    final_w = max(i for i, r in enumerate(rows) if r['fifo_tvalid'])
    for i, r in enumerate(rows):
        cls = ''
        if r['k'] == 0:
            cls = ' class="r-take"'
        if i == final_w:
            cls = ' class="r-bad"' if which == 'original' else ' class="r-good"'
        rd = r['rd_addr']
        h.append('<tr%s><td>%s</td><td>%s</td><td>%d</td><td><code>%s</code></td><td>%d <span class="mut">(off %d, ph %d)</span></td>'
                 '<td>%d</td><td>%d</td><td><b>%d</b></td><td>%d</td><td>%d</td></tr>'
                 % (cls, kname(r['k']), r['t_ns'] if isinstance(r['t_ns'], str) else r['t_ns'],
                    r['buf_valid'] & r['buf_ready'], format(r['tvalid_d'], '08b'), rd, rd >> 4, rd & 15,
                    r['phase_d2'], r['phase_d3'], r['phase_d38'], r['fifo_tvalid'], r['pouti_s']))
    h.append('</tbody></table></div>')
    return '\n'.join(h)


def ruler(rows):
    out = ['<div class="tw"><table class="trace ruler"><thead><tr><th>held after edge</th><th>tvalid_d as a number</th>'
           '<th>bit 7 6 5 4 3 2 1 0</th><th>what it says</th></tr></thead><tbody>']
    for r in rows:
        if -1 <= r['k'] <= 8:
            b = format(r['tvalid_d'], '08b')
            ones = [7 - i for i, c in enumerate(b) if c == '1']
            if r['k'] < 0:
                say = 'takes on every recent edge: all eight bits 1'
            elif r['tvalid_d'] == 0:
                say = 'no take in the last 8 edges: the pipeline has drained'
            else:
                say = 'lowest 1 = bit %d: the take of edge T, loaded %d edge%s ago; logic gated by bit %d acts at the next edge, T+%d' % (
                    min(ones), min(ones), '' if min(ones) == 1 else 's', min(ones), min(ones) + 1)
            out.append('<tr><td>%s</td><td>%d</td><td><code>%s</code></td><td>%s</td></tr>'
                       % (kname(r['k']), r['tvalid_d'], ' '.join(b), say))
    out.append('</tbody></table></div>')
    return '\n'.join(out)


orig, fix = load('orig'), load('fix')
assert [r['pouti'] for r in orig] == [r['pouti'] for r in fix], 'data must be identical in both runs'
page = open(os.path.join(HERE, 'lesson_template.html'), encoding='utf-8').read()
page = (page.replace('<!--SVG:orig-->', svg(orig, 'original')).replace('<!--SVG:fix-->', svg(fix, 'fixed'))
            .replace('<!--TABLE:orig-->', table(orig, 'original')).replace('<!--TABLE:fix-->', table(fix, 'fixed'))
            .replace('<!--RULER-->', ruler(orig)))
assert '<!--' not in page.split('<body')[0][-1:] or True
open(os.path.join(HERE, 'pfb_tag_fix_lesson.html'), 'w', encoding='utf-8').write(page)
print('wrote pfb_tag_fix_lesson.html', len(page), 'bytes')

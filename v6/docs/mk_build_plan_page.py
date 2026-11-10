"""v6/BUILD_PLAN.md -> v6/docs/build_plan.html (one source; diagrams from diagrams/mk_diagrams.py, page mode).
Run: python3 -I v6/docs/mk_build_plan_page.py   (handles the markdown this plan uses: headings, tables,
lists, paragraphs, `code`, **bold**, and the two diagram image lines)."""
import html, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'diagrams'))
import mk_diagrams as D

SVG = {'v6_system.svg': (D.SYSTEM, 'Whole system. The sync controller sits in the top level, wired into each block.'),
       'v6_lane.svg': (D.LANE, 'One lane, all on ce_clk (214.286 MHz). The detector taps the fft4 output before exp_shifter, as in v5.')}

def inline(s):
    s = html.escape(s, quote=False)
    s = re.sub(r'`([^`]+)`', r'<code>\1</code>', s)
    s = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', s)
    return s

def cells(row):
    return [c.strip() for c in row.strip().strip('|').split('|')]

def convert(md):
    out, lines, i = [], md.split('\n'), 0
    while i < len(lines):
        ln = lines[i]
        if not ln.strip():
            i += 1; continue
        if ln.startswith('# '):
            out.append('<h1>%s</h1>' % inline(ln[2:])); i += 1; continue
        if ln.startswith('## '):
            out.append('<h2>%s</h2>' % inline(ln[3:])); i += 1; continue
        m = re.match(r'!\[[^\]]*\]\([^)]*/([^/)]+)\)', ln)
        if m and m.group(1) in SVG:
            d, cap = SVG[m.group(1)]
            out.append('<figure>%s<figcaption>%s</figcaption></figure>' % (D.svg(d, 'page'), cap)); i += 1; continue
        if ln.startswith('|'):
            rows = []
            while i < len(lines) and lines[i].startswith('|'):
                rows.append(lines[i]); i += 1
            h = cells(rows[0]); body = [cells(r) for r in rows[2:]]
            t = ['<div class="tw"><table><tr>' + ''.join('<th>%s</th>' % inline(c) for c in h) + '</tr>']
            for r in body:
                t.append('<tr>' + ''.join('<td>%s</td>' % inline(c) for c in r) + '</tr>')
            out.append(''.join(t) + '</table></div>'); continue
        if re.match(r'(- |\d+\. )', ln):
            tag = 'ul' if ln.startswith('- ') else 'ol'
            items = []
            while i < len(lines) and (re.match(r'(- |\d+\. )', lines[i]) or (lines[i].startswith('   ') and items)):
                if re.match(r'(- |\d+\. )', lines[i]):
                    items.append(re.sub(r'^(- |\d+\. )', '', lines[i]))
                else:
                    items[-1] += ' ' + lines[i].strip()
                i += 1
            out.append('<%s>%s</%s>' % (tag, ''.join('<li>%s</li>' % inline(x) for x in items), tag)); continue
        para = []
        while i < len(lines) and lines[i].strip() and not re.match(r'(#|\||!\[|- |\d+\. )', lines[i]):
            para.append(lines[i].strip()); i += 1
        out.append('<p>%s</p>' % inline(' '.join(para)))
    return '\n'.join(out)

md = open(os.path.join(HERE, '..', 'BUILD_PLAN.md'), encoding='utf-8').read()
head = open(os.path.join(HERE, 'build_plan_page.head.html'), encoding='utf-8').read()
chips = '<p><span class="chip">PLAN REV 2</span><span class="chip">BLOCKS 1-2 DONE</span></p>'
page = head + '<main>\n' + chips + '\n' + convert(md) + '\n</main>\n'
open(os.path.join(HERE, 'build_plan.html'), 'w', encoding='utf-8').write(page)
print('wrote build_plan.html', len(page), 'bytes')

# -*- coding: utf-8 -*-
# Standalone markdown -> HTML converter for HANDOFF.md.
# Reads HANDOFF.md, writes a designed, device-readable page. Touches nothing else.
import io, os, re, html, sys

HERE = os.path.dirname(os.path.abspath(__file__))           # the MyAV folder, on any PC
SRC = os.path.join(HERE, 'HANDOFF.md')
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, 'pfb-handoff.html')

lines = io.open(SRC, encoding='utf-8').read().split('\n')

def inline(t):
    out, i, n = [], 0, len(t)
    while i < n:
        c = t[i]
        if c == '`':
            j = t.find('`', i+1)
            if j == -1: out.append(html.escape(c)); i += 1; continue
            out.append('<code>' + html.escape(t[i+1:j]) + '</code>'); i = j+1; continue
        if t.startswith('**', i):
            j = t.find('**', i+2)
            if j == -1: out.append(html.escape('**')); i += 2; continue
            out.append('<strong>' + inline(t[i+2:j]) + '</strong>'); i = j+2; continue
        if t.startswith('http://', i) or t.startswith('https://', i):
            j = i
            while j < n and t[j] not in ' \t|)': j += 1
            u = t[i:j].rstrip('.,;')
            out.append('<a href="%s" target="_blank" rel="noopener">%s</a>' % (html.escape(u, True), html.escape(u)))
            i = i + len(u); continue
        out.append(html.escape(c)); i += 1
    return ''.join(out)

KIND = [('✅','ok'),('❌','bad'),('⚠','warn'),('\U0001f4cc','note'),
        ('\U0001f511','note'),('\U0001f52c','note'),('\U0001f4d0','note'),('\U0001f9e9','note'),
        ('\U0001f4ca','note'),('\U0001f4cf','note'),('❓','warn'),('\U0001f527','note'),
        ('\U0001f3d7','note'),('\U0001f3af','note'),('\U0001f4c9','note'),('⏱','note'),
        ('\U0001f534','bad'),('\U0001f7e2','ok'),('\U0001f9ea','note'),('\U0001f5a5','note'),
        ('\U0001f50e','note'),('\U0001f6a7','warn'),('\U0001faa4','warn')]
def kind_of(txt):
    t = txt.strip()
    for em, k in KIND:
        if t.startswith(em): return k
    return ''

toc, body, slugs, in_para = [], [], set(), []
def slug(t):
    s = re.sub(r'[^a-z0-9]+','-', re.sub(r'[^\x00-\x7f]','',t).lower()).strip('-')[:60] or 'sec'
    b,k = s,2
    while s in slugs: s = '%s-%d'%(b,k); k += 1
    slugs.add(s); return s
def flush():
    global in_para
    if in_para: body.append('<p>'+inline(' '.join(in_para))+'</p>'); in_para = []

i, n = 0, len(lines)
while i < n:
    ln = lines[i]
    if ln.startswith('```'):
        flush(); buf=[]; i+=1
        while i < n and not lines[i].startswith('```'): buf.append(lines[i]); i+=1
        i+=1
        body.append('<div class="scrollx"><pre><code>'+html.escape('\n'.join(buf))+'</code></pre></div>'); continue
    if ln.startswith('|') and i+1 < n and re.match(r'^\|[\s\-:|]+\|\s*$', lines[i+1]):
        flush()
        def cells(r):
            r=r.strip()
            if r.startswith('|'): r=r[1:]
            if r.endswith('|'): r=r[:-1]
            return [c.strip() for c in r.split('|')]
        head=cells(ln); i+=2; rows=[]
        while i < n and lines[i].strip().startswith('|'): rows.append(cells(lines[i])); i+=1
        t=['<div class="scrollx"><table><thead><tr>']
        for h in head: t.append('<th>'+inline(h)+'</th>')
        t.append('</tr></thead><tbody>')
        for r in rows:
            t.append('<tr>')
            for c in r: t.append('<td>'+inline(c)+'</td>')
            t.append('</tr>')
        t.append('</tbody></table></div>'); body.append(''.join(t)); continue
    m = re.match(r'^(#{1,4})\s+(.*)$', ln)
    if m:
        flush(); lvl, txt = len(m.group(1)), m.group(2)
        if lvl == 1: i += 1; continue
        s = slug(txt); k = kind_of(txt)
        if lvl in (2,3):
            toc.append({'l':lvl,'id':s,'t':re.sub(r'\*\*','',txt),'k':k})
            body.append('<h%d id="%s" class="k-%s">%s</h%d>'%(lvl,s,k,inline(txt),lvl))
        else:
            body.append('<h4 id="%s">%s</h4>'%(s,inline(txt)))
        i += 1; continue
    if re.match(r'^-{3,}\s*$', ln): flush(); body.append('<hr>'); i+=1; continue
    m = re.match(r'^(\s*)([-*]|\d+\.)\s+(.*)$', ln)
    if m:
        flush(); ordered = m.group(2) not in ('-','*'); tag = 'ol' if ordered else 'ul'; items=[]
        while i < n:
            mm = re.match(r'^(\s*)([-*]|\d+\.)\s+(.*)$', lines[i])
            if not mm:
                if items and lines[i].startswith('  ') and lines[i].strip():
                    items[-1] += ' ' + lines[i].strip(); i += 1; continue
                break
            if (mm.group(2) not in ('-','*')) != ordered: break
            items.append(mm.group(3)); i += 1
        body.append('<%s>%s</%s>'%(tag,''.join('<li>%s</li>'%inline(x) for x in items),tag)); continue
    if not ln.strip(): flush(); i+=1; continue
    in_para.append(ln.strip()); i+=1
flush()

TOC = '\n'.join('<a href="#%s" class="t%d k-%s">%s</a>'%(e['id'],e['l'],e['k'],html.escape(e['t'])) for e in toc)
BODY = '\n'.join(body)

SHELL = u'''<title>PFB Channelizer Handoff</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Archivo:wght@500;600;700&family=Source+Serif+4:opsz,wght@8..60,400;8..60,600&family=IBM+Plex+Mono:wght@400;500;600&display=swap">
<style>
:root{--paper:#F5F6F7;--surface:#FFF;--surface-2:#EDF1F3;--ink:#14181C;--ink-2:#4C555C;--ink-3:#79848B;
--rule:#D8DEE2;--rule-2:#C1CAD0;--trace:#0B6E8F;--trace-soft:#E3F0F5;--flag:#96500A;--flag-soft:#FBF0E1;
--ok:#2A6640;--ok-soft:#E5F1E9;--bad:#A03028;--bad-soft:#FBE9E7;--mono-bg:#ECF0F2;
--shadow:0 1px 2px rgba(20,24,28,.06),0 8px 24px -12px rgba(20,24,28,.14);}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){
--paper:#0E1214;--surface:#151A1D;--surface-2:#1C2327;--ink:#E6ECEF;--ink-2:#A0ACB3;--ink-3:#758188;
--rule:#283136;--rule-2:#3A464C;--trace:#5CBEDC;--trace-soft:#122A33;--flag:#DFA452;--flag-soft:#291F12;
--ok:#79C48F;--ok-soft:#14291C;--bad:#E8867C;--bad-soft:#2B1512;--mono-bg:#1A2125;
--shadow:0 1px 2px rgba(0,0,0,.4),0 8px 24px -12px rgba(0,0,0,.6);}}
:root[data-theme="dark"]{--paper:#0E1214;--surface:#151A1D;--surface-2:#1C2327;--ink:#E6ECEF;--ink-2:#A0ACB3;
--ink-3:#758188;--rule:#283136;--rule-2:#3A464C;--trace:#5CBEDC;--trace-soft:#122A33;--flag:#DFA452;
--flag-soft:#291F12;--ok:#79C48F;--ok-soft:#14291C;--bad:#E8867C;--bad-soft:#2B1512;--mono-bg:#1A2125;
--shadow:0 1px 2px rgba(0,0,0,.4),0 8px 24px -12px rgba(0,0,0,.6);}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);font-family:"Source Serif 4",Georgia,serif;
font-size:17px;line-height:1.6;-webkit-font-smoothing:antialiased}
code,kbd{font-family:"IBM Plex Mono",ui-monospace,Menlo,Consolas,monospace}
.shell{display:grid;grid-template-columns:284px minmax(0,1fr);max-width:1360px;margin:0 auto}
nav{position:sticky;top:0;align-self:start;height:100vh;overflow-y:auto;border-right:1px solid var(--rule);
padding:30px 22px 60px;background:var(--paper)}
nav .navhead{font-family:"Archivo",sans-serif;font-weight:700;font-size:14px;margin:0 0 4px}
nav .navsub{font-family:"IBM Plex Mono",monospace;font-size:10.5px;color:var(--ink-3);margin:0 0 20px}
nav a{display:block;text-decoration:none;color:var(--ink-2);font-size:12.5px;line-height:1.35;
padding:5px 9px;border-radius:4px;border-left:2px solid transparent;font-family:"Archivo",sans-serif;font-weight:500}
nav a:hover{background:var(--surface-2);color:var(--ink)}
nav a.t2{margin-top:13px;font-weight:700;color:var(--ink);border-left-color:var(--rule-2)}
nav a.t3{margin-left:9px;font-size:11.5px}
nav a.k-ok{border-left-color:var(--ok)}nav a.k-warn{border-left-color:var(--flag)}
nav a.k-bad{border-left-color:var(--bad)}nav a.k-note{border-left-color:var(--trace)}
nav a.here{background:var(--trace-soft);color:var(--ink)}
main{padding:0 34px 110px;min-width:0}
.mast{border-bottom:1px solid var(--rule);padding:54px 0 32px;margin-bottom:34px}
.eyebrow{font-family:"Archivo",sans-serif;font-weight:600;font-size:11px;letter-spacing:.16em;
text-transform:uppercase;color:var(--trace);margin:0 0 15px}
h1{font-family:"Archivo",sans-serif;font-weight:700;font-size:clamp(30px,4.6vw,46px);line-height:1.05;
letter-spacing:-.022em;margin:0 0 16px;text-wrap:balance}
.standfirst{font-size:18.5px;color:var(--ink-2);margin:0;max-width:62ch}
.meta{font-family:"IBM Plex Mono",monospace;font-size:12px;color:var(--ink-3);margin-top:22px;
display:flex;flex-wrap:wrap;gap:5px 20px}
.banner{margin:26px 0 0;padding:16px 18px;border-radius:5px;background:var(--ok-soft);
border:1px solid color-mix(in srgb,var(--ok) 40%,var(--rule));box-shadow:var(--shadow)}
.banner .tag{font-family:"Archivo",sans-serif;font-weight:600;font-size:10.5px;letter-spacing:.14em;
text-transform:uppercase;color:var(--ok);display:block;margin-bottom:7px}
.banner p{margin:0;font-size:16px;color:var(--ink)}
article{max-width:76ch}
h2{font-family:"Archivo",sans-serif;font-weight:700;font-size:clamp(21px,2.7vw,27px);line-height:1.16;
letter-spacing:-.016em;margin:64px 0 14px;padding-top:20px;border-top:1px solid var(--rule);
text-wrap:balance;scroll-margin-top:18px}
h3{font-family:"Archivo",sans-serif;font-weight:600;font-size:17.5px;margin:40px 0 11px;
scroll-margin-top:18px;padding-left:12px;border-left:3px solid var(--rule-2)}
h3.k-ok{border-left-color:var(--ok)}h3.k-warn{border-left-color:var(--flag)}
h3.k-bad{border-left-color:var(--bad)}h3.k-note{border-left-color:var(--trace)}
h2.k-ok{color:var(--ok)}h2.k-bad{color:var(--bad)}
h4{font-family:"Archivo",sans-serif;font-weight:600;font-size:15px;margin:26px 0 8px}
p{margin:0 0 15px}hr{border:0;border-top:1px solid var(--rule);margin:52px 0}
code{font-size:.855em;background:var(--mono-bg);padding:.11em .34em;border-radius:3px;
border:1px solid color-mix(in srgb,var(--rule) 70%,transparent)}
pre{font-family:"IBM Plex Mono",monospace;background:var(--surface);border:1px solid var(--rule);
border-left:3px solid var(--trace);border-radius:4px;padding:15px 17px;margin:0;font-size:12.8px;line-height:1.6}
pre code{background:none;border:0;padding:0;font-size:inherit;white-space:pre}
.scrollx{overflow-x:auto;-webkit-overflow-scrolling:touch;margin:20px 0}
table{border-collapse:collapse;width:100%;font-size:14px;background:var(--surface);
border:1px solid var(--rule);border-radius:5px;box-shadow:var(--shadow)}
th,td{text-align:left;padding:9px 13px;border-bottom:1px solid var(--rule);vertical-align:top}
th{font-family:"Archivo",sans-serif;font-weight:600;font-size:11px;letter-spacing:.08em;
text-transform:uppercase;color:var(--ink-3);border-bottom:1px solid var(--rule-2);white-space:nowrap}
tbody tr:last-child td{border-bottom:0}td code{white-space:nowrap}
ul,ol{margin:0 0 15px;padding-left:1.3em}li{margin-bottom:7px}li::marker{color:var(--ink-3)}
a{color:var(--trace)}
.navtoggle{display:none}
@media (max-width:900px){.shell{grid-template-columns:1fr}
nav{position:static;height:auto;border-right:0;border-bottom:1px solid var(--rule);padding:16px 20px}
nav .navlinks{display:none;max-height:58vh;overflow-y:auto;margin-top:12px}
nav.open .navlinks{display:block}
.navtoggle{display:block;width:100%;text-align:left;cursor:pointer;font-family:"Archivo",sans-serif;
font-weight:600;font-size:12.5px;letter-spacing:.06em;text-transform:uppercase;color:var(--trace);
background:var(--surface-2);border:1px solid var(--rule);border-radius:5px;padding:11px 14px}
main{padding:0 20px 90px}body{font-size:16.5px}h2{margin-top:48px}}
</style>
<div class="shell">
<nav id="nav">
  <p class="navhead">PFB Channelizer</p>
  <p class="navsub">handoff &middot; __DATE__</p>
  <button class="navtoggle" onclick="document.getElementById('nav').classList.toggle('open')">Contents</button>
  <div class="navlinks">
__TOC__
  </div>
</nav>
<main>
  <header class="mast">
    <p class="eyebrow">NI USRP-2942 &middot; X310 &middot; XC7K410T &middot; RFNoC 3 &middot; UHD 3.15</p>
    <h1>PFB Channelizer Handoff</h1>
    <p class="standfirst">The single file both Cowork and Claude Code read at the start of every
    session and update at real checkpoints. Current snapshot at the top; earlier stages below in
    reverse order.</p>
    <div class="meta"><span>serial 326CEFE</span><span>2x SBX v5</span><span>last updated __DATE__</span></div>
    <div class="banner"><span class="tag">Status</span>
      <p>__STATUS__</p></div>
  </header>
  <article>
__BODY__
  </article>
</main>
</div>
<script>
(function(){var links=[].slice.call(document.querySelectorAll('nav a'));var map={};
links.forEach(function(a){map[a.getAttribute('href').slice(1)]=a;});
var heads=[].slice.call(document.querySelectorAll('h2[id],h3[id]'));
var obs=new IntersectionObserver(function(es){es.forEach(function(e){var a=map[e.target.id];if(!a)return;
if(e.isIntersecting){links.forEach(function(x){x.classList.remove('here');});a.classList.add('here');}});},
{rootMargin:'0px 0px -78% 0px',threshold:0});
heads.forEach(function(h){obs.observe(h);});
links.forEach(function(a){a.addEventListener('click',function(){var nv=document.getElementById('nav');
if(window.innerWidth<=900)nv.classList.remove('open');});});})();
</script>
'''
date = ''
for l in lines[:12]:
    m = re.match(r'^Last updated:\s*([0-9\-]+)', l)
    if m: date = m.group(1); break
status = ''
for l in lines:
    m = re.match(r'^## STATUS:\s*(.*)$', l)     # the banner is the file's own STATUS line
    if m: status = inline(m.group(1).strip()); break
out = SHELL.replace('__TOC__', TOC).replace('__BODY__', BODY).replace('__DATE__', date or '').replace('__STATUS__', status)
io.open(OUT, 'w', encoding='utf-8').write(out)
print('wrote', OUT, len(out), 'bytes;', len(toc), 'toc entries')

#!/usr/bin/env python3
"""mk_github_guide.py -- writes ~/MyAV/GITHUB_GUIDE.html: how the private GitHub backup works, how it is organised,
how to use it, and the complete list of what is on GitHub (every tracked file + every release asset).
Data comes from `git ls-files` (index, so staged files count) and the release staging folder's MD5SUMS.txt.
Re-run after a change worth documenting:  python3 -I ~/MyAV/tools_github/mk_github_guide.py
Local only: reads the repo, writes one file. 2026-11-17."""
import html, json, os, subprocess, sys
from collections import Counter, defaultdict

B = os.path.expanduser("~/MyAV")
REL = os.path.expanduser("~/MyAV_github_release_20261117")
OUT = os.path.join(B, "GITHUB_GUIDE.html")
REPO = "Heman7h18/MyAV"
TAG = "backup-20261117"
LFS_FILE = "v6/rtl/noc/results/20261115_080313/recheck_crashfix/check_norel.txt"

files = subprocess.run(["git", "-C", B, "ls-files", "-z"], capture_output=True, check=True).stdout.decode().split("\0")
files = [f for f in files if f]
if "GITHUB_GUIDE.html" not in files: files.append("GITHUB_GUIDE.html")
def size(p):
    try: return os.lstat(os.path.join(B, p)).st_size
    except FileNotFoundError: return 0
rows = sorted((f, size(f)) for f in files)
total = sum(s for _, s in rows)

# release assets: name, size, md5 (MD5SUMS.txt itself has no md5 line)
md5 = {}
for line in open(os.path.join(REL, "MD5SUMS.txt")):
    h, n = line.split(None, 1); md5[n.strip()] = h
assets = []
for line in open(os.path.join(REL, ".loose.txt")):
    p = line.strip(); n = os.path.basename(p)
    assets.append((n, os.path.getsize(p), md5.get(n, "(this is the checksum list)")))
atotal = sum(s for _, s, _ in assets)

DESC = {
    "v6": "Current design: four fixed 1:4 channelizers (RTL blocks 1-8, system sim, image record, host program rx_channelize_v6, docs, hardware run logs)",
    "v5": "v5 = 4 x 1:16 gated channelizers + antenna switch: host rx_channelize_v5, operator GUIs, docs, run logs",
    "fp_uart": "Antenna switch: front-panel DB-15 pin 3 serial line to the SN74LV8153 (RTL, host antsw_host, GUI, tests)",
    "optimization_scripts": "v4 activity gating (detector + packet gate) work and the backpressure fix experiments",
    "manual_sim": "Vivado projects for simulating by hand (x310_v5, x310_v45b2, coherent start sim, ...)",
    "reports": "HTML / PDF reports (v4 gating, v4.5, v4.5 build 2, ...)",
    "theseus-cores-master": "The open-source theseus-cores base code the channelizer started from (MIT)",
    "PFB_1_16_BACKUP_20260919_142921": "Snapshot of the 1:16 work on 2026-09-19",
    "commutator_sim": "First Vivado simulation project (Phase 0, captured RF through the PFB)",
    "commutator_sim2": "Second Phase 0 simulation project",
    "optimized_1_16_version_1": "Record of the first optimised 1:16 build",
    "optimized_1_16_version_2_4xddc": "Record of the 4 x DDC build v2 (the one that would not enumerate)",
    "optimized_1_16_version_3_4xddc": "Record of the 4 x DDC build v3 (both streams at 100 %)",
    "exported_chat_transcripts": "Earlier conversations exported as text",
    "nested_repos": "Your edits inside the 3 third-party repos (fpga-uhd-3.15, pfb_channelizer_gen, dmrforhemanth) saved as diffs",
    "host_v4": "v4 host program tests + validation GUI link block",
    "bitstream_archive": "Only the small text files; the images and build outputs are in the Release",
    ".claude": "The two Claude skills used in this project (doubt-driven, constraint-driven)",
    ".srcs": "Stray Vivado sources folder",
    "peak_detector_extracted": "Peak / energy detector experiments",
    "rfnoc_gain": "RFNoC gain block example project",
    "rfnoc_channelizer_synth": "Channelizer synthesis project",
    "pfb_1_16_sim": "1:16 PFB simulation projects",
    "pdf_images": "Schematic page images",
    "uhd_xml_patch": "The ddc.xml experiment (reverted) and its original",
}
top = defaultdict(lambda: [0, 0])
for f, s in rows:
    t = f.split("/")[0] if "/" in f else "(top-level files)"
    if t.startswith(("pfb_ver_", "pfb_sw_", "pfb_gate16", "pfb_buf16", "pfb_deep16", "pfb_instr", "pfb_orig", "pfb_fft", "pfb_bisect", "pfb_1_16_lean")):
        t = "pfb_* (39 folders)"
    elif t.startswith(("theseus_pre_", "ettus_pre_", "backup_pre_")):
        t = "*_pre_* backups"
    top[t][0] += 1; top[t][1] += s
DESC["pfb_* (39 folders)"] = "One Vivado project per backpressure experiment of 2026-09-17 (bp0-bp4 patterns, fixes tried)"
DESC["*_pre_* backups"] = "Originals of files before each edit to theseus / Ettus code (pre_phase1, pre_v4, pre_v45, pre_e5, pre_fpuart, pre_ddcduc)"
DESC["(top-level files)"] = "HANDOFF.md, CONSTRAINTS.md, CLAUDE.md, roadmaps, scripts, GRC flowgraphs, host sources at the root"
npfb = len({f.split('/')[0] for f, _ in rows if f.split('/')[0].startswith('pfb_') and f.split('/')[0] != 'pfb_1_16_sim'})
if npfb != 39:
    DESC[f"pfb_* ({npfb} folders)"] = DESC.pop("pfb_* (39 folders)"); top[f"pfb_* ({npfb} folders)"] = top.pop("pfb_* (39 folders)")
toprows = sorted(top.items(), key=lambda kv: -kv[1][0])

def hs(n):
    for u, d in (("GB", 1e9), ("MB", 1e6), ("kB", 1e3)):
        if n >= d: return f"{n/d:.1f} {u}" if n < 10 * d else f"{n/d:.0f} {u}"
    return f"{n} B"
E = html.escape

folder_tr = "\n".join(
    f'<tr><td><code>{E(k)}</code></td><td class="num">{v[0]:,}</td><td class="num">{hs(v[1])}</td><td>{E(DESC.get(k, ""))}</td></tr>'
    for k, v in toprows)
def kind(n):
    if n.endswith((".bin", ".bit")): return "FPGA image"
    if n.endswith(".md5"): return "checksum"
    if n.endswith(".rpt"): return "build report"
    if n.startswith("bitstream_archive__"): return "build outputs"
    if n.endswith(".tar.gz"): return "backup archive"
    if n.endswith(".v"): return "RTL top-level"
    return "list"
asset_tr = "\n".join(
    f'<tr><td><code>{E(n)}</code>{" <b class=dnf>do not flash</b>" if "DO_NOT_FLASH" in n else ""}</td><td>{kind(n)}</td><td class="num">{hs(s)}</td><td><code class="md5">{E(h)}</code></td></tr>'
    for n, s, h in assets)
data = json.dumps([[f, s] for f, s in rows], separators=(",", ":"))
nfiles = len(rows)

page = f"""<title>MyAV GitHub Guide</title>
<meta name="description" content="How the private GitHub backup of the PFB channelizer project works, how it is organised and how to use it">
<style>
:root {{
  --bg: #f6f7f5; --panel: #ffffff; --ink: #1d2422; --ink2: #4a5652; --muted: #77837f; --line: #dde2df;
  --accent: #0b6e63; --accent-soft: #e2f1ee; --warn: #9a4a07; --warn-soft: #fbeedd; --code: #eef1ef;
  --lane-git: #0b6e63; --lane-lfs: #6b4fa3; --lane-rel: #1f5fa8; --lane-off: #8a8f8c;
  color-scheme: light;
}}
@media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]) {{
  --bg: #121615; --panel: #1a201e; --ink: #e5ebe8; --ink2: #b4bfbb; --muted: #87938f; --line: #2c3532;
  --accent: #4cc2b1; --accent-soft: #173330; --warn: #f0a868; --warn-soft: #3a2a1a; --code: #222a27;
  --lane-git: #4cc2b1; --lane-lfs: #b49ae6; --lane-rel: #78aef0; --lane-off: #8a8f8c; color-scheme: dark; }} }}
:root[data-theme="dark"] {{
  --bg: #121615; --panel: #1a201e; --ink: #e5ebe8; --ink2: #b4bfbb; --muted: #87938f; --line: #2c3532;
  --accent: #4cc2b1; --accent-soft: #173330; --warn: #f0a868; --warn-soft: #3a2a1a; --code: #222a27;
  --lane-git: #4cc2b1; --lane-lfs: #b49ae6; --lane-rel: #78aef0; --lane-off: #8a8f8c; color-scheme: dark; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: var(--bg); color: var(--ink); font: 15px/1.6 ui-sans-serif, "Segoe UI", Roboto, "Noto Sans", sans-serif; padding-inline: 16px; }}
main {{ max-width: 980px; margin: 0 auto; padding-block: 28px 64px; }}
h1 {{ font-size: 30px; line-height: 1.2; margin: 0 0 6px; text-wrap: balance; letter-spacing: -0.01em; }}
h2 {{ font-size: 21px; margin: 44px 0 10px; padding-top: 14px; border-top: 1px solid var(--line); text-wrap: balance; }}
h3 {{ font-size: 16px; margin: 22px 0 6px; }}
p, li {{ max-width: 72ch; color: var(--ink); }}
.sub {{ color: var(--ink2); margin: 0 0 18px; }}
.eyebrow {{ font: 600 12px/1 ui-monospace, "JetBrains Mono", Menlo, monospace; letter-spacing: .08em; text-transform: uppercase; color: var(--accent); margin-bottom: 10px; }}
code, pre, .mono {{ font-family: ui-monospace, "JetBrains Mono", "DejaVu Sans Mono", Menlo, monospace; font-size: 13px; }}
code {{ background: var(--code); padding: 1px 5px; border-radius: 4px; overflow-wrap: anywhere; }}
pre {{ background: var(--code); padding: 10px 12px; border-radius: 6px; overflow-x: auto; margin: 6px 0 12px; line-height: 1.45; }}
pre code {{ background: none; padding: 0; }}
a {{ color: var(--accent); }}
.facts {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 10px; margin: 18px 0 6px; }}
.fact {{ background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: 10px 12px; }}
.fact b {{ display: block; font-size: 20px; font-variant-numeric: tabular-nums; }}
.fact span {{ color: var(--muted); font-size: 13px; }}
figure {{ margin: 14px 0; background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: 14px; }}
figure svg {{ width: 100%; height: auto; display: block; }}
figcaption {{ color: var(--ink2); font-size: 13px; margin-top: 8px; }}
.tw {{ overflow-x: auto; background: var(--panel); border: 1px solid var(--line); border-radius: 8px; }}
table {{ border-collapse: collapse; width: 100%; font-size: 13.5px; }}
th, td {{ text-align: left; padding: 7px 10px; border-bottom: 1px solid var(--line); vertical-align: top; }}
th {{ font-size: 12px; text-transform: uppercase; letter-spacing: .05em; color: var(--muted); font-weight: 600; background: var(--panel); position: sticky; top: 0; }}
tr:last-child td {{ border-bottom: 0; }}
td.num {{ text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }}
.md5 {{ font-size: 12px; color: var(--ink2); background: none; padding: 0; }}
.dnf {{ color: var(--warn); font-size: 11px; text-transform: uppercase; letter-spacing: .05em; margin-left: 6px; }}
.note {{ border-left: 3px solid var(--accent); background: var(--accent-soft); padding: 10px 14px; border-radius: 0 6px 6px 0; margin: 12px 0; }}
.warn {{ border-left-color: var(--warn); background: var(--warn-soft); }}
.steps {{ counter-reset: s; list-style: none; padding: 0; }}
.steps > li {{ counter-increment: s; position: relative; padding-left: 34px; margin: 0 0 14px; }}
.steps > li::before {{ content: counter(s); position: absolute; left: 0; top: 1px; width: 22px; height: 22px; border-radius: 50%; background: var(--accent); color: var(--bg); font: 600 12px/22px ui-monospace, monospace; text-align: center; }}
.task {{ background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: 4px 16px 6px; margin: 12px 0; }}
.task h3 {{ margin-top: 12px; }}
#flist {{ max-height: 520px; overflow: auto; }}
#q {{ width: 100%; max-width: 420px; padding: 8px 10px; border: 1px solid var(--line); border-radius: 6px; background: var(--panel); color: var(--ink); font: inherit; margin: 6px 0 10px; }}
.count {{ color: var(--muted); font-size: 13px; }}
details summary {{ cursor: pointer; font-weight: 600; margin: 8px 0; }}
.toc {{ display: flex; flex-wrap: wrap; gap: 6px 14px; font-size: 14px; margin: 14px 0 0; }}
</style>
<main>
<div class="eyebrow">Private backup &middot; set up 2026-11-17</div>
<h1>Your project on GitHub</h1>
<p class="sub">What was uploaded, how the pieces fit together, and the few commands you need. Repository <a href="https://github.com/{REPO}">github.com/{REPO}</a>. It is <b>private</b>: only you can see it.</p>
<div class="facts">
  <div class="fact"><b>{nfiles:,}</b><span>files in the code part ({hs(total)})</span></div>
  <div class="fact"><b>{len(assets)}</b><span>big files in the release ({hs(atotal)})</span></div>
  <div class="fact"><b>1</b><span>file in Git LFS (178 MB log)</span></div>
  <div class="fact"><b>34 / 34</b><span>checksums matched after downloading back</span></div>
</div>
<nav class="toc"><a href="#how">How it works</a><a href="#org">How it is organised</a><a href="#use">How to use it</a><a href="#rules">Rules</a><a href="#assets">Release list</a><a href="#files">Full file list</a></nav>

<h2 id="how">How it works</h2>
<p>GitHub holds your project in three places. Each one suits a different kind of file. Some things deliberately stay only on this PC.</p>
<figure>
<svg viewBox="0 0 900 330" role="img" aria-label="The MyAV folder on this PC feeds three places on GitHub: the git repository for code and documents, Git LFS for one large log, and a release for large images and archives. Some items stay on the PC only.">
  <defs><marker id="ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" fill="currentColor"/></marker></defs>
  <g fill="none" stroke="currentColor" stroke-width="1.5" style="color:var(--ink2)">
    <rect x="20" y="105" width="190" height="120" rx="8"/>
  </g>
  <text x="115" y="135" text-anchor="middle" font-size="15" font-weight="600" fill="var(--ink)">This PC</text>
  <text x="115" y="157" text-anchor="middle" font-size="12" fill="var(--ink2)" font-family="ui-monospace,monospace">~/MyAV</text>
  <text x="115" y="180" text-anchor="middle" font-size="12" fill="var(--ink2)">the working folder,</text>
  <text x="115" y="196" text-anchor="middle" font-size="12" fill="var(--ink2)">always the original</text>
  <g stroke-width="1.6" fill="none">
    <path d="M210 135 C 290 135, 300 50, 380 50" stroke="var(--lane-git)" marker-end="url(#ar)" style="color:var(--lane-git)"/>
    <path d="M210 155 C 290 155, 300 135, 380 135" stroke="var(--lane-lfs)" marker-end="url(#ar)" style="color:var(--lane-lfs)"/>
    <path d="M210 180 C 290 180, 300 220, 380 220" stroke="var(--lane-rel)" marker-end="url(#ar)" style="color:var(--lane-rel)"/>
    <path d="M210 205 C 290 205, 300 298, 380 298" stroke="var(--lane-off)" stroke-dasharray="5 4" marker-end="url(#ar)" style="color:var(--lane-off)"/>
  </g>
  <text x="300" y="80" text-anchor="middle" font-size="11.5" fill="var(--lane-git)" font-family="ui-monospace,monospace">git push</text>
  <text x="300" y="150" text-anchor="middle" font-size="11.5" fill="var(--lane-lfs)" font-family="ui-monospace,monospace">git push (LFS)</text>
  <text x="300" y="214" text-anchor="middle" font-size="11.5" fill="var(--lane-rel)" font-family="ui-monospace,monospace">gh release upload</text>
  <text x="300" y="275" text-anchor="middle" font-size="11.5" fill="var(--lane-off)" font-family="ui-monospace,monospace">not uploaded</text>
  <g fill="var(--panel)" stroke-width="1.5">
    <rect x="385" y="20" width="495" height="62" rx="7" stroke="var(--lane-git)"/>
    <rect x="385" y="105" width="495" height="62" rx="7" stroke="var(--lane-lfs)"/>
    <rect x="385" y="190" width="495" height="62" rx="7" stroke="var(--lane-rel)"/>
    <rect x="385" y="272" width="495" height="50" rx="7" stroke="var(--lane-off)" stroke-dasharray="5 4"/>
  </g>
  <text x="400" y="45" font-size="14" font-weight="600" fill="var(--lane-git)">Repository (git)  &#8212;  the "Code" tab</text>
  <text x="400" y="67" font-size="12" fill="var(--ink2)">{nfiles:,} files: RTL, scripts, host code, docs, results + full history</text>
  <text x="400" y="130" font-size="14" font-weight="600" fill="var(--lane-lfs)">Git LFS  &#8212;  large file storage</text>
  <text x="400" y="152" font-size="12" fill="var(--ink2)">One 178 MB log. Git keeps a small pointer; the real file sits beside it.</text>
  <text x="400" y="215" font-size="14" font-weight="600" fill="var(--lane-rel)">Release "{TAG}"  &#8212;  the "Releases" page</text>
  <text x="400" y="237" font-size="12" fill="var(--ink2)">{len(assets)} files, {hs(atotal)}: FPGA images, build outputs, backup archives, MD5SUMS.txt</text>
  <text x="400" y="294" font-size="13" font-weight="600" fill="var(--ink2)">Stays on this PC only</text>
  <text x="400" y="312" font-size="12" fill="var(--muted)">install_vivado script, your 3 private files, ~35 GB sim scratch</text>
</svg>
<figcaption>Normal git refuses files over 100 MB, and the free Git LFS allowance is about 1 GB. So code and documents go in git, the one oversized log goes in LFS, and the gigabytes of images and archives go in a release, where each file can be up to 2 GB.</figcaption>
</figure>
<h3>Three words you will see</h3>
<ul>
  <li><b>Commit</b>: a saved snapshot of the project, with a message. Every commit since 2026-09-28 is on GitHub, and you can open any of them.</li>
  <li><b>Push</b>: sends new commits from this PC to GitHub. Nothing goes up until you (or Claude, when you ask) push.</li>
  <li><b>Release</b>: a named bundle of downloadable files attached to one commit. Yours is <code>{TAG}</code>.</li>
</ul>

<h2 id="org">How your GitHub is organised</h2>
<pre><code>github.com/Heman7h18            your account
  &#9492;&#9472; MyAV  (private)             the only repository
       &#9500;&#9472; Code tab            the folders below, newest commit of branch "main"
       &#9500;&#9472; Commits             history: one line per saved change (HANDOFF checkpoints, blocks, builds)
       &#9492;&#9472; Releases
            &#9492;&#9472; {TAG}   {len(assets)} big files + MD5SUMS.txt</code></pre>
<h3>Folders in the repository</h3>
<div class="tw"><table>
<thead><tr><th>Folder</th><th class="num">Files</th><th class="num">Size</th><th>What it is</th></tr></thead>
<tbody>
{folder_tr}
</tbody></table></div>
<p class="count">Sizes are the files as stored on this PC. The 11 links in <code>manual_sim/x310_v45b2/built_image/</code> point into <code>bitstream_archive/</code>. They work again once the build-output tars from the release are unpacked.</p>

<h2 id="use">How to use it</h2>
<div class="task"><h3>See it in a browser (any device)</h3>
<ol class="steps">
<li>Open <a href="https://github.com/{REPO}">github.com/{REPO}</a> and sign in. Without signing in the page shows "404", because the repository is private.</li>
<li>Click folders to browse; <code>.md</code> files like <code>HANDOFF.md</code> are shown formatted.</li>
<li>"Commits" (clock icon, top right of the file list) shows the history. "Releases" (right-hand column) has the big files.</li>
</ol></div>

<div class="task"><h3>Save new work to GitHub (on this PC)</h3>
<p>The easy way is to ask Claude: <i>"commit and push"</i>. By hand:</p>
<pre><code>cd ~/MyAV
git status                      # what changed
git add &lt;files&gt;                 # never the .odt, chan16_voice_decoder_dsd.grc or pfb-handoff.html
git commit -m "what you did"
git push</code></pre>
<p>Check that no single file is over 50 MB before adding it. Big files go in a release, not in git (next task).</p></div>

<div class="task"><h3>Add a new bitstream or archive</h3>
<pre><code>md5sum new_image.bin &gt; new_image.bin.md5
gh release create backup-YYYYMMDD --repo {REPO} --title "..." --notes "..." new_image.bin new_image.bin.md5</code></pre>
<p>Or add files to the existing release: <code>gh release upload {TAG} --repo {REPO} file1 file2</code>. You can also drag and drop files on the release's web page (Edit, then "Attach binaries").</p></div>

<div class="task"><h3>Get everything back on another PC</h3>
<pre><code>sudo apt install gh git-lfs
gh auth login                   # GitHub.com, HTTPS, Yes, Login with a web browser
git clone https://github.com/{REPO}.git
gh release download {TAG} --repo {REPO} --dir MyAV_large_files
cd MyAV_large_files &amp;&amp; md5sum -c MD5SUMS.txt     # every line must say OK</code></pre>
<p>Then put the big files back where they lived:</p>
<pre><code>cd ~/MyAV                       # the clone
mkdir -p bitstream_archive
cp ../MyAV_large_files/usrp_x310_* ../MyAV_large_files/rfnoc_ce_auto_inst_* bitstream_archive/
for t in ../MyAV_large_files/bitstream_archive__*.tar; do tar -xf "$t" -C bitstream_archive; done
cp ../MyAV_large_files/backup_*.tar.gz* ../MyAV_large_files/dmr_test_bundle.tar.gz ../MyAV_large_files/theseus-cores-master_KNOWNGOOD_*.tar.gz .</code></pre></div>

<div class="task"><h3>Get one FPGA image only</h3>
<pre><code>gh release download {TAG} --repo {REPO} -p 'usrp_x310_4x4_v6_xg_20261114.bin*'
md5sum -c usrp_x310_4x4_v6_xg_20261114.bin.md5</code></pre>
<p>Flash only a <code>.bin</code> whose md5 matches, never a <code>.bit</code>, and never anything marked "do not flash".</p></div>

<div class="task"><h3>Update another PC that already has a clone</h3>
<pre><code>cd ~/MyAV &amp;&amp; git pull</code></pre></div>

<h2 id="rules">Rules that keep it safe</h2>
<ul>
  <li><b>Private.</b> Keep it that way. Settings, then "Danger Zone", shows and changes the visibility. Anything once made public can be copied and cannot be called back.</li>
  <li><b>Never upload <code>install_vivado_2018_3.sh</code>.</b> It holds a plaintext password, and that password is the old laptop's user name. If that laptop is still used, change its password.</li>
  <li><b>No file over 50 MB in git</b> (GitHub refuses 100 MB). Results folders keep big captures out of git. Big files go in a release.</li>
  <li><b>Never rewrite history again</b> (no <code>git push --force</code>) unless there is a fresh bundle backup first. It was done once, on 2026-11-17, for the 178 MB log.</li>
  <li><b>LFS allowance</b>: the free plan gives about 1 GB of LFS storage and 1 GB of download per month. One file (178 MB) uses part of it. You can see usage under Settings, then Billing.</li>
  <li><b>Your login</b> lives in the PC's keyring (<code>gh auth status</code> shows it). Claude never sees your password or token. To log out: <code>gh auth logout</code>.</li>
</ul>
<div class="note"><b>What changed on this PC on 2026-11-17.</b> The history was rewritten once to move the 178 MB log into LFS, so the old commit id 436fe74 became 7deedcb. Every commit is identical apart from that file. A copy of the old history is in <code>~/MyAV_pre_github_20261117/</code>. The old "local only" push block is renamed <code>.git/hooks/pre-push.local_only_off_20261117</code>. The packing folder <code>~/MyAV_github_release_20261117/</code> (4.5 GB) is the same as the release and can be deleted.</div>

<h2 id="assets">Everything in the release <code>{TAG}</code></h2>
<p class="count">{len(assets)} files, {hs(atotal)}. All of them were downloaded back after the upload, and every checksum matched.</p>
<div class="tw"><table>
<thead><tr><th>File</th><th>Kind</th><th class="num">Size</th><th>md5</th></tr></thead>
<tbody>
{asset_tr}
</tbody></table></div>
<p class="count"><code>backup_full_migration_20261026_no_install_script.tar.gz</code> is the 2026-10-26 migration backup with exactly one entry removed (2,396 entries became 2,395): <code>install_vivado_2018_3.sh</code>.</p>

<h2 id="files">Every file in the repository</h2>
<p class="count">As of 2026-11-17. The file stored in Git LFS is marked <b>LFS</b>. Type to filter, for example <code>v6/host</code> or <code>.md</code>.</p>
<input id="q" type="search" placeholder="Filter by path..." aria-label="Filter the file list">
<div class="count" id="shown"></div>
<div class="tw" id="flist"><table><thead><tr><th>Path</th><th class="num">Size</th></tr></thead><tbody id="fb"></tbody></table></div>
</main>
<script>
const F = {data};
const LFS = {json.dumps(LFS_FILE)};
const fb = document.getElementById('fb'), q = document.getElementById('q'), shown = document.getElementById('shown');
function hs(n) {{ for (const [u, d] of [['GB',1e9],['MB',1e6],['kB',1e3]]) if (n >= d) return (n < 10*d ? (n/d).toFixed(1) : Math.round(n/d)) + ' ' + u; return n + ' B'; }}
function esc(s) {{ return s.replace(/[&<>"]/g, c => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}})[c]); }}
function draw() {{
  const t = q.value.trim().toLowerCase();
  const m = t ? F.filter(r => r[0].toLowerCase().includes(t)) : F;
  const lim = m.slice(0, 1500);
  fb.innerHTML = lim.map(r => '<tr><td><code>' + esc(r[0]) + '</code>' + (r[0] === LFS ? ' <b class="dnf" style="color:var(--lane-lfs)">LFS</b>' : '') + '</td><td class="num">' + hs(r[1]) + '</td></tr>').join('');
  shown.textContent = m.length.toLocaleString() + ' of ' + F.length.toLocaleString() + ' files' + (m.length > lim.length ? ' (first 1,500 shown, filter to narrow)' : '');
}}
q.addEventListener('input', draw); draw();
</script>
"""
open(OUT, "w").write(page)
print(f"wrote {OUT}: {nfiles} files listed ({hs(total)}), {len(assets)} release assets ({hs(atotal)}), {len(toprows)} folder rows")

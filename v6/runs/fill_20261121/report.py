import sys, re, os, glob
D = os.path.expanduser("~/MyAV/v6/runs/fill_20261121")
def cpu(tag):
    a = dict(); b = dict()
    for f, d in ((f"{D}/{tag}.cpu1", a), (f"{D}/{tag}.cpu2", b)):
        for i, l in enumerate(open(f)):
            n, v = l.rsplit(" ", 1); d[(n, i)] = int(v)
    t1, t2 = map(float, open(f"{D}/{tag}.tw").read().split())
    out = [(n, 100.0 * (b[(n, i)] - a.get((n, i), b[(n, i)])) / 100 / (t2 - t1)) for (n, i) in b]
    return sorted([o for o in out if o[1] > 5], key=lambda o: -o[1])
def softirq(tag):
    def rd(f): return {l.split()[0]: list(map(int, l.split()[1:])) for l in open(f)}
    a, b = rd(f"{D}/{tag}.stat1"), rd(f"{D}/{tag}.stat2")
    r = []
    for c in b:
        d = [y - x for x, y in zip(a[c], b[c])]; tot = sum(d) or 1
        si = 100.0 * d[6] / tot; busy = 100.0 * (tot - d[3] - d[4]) / tot
        if busy > 20: r.append(f"{c}:busy{busy:.0f}/si{si:.0f}")
    return " ".join(r)
def eth(tag):
    def rd(f):
        d = {}
        for l in open(f):
            m = re.match(r"\s*(\S+):\s*(\d+)", l)
            if m: d[m.group(1)] = int(m.group(2))
        return d
    a, b = rd(f"{D}/{tag}.eth0"), rd(f"{D}/{tag}.eth1")
    return " ".join(f"{k}+{b[k]-a.get(k,0)}" for k in b if re.search("drop|err|miss|fifo|over", k, re.I) and b[k] != a.get(k, 0)) or "clean"
for tag in sys.argv[1:]:
    h = open(f"{D}/{tag}.host").read()
    lines = [l for l in h.splitlines() if l.startswith("  t=")]
    pk = [int(x) for x in re.findall(r"run\s+(\d+) pkt/s", " ".join(lines[12:]))]
    gb = re.findall(r"link ([\d.]+) Gb/s", " ".join(lines[12:]))
    ns = dict(re.findall(r"(\w+)\s+(\d+)", open(f"{D}/{tag}.nstat").read()))
    print(f"== {tag}: {h.count('dead:')} deaths, held {h.count('held')}, max pkt/s per lane {max(pk) if pk else 0}, "
          f"max link {max(map(float, gb)) if gb else 0} Gb/s, {re.findall('V6 VERDICT: \\w+', h)}")
    for l in re.findall(r"  lane \d: packets.*?->\s*\w+", h): print("  ", l[:200])
    print("   kernel:", {k: ns[k] for k in ("UdpRcvbufErrors", "UdpInErrors", "UdpInDatagrams") if k in ns}, " NIC:", eth(tag))
    print("   threads %CPU:", ", ".join(f"{n}={p:.0f}" for n, p in cpu(tag)[:8]))
    print("   cores:", softirq(tag))

#!/usr/bin/env python3
"""proc_monitor.py -- per-program resource footprint of the PFB channelizer / frequency scheduler stack,
with an SBC sizing report when it stops.  Read-only (/proc only), no external packages.

sys_monitor.py says how busy the WHOLE PC is.  This one says WHICH of your programs uses it:
  FPGA host (rx_channelize_v6), scheduler core (mon_scheduler), each module (drone, terrestrial, air/maritime,
  cellular/IMSI, GNSS, DF/AoA), the UIs, and "everything else" (kernel, softirq, desktop, other apps).
Per sample (default 1 s) and per group: CPU cores used, hottest single thread, RSS / PSS memory, threads, disk writes.
Plus the system softirq (NIC) cost, RAM, and the NIC / loopback traffic.  Every host configuration change
(rx_channelize_v6 --bw / --raw-lanes / --lanes) starts a new "phase", so raw vs channelized runs can be compared.

  python3 proc_monitor.py --until 17:00            live view, report at 17:00 or at Ctrl+C
  python3 proc_monitor.py --until 17:00 --quiet    background logging (no redraw)
  python3 proc_monitor.py --mark "drone scan on"   annotate the running monitor (shows in the report timeline)
  python3 proc_monitor.py --analyze run_logs/proc_monitor_<stamp>.csv [--sbc-ratio 0.5]
Outputs (run_logs/): proc_monitor_<stamp>.csv, _threads.json, _events.json, _report.md, _report.html
"""
import argparse
import csv
import datetime
import html
import json
import math
import os
import platform
import re
import signal
import sys
import time

CLK = os.sysconf("SC_CLK_TCK")
PAGE = os.sysconf("SC_PAGE_SIZE")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# key, label, kind (backend = headless work, gui = screen only, mixed = both in one program, tool = this monitoring), regex
GROUPS = [
    ("host",    "FPGA host (rx_channelize_v6)",   "backend", r"rx_channelize_v6|v6_host_loop"),
    ("core",    "Scheduler core (mon_scheduler)", "backend", r"/mon_scheduler"),
    ("coredash", "Core dashboard (mon_dashboard)", "gui",    r"/mon_dashboard"),
    ("drone",   "Drone module",                   "mixed",   r"modules/drone/"),
    ("terr",    "Terrestrial backend",            "backend", r"modules/terrestrial/(backend|bridge)"),
    ("terr_ui", "Terrestrial UI",                 "gui",     r"modules/terrestrial/ui"),
    ("air",     "Air/Maritime backend",           "backend", r"modules/air_maritime/backend"),
    ("air_ui",  "Air/Maritime UI",                "gui",     r"modules/air_maritime/ui"),
    ("cell_ui", "Cellular/IMSI dashboard",        "gui",     r"imsi_dashboard"),
    ("cell",    "Cellular/IMSI backend",          "backend", r"modules/cellular|LTESniffer|list_monitor|buffer_streamer"),
    ("gnss",    "GNSS module",                    "mixed",   r"modules/gnss/"),
    ("df",      "DF / AoA",                       "mixed",   r"AOA/|/DF/|df_gate|df_desktop|aoa_bridge"),
    ("ui",      "Main UI / ops console / FPGA UI", "gui",    r"main_ui|ops_console|fpga_ui|run_all"),
    ("mon",     "Monitoring tools (this)",        "tool",    r"sys_monitor|proc_monitor"),
]
GKEYS = [g[0] for g in GROUPS]
GLABEL = {g[0]: g[1] for g in GROUPS}
GKIND = {g[0]: g[2] for g in GROUPS}
GRE = [(g[0], re.compile(g[3])) for g in GROUPS]
INTERP = re.compile(r"^(python[\d.]*|bash|sh|perl|node)$")
COLORS = ["#2a6fdb", "#e8743b", "#19a974", "#9b59b6", "#d6a100", "#e0457b", "#00a8c6", "#7f8c8d",
          "#a0522d", "#4c9a2a", "#c0392b", "#5b6abf", "#8e6e00", "#555555", "#999999"]

stop_flag = {"stop": False}


def _stop(_s, _f):
    stop_flag["stop"] = True


def rd(path, default=""):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return default


def classify(pid):
    """Group key of a pid by its executable + script path (never by arbitrary command-string text)."""
    try:
        exe = os.readlink("/proc/%d/exe" % pid)
        argv = [a for a in rd("/proc/%d/cmdline" % pid).split("\0") if a != ""]
    except OSError:
        return None
    if not argv:
        return "other"
    s = exe + " " + argv[0]
    if INTERP.match(os.path.basename(argv[0])) and "-c" not in argv[1:3]:
        for a in argv[1:]:
            if not a.startswith("-"):
                if " " not in a:
                    s += " " + a
                break
    for k, rx in GRE:
        if rx.search(s):
            return k
    return "other"


def parse_stat(txt):
    """-> (comm, utime+stime ticks, num_threads, starttime, rss pages) from /proc/<pid>/stat."""
    i = txt.find("(")
    j = txt.rfind(")")
    f = txt[j + 2:].split()
    return txt[i + 1:j], int(f[11]) + int(f[12]), int(f[17]), int(f[19]), int(f[21])


def read_sys():
    f = rd("/proc/stat").split("\n", 1)[0].split()[1:]
    v = [int(x) for x in f[:8]]
    user, nice, system, idle, iowait, irq, softirq, steal = v
    busy = user + nice + system + irq + softirq + steal
    return busy, system + irq + softirq, irq + softirq


def read_mem():
    d = {}
    for ln in rd("/proc/meminfo").splitlines():
        p = ln.split()
        if len(p) >= 2:
            d[p[0].rstrip(":")] = int(p[1])
    tot = d.get("MemTotal", 0) / 1048576.0
    return tot - d.get("MemAvailable", 0) / 1048576.0, tot


def read_net(nics):
    out = {}
    for ln in rd("/proc/net/dev").splitlines()[2:]:
        name, _, rest = ln.partition(":")
        name = name.strip()
        if name in nics:
            p = rest.split()
            out[name] = (int(p[0]), int(p[1]), int(p[2]) + int(p[3]), int(p[8]))   # rx bytes, rx pkts, rx drop+err, tx bytes
    return out


def host_phase(pid):
    argv = [a for a in rd("/proc/%d/cmdline" % pid).split("\0") if a]
    d = {}
    for i, a in enumerate(argv):
        if a.startswith("--") and i + 1 < len(argv) and not argv[i + 1].startswith("--"):
            d[a] = argv[i + 1]
    return "lanes=%s bw=%s raw=%s mode=%s" % (d.get("--lanes", "?"), d.get("--bw", "?"), d.get("--raw-lanes", "-"),
                                             d.get("--mode", "?")), " ".join(argv)


class Monitor:
    def __init__(self, a, stamp):
        self.a = a
        self.cls = {}          # pid -> (group, starttime)
        self.pprev = {}        # pid -> (ticks, wr_bytes)
        self.tprev = {}        # (pid, tid) -> ticks
        self.tstat = {}        # (pid, tid) -> [group, comm, n, sum, max, n50, n80]
        self.pss = {}          # pid -> (kB, t)
        self.events = []
        self.nics = [n for n in a.nics.split(",") if n]
        self.prev_sys = None
        self.prev_net = None
        self.prev_t = None
        self.phase = ""
        self.present = {k: 0 for k in GKEYS}
        self.marks_pos = 0
        self.marks = os.path.join(a.out_dir, "proc_monitor.marks")
        self.marks_pos = os.path.getsize(self.marks) if os.path.exists(self.marks) else 0
        self.hdr = (["timestamp", "dt_s", "phase", "sys_busy_cores", "sys_kernel_cores", "sys_softirq_cores", "ram_used_gib",
                     "ram_total_gib", "other_cores"]
                    + ["%s_%s" % (k, m) for k in GKEYS for m in ("cores", "hot_cores", "rss_mb", "pss_mb", "thr", "wr_mbps")]
                    + ["%s_%s" % (n, m) for n in self.nics for m in ("rx_mbps", "tx_mbps", "rx_pps", "loss")])
        self.last = {}

    def event(self, kind, text):
        self.events.append({"t": datetime.datetime.now().isoformat(timespec="seconds"), "kind": kind, "text": text})

    def sample(self):
        now = time.time()
        pids = [int(d) for d in os.listdir("/proc") if d.isdigit()]
        alive = set(pids)
        for p in list(self.cls):
            if p not in alive:
                del self.cls[p]
        for p in pids:
            if p not in self.cls:
                g = classify(p)
                if g is not None:
                    self.cls[p] = (g, None)
        busy, kern, soft = read_sys()
        net = read_net(self.nics)
        dt = (now - self.prev_t) if self.prev_t else None
        agg = {k: {"cores": 0.0, "hot": 0.0, "rss": 0.0, "pss": 0.0, "thr": 0, "wr": 0.0, "n": 0} for k in GKEYS}
        hostpid = None
        seen_t = set()
        seen_p = set()
        for p, (g, st0) in list(self.cls.items()):
            if g == "other":
                continue
            txt = rd("/proc/%d/stat" % p)
            if not txt:
                continue
            try:
                comm, ticks, nthr, start, rss = parse_stat(txt)
            except (ValueError, IndexError):
                continue
            if st0 is not None and st0 != start:            # pid reused
                self.pprev.pop(p, None)
            self.cls[p] = (g, start)
            seen_p.add(p)
            A = agg[g]
            A["n"] += 1
            A["thr"] += nthr
            A["rss"] += rss * PAGE / 1048576.0
            if g == "host" and hostpid is None and "rx_channelize" in rd("/proc/%d/cmdline" % p):
                hostpid = p
            wr = 0
            for ln in rd("/proc/%d/io" % p).splitlines():
                if ln.startswith("write_bytes:"):
                    wr = int(ln.split()[1])
            ps = self.pss.get(p)
            if ps is None or now - ps[1] > 15:
                kb = 0
                for ln in rd("/proc/%d/smaps_rollup" % p).splitlines():
                    if ln.startswith("Pss:"):
                        kb = int(ln.split()[1])
                ps = (kb, now)
                self.pss[p] = ps
            A["pss"] += (ps[0] / 1024.0) if ps[0] else rss * PAGE / 1048576.0
            pv = self.pprev.get(p)
            if pv is not None and dt:
                A["cores"] += max(0, ticks - pv[0]) / CLK / dt
                A["wr"] += max(0, wr - pv[1]) / 1048576.0 / dt
            self.pprev[p] = (ticks, wr)
            for tid in os.listdir("/proc/%d/task" % p) if os.path.isdir("/proc/%d/task" % p) else []:
                tt = rd("/proc/%d/task/%s/stat" % (p, tid))
                if not tt:
                    continue
                try:
                    tcomm, tticks, _, _, _ = parse_stat(tt)
                except (ValueError, IndexError):
                    continue
                key = (p, int(tid))
                seen_t.add(key)
                pt = self.tprev.get(key)
                self.tprev[key] = tticks
                if pt is None or not dt:
                    continue
                u = max(0, tticks - pt) / CLK / dt
                A["hot"] = max(A["hot"], u)
                s = self.tstat.get(key)
                if s is None:
                    s = self.tstat[key] = [g, tcomm, 0, 0.0, 0.0, 0, 0]
                s[1] = tcomm
                s[2] += 1
                s[3] += u
                s[4] = max(s[4], u)
                s[5] += u >= 0.5
                s[6] += u >= 0.8
        for p in [p for p in self.pprev if p not in seen_p]:
            del self.pprev[p]
        for k in [k for k in self.tprev if k not in seen_t]:
            del self.tprev[k]
            s = self.tstat.get(k)
            if s is not None and s[4] < 0.05:
                del self.tstat[k]
        for k in GKEYS:                                   # module start / stop events
            n = agg[k]["n"]
            if n and not self.present[k]:
                self.event("start", "%s running (%d process%s)" % (GLABEL[k], n, "" if n == 1 else "es"))
            if not n and self.present[k]:
                self.event("stop", "%s stopped" % GLABEL[k])
            self.present[k] = n
        ph, full = ("host-down", "")
        if hostpid:
            ph, full = host_phase(hostpid)
        if ph != self.phase:
            self.event("config", "host: " + (full[:400] if full else "not running"))
            self.phase = ph
        try:                                              # --mark lines
            if os.path.exists(self.marks) and os.path.getsize(self.marks) > self.marks_pos:
                with open(self.marks) as f:
                    f.seek(self.marks_pos)
                    for ln in f.read().splitlines():
                        if ln.strip():
                            self.event("mark", ln.strip())
                    self.marks_pos = f.tell()
        except OSError:
            pass
        row = None
        if dt and self.prev_sys:
            sb = (busy - self.prev_sys[0]) / CLK / dt
            sk = (kern - self.prev_sys[1]) / CLK / dt
            ss = (soft - self.prev_sys[2]) / CLK / dt
            used, tot = read_mem()
            proj = sum(agg[k]["cores"] for k in GKEYS)
            row = {"timestamp": datetime.datetime.now().isoformat(timespec="seconds"), "dt_s": "%.3f" % dt, "phase": ph,
                   "sys_busy_cores": "%.3f" % sb, "sys_kernel_cores": "%.3f" % sk, "sys_softirq_cores": "%.3f" % ss,
                   "ram_used_gib": "%.3f" % used, "ram_total_gib": "%.3f" % tot, "other_cores": "%.3f" % max(0.0, sb - proj)}
            for k in GKEYS:
                A = agg[k]
                row.update({"%s_cores" % k: "%.3f" % A["cores"], "%s_hot_cores" % k: "%.3f" % A["hot"],
                            "%s_rss_mb" % k: "%.1f" % A["rss"], "%s_pss_mb" % k: "%.1f" % A["pss"],
                            "%s_thr" % k: A["thr"], "%s_wr_mbps" % k: "%.3f" % A["wr"]})
            for n in self.nics:
                c, pv = net.get(n), (self.prev_net or {}).get(n)
                if c and pv:
                    row.update({"%s_rx_mbps" % n: "%.2f" % ((c[0] - pv[0]) * 8 / dt / 1e6),
                                "%s_tx_mbps" % n: "%.2f" % ((c[3] - pv[3]) * 8 / dt / 1e6),
                                "%s_rx_pps" % n: "%d" % ((c[1] - pv[1]) / dt), "%s_loss" % n: c[2] - pv[2]})
                else:
                    row.update({"%s_rx_mbps" % n: "0", "%s_tx_mbps" % n: "0", "%s_rx_pps" % n: "0", "%s_loss" % n: "0"})
            self.last = {"agg": agg, "sb": sb, "ss": ss, "used": used, "tot": tot, "ph": ph}
        self.prev_sys = (busy, kern, soft)
        self.prev_net = net
        self.prev_t = now
        return row

    def save_sidecars(self, prefix):
        th = []
        for (p, t), s in self.tstat.items():
            if s[2] >= 3:
                th.append({"pid": p, "tid": t, "group": s[0], "comm": s[1], "n": s[2], "mean": s[3] / s[2], "max": s[4],
                           "share50": s[5] / s[2], "share80": s[6] / s[2]})
        th.sort(key=lambda x: -x["mean"])
        tmp = prefix + "_threads.json.tmp"
        with open(tmp, "w") as f:
            json.dump(th[:300], f)
        os.replace(tmp, prefix + "_threads.json")
        with open(prefix + "_events.json", "w") as f:
            json.dump(self.events, f)


def draw(m, n, target, csvp):
    L = m.last
    if not L:
        return
    out = ["\033[H\033[J proc_monitor  sample %d  %s%s" % (n, datetime.datetime.now().strftime("%H:%M:%S"),
                                                           ("  until " + target.strftime("%H:%M")) if target else ""),
           " log: %s" % csvp, " phase: %s" % L["ph"], "",
           " %-34s %7s %7s %9s %9s %5s" % ("group", "cores", "hotthr", "RSS MB", "PSS MB", "thr")]
    rows = sorted(((k, L["agg"][k]) for k in GKEYS if L["agg"][k]["n"]), key=lambda x: -x[1]["cores"])
    for k, A in rows:
        out.append(" %-34s %7.2f %7.2f %9.0f %9.0f %5d" % (GLABEL[k], A["cores"], A["hot"], A["rss"], A["pss"], A["thr"]))
    proj = sum(A["cores"] for k, A in L["agg"].items() if k != "mon")
    out += ["", " project total %.2f cores | whole PC busy %.2f of %d (kernel softirq %.2f) | RAM %.1f / %.1f GiB"
            % (proj, L["sb"], os.cpu_count(), L["ss"], L["used"], L["tot"])]
    sys.stdout.write("\n".join(out) + "\n")
    sys.stdout.flush()


# ----------------------------------------------------------------------------------------------- analysis
def pct(v, p):
    if not v:
        return 0.0
    s = sorted(v)
    k = (len(s) - 1) * p / 100.0
    lo, hi = int(math.floor(k)), int(math.ceil(k))
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def mean(v):
    return sum(v) / len(v) if v else 0.0


def fnum(x, d=2):
    return ("%." + str(d) + "f") % x


def cpu_model():
    for ln in rd("/proc/cpuinfo").splitlines():
        if ln.startswith("model name"):
            return ln.split(":", 1)[1].strip()
    return platform.processor()


def next_ram(gb):
    for s in (2, 4, 8, 16, 32, 64):
        if gb <= s:
            return s
    return int(math.ceil(gb / 16.0) * 16)


def downsample(v, n=500):
    if len(v) <= n:
        return v
    step = len(v) / float(n)
    return [mean(v[int(i * step):max(int((i + 1) * step), int(i * step) + 1)]) for i in range(n)]


def chart_cores(series, labels, colors, w=900, h=300):
    """Stacked area of per-group cores over time (one scale, labelled ticks)."""
    n = len(next(iter(series.values())))
    if n < 2:
        return "<p>not enough samples</p>"
    tot = [sum(series[k][i] for k in series) for i in range(n)]
    ymax = max(tot) * 1.08 or 1.0
    step = 10 ** math.floor(math.log10(ymax))
    for mlt in (1, 2, 5, 10):
        if ymax / (step * mlt) <= 6:
            step *= mlt
            break
    ymax = math.ceil(ymax / step) * step
    L, R, T, B = 46, 8, 8, 24
    X = lambda i: L + (w - L - R) * i / (n - 1)
    Y = lambda v: T + (h - T - B) * (1 - v / ymax)
    parts = ['<svg viewBox="0 0 %d %d" role="img" aria-label="Project CPU cores over time, stacked by program" '
             'style="width:100%%;height:auto;display:block">' % (w, h)]
    y = 0.0
    while y <= ymax + 1e-9:
        parts.append('<line x1="%d" x2="%d" y1="%.1f" y2="%.1f" stroke="currentColor" opacity=".15"/>' % (L, w - R, Y(y), Y(y)))
        parts.append('<text x="%d" y="%.1f" font-size="11" text-anchor="end" fill="currentColor" opacity=".7">%s</text>'
                     % (L - 5, Y(y) + 4, fnum(y, 0 if step >= 1 else 1)))
        y += step
    base = [0.0] * n
    for k, c in zip(series, colors):
        top = [base[i] + series[k][i] for i in range(n)]
        pts = ["%.1f,%.1f" % (X(i), Y(top[i])) for i in range(n)] + ["%.1f,%.1f" % (X(i), Y(base[i])) for i in range(n - 1, -1, -1)]
        parts.append('<polygon points="%s" fill="%s" opacity=".9"><title>%s</title></polygon>' % (" ".join(pts), c, html.escape(labels[k])))
        base = top
    parts.append('<text x="%d" y="%d" font-size="11" fill="currentColor" opacity=".7">cores</text>' % (L, T + 2))
    parts.append("</svg>")
    return "".join(parts)


def analyze(csv_path, a):
    prefix = csv_path[:-4] if csv_path.endswith(".csv") else csv_path
    with open(csv_path) as f:
        rows = list(csv.DictReader(f))
    if len(rows) < 2:
        print("analyze: not enough samples in", csv_path)
        return None
    threads = json.load(open(prefix + "_threads.json")) if os.path.exists(prefix + "_threads.json") else []
    events = json.load(open(prefix + "_events.json")) if os.path.exists(prefix + "_events.json") else []
    F = lambda col: [float(r.get(col) or 0) for r in rows]
    n = len(rows)
    t0, t1 = rows[0]["timestamp"], rows[-1]["timestamp"]
    dur = (datetime.datetime.fromisoformat(t1) - datetime.datetime.fromisoformat(t0)).total_seconds()
    nics = sorted({c[:-len("_rx_mbps")] for c in rows[0] if c.endswith("_rx_mbps")})
    cores_tot = os.cpu_count()
    cores = {k: F("%s_cores" % k) for k in GKEYS}
    present = [k for k in GKEYS if max(cores[k]) > 0.005 or max(F("%s_rss_mb" % k)) > 0]
    proj_keys = [k for k in present if k != "mon"]
    be_keys = [k for k in proj_keys if GKIND[k] in ("backend", "mixed")]
    gui_keys = [k for k in proj_keys if GKIND[k] == "gui"]
    tot_all = [sum(cores[k][i] for k in proj_keys) for i in range(n)]
    tot_be = [sum(cores[k][i] for k in be_keys) for i in range(n)]
    tot_gui = [sum(cores[k][i] for k in gui_keys) for i in range(n)]
    pss = {k: F("%s_pss_mb" % k) for k in present}
    ram_all = [sum(pss[k][i] for k in proj_keys) for i in range(n)]
    ram_be = [sum(pss[k][i] for k in be_keys) for i in range(n)]
    ratio, head = a.sbc_ratio, a.headroom
    hot = {k: F("%s_hot_cores" % k) for k in be_keys}
    hot_p95 = max((pct(hot[k], 95), k) for k in be_keys) if be_keys else (0.0, "")
    out = {}

    def sbc_cores(c, r):
        return int(math.ceil(c / r * (1 + head)))

    # phases
    ph = {}
    for i, r in enumerate(rows):
        ph.setdefault(r["phase"], []).append(i)
    phase_rows = []
    for p, idx in ph.items():
        be = [tot_be[i] for i in idx]
        phase_rows.append((p, len(idx), mean(be), pct(be, 95), max(be),
                           mean([cores["host"][i] for i in idx]) if "host" in cores else 0,
                           mean([cores["core"][i] for i in idx]) if "core" in cores else 0))
    # tables
    T_grp = []
    for k in proj_keys + (["mon"] if "mon" in present else []):
        v = cores[k]
        T_grp.append((GLABEL[k], GKIND[k], mean(v), pct(v, 95), pct(v, 99), max(v), pct(hot[k], 95) if k in hot else pct(F("%s_hot_cores" % k), 95),
                      mean(pss[k]), max(pss[k]), int(max(F("%s_thr" % k))), mean(F("%s_wr_mbps" % k))))
    oth = F("other_cores")
    sb, sk, ss = F("sys_busy_cores"), F("sys_kernel_cores"), F("sys_softirq_cores")
    net_rows = []
    for nic in nics:
        rx, tx, pps, loss = F("%s_rx_mbps" % nic), F("%s_tx_mbps" % nic), F("%s_rx_pps" % nic), F("%s_loss" % nic)
        net_rows.append((nic, mean(rx), pct(rx, 95), max(rx), mean(tx), max(tx), max(pps), int(sum(loss))))
    wr_tot = [sum(float(r.get("%s_wr_mbps" % k) or 0) for k in proj_keys) for r in rows]
    ths = [t for t in threads if t["group"] != "mon"][:15]

    # sizing
    ram_need = max(ram_be) / 1024.0 * (1 + head)
    nic_peak = max([r[3] for r in net_rows if r[0] != "lo"] or [0.0])
    sz = []
    for r in (0.35, 0.5, 0.7, 1.0):
        sz.append((r, sbc_cores(pct(tot_be, 95), r), sbc_cores(max(tot_be), r), "yes" if hot_p95[0] / 0.8 <= r else "NO"))
    verdict_thread = ("%s hottest thread p95 = %.2f of a Xeon core: the SBC core must be >= %.2f x this PC's core speed "
                      "(or that work must be split across threads)" % (GLABEL.get(hot_p95[1], "-"), hot_p95[0], hot_p95[0] / 0.8))

    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    cfg = [e for e in events if e["kind"] == "config"]
    L = []
    A = L.append
    A("# PFB channelizer / frequency scheduler -- resource footprint & SBC sizing")
    A("")
    A("Run %s .. %s (%.1f min, %d samples at ~%.1f s).  Machine: %s, %d hardware threads, %.1f GiB RAM.  Report made %s."
      % (t0, t1, dur / 60.0, n, dur / max(1, n - 1), cpu_model(), cores_tot, float(rows[0]["ram_total_gib"]), stamp))
    A("")
    A("## 1. Answer in four lines")
    A("- **CPU, headless backend** (host + core + module backends; GUIs excluded): mean %s, p95 %s, max %s cores of this PC "
      "(= %s %% / %s %% / %s %% of %d threads)." % (fnum(mean(tot_be)), fnum(pct(tot_be, 95)), fnum(max(tot_be)),
                                                   fnum(100 * mean(tot_be) / cores_tot, 1), fnum(100 * pct(tot_be, 95) / cores_tot, 1),
                                                   fnum(100 * max(tot_be) / cores_tot, 1), cores_tot))
    A("- **CPU, everything of yours incl. GUIs**: mean %s, p95 %s, max %s cores (GUIs alone: mean %s)."
      % (fnum(mean(tot_all)), fnum(pct(tot_all, 95)), fnum(max(tot_all)), fnum(mean(tot_gui))))
    A("- **RAM (PSS, backend)**: mean %s MiB, peak %s MiB -> with %d %% headroom %s GB -> choose >= %d GB." %
      (fnum(mean(ram_be), 0), fnum(max(ram_be), 0), int(head * 100), fnum(ram_need, 1), next_ram(ram_need)))
    A("- **Network**: busiest data NIC peak %s Mb/s (%s Gb/s); kernel softirq (NIC) cost mean %s cores, p95 %s."
      % (fnum(nic_peak, 0), fnum(nic_peak / 1000.0, 2), fnum(mean(ss)), fnum(pct(ss, 95))))
    A("")
    A("## 2. Per program (cores are fractions of ONE core of this CPU; 1.00 = one core fully busy)")
    A("")
    A("| program | kind | mean | p95 | p99 | max | hottest thread p95 | mean PSS MB | peak PSS MB | threads | disk MB/s |")
    A("|---|---|---|---|---|---|---|---|---|---|---|")
    for r in T_grp:
        A("| %s | %s | %s | %s | %s | %s | %s | %s | %s | %d | %s |" % (r[0], r[1], fnum(r[2]), fnum(r[3]), fnum(r[4]), fnum(r[5]),
                                                                   fnum(r[6]), fnum(r[7], 0), fnum(r[8], 0), r[9], fnum(r[10], 2)))
    A("| everything else (kernel, desktop, other apps, IRQ) | - | %s | %s | %s | %s | - | - | - | - | - |"
      % (fnum(mean(oth)), fnum(pct(oth, 95)), fnum(pct(oth, 99)), fnum(max(oth))))
    A("| whole PC busy | - | %s | %s | %s | %s | - | - | - | - | - |" % (fnum(mean(sb)), fnum(pct(sb, 95)), fnum(pct(sb, 99)), fnum(max(sb))))
    A("")
    A("Totals are computed per sample then summarised (the peak of the sum, not the sum of peaks).  PSS = memory shared libraries "
      "counted once, the honest figure for sizing.  Kernel work inside softirq/IRQ (NIC receive) is in 'everything else' and listed "
      "separately in section 4.")
    A("")
    A("## 3. Hottest threads (a thread cannot be spread over cores: this decides the minimum core speed)")
    A("")
    A("| program | thread | mean | max | samples >= 50 % | samples >= 80 % |")
    A("|---|---|---|---|---|---|")
    for t in ths:
        A("| %s | %s (tid %d) | %s | %s | %s %% | %s %% |" % (GLABEL.get(t["group"], t["group"]), t["comm"], t["tid"], fnum(t["mean"]),
                                                          fnum(t["max"]), fnum(100 * t["share50"], 1), fnum(100 * t["share80"], 1)))
    A("")
    A("## 4. Network, kernel, disk")
    A("")
    A("| interface | rx mean Mb/s | rx p95 | rx max | tx mean | tx max | rx pkt/s max | drops+errors |")
    A("|---|---|---|---|---|---|---|---|")
    for r in net_rows:
        A("| %s | %s | %s | %s | %s | %s | %d | %d |" % (r[0], fnum(r[1], 1), fnum(r[2], 1), fnum(r[3], 1), fnum(r[4], 1), fnum(r[5], 1), r[6], r[7]))
    A("")
    A("`lo` = local ZeroMQ traffic between host, core and modules: on an SBC it costs memory bandwidth and CPU, not a NIC.  "
      "Kernel (system+irq+softirq): mean %s cores, p95 %s; softirq alone mean %s, p95 %s, max %s.  Disk writes of your programs: mean %s MB/s, max %s MB/s."
      % (fnum(mean(sk)), fnum(pct(sk, 95)), fnum(mean(ss)), fnum(pct(ss, 95)), fnum(max(ss)), fnum(mean(wr_tot)), fnum(max(wr_tot))))
    A("")
    A("## 5. By host configuration (phase = rx_channelize_v6 --lanes / --bw / --raw-lanes / --mode)")
    A("")
    A("| configuration | samples | backend mean | p95 | max | host mean | core mean |")
    A("|---|---|---|---|---|---|---|")
    for r in phase_rows:
        A("| `%s` | %d | %s | %s | %s | %s | %s |" % (r[0], r[1], fnum(r[2]), fnum(r[3]), fnum(r[4]), fnum(r[5]), fnum(r[6])))
    A("")
    A("## 6. SBC sizing")
    A("")
    A("Assumptions (change with --sbc-ratio / --headroom): %d %% headroom; **per-core speed of the SBC relative to one core of this PC "
      "is an assumption, not a measurement** -- the table shows how the answer moves.  Vectorised FFT/FIR code (AVX2/AVX-512 here, NEON "
      "128-bit on ARM) usually widens the gap.  The only trustworthy number is the same `mon_scheduler` + host run on the candidate board." % int(head * 100))
    A("")
    A("| SBC core speed vs this PC | SBC cores for p95 load | SBC cores for max load | hottest thread fits |")
    A("|---|---|---|---|")
    for r in sz:
        A("| %s x | %d | %d | %s |" % (fnum(r[0]), r[1], r[2], r[3]))
    A("")
    A("- %s." % verdict_thread)
    A("- RAM: %d GB minimum (backend PSS peak %s MiB + %d %%); %d GB if the GUIs/desktop stay on the same board (PSS peak %s MiB)."
      % (next_ram(ram_need), fnum(max(ram_be), 0), int(head * 100), next_ram(max(ram_all) / 1024.0 * (1 + head)), fnum(max(ram_all), 0)))
    A("- Network: data peak %s Mb/s over the data NICs -> needs %s." % (fnum(nic_peak, 0), "2 x 10 GbE (the X310 has 2 SFP+; one link carries up to ~9.8 Gb/s)"
                                                                    if nic_peak > 1500 else "1 GbE is enough for this run"))
    A("- GUIs (%s): %s cores mean -- keep them on the operator PC if the SBC is headless; 'mixed' programs (drone, GNSS, DF) contain both and could not be split here, "
      "so the backend figure above is an upper bound for them." % (", ".join(GLABEL[k] for k in gui_keys) or "none", fnum(mean(tot_gui))))
    A("- Only the configuration(s) and activity seen in this run are covered: sizing for a busier day needs a run with all modules scanning (see timeline).")
    A("")
    A("## 7. Timeline (starts, stops, configuration changes, marks)")
    A("")
    for e in events[:200]:
        A("- %s  **%s**  %s" % (e["t"], e["kind"], e["text"].replace("|", "/")))
    md = "\n".join(L) + "\n"
    with open(prefix + "_report.md", "w") as f:
        f.write(md)

    # html
    stack_keys = sorted(proj_keys, key=lambda k: -mean(cores[k]))
    series = {k: downsample(cores[k]) for k in stack_keys}
    cols = {k: COLORS[i % len(COLORS)] for i, k in enumerate(stack_keys)}
    chart = chart_cores(series, GLABEL, [cols[k] for k in stack_keys])
    legend = "".join('<span class="lg"><i style="background:%s"></i>%s</span>' % (cols[k], html.escape(GLABEL[k])) for k in stack_keys)

    def tab(head_, body):
        return "<div class='sc'><table><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>" % (
            "".join("<th>%s</th>" % h for h in head_), "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % html.escape(str(c)) for c in r) for r in body))

    big = [("Backend CPU p95", "%s cores" % fnum(pct(tot_be, 95)), "mean %s, max %s" % (fnum(mean(tot_be)), fnum(max(tot_be)))),
           ("RAM (PSS) peak", "%s MiB" % fnum(max(ram_be), 0), "-> %d GB with headroom" % next_ram(ram_need)),
           ("Data NIC peak", "%s Gb/s" % fnum(nic_peak / 1000.0, 2), "softirq mean %s cores" % fnum(mean(ss))),
           ("Hottest thread p95", "%s core" % fnum(hot_p95[0]), html.escape(GLABEL.get(hot_p95[1], "-")))]
    tiles = "".join("<div class='t'><b>%s</b><span>%s</span><small>%s</small></div>" % (a_, b_, c_) for a_, b_, c_ in big)
    TMPL = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>PFB resource footprint</title><style>
:root{--bg:#fafaf8;--fg:#1d2330;--mut:#5d6677;--card:#fff;--line:#dfe2e8}
@media (prefers-color-scheme:dark){:root{--bg:#14171d;--fg:#e6e9ef;--mut:#98a1b3;--card:#1c2028;--line:#2c323d}}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,sans-serif}
main{max-width:1100px;margin:0 auto;padding:24px 16px 60px}h1{font-size:24px;margin:.2em 0}h2{font-size:18px;margin:1.8em 0 .5em}
.sub{color:var(--mut)}.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin:18px 0}
.t{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px}.t b{display:block;font-size:12px;color:var(--mut);font-weight:600}
.t span{font-size:24px;font-weight:650}.t small{display:block;color:var(--mut)}
.sc{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:13px;font-variant-numeric:tabular-nums}
th,td{padding:5px 9px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}th:first-child,td:first-child{text-align:left}
th{color:var(--mut);font-weight:600}.lg{display:inline-flex;align-items:center;gap:5px;margin:2px 12px 2px 0;font-size:12px}
.lg i{width:11px;height:11px;border-radius:2px;display:inline-block}code{font-size:12px}li{margin:.25em 0}
</style></head><body><main>
<h1>Resource footprint of the channelizer + scheduler stack</h1>
<p class="sub">__t0__ &ndash; __t1__ &middot; __mins__ min &middot; __cpu__ &middot; __thr__ threads &middot; __ram__ GiB RAM</p>
<div class="tiles">__tiles__</div>
<h2>CPU cores used over time, by program</h2>
<figure style="margin:0">__chart__<figcaption class="sub">Stacked: each colour is one program group; height = cores busy (1.0 = one core). Hover a band for its name.</figcaption></figure>
<div>__legend__</div>
<h2>Per program</h2>__t_grp__
<h2>Hottest threads</h2>__t_thr__
<h2>Network</h2>__t_net__
<h2>By host configuration</h2>__t_ph__
<h2>SBC sizing</h2><p class="sub">Per-core speed of the SBC relative to this PC is an assumption (__head__% headroom); measure the same run on the candidate board.</p>__t_sz__
<ul><li>__vt__.</li><li>RAM: at least __rb__ GB (backend PSS peak __rp__ MiB + headroom).</li></ul>
<h2>Timeline</h2><ul>__tl__</ul>
</main></body></html>"""
    vals = dict(
        t0=t0, t1=t1, mins=dur / 60.0, cpu=html.escape(cpu_model()), thr=cores_tot, ram=float(rows[0]["ram_total_gib"]), tiles=tiles, chart=chart,
        legend=legend, head=int(head * 100), vt=html.escape(verdict_thread), rb=next_ram(ram_need), rp=max(ram_be),
        t_grp=tab(["program", "kind", "mean", "p95", "p99", "max", "hot thr p95", "mean PSS MB", "peak PSS MB", "threads", "disk MB/s"],
                  [[r[0], r[1], fnum(r[2]), fnum(r[3]), fnum(r[4]), fnum(r[5]), fnum(r[6]), fnum(r[7], 0), fnum(r[8], 0), r[9], fnum(r[10])] for r in T_grp]
                  + [["everything else", "-", fnum(mean(oth)), fnum(pct(oth, 95)), fnum(pct(oth, 99)), fnum(max(oth)), "-", "-", "-", "-", "-"],
                     ["whole PC busy", "-", fnum(mean(sb)), fnum(pct(sb, 95)), fnum(pct(sb, 99)), fnum(max(sb)), "-", "-", "-", "-", "-"]]),
        t_thr=tab(["program", "thread", "mean", "max", ">=50%", ">=80%"],
                  [[GLABEL.get(t["group"], t["group"]), "%s (%d)" % (t["comm"], t["tid"]), fnum(t["mean"]), fnum(t["max"]),
                    fnum(100 * t["share50"], 1) + " %", fnum(100 * t["share80"], 1) + " %"] for t in ths]),
        t_net=tab(["interface", "rx mean Mb/s", "rx p95", "rx max", "tx mean", "tx max", "rx pkt/s max", "drops+err"],
                  [[r[0], fnum(r[1], 1), fnum(r[2], 1), fnum(r[3], 1), fnum(r[4], 1), fnum(r[5], 1), r[6], r[7]] for r in net_rows]),
        t_ph=tab(["configuration", "samples", "backend mean", "p95", "max", "host mean", "core mean"],
                 [[r[0], r[1], fnum(r[2]), fnum(r[3]), fnum(r[4]), fnum(r[5]), fnum(r[6])] for r in phase_rows]),
        t_sz=tab(["SBC core speed vs this PC", "SBC cores @ p95", "SBC cores @ max", "hottest thread fits"],
                 [[fnum(r[0]) + " x", r[1], r[2], r[3]] for r in sz]),
        tl="".join("<li>%s <b>%s</b> %s</li>" % (html.escape(e["t"]), html.escape(e["kind"]), html.escape(e["text"])) for e in events[:200]))
    vals.update(mins="%.1f" % (dur / 60.0), ram="%.0f" % float(rows[0]["ram_total_gib"]), rp="%.0f" % max(ram_be))
    page = TMPL
    for k_, v_ in vals.items():
        page = page.replace("__%s__" % k_, str(v_))
    with open(prefix + "_report.html", "w") as f:
        f.write(page)
    print("report:", prefix + "_report.md", "|", prefix + "_report.html")
    return prefix


def parse_until(s):
    now = datetime.datetime.now()
    for fmt in ("%H:%M:%S", "%H:%M"):
        try:
            t = datetime.datetime.strptime(s, fmt).time()
            d = datetime.datetime.combine(now.date(), t)
            return d if d > now else d + datetime.timedelta(days=1)
        except ValueError:
            pass
    raise SystemExit("bad --until: " + s)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-i", "--interval", type=float, default=1.0)
    ap.add_argument("--until", default="", help="HH:MM[:SS] stop time")
    ap.add_argument("--duration", type=float, default=0.0, help="stop after N seconds")
    ap.add_argument("--out-dir", default=os.path.join(ROOT, "run_logs"))
    ap.add_argument("--prefix", default="")
    ap.add_argument("--nics", default="enp101s0,enp180s0,lo", help="interfaces to record")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--analyze", default="", help="only (re)build the reports of an existing CSV")
    ap.add_argument("--mark", default="", help="add a timeline note to the running monitor and exit")
    ap.add_argument("--sbc-ratio", type=float, default=0.5, help="assumed SBC core speed vs this PC's core (default 0.5)")
    ap.add_argument("--headroom", type=float, default=0.30, help="spare capacity kept free on the SBC (default 0.30)")
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)
    if a.mark:
        with open(os.path.join(a.out_dir, "proc_monitor.marks"), "a") as f:
            f.write("%s\n" % a.mark)
        print("mark added (picked up within one sample)")
        return
    if a.analyze:
        analyze(a.analyze, a)
        return
    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    prefix = os.path.join(a.out_dir, a.prefix or ("proc_monitor_" + stamp))
    csvp = prefix + ".csv"
    target = parse_until(a.until) if a.until else None
    end = time.time() + a.duration if a.duration else None
    m = Monitor(a, stamp)
    m.event("run", "proc_monitor started, %d hardware threads" % os.cpu_count())
    n = 0
    last_save = time.time()
    with open(csvp, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=m.hdr)
        w.writeheader()
        m.sample()
        while not stop_flag["stop"]:
            t_next = time.time() + a.interval
            while time.time() < t_next and not stop_flag["stop"]:
                time.sleep(min(0.1, max(0.0, t_next - time.time())))
            row = m.sample()
            if row:
                w.writerow(row)
                f.flush()
                n += 1
                if not a.quiet:
                    draw(m, n, target, csvp)
            if time.time() - last_save > 60:
                m.save_sidecars(prefix)
                last_save = time.time()
            if (target and datetime.datetime.now() >= target) or (end and time.time() >= end):
                break
    m.event("run", "proc_monitor stopped after %d samples" % n)
    m.save_sidecars(prefix)
    print("\nstopped after %d samples; writing reports ..." % n)
    analyze(csvp, a)


if __name__ == "__main__":
    main()

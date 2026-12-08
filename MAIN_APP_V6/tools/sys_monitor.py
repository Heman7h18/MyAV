#!/usr/bin/env python3
"""Live system monitor + analyzer + Markdown/HTML report generator.

Monitors all 32 CPU cores, memory/swap, GPU 1 & GPU 2, and all Ethernet NICs
until a target clock time (--until 17:00), a duration (--duration), or Ctrl+C,
then analyzes the session CSV and writes a Markdown + HTML report.
"""

import argparse
import csv
import glob
import html
import math
import os
import re
import signal
import subprocess
import sys
import time
from datetime import datetime, timedelta

RUNNING = True


def _stop_handler(_signum, _frame):
    global RUNNING
    RUNNING = False


def read_text(path, default=""):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return default


def read_int(path, default=0):
    val = read_text(path)
    try:
        return int(val)
    except ValueError:
        return default


def read_cpu_stat():
    """Return {label: (total, idle)} for 'cpu' and each 'cpuN'."""
    stats = {}
    with open("/proc/stat", "r", encoding="utf-8") as f:
        for line in f:
            if not line.startswith("cpu"):
                break
            parts = line.split()
            name = parts[0]
            vals = [int(x) for x in parts[1:]]
            idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
            stats[name] = (sum(vals), idle)
    return stats


def read_cpu_freqs_ghz():
    """Return {cpuN: ghz} from cpufreq sysfs or /proc/cpuinfo fallback."""
    freqs = {}
    for p in glob.glob("/sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq"):
        m = re.search(r"/(cpu\d+)/", p)
        if m:
            khz = read_int(p, -1)
            if khz > 0:
                freqs[m.group(1)] = khz / 1e6
    if freqs:
        return freqs

    idx = 0
    for line in read_text("/proc/cpuinfo").splitlines():
        if line.startswith("cpu MHz"):
            try:
                freqs[f"cpu{idx}"] = float(line.split(":", 1)[1].strip()) / 1000.0
            except ValueError:
                pass
            idx += 1
    return freqs


def read_memory():
    """Return memory & swap stats in GiB."""
    info = {}
    for line in read_text("/proc/meminfo").splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        info[k] = int(v.strip().split()[0])
    total_kb = info.get("MemTotal", 0)
    avail_kb = info.get("MemAvailable", info.get("MemFree", 0))
    used_kb = max(0, total_kb - avail_kb)
    swap_total_kb = info.get("SwapTotal", 0)
    swap_free_kb = info.get("SwapFree", 0)
    swap_used_kb = max(0, swap_total_kb - swap_free_kb)
    g = 1024 * 1024
    return {
        "total_gib": total_kb / g,
        "used_gib": used_kb / g,
        "avail_gib": avail_kb / g,
        "pct": (100.0 * used_kb / total_kb) if total_kb else 0.0,
        "swap_total_gib": swap_total_kb / g,
        "swap_used_gib": swap_used_kb / g,
    }


def query_nvidia_smi():
    """Try reading NVIDIA GPU stats via nvidia-smi."""
    try:
        res = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=index,name,utilization.gpu,memory.used,memory.total,temperature.gpu",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            capture_output=True,
            timeout=1.5,
        )
    except FileNotFoundError:
        return [], "nvidia-smi not found"
    except subprocess.TimeoutExpired:
        return [], "nvidia-smi timeout"

    if res.returncode != 0:
        err = (res.stdout + res.stderr).strip().splitlines()
        return [], err[0] if err else f"nvidia-smi rc={res.returncode}"

    gpus = []
    for line in res.stdout.strip().splitlines():
        cols = [c.strip() for c in line.split(",")]
        if len(cols) >= 6:
            gpus.append(
                {
                    "index": cols[0],
                    "name": cols[1],
                    "util": cols[2],
                    "mem_used": cols[3],
                    "mem_total": cols[4],
                    "temp": cols[5],
                }
            )
    return gpus, ""


def read_gpus():
    """Read DRM GPUs and enrich NVIDIA cards via nvidia-smi when working."""
    nv_list, nv_err = query_nvidia_smi()
    gpus = []
    cards = sorted(
        glob.glob("/sys/class/drm/card[0-9]"),
        key=lambda p: int(re.search(r"card(\d+)$", p).group(1)),
    )
    nv_idx = 0
    for idx, card_path in enumerate(cards, start=1):
        dev = os.path.join(card_path, "device")
        drv_link = os.path.realpath(os.path.join(dev, "driver")) if os.path.exists(os.path.join(dev, "driver")) else ""
        driver = os.path.basename(drv_link) if drv_link else "unknown"
        pci_slot = ""
        for line in read_text(os.path.join(dev, "uevent")).splitlines():
            if line.startswith("PCI_SLOT_NAME="):
                pci_slot = line.split("=", 1)[1]
                break
        power_state = read_text(os.path.join(dev, "power_state"), "?")

        entry = {
            "label": f"GPU {idx} ({os.path.basename(card_path)})",
            "driver": driver,
            "pci": pci_slot,
            "power": power_state,
            "util_pct": "",
            "vram_mib": "",
            "temp_c": "",
            "detail": "",
        }
        if driver == "nvidia":
            if nv_idx < len(nv_list):
                nv = nv_list[nv_idx]
                nv_idx += 1
                entry["util_pct"] = nv["util"]
                entry["vram_mib"] = f"{nv['mem_used']}/{nv['mem_total']}"
                entry["temp_c"] = nv["temp"]
                entry["detail"] = f"{nv['name']} | VRAM {entry['vram_mib']} MiB | {nv['temp']} C"
            else:
                entry["detail"] = f"NVIDIA ({nv_err or 'no NVML data'})"
        else:
            entry["detail"] = f"{driver} (onboard/display, no hardware load counter)"
        gpus.append(entry)
    return gpus


def read_nics():
    """Return {iface: dict} for non-loopback network interfaces."""
    nics = {}
    for path in sorted(glob.glob("/sys/class/net/*")):
        iface = os.path.basename(path)
        if iface == "lo" or not os.path.isdir(os.path.join(path, "statistics")):
            continue
        oper = read_text(os.path.join(path, "operstate"), "unknown").upper()
        speed = read_int(os.path.join(path, "speed"), -1)
        sdir = os.path.join(path, "statistics")
        nics[iface] = {
            "state": oper,
            "speed_mbps": speed if speed > 0 else 0,
            "rx_bytes": read_int(os.path.join(sdir, "rx_bytes")),
            "tx_bytes": read_int(os.path.join(sdir, "tx_bytes")),
            "rx_pkts": read_int(os.path.join(sdir, "rx_packets")),
            "tx_pkts": read_int(os.path.join(sdir, "tx_packets")),
            "rx_drop": read_int(os.path.join(sdir, "rx_dropped")),
            "rx_err": read_int(os.path.join(sdir, "rx_errors")),
        }
    return nics


def make_bar(pct, width=16):
    pct_clamped = max(0.0, min(100.0, pct))
    filled = int(round(width * pct_clamped / 100.0))
    return "[" + "#" * filled + "-" * (width - filled) + "]"


def cpu_sort_key(name):
    return -1 if name == "cpu" else int(name[3:])


def parse_until_time(hhmm_str):
    """Parse HH:MM or HH:MM:SS into the next local datetime at or after now."""
    now = datetime.now()
    fmt = "%H:%M:%S" if hhmm_str.count(":") == 2 else "%H:%M"
    parsed = datetime.strptime(hhmm_str, fmt).time()
    target = now.replace(hour=parsed.hour, minute=parsed.minute, second=parsed.second, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return target


def format_dashboard(cpu_pcts, freqs, mem, gpus, nic_rates, interval_s, target_end, csv_path, sample_n):
    lines = []
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    until_str = f"until {target_end.strftime('%H:%M:%S')}" if target_end else "manual stop (Ctrl+C)"
    total_pct = cpu_pcts.get("cpu", 0.0)
    core_names = sorted((k for k in cpu_pcts if k != "cpu"), key=cpu_sort_key)

    lines.append(f"=== System Monitor ({now_str} | sample #{sample_n} | {until_str}) ===")
    lines.append(f"Log CSV: {csv_path}")
    lines.append(
        f"CPU Total ({len(core_names)} cores): {total_pct:5.1f}% {make_bar(total_pct, 22)}   "
        f"RAM: {mem['used_gib']:.1f}/{mem['total_gib']:.1f} GiB ({mem['pct']:.1f}%) {make_bar(mem['pct'], 16)}   "
        f"Swap: {mem['swap_used_gib']:.1f}/{mem['swap_total_gib']:.1f} GiB"
    )
    lines.append("")
    lines.append("CPU Cores:")
    cols = 4
    rows = (len(core_names) + cols - 1) // cols
    for r in range(rows):
        row_cells = []
        for c in range(cols):
            idx = r * cols + c
            if idx >= len(core_names):
                continue
            cname = core_names[idx]
            pct = cpu_pcts[cname]
            ghz = freqs.get(cname, 0.0)
            row_cells.append(f"{cname:>5}: {pct:5.1f}% {ghz:4.2f}GHz {make_bar(pct, 8)}")
        lines.append("  " + " | ".join(row_cells))

    lines.append("")
    lines.append("GPUs:")
    for g in gpus:
        util = f"{g['util_pct']}%" if g["util_pct"] != "" else "N/A"
        lines.append(f"  {g['label']} [{g['pci']}] power={g['power']} util={util} | {g['detail']}")

    lines.append("")
    lines.append("Ethernet Connections (drops/errs = since monitor started):")
    lines.append(
        f"  {'Iface':<10} {'State':<6} {'Link':>7} {'RX Mbps':>9} {'TX Mbps':>9} "
        f"{'RX pkt/s':>9} {'TX pkt/s':>9} {'RunDrop':>8} {'RunErr':>7}"
    )
    for iface, r in nic_rates.items():
        link_str = f"{r['speed_mbps']}M" if r["speed_mbps"] > 0 else "-"
        lines.append(
            f"  {iface:<10} {r['state']:<6} {link_str:>7} {r['rx_mbps']:9.2f} {r['tx_mbps']:9.2f} "
            f"{r['rx_pps']:9.0f} {r['tx_pps']:9.0f} {r['run_drop']:8d} {r['run_err']:7d}"
        )
    return "\n".join(lines)


def stats_summary(values):
    """Return min, avg, p95, max for a non-empty list of floats."""
    if not values:
        return 0.0, 0.0, 0.0, 0.0
    s = sorted(values)
    n = len(s)
    p95_idx = min(n - 1, int(math.ceil(0.95 * n)) - 1)
    return s[0], sum(s) / n, s[p95_idx], s[-1]


def analyze_csv(csv_path, out_prefix=None):
    """Analyze recorded CSV metrics and write Markdown + HTML reports."""
    with open(csv_path, "r", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise RuntimeError(f"CSV has no data rows: {csv_path}")

    if out_prefix is None:
        out_prefix = csv_path[:-4] if csv_path.endswith(".csv") else csv_path
    md_path = out_prefix + "_report.md"
    html_path = out_prefix + "_report.html"

    headers = list(rows[0].keys())
    core_cols = sorted([h for h in headers if re.match(r"^cpu\d+_pct$", h)], key=lambda s: int(s[3:-4]))
    nic_names = [h[:-8] for h in headers if h.endswith("_rx_mbps")]
    gpu_indices = sorted({m.group(1) for h in headers for m in [re.match(r"^gpu(\d+)_detail$", h)] if m}, key=int)

    ts_list = [datetime.fromisoformat(r["timestamp"]) for r in rows]
    start_ts, end_ts = ts_list[0], ts_list[-1]
    duration_s = max(1.0, (end_ts - start_ts).total_seconds())
    duration_h = duration_s / 3600.0

    cpu_totals = [float(r["cpu_total_pct"]) for r in rows]
    ram_used = [float(r["ram_used_gib"]) for r in rows]
    ram_pcts = [float(r["ram_pct"]) for r in rows]
    ram_total_gib = float(rows[-1].get("ram_total_gib", 0.0) or 0.0)
    swap_used = [float(r.get("swap_used_gib", 0.0) or 0.0) for r in rows]

    cpu_min, cpu_avg, cpu_p95, cpu_max = stats_summary(cpu_totals)
    ram_min, ram_avg, ram_p95, ram_max = stats_summary(ram_used)
    ram_growth_gib = ram_used[-1] - ram_used[0]
    ram_growth_rate = ram_growth_gib / max(duration_h, 1.0 / 3600.0)

    core_stats = []
    saturated_cores = []
    for col in core_cols:
        cname = col[:-4]
        vals = [float(r[col]) for r in rows]
        cmin, cavg, cp95, cmax = stats_summary(vals)
        high_pct = 100.0 * sum(1 for v in vals if v >= 90.0) / len(vals)
        core_stats.append((cname, cmin, cavg, cp95, cmax, high_pct))
        if cp95 >= 90.0 or high_pct >= 10.0:
            saturated_cores.append((cname, cp95, high_pct))

    nic_stats = []
    total_run_drops = 0
    total_run_errs = 0
    for nic in nic_names:
        rx_vals = [float(r[f"{nic}_rx_mbps"]) for r in rows]
        tx_vals = [float(r[f"{nic}_tx_mbps"]) for r in rows]
        dts = [float(r.get("dt_s", 1.0) or 1.0) for r in rows]
        rx_gb = sum(mbps * dt / 8000.0 for mbps, dt in zip(rx_vals, dts))
        tx_gb = sum(mbps * dt / 8000.0 for mbps, dt in zip(tx_vals, dts))
        drops = int(float(rows[-1].get(f"{nic}_run_drop", 0) or 0))
        errs = int(float(rows[-1].get(f"{nic}_run_err", 0) or 0))
        total_run_drops += drops
        total_run_errs += errs
        rmin, ravg, rp95, rmax = stats_summary(rx_vals)
        tmin, tavg, tp95, tmax = stats_summary(tx_vals)
        state = rows[-1].get(f"{nic}_state", "?")
        speed = rows[-1].get(f"{nic}_speed_mbps", "0")
        nic_stats.append(
            {
                "nic": nic,
                "state": state,
                "speed": speed,
                "rx_avg": ravg,
                "rx_p95": rp95,
                "rx_max": rmax,
                "tx_avg": tavg,
                "tx_max": tmax,
                "rx_gb": rx_gb,
                "tx_gb": tx_gb,
                "drops": drops,
                "errs": errs,
            }
        )

    gpu_summaries = []
    for gi in gpu_indices:
        detail = rows[-1].get(f"gpu{gi}_detail", "")
        power = rows[-1].get(f"gpu{gi}_power", "?")
        utils = [float(r[f"gpu{gi}_util_pct"]) for r in rows if r.get(f"gpu{gi}_util_pct", "") not in ("", "N/A")]
        if utils:
            gmin, gavg, gp95, gmax = stats_summary(utils)
            util_str = f"avg {gavg:.1f}%, p95 {gp95:.1f}%, max {gmax:.1f}%"
        else:
            util_str = "N/A"
        gpu_summaries.append((f"GPU {gi}", power, util_str, detail))

    anomalies = []
    prev_drops = {nic: 0 for nic in nic_names}
    for r in rows:
        t = r["timestamp"]
        ct = float(r["cpu_total_pct"])
        rp = float(r["ram_pct"])
        if ct >= 85.0:
            anomalies.append((t, "HIGH CPU", f"Total CPU {ct:.1f}%"))
        if rp >= 85.0:
            anomalies.append((t, "HIGH RAM", f"RAM {rp:.1f}% ({r['ram_used_gib']} GiB)"))
        for nic in nic_names:
            d = int(float(r.get(f"{nic}_run_drop", 0) or 0))
            if d > prev_drops[nic]:
                anomalies.append((t, "NIC DROP", f"{nic} +{d - prev_drops[nic]} RX drops (run total {d})"))
                prev_drops[nic] = d

    # Verdict heuristics
    issues = []
    if cpu_p95 >= 85.0:
        issues.append(f"High total CPU (p95 {cpu_p95:.1f}%)")
    if saturated_cores:
        issues.append(f"{len(saturated_cores)} core(s) >=90% busy (top: {saturated_cores[0][0]} p95 {saturated_cores[0][1]:.1f}%)")
    if ram_p95 >= 85.0 or (duration_h >= 0.25 and ram_growth_rate >= 0.5):
        issues.append(f"Memory pressure/growth ({ram_growth_gib:+.2f} GiB over {duration_h:.2f}h)")
    if total_run_drops > 0 or total_run_errs > 0:
        issues.append(f"Ethernet drops/errors observed ({total_run_drops} drops, {total_run_errs} errs)")
    verdict = "HEALTHY" if not issues else ("WARN: " + "; ".join(issues))

    # Write Markdown report
    md_lines = [
        f"# System Monitoring & Analysis Report",
        "",
        f"- **Window:** `{start_ts.strftime('%Y-%m-%d %H:%M:%S')}` to `{end_ts.strftime('%Y-%m-%d %H:%M:%S')}` ({duration_h:.2f} h / {duration_s:.0f} s, {len(rows)} samples)",
        f"- **Source CSV:** `{csv_path}`",
        f"- **Overall Verdict:** **{verdict}**",
        "",
        "## 1. Executive Summary",
        f"- **CPU (32 cores):** min `{cpu_min:.1f}%`, avg `{cpu_avg:.1f}%`, p95 `{cpu_p95:.1f}%`, max `{cpu_max:.1f}%`",
        f"- **Memory ({ram_total_gib:.1f} GiB total):** start `{ram_used[0]:.2f} GiB`, avg `{ram_avg:.2f} GiB`, p95 `{ram_p95:.2f} GiB`, max `{ram_max:.2f} GiB`, end `{ram_used[-1]:.2f} GiB` (net `{ram_growth_gib:+.2f} GiB`, `{ram_growth_rate:+.2f} GiB/h`); max swap `{max(swap_used):.2f} GiB`",
        f"- **Ethernet Drops/Errors (this session):** `{total_run_drops}` RX drops, `{total_run_errs}` RX errors across all NICs",
        "",
        "## 2. GPUs",
        "| GPU | Power State | Utilization | Details |",
        "| --- | --- | --- | --- |",
    ]
    for gname, gpow, gutil, gdet in gpu_summaries:
        md_lines.append(f"| {gname} | {gpow} | {gutil} | {gdet} |")

    md_lines.extend(
        [
            "",
            "## 3. Ethernet Connections",
            "| Interface | State | Link (Mbps) | RX Avg (Mbps) | RX p95 (Mbps) | RX Max (Mbps) | TX Avg (Mbps) | Total RX (GB) | Total TX (GB) | Run RX Drops | Run RX Errors |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for n in nic_stats:
        md_lines.append(
            f"| {n['nic']} | {n['state']} | {n['speed']} | {n['rx_avg']:.2f} | {n['rx_p95']:.2f} | {n['rx_max']:.2f} | "
            f"{n['tx_avg']:.2f} | {n['rx_gb']:.3f} | {n['tx_gb']:.3f} | {n['drops']} | {n['errs']} |"
        )

    md_lines.extend(
        [
            "",
            "## 4. Per-Core CPU Breakdown (32 Cores)",
            "| Core | Min % | Avg % | p95 % | Max % | Time >=90% |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for cname, cmin, cavg, cp95, cmax, high_pct in core_stats:
        md_lines.append(f"| {cname} | {cmin:.1f} | {cavg:.1f} | {cp95:.1f} | {cmax:.1f} | {high_pct:.1f}% |")

    md_lines.extend(["", "## 5. Anomalies & Events"])
    if not anomalies:
        md_lines.append("- None observed (CPU < 85%, RAM < 85%, 0 new Ethernet drops).")
    else:
        md_lines.append(f"- Total flagged events: **{len(anomalies)}** (showing first 100):")
        for t, kind, msg in anomalies[:100]:
            md_lines.append(f"  - `{t}` **{kind}**: {msg}")

    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(md_lines) + "\n")

    # Build simple inline SVG sparklines for HTML report
    def svg_line(series, color, y_max=100.0, width=760, height=110):
        if len(series) < 2:
            series = series * 2
        pts = []
        npts = min(len(series), 300)
        step = max(1, len(series) // npts)
        sampled = series[::step]
        for i, val in enumerate(sampled):
            x = (i / max(1, len(sampled) - 1)) * width
            y = height - (max(0.0, min(y_max, val)) / max(1e-6, y_max)) * (height - 10) - 5
            pts.append(f"{x:.1f},{y:.1f}")
        return (
            f'<svg viewBox="0 0 {width} {height}" class="chart">'
            f'<polyline fill="none" stroke="{color}" stroke-width="2" points="{" ".join(pts)}" /></svg>'
        )

    badge_cls = "ok" if not issues else "warn"
    nic_rows_html = "".join(
        f"<tr><td>{html.escape(n['nic'])}</td><td>{html.escape(n['state'])}</td><td>{html.escape(str(n['speed']))}</td>"
        f"<td>{n['rx_avg']:.2f}</td><td>{n['rx_p95']:.2f}</td><td>{n['rx_max']:.2f}</td>"
        f"<td>{n['tx_avg']:.2f}</td><td>{n['rx_gb']:.3f}</td><td>{n['drops']}</td><td>{n['errs']}</td></tr>"
        for n in nic_stats
    )
    core_cards_html = "".join(
        f"<div class='core-card'><b>{cname}</b><span>avg {cavg:.1f}% | p95 {cp95:.1f}% | max {cmax:.1f}%</span>"
        f"<div class='bar'><div style='width:{min(100, cavg):.1f}%'></div></div></div>"
        for cname, cmin, cavg, cp95, cmax, _ in core_stats
    )
    gpu_rows_html = "".join(
        f"<tr><td>{html.escape(g)}</td><td>{html.escape(p)}</td><td>{html.escape(u)}</td><td>{html.escape(d)}</td></tr>"
        for g, p, u, d in gpu_summaries
    )
    anom_html = (
        "<p>No anomalies observed (CPU &lt; 85%, RAM &lt; 85%, 0 new Ethernet drops).</p>"
        if not anomalies
        else "<ul>"
        + "".join(f"<li><code>{html.escape(t)}</code> <b>{html.escape(k)}</b>: {html.escape(m)}</li>" for t, k, m in anomalies[:100])
        + "</ul>"
    )

    html_doc = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>System Monitor Report ({start_ts.strftime('%Y-%m-%d %H:%M')})</title>
<style>
  body {{ font-family: system-ui, sans-serif; background:#11161c; color:#e6edf3; margin:24px; line-height:1.45; }}
  h1,h2 {{ color:#fff; }}
  .badge {{ display:inline-block; padding:4px 10px; border-radius:6px; font-weight:600; }}
  .ok {{ background:#1f6f3b; color:#d2ffe0; }}
  .warn {{ background:#8a5300; color:#ffe6b3; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(220px,1fr)); gap:12px; margin:16px 0; }}
  .card {{ background:#1a212a; border:1px solid #2b3542; border-radius:8px; padding:12px; }}
  .cores {{ display:grid; grid-template-columns:repeat(4,minmax(170px,1fr)); gap:8px; }}
  .core-card {{ background:#1a212a; border:1px solid #2b3542; border-radius:6px; padding:8px; font-size:13px; }}
  .core-card span {{ display:block; color:#9fb0c3; font-size:12px; margin:2px 0 4px; }}
  .bar {{ background:#2b3542; height:7px; border-radius:4px; overflow:hidden; }}
  .bar div {{ background:#3b82f6; height:100%; }}
  table {{ width:100%; border-collapse:collapse; margin:10px 0 20px; font-size:14px; }}
  th,td {{ border:1px solid #2b3542; padding:7px 10px; text-align:right; }}
  th:first-child,td:first-child,th:nth-child(2),td:nth-child(2) {{ text-align:left; }}
  th {{ background:#1a212a; }}
  .chart {{ width:100%; max-width:900px; background:#151b22; border:1px solid #2b3542; border-radius:6px; }}
</style>
</head>
<body>
<h1>System Monitoring &amp; Analysis Report</h1>
<p>Window: <b>{start_ts.strftime('%Y-%m-%d %H:%M:%S')}</b> &rarr; <b>{end_ts.strftime('%Y-%m-%d %H:%M:%S')}</b> ({duration_h:.2f} h, {len(rows)} samples)</p>
<p>Verdict: <span class="badge {badge_cls}">{html.escape(verdict)}</span></p>
<div class="grid">
  <div class="card"><b>CPU Total</b><br>avg {cpu_avg:.1f}% | p95 {cpu_p95:.1f}% | max {cpu_max:.1f}%</div>
  <div class="card"><b>Memory ({ram_total_gib:.1f} GiB)</b><br>avg {ram_avg:.2f} GiB | max {ram_max:.2f} GiB | delta {ram_growth_gib:+.2f} GiB</div>
  <div class="card"><b>Ethernet Session Drops</b><br>{total_run_drops} RX drops / {total_run_errs} RX errors</div>
</div>
<h2>CPU Total (%) Over Time</h2>
{svg_line(cpu_totals, "#3b82f6", 100.0)}
<h2>RAM Used (%) Over Time</h2>
{svg_line(ram_pcts, "#a855f7", 100.0)}
<h2>GPUs</h2>
<table><tr><th>GPU</th><th>Power</th><th>Util</th><th>Details</th></tr>{gpu_rows_html}</table>
<h2>Ethernet Connections</h2>
<table><tr><th>Interface</th><th>State</th><th>Link</th><th>RX Avg</th><th>RX p95</th><th>RX Max</th><th>TX Avg</th><th>Total RX GB</th><th>Run Drops</th><th>Run Errs</th></tr>{nic_rows_html}</table>
<h2>All 32 CPU Cores</h2>
<div class="cores">{core_cards_html}</div>
<h2>Anomalies &amp; Events</h2>
{anom_html}
</body>
</html>
"""
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html_doc)

    return md_path, html_path, verdict


def main():
    parser = argparse.ArgumentParser(description="Monitor 32 CPU cores, RAM, GPUs, and Ethernet with automatic analysis report.")
    parser.add_argument("-i", "--interval", type=float, default=1.0, help="Refresh/sample interval in seconds (default: 1.0)")
    parser.add_argument("--until", default="", help="Stop automatically at HH:MM or HH:MM:SS (e.g. --until 17:00)")
    parser.add_argument("--duration", type=float, default=0.0, help="Stop automatically after N seconds (optional)")
    parser.add_argument("--once", action="store_true", help="Print one sample and exit (no report)")
    parser.add_argument("--out-dir", default="/home/avgarde-imsi-2/MAIN_APP_V6/run_logs", help="Directory for CSV & reports")
    parser.add_argument("--prefix", default="", help="Output filename prefix (default: sys_monitor_<timestamp>)")
    parser.add_argument("--quiet", action="store_true", help="Do not redraw terminal dashboard (background logging mode)")
    parser.add_argument("--analyze", default="", help="Only analyze an existing CSV file and generate its reports")
    args = parser.parse_args()

    if args.analyze:
        md_path, html_path, verdict = analyze_csv(args.analyze)
        print(f"Verdict: {verdict}\nMarkdown report: {md_path}\nHTML report: {html_path}")
        return

    signal.signal(signal.SIGINT, _stop_handler)
    signal.signal(signal.SIGTERM, _stop_handler)

    target_end = parse_until_time(args.until) if args.until else None
    if args.duration > 0:
        dur_end = datetime.now() + timedelta(seconds=args.duration)
        target_end = min(target_end, dur_end) if target_end else dur_end

    os.makedirs(args.out_dir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    prefix = args.prefix or f"sys_monitor_{stamp}"
    base_path = os.path.join(args.out_dir, prefix)
    csv_path = base_path + ".csv"

    prev_cpu = read_cpu_stat()
    base_nics = read_nics()
    prev_nics = base_nics
    prev_t = time.monotonic()

    core_count = max(0, len(prev_cpu) - 1)
    core_hdrs = [f"cpu{i}_pct" for i in range(core_count)]
    nic_names = list(base_nics.keys())
    nic_hdrs = []
    for iface in nic_names:
        nic_hdrs.extend(
            [f"{iface}_state", f"{iface}_speed_mbps", f"{iface}_rx_mbps", f"{iface}_tx_mbps", f"{iface}_rx_pps", f"{iface}_run_drop", f"{iface}_run_err"]
        )
    init_gpus = read_gpus()
    gpu_hdrs = []
    for gi in range(1, len(init_gpus) + 1):
        gpu_hdrs.extend([f"gpu{gi}_power", f"gpu{gi}_util_pct", f"gpu{gi}_detail"])

    csv_file = None if args.once else open(csv_path, "w", newline="", encoding="utf-8")
    csv_writer = csv.writer(csv_file) if csv_file else None
    if csv_writer:
        csv_writer.writerow(
            ["timestamp", "dt_s", "cpu_total_pct", "ram_used_gib", "ram_total_gib", "ram_pct", "swap_used_gib", *core_hdrs, *gpu_hdrs, *nic_hdrs]
        )

    sample_n = 0
    try:
        while RUNNING:
            if target_end and datetime.now() >= target_end:
                break
            time.sleep(max(0.2, args.interval))
            if not RUNNING:
                break

            now_dt = datetime.now()
            now_t = time.monotonic()
            dt = max(1e-6, now_t - prev_t)
            sample_n += 1

            cur_cpu = read_cpu_stat()
            cpu_pcts = {}
            for name, (tot2, idle2) in cur_cpu.items():
                tot1, idle1 = prev_cpu.get(name, (tot2, idle2))
                dtot = tot2 - tot1
                didle = idle2 - idle1
                cpu_pcts[name] = (100.0 * (dtot - didle) / dtot) if dtot > 0 else 0.0

            freqs = read_cpu_freqs_ghz()
            mem = read_memory()
            gpus = read_gpus()
            cur_nics = read_nics()

            nic_rates = {}
            for iface, c in cur_nics.items():
                p = prev_nics.get(iface, c)
                b0 = base_nics.get(iface, c)
                nic_rates[iface] = {
                    "state": c["state"],
                    "speed_mbps": c["speed_mbps"],
                    "rx_mbps": max(0.0, (c["rx_bytes"] - p["rx_bytes"]) * 8.0 / (dt * 1e6)),
                    "tx_mbps": max(0.0, (c["tx_bytes"] - p["tx_bytes"]) * 8.0 / (dt * 1e6)),
                    "rx_pps": max(0.0, (c["rx_pkts"] - p["rx_pkts"]) / dt),
                    "tx_pps": max(0.0, (c["tx_pkts"] - p["tx_pkts"]) / dt),
                    "run_drop": max(0, c["rx_drop"] - b0["rx_drop"]),
                    "run_err": max(0, c["rx_err"] - b0["rx_err"]),
                }

            if csv_writer:
                core_vals = [f"{cpu_pcts.get(f'cpu{i}', 0.0):.1f}" for i in range(core_count)]
                gpu_vals = []
                for gi in range(len(init_gpus)):
                    g = gpus[gi] if gi < len(gpus) else {"power": "?", "util_pct": "", "detail": ""}
                    gpu_vals.extend([g["power"], g["util_pct"], g["detail"]])
                nic_vals = []
                for iface in nic_names:
                    nr = nic_rates.get(iface, {"state": "?", "speed_mbps": 0, "rx_mbps": 0.0, "tx_mbps": 0.0, "rx_pps": 0.0, "run_drop": 0, "run_err": 0})
                    nic_vals.extend(
                        [
                            nr["state"],
                            str(nr["speed_mbps"]),
                            f"{nr['rx_mbps']:.2f}",
                            f"{nr['tx_mbps']:.2f}",
                            f"{nr['rx_pps']:.0f}",
                            str(nr["run_drop"]),
                            str(nr["run_err"]),
                        ]
                    )
                csv_writer.writerow(
                    [
                        now_dt.isoformat(timespec="seconds"),
                        f"{dt:.3f}",
                        f"{cpu_pcts.get('cpu', 0.0):.1f}",
                        f"{mem['used_gib']:.3f}",
                        f"{mem['total_gib']:.3f}",
                        f"{mem['pct']:.1f}",
                        f"{mem['swap_used_gib']:.3f}",
                        *core_vals,
                        *gpu_vals,
                        *nic_vals,
                    ]
                )
                csv_file.flush()

            if not args.quiet:
                output = format_dashboard(cpu_pcts, freqs, mem, gpus, nic_rates, dt, target_end, csv_path, sample_n)
                if sys.stdout.isatty() and not args.once:
                    sys.stdout.write("\033[H\033[J" + output + "\n")
                else:
                    sys.stdout.write(output + "\n")
                sys.stdout.flush()

            prev_cpu = cur_cpu
            prev_nics = cur_nics
            prev_t = now_t

            if args.once or (target_end and now_dt >= target_end):
                break
    finally:
        if csv_file:
            csv_file.close()

    if not args.once and sample_n > 0:
        md_path, html_path, verdict = analyze_csv(csv_path, base_path)
        print(f"\n=== Session Complete ({sample_n} samples) ===")
        print(f"Verdict: {verdict}")
        print(f"CSV log: {csv_path}")
        print(f"Markdown report: {md_path}")
        print(f"HTML report: {html_path}")


if __name__ == "__main__":
    main()

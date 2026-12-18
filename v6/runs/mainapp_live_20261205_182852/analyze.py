#!/usr/bin/env python3
"""Numbers for the 2026-12-04 live run report, from the recorded files only (feed.jsonl, net_counters.csv, sys.log, the logs
copied to logs/). Writes summary.json + minute.csv next to this script and prints the summary."""
import collections
import csv
import json
import os
import re
import sys

R = os.path.dirname(os.path.abspath(__file__))
t_end = float(sys.argv[1]) if len(sys.argv) > 1 else 9e18

# ---- feed: status / look / modules
st, looks, mods = [], [], {}
for line in open(os.path.join(R, "feed.jsonl")):
    o = json.loads(line)
    if o["_rx"] > t_end:
        break
    if o["type"] == "status":
        st.append(o)
    elif o["type"] == "look":
        looks.append(o)
    elif o["type"] == "modules":
        for c in o.get("clients", []):
            mods[(o["lane"], c.get("name"))] = (o["_rx"], c.get("sent"), c.get("drops"))
t0 = st[0]["_rx"]
s = {"t0": t0, "t_last": st[-1]["_rx"], "minutes": round((st[-1]["_rx"] - t0) / 60, 1),
     "overflows_first": st[0].get("overflows"), "overflows_last": st[-1].get("overflows")}
gaps = [b["_rx"] - a["_rx"] for a, b in zip(st, st[1:])]
s["status_gap_max_s"] = round(max(gaps), 2) if gaps else None
s["status_gaps_over_3s"] = sum(g > 3 for g in gaps)
per = collections.defaultdict(lambda: collections.Counter())
bands_active = collections.defaultdict(collections.Counter)
peaks = collections.defaultdict(list)
for lk in looks:
    L = lk["lane"]
    per[L]["looks"] += 1
    if lk.get("active"):
        per[L]["active"] += 1
        bands_active[L][lk["band"]] += 1
    if lk.get("peak") is not None:
        per[L]["with_samples"] += 1
        peaks[L].append(lk["peak"])
    if lk.get("lo_locked") is False:
        per[L]["lo_unlocked"] += 1
s["lanes"] = {L: dict(per[L], top_active_bands=bands_active[L].most_common(8),
                      peak_max=max(peaks[L]) if peaks[L] else None) for L in sorted(per)}
s["modules"] = {"%d %s" % k: {"sent": v[1], "drops": v[2]} for k, v in sorted(mods.items())}
s["df_active_seen"] = any(o.get("df_active") for o in st)
s["thr_db_status"] = st[-1].get("thr_db")

# per-minute series
mins = collections.OrderedDict()
for o in st:
    m = int((o["_rx"] - t0) // 60)
    mins.setdefault(m, {"ovf_first": o["overflows"], "ovf_last": o["overflows"]})["ovf_last"] = o["overflows"]
for lk in looks:
    m = int((lk["_rx"] - t0) // 60)
    d = mins.setdefault(m, {"ovf_first": None, "ovf_last": None})
    d["looks_%d" % lk["lane"]] = d.get("looks_%d" % lk["lane"], 0) + 1
    if lk.get("active"):
        d["act_%d" % lk["lane"]] = d.get("act_%d" % lk["lane"], 0) + 1
prev = None
with open(os.path.join(R, "minute.csv"), "w") as f:
    cols = ["min", "ovf"] + ["looks_%d" % l for l in range(4)] + ["act_%d" % l for l in range(4)]
    f.write(",".join(cols) + "\n")
    for m, d in mins.items():
        ovf = (d["ovf_last"] - prev) if (prev is not None and d["ovf_last"] is not None) else ""
        if d["ovf_last"] is not None:
            prev = d["ovf_last"]
        f.write(",".join([str(m), str(ovf)] + [str(d.get(c, 0)) for c in cols[2:]]) + "\n")

# ---- network counters (first vs last row inside the window)
rows = [r for r in csv.DictReader(open(os.path.join(R, "net_counters.csv"))) if float(r["epoch"]) <= t_end]
a, b = rows[0], rows[-1]
s["net"] = {k: int(b[k]) - int(a[k]) for k in a if k != "epoch" and not k.endswith(("rx_packets", "rx_bytes", "udp_in"))}
s["net"]["seconds"] = round(float(b["epoch"]) - float(a["epoch"]), 1)
for nic in ("enp101s0", "enp180s0"):
    s["net"][nic + "_Gbps_mean"] = round((int(b[nic + "_rx_bytes"]) - int(a[nic + "_rx_bytes"])) * 8 / 1e9 / max(1, s["net"]["seconds"]), 3)

# ---- logs
L = os.path.join(R, "logs")
def lines(name):
    p = os.path.join(L, name)
    return open(p, errors="replace").read().splitlines() if os.path.exists(p) else []
host = lines("v6_host.log")
s["host"] = {"proof_PASS": sum("proof=PASS" in x for x in host), "proof_FAIL": sum("proof=FAIL" in x for x in host),
             "fw_comm_failure": sum("fw communication failure" in x for x in host),
             "host_restarts": sum("[v6_host_loop]" in x and "exit" in x for x in host),
             "verdict": [x.strip() for x in host if "V6 VERDICT" in x][-3:]}
core = lines("mon_scheduler.log")
ovf = collections.Counter(m.group(1) for x in core for m in [re.search(r"\[ovf\] radio stream (\d)", x)] if m)
s["core"] = {"ovf_by_stream": dict(ovf), "ACTIVE": sum(x.startswith("[ACTIVE]") for x in core),
             "OPEN_no_samples": sum(x.startswith("[OPEN]") for x in core),
             "no_samples_lines": sum("no samples from radio stream" in x for x in core),
             "hold_lines": sum(x.startswith("[hold]") for x in core)}
cell = lines("cellular.log")
s["cellular"] = {"acquiring": sum("acquiring" in x for x in cell), "no_signal": sum("no_signal" in x for x in cell),
                 "other_state": collections.Counter(m.group(1) for x in cell for m in [re.search(r"\] (\w+) \[f\d+\]", x)] if m).most_common(10),
                 "imsi_lines": sum(bool(re.search(r"imsi|tmsi", x, re.I)) for x in cell)}
dr = lines("drone.log")
s["drone"] = {"receive_stalled": sum("receive stalled" in x for x in dr), "ui_lines": sum(x.startswith("[ui]") for x in dr),
              "detections": sum(bool(re.search(r"detect|DroneID|DJI", x)) for x in dr)}
json.dump(s, open(os.path.join(R, "summary.json"), "w"), indent=1, default=str)
print(json.dumps(s, indent=1, default=str))

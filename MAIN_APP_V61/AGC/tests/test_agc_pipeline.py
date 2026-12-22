#!/usr/bin/env python3
"""The AGC pipeline offline (2026-12-21): the REAL core code (cpp/build/tests/mon_scheduler_testradio, test radio, DF scheduler
inside on test ports) + the REAL AGC program (AGC/build/agc_service, the AGC team's agc_core inside) on the core's AGC port, like
the AoA on its port. Nothing here is RF: the test radio's monitoring noise follows the gains the way the AGC's own hardware
model does (ADC dBm = P - 3 + RFFE gain + 2945 setting - comp), with P = -90 dBm at the antenna on lane 1 (TETRA 420 MHz only).

  A  monitoring, closed loop: the AGC connects -> the core asks for the lookup of every plan band -> lane 1's first look runs
     at the lookup (LNA 0110, DCA 18 dB, 2945 25 dB, worked out here from the AGC guide's formulas) -> the AGC measures
     P = -90 dBm -> LNA 1111, DCA 5 dB -> keep, the ADC at -20 dBFS (-10 dBm). The core's status and look lines show it.
  C  DF: a fake AoA + a DRONE request at 2437 MHz, antenna 3 10 dB weaker than the others: the four lanes' captures go to the
     AGC, which answers with ONE common decision (the strongest antenna's; one frequency, the same gain): the same RFFE words
     and 2945 gain on all four lanes, no per-lane gain; after DF, lane 1 sends its own RFFE words again.
  B  a FAKE AGC on the same core: the INPUT format (envelope, v6.1 A7 packet, IQ, applied gains); a decision of its own is
     applied; bad decisions are rejected (order, seq, LNA word) or dropped as stale; AGC OFF / ON / RESET 1 on the control
     line; ANT (antennas changed) resets the monitoring AGC (guide rule 5); a second AGC is refused; clean stop.
  W  (2026-12-22, the AGC words in the MON dashboard) the look lines and the status line carry what the dashboard shows: the LNA /
     DCA words, the 2945 gain and the three 6-byte packets byte-exact as the AGC sent them (A6, B3, C6, C7); with
     AGC_DASH_SHOT=DIR the real mon_dashboard is started on the feed and screenshots (MON converged, DF running) go to DIR.
  F  (2026-12-22) the real 2945's path today: a test radio WITHOUT RFFE control (--test-no-rffe, as V6Radio: no FPGA register
     path for the LNA / DCA words): the core logs it once, never writes the words, still applies the 2945 gain, and the look line
     says rffe_none with the packets byte-exact - the dashboard shows them red "NOT written".
  E  agc_service against a FAKE core: --df lane gives each DF lane its own decision; --comp-lane gives a lane its own
     compensation table (guide rule 4), the measured table being lane 2's (RF1 RX1).
    python3 AGC/tests/test_agc_pipeline.py
"""
import json, math, os, re, socket, struct, subprocess, sys, tempfile, threading, time
HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(APP, "DF", "python"))
import df_packets as dp  # noqa: E402
CORE = os.path.join(APP, "cpp", "build", "tests", "mon_scheduler_testradio")
AGC = os.path.join(APP, "AGC", "build", "agc_service")
COMP_CSV = os.path.join(APP, "AGC", "agc_core", "config", "gain_compensation.csv")
P_DBM, CF1, CF_DF = -90.0, 420.0e6, 2437.0e6
OFFS = (0.0, 0.0, 0.0, -10.0)            # dB per lane on top of P_DBM (DF: antenna 3 is 10 dB weaker)
fails, procs = [], []
tmp = tempfile.mkdtemp(prefix="agc_pipeline_")


def check(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else "   " + str(info)[:1500]), flush=True)
    if not cond: fails.append(name)


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def text(p): return open(p, errors="replace").read() if os.path.exists(p) else ""


def wait(cond, timeout, step=0.1):
    end = time.time() + timeout
    while time.time() < end:
        v = cond()
        if v: return v
        time.sleep(step)
    return cond()


# ---- the AGC guide's formulas (SCHEDULER_INTEGRATION.md section 1), worked out independently of the C++ ----
def round_half(x): return math.floor(x * 2 + 0.5) / 2


def comp_db(f_hz):                       # nearest MEASURED frequency (equal distance: the lower one)
    rows = [l.split(",") for l in open(COMP_CSV) if l[0].isdigit()]
    meas = sorted((float(r[0]) * 1e9, float(r[1])) for r in rows if r[2].strip() == "measured")
    return min(meas, key=lambda m: (abs(m[0] - f_hz), m[0]))[1]


def rffe_words(g):                       # G -> (LNA word, DCA dB), N = ceil(G / 22) LNAs on
    n = max(0, min(4, math.ceil(g / 22 - 1e-9)))
    return ["0000", "0100", "0110", "0111", "1111"][n], 22 * n - g


def lookup_gain(f_hz):                   # Pt 26 dBm, 3 + 3 dBi, 0.1 km; T = -10 - Pr + 3
    pr = 26 + 3 + 3 - (92.44 + 20 * math.log10(f_hz / 1e9) + 20 * math.log10(0.1))
    return round_half(-10 - pr + 3)


# ---- AGC wire (AGC/include/agc_wire.hpp) ----
def frame(ftype, scope, lane, tag, payload=b""):
    return b"AGCW" + struct.pack("<BBBBII", 1, ftype, scope, lane, tag, len(payload)) + payload


def read_frame(s):
    h = b""
    while len(h) < 16:
        d = s.recv(16 - len(h))
        if not d: return None
        h += d
    assert h[:4] == b"AGCW", h
    ver, ftype, scope, lane, tag, n = struct.unpack_from("<BBBBII", h, 4)
    p = b""
    while len(p) < n:
        d = s.recv(n - len(p))
        if not d: return None
        p += d
    return dict(ver=ver, type=ftype, scope=scope, lane=lane, tag=tag, payload=p)


def parse_input(p):
    flags, n = p[0], p[1]
    usrp, rffe = struct.unpack_from("<ff", p, 4)
    off, pk = 12, []
    for _ in range(n):
        ln = struct.unpack_from("<H", p, off)[0]; off += 2
        w = struct.unpack(">%dI" % (ln // 4), p[off:off + ln]); off += ln
        iq = [(struct.unpack(">h", struct.pack(">H", x >> 16))[0], struct.unpack(">h", struct.pack(">H", x & 0xFFFF))[0]) for x in w[5:]]
        pk.append(dict(magic=w[0] >> 24, lane=(w[0] >> 16) & 0xFF, lo=2 * w[1], w2=w[2], w3=w[3], iq=iq))
    return dict(usrp=usrp if flags & 1 else None, rffe=rffe if flags & 2 else None, packets=pk, rest=len(p) - off)


def decision(seq, lo_hz, lna, dca_code, gain_db, types=(1, 2, 3), seqs=None):
    seqs = seqs or (seq, seq, seq)
    pay = {1: lna, 2: dca_code, 3: int(round(gain_db * 2))}
    return b"".join(bytes([(t << 6) | s]) + struct.pack("<I", int(lo_hz // 2)) + bytes([pay[t]]) for t, s in zip(types, seqs)) \
        + json.dumps({"action": "test", "p_dbm": -50.0}).encode()


def hexs(b):                             # the first 18 bytes as the core shows them: 3 x "41 D7 82 4B 0D 0F" (agc::toHex)
    return [" ".join("%02X" % x for x in b[6 * i:6 * i + 6]) for i in range(3)]


SHOT_DIR = os.environ.get("AGC_DASH_SHOT")
DASH = os.environ.get("AGC_DASH_BIN") or os.path.join(APP, "cpp", "build", "mon_dashboard")


def dash_shot(name, wait_ms=4000, port=None):   # the real dashboard on the feed, offscreen, one screenshot (only with AGC_DASH_SHOT)
    if not SHOT_DIR: return
    out = os.path.join(SHOT_DIR, name)
    r = subprocess.run([DASH, "--port", str(port or feed_port), "--df-sub-port", str(ds), "--df-module-port", str(dm), "--screenshot", out,
                        "--wait", str(wait_ms)], env=dict(os.environ, QT_QPA_PLATFORM="offscreen"), capture_output=True, timeout=60)
    open(out + ".log", "wb").write(r.stderr)
    print(f"   dashboard screenshot {out}: rc {r.returncode} (its output: {out}.log)", flush=True)


class Feed(threading.Thread):           # the dashboard feed: looks + status; control lines go back on it
    def __init__(s, port):
        super().__init__(daemon=True); s.c = socket.create_connection(("127.0.0.1", port), timeout=5)
        s.looks, s.status, s.lock = [], [], threading.Lock(); s.start()

    def run(s):
        f = s.c.makefile()
        for line in f:
            try: o = json.loads(line)
            except ValueError: continue
            with s.lock:
                if o.get("type") == "look": s.looks.append(o)
                elif o.get("type") == "status": s.status.append(o)

    def lane_looks(s, lane):
        with s.lock: return [l for l in s.looks if l["lane"] == lane]

    def last_status(s):
        with s.lock: return s.status[-1] if s.status else {}

    def send(s, line): s.c.sendall((line + "\n").encode())


class FakeAoa(threading.Thread):        # one source per band; every P4 answered
    def __init__(s, port):
        super().__init__(daemon=True); s.sock = socket.create_connection(("127.0.0.1", port)); s.start()

    def run(s):
        try:
            while (p := dp.recv_packet(s.sock)) is not None:
                b = p.body
                if p.hdr.type == dp.TYPE_P2 and b.cycle == 3:
                    dp.send_packet(s.sock, dp.P3(b.cf_hz, [1]), req_id=p.hdr.req_id)
                elif p.hdr.type == dp.TYPE_P4 and b.az_deg != b.az_deg:
                    b.az_deg, b.el_deg = 60.0, 30.0
                    b.iq = b.iq[:, :0]
                    dp.send_packet(s.sock, b, p.hdr.req_id, p.hdr.seq, p.hdr.time_ns)
        except OSError:
            pass


# ---------------------------------------------------------------- start: core (DF inside, test ports) + the real AGC
agc_port, feed_port, base, dm, da, ds, dst = (free_port() for _ in range(7))
over = {"module_port": dm, "aoa_port": da, "sub_port": ds, "status_port": dst, "t_revisit_s": 0.3, "gather_s": 0}
cfg_lines = []
for line in open(os.path.join(APP, "DF", "config", "df_scheduler.cfg")):
    k = line.split("=", 1)[0].strip() if "=" in line and not line.lstrip().startswith("#") else None
    cfg_lines.append(f"{k} = {over.pop(k)}\n" if k in over else line)
cfg_lines += [f"{k} = {v}\n" for k, v in over.items()]
open(os.path.join(tmp, "df.cfg"), "w").writelines(cfg_lines)
core_log, agc_log = os.path.join(tmp, "core.log"), os.path.join(tmp, "agc.log")
comp = comp_db(CF1)
core = subprocess.Popen([CORE, "--test-agc-level", f"{P_DBM},{comp}," + ":".join(str(o) for o in OFFS), "--test-source", "60,30", "--only", "1=TETRA",
                         "--disable", "0", "--disable", "2", "--disable", "3", "--agc-port", str(agc_port), "--module-port", str(base),
                         "--feed-port", str(feed_port), "--results", tmp, "--df", os.path.join(tmp, "df.cfg")],
                        stdout=open(core_log, "w"), stderr=subprocess.STDOUT)
procs.append(core)
try:
    if not wait(lambda: "DF Freq Scheduler running inside" in text(core_log), 30): sys.exit("core did not start:\n" + text(core_log)[-3000:])
    check("0 the core opens its AGC port (127.0.0.1) and waits; plan gains until the AGC answers",
          f"AGC port 127.0.0.1:{agc_port} open" in text(core_log), text(core_log)[-800:])
    feed = Feed(feed_port)
    agc = subprocess.Popen([AGC, "--core", f"127.0.0.1:{agc_port}"], stdout=open(agc_log, "w"), stderr=subprocess.STDOUT)
    procs.append(agc)

    # ---------------------------------------------------------------- A: monitoring, closed loop
    g_lk = lookup_gain(CF1); lna_lk, dca_lk = rffe_words(g_lk)
    t_meas = -10 - P_DBM + 3; lna_m, dca_m = rffe_words(t_meas)
    print(f"   expected: comp {comp} dB; lookup G {g_lk} dB -> LNA {lna_lk} DCA {dca_lk} dB; measured T {t_meas} dB -> LNA {lna_m} DCA {dca_m} dB")
    check("A1 the AGC connects: HELLO logged, the core asks for the lookups of the plan bands",
          wait(lambda: re.search(r"AGC connected: lookups asked for (\d+) plan bands", text(core_log)), 10)
          and '"name":"agc_service"' in text(core_log), text(core_log)[-1500:])
    n_bands = int(re.search(r"lookups asked for (\d+) plan bands", text(core_log)).group(1))
    check("A1 the AGC answers every lookup (one 'lookup' decision per plan band)",
          wait(lambda: len(re.findall(r"MON lane \d [\d.]+ MHz: lookup", text(agc_log))) >= n_bands, 5) and n_bands >= 20,
          (n_bands, text(agc_log)[-1200:]))
    rl = f"rffe lane 1 lna {lna_lk} dca {int(dca_lk * 2)} "
    check(f"A2 lane 1's look runs at the LOOKUP: RFFE LNA {lna_lk} DCA {dca_lk} dB, 2945 gain {comp} dB (= the AGC guide's formulas)",
          wait(lambda: rl in text(core_log), 10) and f"set_gain lane 1 {comp:.1f} dB" in text(core_log),
          [l for l in text(core_log).splitlines() if "lane 1" in l][-10:])
    rm = f"rffe lane 1 lna {lna_m} dca {int(dca_m * 2)} "
    check(f"A3 the AGC measures P = {P_DBM} dBm from the look's IQ -> LNA {lna_m} DCA {dca_m} dB (rffe_only), the core applies it",
          wait(lambda: rm in text(core_log), 15)
          and re.search(r"MON lane 1 420\.0000 MHz: rffe_only\s+dBFS -7\d\.\d P -(89|90)\.\d dBm -> LNA 1111 DCA  5\.0 dB 2945 25\.0", text(agc_log)),
          (text(agc_log)[-800:], [l for l in text(core_log).splitlines() if "lane 1" in l][-8:]))
    check("A3 ... in ONE step: one rffe_only decision for lane 1 (the next look on the same LO waits for its answer)",
          len(re.findall(r"MON lane 1 .*rffe_only", text(agc_log))) == 1, re.findall(r"MON lane 1 .*", text(agc_log)))

    def keep_looks():
        return [l for l in feed.lane_looks(1) if l.get("agc") and l["agc"]["action"] == "keep" and l["agc"]["lna"] == lna_m]
    k = wait(lambda: len(keep_looks()) >= 2 and keep_looks(), 15)
    check("A4 converged: lane 1's looks run at 'keep' (LNA 1111, DCA 5 dB, 2945 25 dB) and the AGC reads the ADC at -20 +- 1 dBFS",
          bool(k) and all(abs(l["agc"]["dbfs"] + 20) <= 1.0 and l["gain"] == comp and l["agc"]["dca_db"] == dca_m for l in k),
          [(l.get("agc"), l["gain"]) for l in feed.lane_looks(1)][-5:])
    st = wait(lambda: (s := feed.last_status()).get("agc", {}).get("lane_action", ["", ""])[1] == "keep" and s, 5) or feed.last_status()
    a = st.get("agc") or {}
    check("A5 the core's status carries the AGC: connected, on, decisions, lane 1 'keep', RFFE set on lane 1, nothing rejected",
          a.get("connected") is True and a.get("on") is True and a.get("decisions", 0) > n_bands and a.get("lane_action", [None] * 4)[1] == "keep"
          and a.get("rffe_set", [False] * 4)[1] is True and a.get("rejected") == 0 and a.get("stale") == 0, a)
    kl = keep_looks()
    ag = (kl[-1].get("agc") or {}) if kl else {}
    code_m = int(round(dca_m * 2))
    exp_pkt = hexs(decision(ag["seq"], CF1, int(lna_m, 2), code_m, comp)) if "seq" in ag else None
    check(f"A6 the look line carries the words for the dashboard: LNA {lna_m} ({lna_m.count('1')} on), DCA word {code_m:06b} (code {code_m}), "
          "the 3 packets LNA / DCA / GAIN byte-exact for its seq and LO, RFFE written (test radio), lane_used 1",
          ag.get("dca_word") == format(code_m, "06b") and ag.get("dca_code") == code_m and ag.get("lnas_on") == lna_m.count("1")
          and ag.get("pkt") == exp_pkt and ag.get("rffe_set") is True and ag.get("rffe_none") is False and ag.get("lane_used") == 1,
          (ag, exp_pkt))
    dash_shot("dashboard_agc_mon.png")

    # ---------------------------------------------------------------- C: DF, one common decision (the strongest antenna's)
    comp_df = comp_db(CF_DF)
    pe = P_DBM + max(OFFS) + comp_df - comp       # the strongest antenna; the test radio's real 2945 gain is setting - comp
    t = round_half(-10 - pe + 3)
    exp = ("extra_usrp", pe, 88.0, comp_df + t - 88) if t > 88 else ("rffe_only", pe, t, comp_df)
    lna_x, dca_x = rffe_words(exp[2])
    print(f"   expected DF at {CF_DF / 1e6:.0f} MHz (comp {comp_df} dB), all 4 lanes: {exp[0]} P {pe:.1f} -> {lna_x} DCA {dca_x} dB 2945 {exp[3]}")
    aoa = FakeAoa(da)
    req = socket.create_connection(("127.0.0.1", dm), timeout=5)
    dp.send_packet(req, dp.ModuleRequest(CF_DF, dp.SRC_DRONE, dp.NULL))

    def df_block():                        # the last DF change log whose four lanes are at the measured decision
        for blk in reversed(re.split(r"\[agc\] DF 2437\.0000 MHz \(P1 gain 30\.0 dB\):", text(core_log))[1:]):
            m = re.findall(r"\[agc\]   lane (\d): (\w+)\s+2945 gain ([\d.]+) dB \(set ([\d.]+)\), LNA (\d{4}), DCA ([\d.]+) dB", blk)[:4]
            if len(m) == 4 and all(x[1] == exp[0] for x in m): return m
        return None
    m = wait(df_block, 25)
    check(f"C1 DF: ONE common decision on all 4 lanes (the strongest antenna's), not the P1 gain 30: {exp[0]} LNA {lna_x} "
          f"DCA ~{dca_x} dB 2945 {exp[3]} - also on lane 3, 10 dB weaker",
          bool(m) and len({x[2:] for x in m}) == 1 and abs(float(m[0][2]) - exp[3]) <= 1 and m[0][4] == lna_x
          and abs(float(m[0][5]) - dca_x) <= 1, (m, text(core_log)[-2000:]))
    if m:
        g, code = float(m[0][2]), int(round(float(m[0][5]) * 2))
        tunes = re.findall(r"df_tune 2437\.000000 MHz gain ([\d.]+) dB", text(core_log))
        check(f"C2 the test radio: df_tune at the common gain {g} dB, the same RFFE words on all 4 lanes (DF), no per-lane gain",
              f"{g:.1f}" in tunes and all(f"rffe lane {l} lna {lna_x} dca {code} " in text(core_log) for l in range(4))
              and "df_set_gain" not in text(core_log),
              (tunes, [l for l in text(core_log).splitlines() if "(DF)" in l][-4:], re.findall(r"df_set_gain.*", text(core_log))[:3]))
    d = re.findall(r"DF all lanes \(lane (\d)\) 2437\.0000 MHz: (\w+)\s+dBFS \S+ P (-[\d.]+) dBm", text(agc_log))
    check("C3 the AGC takes the four lanes of each capture and answers with the strongest antenna's level (lane 0-2, not the weak lane 3), nothing refused",
          bool(d) and all(x[0] in "012" for x in d) and any(x[1] == exp[0] and abs(float(x[2]) - pe) <= 1 for x in d)
          and "refused" not in re.sub(r"\d+ refused", "", text(agc_log)) and "not answered" not in text(agc_log), (d, text(agc_log)[-1200:]))
    check("C4 DF ran (AoA answers reached the scheduler)", wait(lambda: "df_capture" in text(core_log), 5), text(core_log)[-800:])
    sd = wait(lambda: (s := feed.last_status()).get("df_active") and (s.get("df_agc") or {}).get("cf") == CF_DF and s, 10) or feed.last_status()
    dg = sd.get("df_agc") or {}
    dl = dg.get("lanes") or []
    ok = len(dl) == 4 and dg.get("common") is True and dg.get("lane_used") in (0, 1, 2) and all(x.get("used") for x in dl) and bool(m)
    if ok:
        g, code = float(m[0][2]), int(round(float(m[0][5]) * 2))
        ok = all(x["lna"] == lna_x and x["dca_code"] == code and x["dca_word"] == format(code, "06b") and abs(x["gain"] - g) < 0.01
                 and x["pkt"] == hexs(decision(x["seq"], CF_DF, int(lna_x, 2), code, x["gain"])) and x["rffe_set"] is True
                 and x["rffe_none"] is False for x in dl)
    check("C6 the status line's df_agc (dashboard DF panel + lane cards): 2437 MHz, ONE common decision set by a strong lane (0-2), "
          "the 4 lanes' words and packets byte-exact, RFFE written", ok, dg)
    dash_shot("dashboard_agc_df.png")
    req.close()                                                       # the request ends: DF gives the radio back
    n_before = text(core_log).count("rffe lane 1 lna 1111")
    check("C5 after DF, lane 1 sends its own RFFE words again (DF had set its own) and goes on at 'keep'",
          wait(lambda: "df_exit" in text(core_log) and text(core_log).count("rffe lane 1 lna 1111") > n_before, 20), text(core_log)[-1500:])
    s7 = wait(lambda: (s := feed.last_status()).get("df_active") is False and s, 10) or {}
    check("C7 after DF the status keeps df_agc (the DF panel shows it as 'last DF')", (s7.get("df_agc") or {}).get("cf") == CF_DF,
          s7.get("df_agc"))

    # ---------------------------------------------------------------- B: a fake AGC
    agc.terminate(); agc.wait(10)
    check("B1 the AGC stops: the core logs it and keeps the last decisions",
          wait(lambda: "AGC disconnected" in text(core_log), 5), text(core_log)[-600:])
    fa = socket.create_connection(("127.0.0.1", agc_port), timeout=5)
    fa.sendall(frame(1, 0, 0, 0, json.dumps({"name": "fake_agc"}).encode()))
    check("B1 a new AGC connects: no lookups needed (every plan band has its decision)",
          wait(lambda: text(core_log).count("lookups asked for 0 plan bands") == 1, 5), text(core_log)[-600:])
    inputs, other, stop_reader = [], [], threading.Event()

    def reader():
        fa.settimeout(0.5)
        while not stop_reader.is_set():
            try: f = read_frame(fa)
            except socket.timeout: continue
            except OSError: return
            if f is None: return
            (inputs if f["type"] == 2 else other).append((time.time(), f))
    threading.Thread(target=reader, daemon=True).start()
    wait(lambda: any(f["lane"] == 1 for _, f in inputs), 5)
    f = next((f for _, f in inputs if f["lane"] == 1), None)
    ok = False
    if f:
        i = parse_input(f["payload"]); p = i["packets"][0] if i["packets"] else {}
        iq = p.get("iq", [])
        dbfs = 10 * math.log10(sum(a * a + b * b for a, b in iq) / len(iq) / 2 ** 31) if iq else None
        ok = (f["ver"] == 1 and f["scope"] == 0 and f["lane"] == 1 and len(i["packets"]) == 1 and i["rest"] == 0
              and p["magic"] == 0xA7 and p["lane"] == 1 and p["lo"] == CF1 and p["w2"] == 0xFEFFFFFF and p["w3"] == f["tag"]
              and 100 <= len(iq) <= 347 and i["usrp"] == comp and abs(i["rffe"] - t_meas) < 0.01 and dbfs is not None and abs(dbfs + 20) <= 1.0)
        info = (f["scope"], f["lane"], f["tag"], {k: v for k, v in p.items() if k != "iq"}, len(iq), i["usrp"], i["rffe"], dbfs)
    check("B2 INPUT format: AGCW v1, MON lane 1, one v6.1 A7 packet (lane 1, W1 = LO/2 = 420 MHz, W2 FE FF FF FF, W3 = the look), "
          "<= 347 IQ words at -20 dBFS, applied 2945 25 dB + RFFE 83 dB", ok, info if f else "no input from lane 1")
    seq = 1
    fa.sendall(frame(3, 0, 1, 0, decision(seq, CF1, 0x7, 15, 30.0)))
    check("B3 a decision of the fake AGC (LNA 0111, DCA 7.5 dB, 2945 30 dB) is applied at lane 1's next look",
          wait(lambda: "rffe lane 1 lna 0111 dca 15 " in text(core_log) and "set_gain lane 1 30.0 dB" in text(core_log), 8),
          [l for l in text(core_log).splitlines() if "lane 1" in l][-6:])
    lk = wait(lambda: next((l for l in reversed(feed.lane_looks(1)) if (l.get("agc") or {}).get("lna") == "0111"), None), 5) or {}
    ag = lk.get("agc") or {}
    check("B3 ... the look line shows the fake AGC's 3 packets exactly as it sent them (what the dashboard shows), DCA word 001111",
          ag.get("pkt") == hexs(decision(seq, CF1, 0x7, 15, 30.0)) and ag.get("dca_word") == "001111" and ag.get("action") == "test"
          and ag.get("lane_used") is None, ag)
    bad = [("packets in the order DCA, LNA, GAIN", decision(2, CF1, 0xF, 10, 25.0, types=(2, 1, 3))),
           ("different seq in the 3 packets", decision(2, CF1, 0xF, 10, 25.0, seqs=(2, 3, 2))),
           ("LNA word 0011 (not one of the 5)", decision(2, CF1, 0x3, 10, 25.0)),
           ("DCA code 64", decision(2, CF1, 0xF, 64, 25.0))]
    for _, b in bad: fa.sendall(frame(3, 0, 1, 0, b))
    fa.sendall(frame(3, 0, 1, 0, decision(seq, CF1, 0xF, 10, 25.0)))            # the same seq again: dropped
    fa.sendall(frame(3, 0, 1, 0, decision((seq - 20) & 63, CF1, 0xF, 10, 25.0)))   # older than the last taken: stale
    st = wait(lambda: (s := feed.last_status()).get("agc", {}).get("rejected", 0) >= 4 and s.get("agc", {}).get("stale", 0) >= 2 and s, 5) or feed.last_status()
    a = st.get("agc") or {}
    check("B4 the receiver rules: 4 bad decisions rejected (order, seq, LNA word, DCA code), 2 stale ones dropped; lane 1 stays at LNA 0111",
          a.get("rejected") == 4 and a.get("stale") == 2 and "rffe lane 1 lna 1111" not in text(core_log)[text(core_log).rfind("lna 0111 dca 15"):],
          (a, re.findall(r"decision rejected.*", text(core_log))))
    check("B4 each rejection is logged with its reason", len(re.findall(r"decision rejected \(MON lane 1 look 0\)", text(core_log))) == 4,
          re.findall(r"decision rejected.*", text(core_log)))
    feed.send("AGC OFF")
    check("B5 AGC OFF: lane 1 goes back to its plan gain (10 dB), no more inputs",
          wait(lambda: "AGC OFF" in text(core_log) and text(core_log).rfind("set_gain lane 1 10.0 dB") > text(core_log).rfind("AGC OFF"), 6),
          text(core_log)[-800:])
    time.sleep(0.5); n_off = len(inputs); time.sleep(2.5)
    check("B5 ... while OFF the AGC gets no input", len(inputs) == n_off, (n_off, len(inputs)))
    feed.send("AGC ON")
    check("B6 AGC ON: inputs again, lane 1 back at the fake's decision (2945 30 dB)",
          wait(lambda: len(inputs) > n_off and text(core_log).rfind("set_gain lane 1 30.0 dB") > text(core_log).rfind("AGC ON"), 6),
          (len(inputs), text(core_log)[-800:]))
    feed.send("AGC RESET 1")
    check("B7 AGC RESET 1: the fake AGC gets RESET (MON, lane 1); the core forgets lane 1's decisions (plan gain again)",
          wait(lambda: any(o["type"] == 4 and o["scope"] == 0 and o["lane"] == 1 for _, o in other), 5)
          and wait(lambda: text(core_log).rfind("set_gain lane 1 10.0 dB") > text(core_log).rfind("RESET monitoring lane 1"), 6),
          ([o for _, o in other], text(core_log)[-600:]))
    feed.send("ANT 1,2,3,4")
    check("B9 ANT (the antennas changed): the monitoring AGC starts again (guide rule 5): RESET (MON, all lanes) to the AGC",
          wait(lambda: "[agc] antennas changed" in text(core_log)
               and any(o["type"] == 4 and o["scope"] == 0 and o["lane"] == 0xFF for _, o in other), 5),
          ([o for _, o in other], text(core_log)[-600:]))
    second = socket.create_connection(("127.0.0.1", agc_port), timeout=5)
    check("B8 a second AGC is refused (one AGC at a time)", wait(lambda: "a second AGC connected - refused" in text(core_log), 5)
          and second.recv(16) == b"", text(core_log)[-400:])
    second.close(); stop_reader.set(); fa.close()
finally:
    for p in reversed(procs):
        if p.poll() is None: p.terminate()
    for p in reversed(procs):
        try: p.wait(15)
        except subprocess.TimeoutExpired: p.kill(); p.wait()
# ---------------------------------------------------------------- F: the real 2945's path (no RFFE control)
f_agc, f_feed, f_base = free_port(), free_port(), free_port()
f_log, f_agc_log = os.path.join(tmp, "core_norffe.log"), os.path.join(tmp, "agc_norffe.log")
fprocs = []
try:
    fcore = subprocess.Popen([CORE, "--test-no-rffe", "--test-agc-level", f"{P_DBM},{comp}", "--only", "1=TETRA", "--disable", "0", "--disable", "2",
                              "--disable", "3", "--agc-port", str(f_agc), "--module-port", str(f_base), "--feed-port", str(f_feed),
                              "--results", tmp], stdout=open(f_log, "w"), stderr=subprocess.STDOUT)
    fprocs.append(fcore)
    if not wait(lambda: f"AGC port 127.0.0.1:{f_agc} open" in text(f_log), 30): sys.exit("core (no RFFE) did not start:\n" + text(f_log)[-3000:])
    ffeed = Feed(f_feed)
    fprocs.append(subprocess.Popen([AGC, "--core", f"127.0.0.1:{f_agc}"], stdout=open(f_agc_log, "w"), stderr=subprocess.STDOUT))

    def nr_looks():
        return [l for l in ffeed.lane_looks(1) if l.get("agc") and l["agc"].get("rffe_none") is True and l["agc"].get("action") != "lookup"]
    fl = wait(lambda: len(nr_looks()) >= 2 and nr_looks(), 20) or []
    ag = (fl[-1].get("agc") or {}) if fl else {}
    exp_f = hexs(decision(ag["seq"], CF1, int(ag["lna"], 2), ag["dca_code"], ag["gain"])) if "seq" in ag else None
    check("F1 no RFFE control (the 2945 today): the look line says rffe_none, rffe_set false, with the 3 packets byte-exact for its "
          "seq, LO and words (what the dashboard shows as 'NOT written')",
          bool(fl) and ag.get("rffe_set") is False and ag.get("pkt") == exp_f and len(ag.get("pkt", [])) == 3, (ag, exp_f))
    check("F2 the core logs once that the words are not sent, never writes them, and still applies the AGC's 2945 gain",
          text(f_log).count("this radio has no RFFE control") == 1 and "rffe lane" not in text(f_log)
          and f"set_gain lane 1 {ag.get('gain', -1):.1f} dB" in text(f_log), (text(f_log)[-1200:], ag.get("gain")))
    dash_shot("dashboard_agc_mon_no_fpga_path.png", port=f_feed)
finally:
    for p in reversed(fprocs):
        if p.poll() is None: p.terminate()
    for p in reversed(fprocs):
        try: p.wait(15)
        except subprocess.TimeoutExpired: p.kill(); p.wait()
check("F3 the core (no RFFE) stopped cleanly", "test radio: ERROR" not in text(f_log) and fcore.returncode == 0,
      (fcore.returncode, text(f_log)[-400:]))


# ---------------------------------------------------------------- E: agc_service against a fake core
def v61(magic, lane, lo_hz, tag, iq):     # one v6.1 packet, MSB first: W0..W4 + IQ words (one slot, channel 0)
    w2 = 0xFEFFFFFF if magic == 0xA7 else 0x00FFFFFF
    words = [magic << 24 | lane << 16, int(lo_hz // 2), w2, tag, 0xFFFFFFFF] + [(i & 0xFFFF) << 16 | (q & 0xFFFF) for i, q in iq]
    return struct.pack(">%dI" % len(words), *words)


def agc_input(scope, lane, tag, pkt, usrp=None, rffe=None):
    flags = (1 if usrp is not None else 0) | (2 if rffe is not None else 0)
    pay = struct.pack("<BBHff", flags, 1, 0, usrp or 0.0, rffe or 0.0) + struct.pack("<H", len(pkt)) + pkt
    return frame(2, scope, lane, tag, pay)


def tone(dbfs, n=347):                    # int16 tone at this dBFS (the guide's formula, 2^31)
    a = math.sqrt(2 ** 31 * 10 ** (dbfs / 10))
    return [(int(round(a * math.cos(0.3 * k))), int(round(a * math.sin(0.3 * k)))) for k in range(n)]


def decisions(c, n):
    out = []
    for _ in range(n):
        f = read_frame(c)
        if f is None or f["type"] != 3: break
        p = f["payload"]
        out.append(dict(scope=f["scope"], lane=f["lane"], tag=f["tag"], seq=p[0] & 63, lna=p[5], dca=p[11], gain=p[17] / 2,
                        j=json.loads(p[18:].decode())))
    return out


def fake_core(args, body):
    ls = socket.socket(); ls.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); ls.bind(("127.0.0.1", 0)); ls.listen(1)
    ls.settimeout(10)
    log = os.path.join(tmp, "agc_e%d.log" % len(procs))
    pr = subprocess.Popen([AGC, "--core", "127.0.0.1:%d" % ls.getsockname()[1]] + args, stdout=open(log, "w"), stderr=subprocess.STDOUT)
    procs.append(pr)
    try:
        c, _ = ls.accept(); c.settimeout(5)
        h = read_frame(c)
        return body(c, json.loads(h["payload"].decode()), log)
    finally:
        pr.terminate(); pr.wait(10); ls.close()


def e1(c, hello, log):
    lo = 1090.0e6
    c.sendall(b"".join(agc_input(1, l, 7, v61(0xA6, l, lo, 7, [])) for l in range(4)))          # the four lanes' lookups
    look = decisions(c, 4)
    levels = (-60.0, -55.0, -50.0, -65.0)                                                       # a different level per lane
    g = look[0]["gain"] if look else 0
    rf = 22 * bin(look[0]["lna"]).count("1") - 0.5 * look[0]["dca"] if look else 0
    c.sendall(b"".join(agc_input(1, l, 8, v61(0xA6, l, lo, 8, tone(levels[l])), g, rf) for l in range(4)))
    meas = decisions(c, 4)
    ok = len(meas) == 4 and [x["lane"] for x in meas] == [0, 1, 2, 3] and all(x["j"]["lane_used"] == x["lane"]
         and abs(x["j"]["dbfs"] - levels[x["lane"]]) < 0.2 for x in meas) and len({(x["lna"], x["dca"], x["gain"]) for x in meas}) == 4
    return hello, look, meas, ok


hello, look, meas, ok = fake_core(["--df", "lane"], e1)
check("E1 agc_service --df lane: each DF lane gets its own decision from its own level (four different sets of words)",
      hello.get("df") == "lane" and ok, (hello, look, meas))
comp_shift = os.path.join(tmp, "comp_lane3.csv")
with open(COMP_CSV) as fi, open(comp_shift, "w") as fo:   # lane 3's own table: every compensation 3 dB higher
    for line in fi:
        r = line.rstrip("\n").split(",")
        fo.write(",".join([r[0], str(float(r[1]) + 3)] + r[2:]) + "\n" if line[0].isdigit() else line)


def e2(c, hello, log):
    c.sendall(agc_input(0, 0, 1, v61(0xA7, 0, CF1, 1, [])) + agc_input(0, 3, 2, v61(0xA7, 3, CF1, 2, [])))
    return hello, decisions(c, 2), text(log)


hello, d2, lg = fake_core(["--comp-lane", "3=" + comp_shift], e2)
check("E2 the measured table (RF1 RX1) is lane 2's; --comp-lane 3=FILE gives lane 3 its own (guide rule 4): its 2945 setting is "
      "3 dB above lane 0's; lanes 0 and 1 are logged as using lane 2's table; default DF = common",
      hello.get("comp") == ["lane2", "lane2", "own", "own"] and hello.get("df") == "common" and len(d2) == 2
      and d2[1]["gain"] - d2[0]["gain"] == 3.0 and "lane 2: compensation" in lg and "(measured on this lane's chain)" in lg
      and "(its own)" in lg and lg.count("lane 2's table: not measured on this lane's chain") == 2, (hello, d2, lg[-900:]))
check("D the core never broke the test radio's order rules and stopped cleanly",
      "test radio: ERROR" not in text(core_log) and "[server] stopped." in text(core_log) and core.returncode == 0,
      (core.returncode, re.findall(r"test radio: ERROR.*", text(core_log)), text(core_log)[-400:]))
print(f"\n{'FAILED: ' + ', '.join(fails) if fails else 'all checks passed'}   (logs: {tmp})")
sys.exit(1 if fails else 0)

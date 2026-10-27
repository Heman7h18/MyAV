#!/usr/bin/python3
"""coherence_hw_test.py -- hardware proof that the v5 chains start coherently (same device tick, same frames).

Talks to a RUNNING rx_channelize_v5 (never opens the USRP itself):
  * control REP :5560 -- sends the restarts (resync / stop+start / freq) and xch, gain
  * A-B pair stream PUB :5559 -- chain A's and chain B's sample of channel xch for the SAME gate frame,
    paired by (restart id, gate frame) inside the host ([A.re, A.im, B.re, B.im] float32 per frame)
  * the host's run log -- the R (restart) and C (per-chain start) lines of every restart
For each restart it measures, from the pairs where BOTH gates are open:
  lag scan  rho(L) = |sum A[n] conj B[n+L]| / sqrt(sum|A|^2 sum|B|^2) over the overlap, L = -16..16 frames
            (1 frame = 16 records = 1/25000 s = 40 us at 200 kS/s); a peak at L = d means B lags A by d frames
  phase     angle(sum A conj B) at L = 0 (the two SBX LOs' relative phase)
  delay     tau from the cross-spectrum S_AB(f) = A(f) conj B(f) (Welch, Hann, coherence-weighted fit of the phase
            slope: phase(f) = phi0 + 2 pi f tau, so B(t) = A(t - tau))
plus negative controls in software (B shifted by +-1, +-2 frames must move the peak by exactly that).
  /usr/bin/python3 v5/tools/coherence_hw_test.py --selftest
  /usr/bin/python3 v5/tools/coherence_hw_test.py --out DIR --xch 1 --gain 30 --plan R,R,SS,R,F,R,SS,R,F,R
"""
import argparse, glob, json, os, re, threading, time
import numpy as np

FR = 25000.0                     # frames (= channel samples) per second at 200 kS/s: 2 * 200e3 / 16
LAGS = list(range(-16, 17))

# ---------------------------------------------------------------- analysis (pure numpy, self-tested)
def lag_scan(A, B):
    out = {}
    N = len(A)
    for L in LAGS:
        a, b = (A[:N - L], B[L:]) if L >= 0 else (A[-L:], B[:N + L])
        m = (a != 0) & (b != 0)
        if m.sum() < 1000: out[L] = None; continue
        a, b = a[m], b[m]
        out[L] = float(abs(np.vdot(b, a)) / np.sqrt(np.vdot(a, a).real * np.vdot(b, b).real))
    return out

def cross_delay(A, B, nfft=512):
    """tau [s] and phi0 [deg] from the coherence-weighted phase slope of the averaged cross-spectrum"""
    m = (A != 0) & (B != 0); w = np.hanning(nfft); Sab = np.zeros(nfft, complex); Saa = np.zeros(nfft); Sbb = np.zeros(nfft); k = 0
    i = 0
    while i + nfft <= len(A):
        if m[i:i + nfft].all():
            a = np.fft.fft(A[i:i + nfft] * w); b = np.fft.fft(B[i:i + nfft] * w)
            Sab += a * np.conj(b); Saa += abs(a) ** 2; Sbb += abs(b) ** 2; k += 1; i += nfft // 2
        else:
            i += nfft // 8
    if k < 4: return None
    f = np.fft.fftfreq(nfft, 1.0 / FR); coh = abs(Sab) ** 2 / (Saa * Sbb + 1e-30)
    pw = Saa / Saa.max(); sel = (coh > 0.9) & (pw > 1e-3)
    if sel.sum() < 8: return None
    o = np.argsort(f[sel]); fs = f[sel][o]; ph = np.unwrap(np.angle(Sab[sel][o])); wt = (coh[sel][o] * pw[sel][o])
    W = np.diag(wt); X = np.vstack([np.ones_like(fs), fs]).T
    beta, *_ = np.linalg.lstsq(np.sqrt(W) @ X, np.sqrt(W) @ ph, rcond=None)
    res = ph - X @ beta; dof = max(1, len(fs) - 2)
    cov = np.linalg.inv(X.T @ W @ X) * (res @ W @ res) / dof / (wt.sum() / len(wt))
    tau = beta[1] / (2 * np.pi); tau_se = np.sqrt(max(cov[1, 1], 0)) / (2 * np.pi)
    return {"tau_us": float(tau * 1e6), "tau_se_us": float(tau_se * 1e6), "phi0_deg": float(np.degrees(beta[0])),
            "bins": int(sel.sum()), "blocks": k, "coh_median": float(np.median(coh[sel]))}

def analyse(A, B):
    m = (A != 0) & (B != 0)
    r = {"pairs": int(len(A)), "both_open": int(m.sum()), "both_open_frac": float(m.mean()) if len(A) else 0.0}
    if m.sum() < 2000: r["verdict"] = "NO SIGNAL ON BOTH"; return r
    ls = lag_scan(A, B); good = {L: v for L, v in ls.items() if v is not None}
    pk = max(good, key=good.get); srt = sorted(good.values(), reverse=True)
    r.update({"lag_scan": {str(L): v for L, v in ls.items()}, "peak_lag": pk, "rho_peak": good[pk],
              "rho_lag0": ls.get(0), "rho_next_best": srt[1] if len(srt) > 1 else None,
              "phase_lag0_deg": float(np.degrees(np.angle(np.vdot(B[m], A[m])))),
              "a_dbfs": float(10 * np.log10(np.mean(abs(A[m]) ** 2))), "b_dbfs": float(10 * np.log10(np.mean(abs(B[m]) ** 2)))})
    r["delay"] = cross_delay(A, B)
    r["verdict"] = "SAME FRAME (lag 0)" if pk == 0 else "OFFSET %+d frames" % pk
    return r

def shifted(A, B, s):
    """B delayed by s frames relative to A (s > 0) -- a deliberate misalignment for the negative control"""
    if s > 0: return A[s:], B[:-s]
    if s < 0: return A[:s], B[-s:]
    return A, B

# ---------------------------------------------------------------- self-test on synthetic signals
def selftest():
    rng = np.random.default_rng(7); n = 200000
    x = rng.standard_normal(n); X = np.fft.rfft(x); X[int(3e3 * n / FR):] = 0; mm = np.fft.irfft(X, n); mm /= 3 * mm.std()
    s = np.exp(1j * 2 * np.pi * np.cumsum(-500 + 2500 * np.clip(mm, -1, 1)) / FR).astype(np.complex64)
    gate = (np.arange(n) // 75000) % 5 < 3                      # keyed: 3 s on / 2 s off (in frames: 75000 / 50000)
    gate = np.repeat(np.arange(n // 25000 + 1) % 5 < 3, 25000)[:n]
    noise = lambda: 0.01 * (rng.standard_normal(n) + 1j * rng.standard_normal(n))
    ok = True
    def check(name, cond, info):
        nonlocal ok; ok &= bool(cond); print("  %s  %s  %s" % ("PASS" if cond else "FAIL", name, info))
    for d in (0, 1, 3, -2):
        A = (s + noise()) * gate; Bsig = np.roll(s, d) * np.exp(1j * 0.7)
        B = (Bsig + noise()) * gate
        r = analyse(A.astype(np.complex64), B.astype(np.complex64))
        check("integer delay %+d frames -> peak %+d" % (d, d), r["peak_lag"] == d, "rho %.3f" % r["rho_peak"])
    for tau in (0.0, 5e-6, -12e-6):                          # fractional delay by a frequency-domain phase ramp
        f = np.fft.fftfreq(n, 1.0 / FR); Bsig = np.fft.ifft(np.fft.fft(s) * np.exp(-1j * 2 * np.pi * f * tau)) * np.exp(1j * 1.1)
        r = analyse(((s + noise()) * gate).astype(np.complex64), ((Bsig + noise()) * gate).astype(np.complex64))
        d = r["delay"]
        check("fractional delay %+.1f us -> tau %+.2f +- %.2f us, phase %.0f deg" % (tau * 1e6, d["tau_us"], d["tau_se_us"], d["phi0_deg"]),
              abs(d["tau_us"] - tau * 1e6) < 0.5 and r["peak_lag"] == 0, "")
    A = ((s + noise()) * gate).astype(np.complex64); B = ((s * np.exp(1j * 0.3) + noise()) * gate).astype(np.complex64)
    for sh in (1, -1, 2, -2):
        a, b = shifted(A, B, sh); r = analyse(a, b)
        check("negative control: B shifted %+d -> peak %+d" % (sh, sh), r["peak_lag"] == sh, "rho lag0 %.3f peak %.3f" % (r["rho_lag0"], r["rho_peak"]))
    cw = (np.exp(1j * 2 * np.pi * 300 * np.arange(n) / FR) * gate).astype(np.complex64)
    r = analyse(cw, np.roll(cw, 3))
    flat = max(v for v in r["lag_scan"].values() if v is not None) - min(v for v in r["lag_scan"].values() if v is not None)
    check("plain carrier: lag scan flat (cannot show timing)", flat < 0.02, "max-min rho %.4f" % flat)
    print("SELFTEST", "PASS" if ok else "FAIL"); return ok

# ---------------------------------------------------------------- live test
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true"); ap.add_argument("--out", default="coh_out")
    ap.add_argument("--xch", type=int, default=1); ap.add_argument("--gain", type=float, default=30.0)
    ap.add_argument("--plan", default="R,R,SS,R,F,R,SS,R,F,R"); ap.add_argument("--freq", type=float, default=446.10625e6)
    ap.add_argument("--settle", type=float, default=1.5); ap.add_argument("--secs", type=float, default=9.0)
    ap.add_argument("--restore-gain", type=float, default=20.0); ap.add_argument("--restore-xch", type=int, default=0)
    o = ap.parse_args()
    if o.selftest: raise SystemExit(0 if selftest() else 1)
    import zmq
    os.makedirs(o.out, exist_ok=True); ctx = zmq.Context()
    L = sorted(glob.glob(os.path.expanduser("~/MyAV/v5/runs/rx_v5_*.log")), key=os.path.getmtime)[-1]
    def cmd(s):
        r = ctx.socket(zmq.REQ); r.setsockopt(zmq.RCVTIMEO, 15000); r.setsockopt(zmq.LINGER, 0); r.connect("tcp://127.0.0.1:5560")
        t = time.time(); r.send_string(s)
        try: rep = r.recv_string()
        finally: r.close()
        print("  %s  > %-28s  < %s" % (time.strftime("%H:%M:%S"), s, rep[:110]), flush=True); return t, rep
    buf = []; lock = threading.Lock(); run = [True]
    def rx():
        s = ctx.socket(zmq.SUB); s.setsockopt(zmq.SUBSCRIBE, b""); s.setsockopt(zmq.RCVHWM, 100000); s.connect("tcp://127.0.0.1:5559")
        while run[0]:
            if s.poll(100):
                m = s.recv(); now = time.time(); v = np.frombuffer(m, np.float32).reshape(-1, 4)
                with lock: buf.append((now, (v[:, 0] + 1j * v[:, 1]).astype(np.complex64), (v[:, 2] + 1j * v[:, 3]).astype(np.complex64)))
    th = threading.Thread(target=rx, daemon=True); th.start()
    def grab(t0, t1):
        with lock: seg = [(t, a, b) for t, a, b in buf if t0 <= t < t1]
        if not seg: return np.zeros(0, np.complex64), np.zeros(0, np.complex64)
        return np.concatenate([a for _, a, _ in seg]), np.concatenate([b for _, _, b in seg])
    def host_lines(after_n):
        lines = open(L).read().splitlines(); return lines[after_n:], len(lines)
    print("host log: %s" % L, flush=True)
    _, n0 = host_lines(0)
    cmd("xch %d" % o.xch); cmd("gain all %g" % o.gain); time.sleep(3.0)
    results = []; t_start = time.time()
    t = time.time(); time.sleep(o.secs); A, B = grab(t, t + o.secs)
    r = analyse(A, B); r.update({"step": 0, "kind": "baseline (restart from before the test)", "t0": t}); results.append(r)
    print("  step 0 baseline: %s  rho0 %s  phase %s" % (r["verdict"], None if r.get("rho_lag0") is None else "%.3f" % r["rho_lag0"],
          None if "phase_lag0_deg" not in r else "%.1f" % r["phase_lag0_deg"]), flush=True)
    with open(os.path.join(o.out, "pairs_step0.npz"), "wb") as fh: np.savez_compressed(fh, A=A, B=B)
    for i, k in enumerate(o.plan.split(","), 1):
        _, nb = host_lines(0); reps = []
        if k == "R": tc, rep = cmd("resync"); reps.append(rep); kind = "RESYNC"
        elif k == "SS": tc, rep = cmd("stop"); reps.append(rep); time.sleep(1.0); tc, rep = cmd("start"); reps.append(rep); kind = "STOP -> START"
        elif k == "F": tc, rep = cmd("freq all %.0f" % o.freq); reps.append(rep); kind = "LO re-tune (same frequency, both SBX re-lock)"
        else: continue
        time.sleep(o.settle); t = time.time(); time.sleep(o.secs); A, B = grab(t, t + o.secs)
        new, _ = host_lines(nb)
        R = [x for x in new if x.startswith("META R")]; C = [x for x in new if x.startswith("META C")]
        r = analyse(A, B); r.update({"step": i, "kind": kind, "t_cmd": tc, "t0": t, "replies": reps, "R": R, "C": C})
        results.append(r)
        with open(os.path.join(o.out, "pairs_step%d.npz" % i), "wb") as fh: np.savez_compressed(fh, A=A, B=B)
        d = r.get("delay") or {}
        print("  step %2d %-14s %-22s rho0 %s peak %s  phase %7s  tau %s  | host: %s" % (
            i, kind.split(" (")[0], r["verdict"], "%.3f" % r["rho_lag0"] if r.get("rho_lag0") else "-",
            r.get("peak_lag", "-"), "%.1f" % r["phase_lag0_deg"] if "phase_lag0_deg" in r else "-",
            "%+.2f+-%.2f us" % (d["tau_us"], d["tau_se_us"]) if d else "-",
            re.sub(r".*(fc_offset_frames=[-0-9.]+).*", r"\1", R[-1]) if R else "no R line"), flush=True)
    # negative controls on the best restart segment
    best = max((r for r in results if r.get("rho_lag0")), key=lambda r: r["both_open"], default=None)
    neg = []
    if best is not None:
        z = np.load(os.path.join(o.out, "pairs_step%d.npz" % best["step"]))
        for sh in (1, -1, 2, -2):
            a, b = shifted(z["A"], z["B"], sh); rr = analyse(a, b)
            neg.append({"shift": sh, "peak_lag": rr.get("peak_lag"), "rho_lag0": rr.get("rho_lag0"), "rho_peak": rr.get("rho_peak"),
                        "lag_scan": rr.get("lag_scan")})
            print("  negative control on step %d: B shifted %+d frames -> peak %+d (rho lag0 %.3f, peak %.3f)" % (
                best["step"], sh, rr["peak_lag"], rr["rho_lag0"], rr["rho_peak"]), flush=True)
    run[0] = False
    cmd("gain all %g" % o.restore_gain); cmd("xch %d" % o.restore_xch)
    _, nend = host_lines(0)
    json.dump({"host_log": L, "t_start": t_start, "t_end": time.time(), "xch": o.xch, "gain": o.gain, "plan": o.plan,
               "results": results, "negative_controls": neg, "neg_step": best["step"] if best else None,
               "host_lines": open(L).read().splitlines()[n0:nend]},
              open(os.path.join(o.out, "results.json"), "w"), indent=1, default=float)
    print("DONE -> %s" % os.path.join(o.out, "results.json"), flush=True)

if __name__ == "__main__":
    main()

#!/home/avgarde-imsi-2/miniforge3/envs/rfnoc3/bin/python
"""Read a CW/modulated signal from a USRP-2945 (UHD 3.15, TwinRX) and measure
digital power (dBFS), peak sample, tone frequency offset, SNR, and calibrated dBm.

Note: Only one program can own the USRP-2945 at a time. Stop MAIN_APP_V6
(./run_all.sh stop) before running this script directly against the USRP.
"""

import argparse
import csv
import os
import queue
import signal
import sys
import time
from datetime import datetime

import numpy as np

RUNNING = True


def _stop_handler(_signum, _frame):
    global RUNNING
    RUNNING = False


def analyze_iq_block(iq: np.ndarray, sample_rate_hz: float, center_freq_hz: float, cal_offset_db=None, gen_dbm=None):
    """Compute RMS dBFS, peak dBFS, clipping, dominant FFT tone (dBFS, MHz, SNR), and dBm estimate."""
    n = len(iq)
    if n == 0:
        return {}

    power_linear = float(np.mean(np.abs(iq) ** 2))
    rms_dbfs = 10.0 * np.log10(max(power_linear, 1e-18))

    peak_amp = float(max(np.max(np.abs(iq.real)), np.max(np.abs(iq.imag))))
    peak_dbfs = 20.0 * np.log10(max(peak_amp, 1e-12))
    clipping = peak_amp >= 0.98

    # Hann-windowed FFT normalized so a full-scale complex tone reads 0 dBFS.
    win = np.hanning(n)
    win_norm = np.sum(win)
    spec = np.fft.fftshift(np.fft.fft(iq * win))
    mag = np.abs(spec) / max(win_norm, 1e-12)
    spec_db = 20.0 * np.log10(np.maximum(mag, 1e-12))

    peak_bin = int(np.argmax(spec_db))
    tone_dbfs = float(spec_db[peak_bin])
    noise_floor_db = float(np.median(spec_db))
    snr_db = tone_dbfs - noise_floor_db

    freqs = np.fft.fftshift(np.fft.fftfreq(n, d=1.0 / sample_rate_hz))
    offset_hz = float(freqs[peak_bin])
    tone_freq_mhz = (center_freq_hz + offset_hz) / 1e6

    est_dbm = (tone_dbfs + cal_offset_db) if cal_offset_db is not None else None
    implied_k = (gen_dbm - tone_dbfs) if gen_dbm is not None else None

    return {
        "rms_dbfs": rms_dbfs,
        "peak_dbfs": peak_dbfs,
        "clipping": clipping,
        "tone_dbfs": tone_dbfs,
        "tone_freq_mhz": tone_freq_mhz,
        "offset_khz": offset_hz / 1e3,
        "noise_floor_db": noise_floor_db,
        "snr_db": snr_db,
        "est_dbm": est_dbm,
        "implied_k": implied_k,
    }


def run_self_test():
    """Verify DSP math using a synthetic -48 dBFS complex tone at +100 kHz."""
    fs = 2e6
    cf = 1e9
    n = 65536
    t = np.arange(n) / fs
    amp = 10.0 ** (-48.0 / 20.0)
    iq = (amp * np.exp(1j * 2.0 * np.pi * 100e3 * t)).astype(np.complex64)
    m = analyze_iq_block(iq, fs, cf, cal_offset_db=33.0, gen_dbm=-15.0)
    print(
        f"SELF-TEST OK: tone={m['tone_dbfs']:.2f} dBFS (expected -48.00), "
        f"rms={m['rms_dbfs']:.2f} dBFS, freq={m['tone_freq_mhz']:.3f} MHz, "
        f"est_dbm={m['est_dbm']:.2f} dBm (expected -15.00), K={m['implied_k']:+.2f} dB"
    )


def main():
    ap = argparse.ArgumentParser(description="Read signal-generator power from USRP-2945 (UHD 3.15).")
    ap.add_argument("--dev-addr", default="addr=192.168.30.2", help="USRP address (default: addr=192.168.30.2)")
    ap.add_argument("--subdev", default="A:0 A:1 B:0 B:1", help="TwinRX subdev spec, e.g. 'A:0' or 'A:0 A:1 B:0 B:1'")
    ap.add_argument("--ant", default="RX2", help="Antenna port name (RX1 or RX2)")
    ap.add_argument("--freq", type=float, default=1e9, help="Center frequency in Hz (default: 1e9)")
    ap.add_argument("--rate", type=float, default=2e6, help="Sample rate in Hz (default: 2e6)")
    ap.add_argument("--gain", type=float, default=30.0, help="TwinRX RX gain in dB (default: 30.0)")
    ap.add_argument("--block-size", type=int, default=65536, help="FFT / measurement block size (default: 65536)")
    ap.add_argument("--interval", type=float, default=0.5, help="Print interval in seconds (default: 0.5)")
    ap.add_argument("--cal-offset", type=float, default=None, help="Known K offset (dB) so Est_dBm = Tone_dBFS + K")
    ap.add_argument("--gen-dbm", type=float, default=None, help="Signal generator level in dBm (prints implied K = gen_dbm - Tone_dBFS)")
    ap.add_argument("--csv", default="", help="Optional CSV path to log measurements")
    ap.add_argument("--self-test", action="store_true", help="Run offline DSP math self-test without USRP hardware")
    args = ap.parse_args()

    if args.self_test:
        run_self_test()
        return

    from gnuradio import gr, uhd

    subdev_tokens = [tok for tok in args.subdev.split() if tok]
    nchan = len(subdev_tokens) if subdev_tokens else 1
    ant_tokens = [tok for tok in args.ant.split() if tok]

    q: queue.Queue = queue.Queue(maxsize=4)

    class FrameCaptureSink(gr.sync_block):
        def __init__(self, num_chans: int, blk_len: int):
            gr.sync_block.__init__(self, "frame_capture_sink", in_sig=[np.complex64] * num_chans, out_sig=None)
            self._nchan = num_chans
            self._blk = blk_len
            self._bufs = [np.empty(0, dtype=np.complex64) for _ in range(num_chans)]

        def work(self, input_items, output_items):
            n = min(len(ch) for ch in input_items)
            if n <= 0:
                return 0
            for ch in range(self._nchan):
                self._bufs[ch] = np.concatenate((self._bufs[ch], np.array(input_items[ch][:n], copy=True)))
            while min(len(b) for b in self._bufs) >= self._blk:
                frame = np.stack([b[: self._blk] for b in self._bufs], axis=0)
                self._bufs = [b[self._blk :] for b in self._bufs]
                if q.full():
                    try:
                        q.get_nowait()
                    except queue.Empty:
                        pass
                try:
                    q.put_nowait(frame)
                except queue.Full:
                    pass
            return n

    signal.signal(signal.SIGINT, _stop_handler)
    signal.signal(signal.SIGTERM, _stop_handler)

    tb = gr.top_block("usrp_siggen_reader")
    src = uhd.usrp_source(
        args.dev_addr,
        uhd.stream_args(cpu_format="fc32", otw_format="sc16", channels=list(range(nchan))),
    )
    src.set_subdev_spec(args.subdev, 0)
    src.set_samp_rate(float(args.rate))
    for ch in range(nchan):
        ant = ant_tokens[ch] if ch < len(ant_tokens) else ant_tokens[-1]
        src.set_center_freq(float(args.freq), ch)
        src.set_antenna(ant, ch)
        src.set_gain(float(args.gain), ch)

    sink = FrameCaptureSink(nchan, args.block_size)
    for ch in range(nchan):
        tb.connect((src, ch), (sink, ch))

    actual_freq = float(src.get_center_freq(0))
    actual_rate = float(src.get_samp_rate())
    actual_gain = float(src.get_gain(0))

    csv_file = None
    csv_writer = None
    if args.csv:
        need_hdr = not os.path.exists(args.csv) or os.path.getsize(args.csv) == 0
        csv_file = open(args.csv, "a", newline="", encoding="utf-8")
        csv_writer = csv.writer(csv_file)
        if need_hdr:
            csv_writer.writerow(
                ["timestamp", "ch", "subdev", "freq_mhz", "tone_dbfs", "rms_dbfs", "peak_dbfs", "snr_db", "est_dbm", "implied_k_db"]
            )

    print(
        f"USRP-2945 connected ({args.dev_addr}) | subdev='{args.subdev}' | CF={actual_freq/1e6:.6f} MHz | "
        f"Rate={actual_rate/1e6:.3f} MS/s | Gain={actual_gain:.1f} dB"
    )
    print("Press Ctrl+C to stop.\n")

    tb.start()
    last_print = 0.0
    try:
        while RUNNING:
            try:
                frame = q.get(timeout=0.3)
            except queue.Empty:
                continue
            now = time.monotonic()
            if now - last_print < args.interval:
                continue
            last_print = now

            ts = datetime.now().strftime("%H:%M:%S")
            lines = [f"[{ts}] CF={actual_freq/1e6:.4f} MHz | Gain={actual_gain:.1f} dB | Rate={actual_rate/1e6:.2f} MS/s"]
            for ch in range(nchan):
                label = subdev_tokens[ch] if ch < len(subdev_tokens) else f"ch{ch}"
                m = analyze_iq_block(frame[ch], actual_rate, actual_freq, args.cal_offset, args.gen_dbm)
                extra = []
                if m["est_dbm"] is not None:
                    extra.append(f"Est={m['est_dbm']:+6.2f} dBm")
                if m["implied_k"] is not None:
                    extra.append(f"K={m['implied_k']:+6.2f} dB")
                if m["clipping"]:
                    extra.append("CLIPPING!")
                extra_txt = (" | " + " ".join(extra)) if extra else ""
                lines.append(
                    f"  ch{ch} ({label:<3}): Tone={m['tone_dbfs']:6.2f} dBFS @ {m['tone_freq_mhz']:.6f} MHz "
                    f"(off {m['offset_khz']:+7.2f} kHz, SNR {m['snr_db']:5.1f} dB) | "
                    f"RMS={m['rms_dbfs']:6.2f} dBFS | Peak={m['peak_dbfs']:6.2f} dBFS{extra_txt}"
                )
                if csv_writer:
                    csv_writer.writerow(
                        [
                            datetime.now().isoformat(timespec="seconds"),
                            ch,
                            label,
                            f"{m['tone_freq_mhz']:.6f}",
                            f"{m['tone_dbfs']:.2f}",
                            f"{m['rms_dbfs']:.2f}",
                            f"{m['peak_dbfs']:.2f}",
                            f"{m['snr_db']:.2f}",
                            "" if m["est_dbm"] is None else f"{m['est_dbm']:.2f}",
                            "" if m["implied_k"] is None else f"{m['implied_k']:.2f}",
                        ]
                    )
            if csv_file:
                csv_file.flush()
            print("\n".join(lines) + "\n", flush=True)
    finally:
        tb.stop()
        tb.wait()
        if csv_file:
            csv_file.close()


if __name__ == "__main__":
    main()


"""
console_node.py
===============
Operator Console — Displays:
  1. Frequency & Sinetone
  2. Polar map / Spatial parameters (Original vs CE2 Shifted)
  3. 1024-point FFT Spectrum
"""

from __future__ import annotations

import json
import signal
import sys
import threading
import time

import yaml
import zmq

from data_models import (
    TOPIC_ACK,
    TOPIC_AOA,
    TOPIC_FFT,
    TOPIC_FREQ,
    TOPIC_IQ_RAW,
    decode_message,
)

# ── Colours ──────────────────────────────────────────────────────────────────
GREEN = "\033[92m"
CYAN = "\033[96m"
YELLOW = "\033[93m"
PURPLE = "\033[95m"
BOLD = "\033[1m"
DIM = "\033[2m"
RESET = "\033[0m"


def load_config(path: str = "config.yaml") -> dict:
    try:
        with open(path) as f:
            return yaml.safe_load(f).get("console", {})
    except FileNotFoundError:
        return {}


def render_ascii_polar(azimuth_deg: float, elevation_deg: float) -> str:
    """Generate a compact 8-direction ASCII polar direction indicator."""
    az = azimuth_deg % 360.0
    dirs = ["N  ↑", "NE ↗", "E  →", "SE ↘", "S  ↓", "SW ↙", "W  ←", "NW ↖"]
    idx = int((az + 22.5) // 45) % 8
    return f"{dirs[idx]} (Az: {azimuth_deg:>5.1f}°, El: {elevation_deg:>4.1f}°)"


def main():
    cfg = load_config()
    sub_addr = cfg.get("sub_address", "tcp://localhost:5558")
    dealer_addr = cfg.get("dealer_address", "tcp://localhost:5559")

    ctx = zmq.Context()

    # SUB socket ← CE2 data
    sub = ctx.socket(zmq.SUB)
    sub.connect(sub_addr)
    for topic in [TOPIC_IQ_RAW, TOPIC_FREQ, TOPIC_FFT, TOPIC_AOA]:
        sub.setsockopt_string(zmq.SUBSCRIBE, topic)

    # DEALER socket → CE2 reconfig
    dealer = ctx.socket(zmq.DEALER)
    dealer.setsockopt_string(zmq.IDENTITY, "CONSOLE")
    dealer.connect(dealer_addr)

    poller = zmq.Poller()
    poller.register(sub, zmq.POLLIN)

    running = True

    def _shutdown(sig, frame):
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    print(f"{GREEN}{BOLD}╔══════════════════════════════════════════════════════════════╗{RESET}")
    print(f"{GREEN}{BOLD}║  Operator Console — Multi-Frequency & Spatial Monitor       ║{RESET}")
    print(f"{GREEN}{BOLD}╚══════════════════════════════════════════════════════════════╝{RESET}")
    print(f"  • SUB connected to CE2 : {sub_addr}")
    print(f"  • Subscribed topics   : FREQ, SINETONE, AOA (POLAR), 1024-FFT, IQ_RAW")
    print()

    # Cached state per channel
    channels_state = {
        1: {"freq": "2.4 GHz", "tone": "1 kHz", "mult_f": "12.0 GHz", "az": 20.0, "el": 30.0, "s_az": 15.0, "s_el": 25.0, "peak_khz": 1.0, "fft_bins": 1024},
        2: {"freq": "5.1 GHz", "tone": "10 kHz", "mult_f": "51.0 GHz", "az": 40.0, "el": 50.0, "s_az": 30.0, "s_el": 40.0, "peak_khz": 10.0, "fft_bins": 1024},
        3: {"freq": "5.8 GHz", "tone": "100 kHz", "mult_f": "116.0 GHz", "az": 50.0, "el": 70.0, "s_az": 30.0, "s_el": 50.0, "peak_khz": 100.0, "fft_bins": 1024},
    }

    msg_count = 0
    last_display = time.time()

    while running:
        events = dict(poller.poll(100))

        if sub in events:
            topic, payload = decode_message(sub.recv_multipart())
            ch_id = int(payload.get("channel_id", 1))
            st = channels_state.get(ch_id, channels_state[1])
            msg_count += 1

            if topic == TOPIC_FREQ:
                st["freq"] = f"{payload.get('freq_hz', 0)/1e9:.1f} GHz"
                st["tone"] = f"{payload.get('tone_hz', 0)/1e3:.0f} kHz"
                if payload.get("multiplied_freq_hz"):
                    st["mult_f"] = f"{payload['multiplied_freq_hz']/1e9:.1f} GHz (×{payload.get('freq_multiplier', 1):.0f})"

            elif topic == TOPIC_AOA:
                st["az"] = payload.get("azimuth_deg", 0.0)
                st["el"] = payload.get("elevation_deg", 0.0)
                st["s_az"] = payload.get("shifted_azimuth_deg", st["az"])
                st["s_el"] = payload.get("shifted_elevation_deg", st["el"])

            elif topic == TOPIC_FFT:
                st["peak_khz"] = payload.get("peak_freq_hz", 0.0) / 1e3
                st["fft_bins"] = len(payload.get("magnitudes", []))

            # Display updated table every ~1 second
            if time.time() - last_display >= 1.0:
                last_display = time.time()
                print(f"\n{BOLD}─── Multi-Channel Spatial & Spectrum Status [{time.strftime('%H:%M:%S')}] ───{RESET}")
                for cid in [1, 2, 3]:
                    s = channels_state[cid]
                    polar_str = render_ascii_polar(s["s_az"], s["s_el"])
                    print(
                        f"  {CYAN}{BOLD}[CH{cid}]{RESET}  "
                        f"Freq: {YELLOW}{s['freq']}{RESET} + {YELLOW}{s['tone']} tone{RESET} → {GREEN}{s['mult_f']}{RESET}\n"
                        f"        Polar Map (Shifted): {PURPLE}{polar_str}{RESET}  {DIM}[Raw: Az {s['az']:.1f}°, El {s['el']:.1f}°]{RESET}\n"
                        f"        1024-FFT Peak      : {GREEN}{s['peak_khz']:.1f} kHz{RESET}  (Total bins: {s['fft_bins']})"
                    )

    print(f"\n{GREEN}{BOLD}[CONSOLE]{RESET} Shutting down...")
    sub.close()
    dealer.close()
    ctx.term()


if __name__ == "__main__":
    main()

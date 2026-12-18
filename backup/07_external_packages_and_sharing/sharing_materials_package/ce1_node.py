"""
ce1_node.py
===========
Compute Engine 1 — Multi-frequency Signal Generator & Publisher.

Specifications
--------------
- 3 Frequency Channels:
    1. 2.4 GHz + 1 kHz sinetone, (Az, El) = (20, 30)
    2. 5.1 GHz + 10 kHz sinetone, (Az, El) = (40, 50)
    3. 5.8 GHz + 100 kHz sinetone, (Az, El) = (50, 70)
- 1024-point FFT calculation
- Publishes 4 topics:
    - IQ_RAW
    - FREQ
    - FFT
    - AOA
"""

from __future__ import annotations

import json
import signal
import sys
import time

import yaml
import zmq

from data_models import (
    TOPIC_ACK,
    TOPIC_AOA,
    TOPIC_FFT,
    TOPIC_FREQ,
    TOPIC_IQ_RAW,
    encode_message,
)
from dummy_data_engine import MultiChannelScheduler

# ── Colours ──────────────────────────────────────────────────────────────────
CYAN = "\033[96m"
RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
YELLOW = "\033[93m"


def load_config(path: str = "config.yaml") -> dict:
    try:
        with open(path) as f:
            return yaml.safe_load(f).get("ce1", {})
    except FileNotFoundError:
        return {}


def main():
    cfg = load_config()
    pub_addr = cfg.get("pub_address", "tcp://*:5556")
    router_addr = cfg.get("router_address", "tcp://*:5557")
    hz = cfg.get("scheduler_hz", 10)

    ctx = zmq.Context()

    # PUB socket — high-rate data out
    pub = ctx.socket(zmq.PUB)
    pub.setsockopt(zmq.SNDHWM, 2000)
    pub.bind(pub_addr)

    # ROUTER socket — config commands in
    router = ctx.socket(zmq.ROUTER)
    router.bind(router_addr)

    # Poller for non-blocking ROUTER reads
    poller = zmq.Poller()
    poller.register(router, zmq.POLLIN)

    scheduler = MultiChannelScheduler(hz=hz)

    running = True

    def _shutdown(sig, frame):
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    print(f"{CYAN}{BOLD}╔══════════════════════════════════════════════════════════════╗{RESET}")
    print(f"{CYAN}{BOLD}║  CE1 — 3-Channel Signal Engine & Publisher                   ║{RESET}")
    print(f"{CYAN}{BOLD}╚══════════════════════════════════════════════════════════════╝{RESET}")
    print(f"  • Publisher bound on : {pub_addr}")
    print(f"  • Router    bound on : {router_addr}")
    print(f"  • Channels configured:")
    print(f"     [CH1]  2.4 GHz  +   1 kHz tone  ·  Initial (Az, El) = (20°, 30°)")
    print(f"     [CH2]  5.1 GHz  +  10 kHz tone  ·  Initial (Az, El) = (40°, 50°)")
    print(f"     [CH3]  5.8 GHz  + 100 kHz tone  ·  Initial (Az, El) = (50°, 70°)")
    print(f"  • FFT Size : 1024 points")
    print(f"  • Topics   : IQ_RAW, FREQ, FFT, AOA")
    print()

    tick = 0
    while running:
        loop_start = time.time()

        # ── Generate and publish for all 3 channels ──────────────────────────
        bursts = scheduler.tick_all()
        for ch_id, iq, freq_info, fft_res, aoa in bursts:
            # 1. IQ_RAW (1024 points)
            pub.send_multipart(encode_message(TOPIC_IQ_RAW, iq))
            # 2. FREQ
            pub.send_multipart(encode_message(TOPIC_FREQ, freq_info))
            # 3. FFT (1024 points)
            pub.send_multipart(encode_message(TOPIC_FFT, fft_res))
            # 4. AOA
            pub.send_multipart(encode_message(TOPIC_AOA, aoa))

        tick += 1
        if tick % hz == 0:
            print(f"{CYAN}[CE1]{RESET} tick={tick:>5}")
            for ch_id, iq, freq_info, fft_res, aoa in bursts:
                f_ghz = freq_info.freq_hz / 1e9
                t_khz = freq_info.tone_hz / 1e3
                print(
                    f"  {DIM}CH{ch_id}{RESET} {f_ghz:.1f} GHz + {t_khz:>3.0f} kHz tone  "
                    f"| AOA: az={aoa.azimuth_deg:>5.1f}° el={aoa.elevation_deg:>4.1f}°  "
                    f"| 1024 FFT peak @ bin {fft_res.peak_bin} ({fft_res.peak_freq_hz/1e3:.1f} kHz)"
                )

        # ── Check for config commands (non-blocking) ─────────────────────────
        events = dict(poller.poll(0))
        if router in events:
            frames = router.recv_multipart()
            identity = frames[0]
            topic = frames[1].decode("utf-8") if len(frames) > 1 else ""
            payload_raw = frames[2].decode("utf-8") if len(frames) > 2 else "{}"
            try:
                payload = json.loads(payload_raw)
            except json.JSONDecodeError:
                payload = {}

            print(f"{CYAN}{BOLD}[CE1]{RESET} ← CONFIG topic={topic} payload={payload}")
            ack = json.dumps({"ack": True, "topic": topic}).encode("utf-8")
            router.send_multipart([identity, TOPIC_ACK.encode("utf-8"), ack])

        # ── Maintain rate ────────────────────────────────────────────────────
        elapsed = time.time() - loop_start
        sleep_time = scheduler.interval - elapsed
        if sleep_time > 0:
            time.sleep(sleep_time)

    print(f"\n{CYAN}{BOLD}[CE1]{RESET} Shutting down...")
    pub.close()
    router.close()
    ctx.term()


if __name__ == "__main__":
    main()

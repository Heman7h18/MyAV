"""
ce2_node.py
===========
Compute Engine 2 — Processing & Transformation Node.

Logic
-----
1. Subscribes to CE1 on tcp://localhost:5556 for 4 topics:
   - IQ_RAW
   - FREQ
   - FFT
   - AOA
2. Identifies the channel frequency:
   - 2.4 GHz  → Frequency Multiplier: x5  (12.0 GHz)  |  Spatial Shift: -5° (Az & El)
   - 5.1 GHz  → Frequency Multiplier: x10 (51.0 GHz)  |  Spatial Shift: -10° (Az & El)
   - 5.8 GHz  → Frequency Multiplier: x20 (116.0 GHz) |  Spatial Shift: -20° (Az & El)
3. Re-publishes all 4 processed topics to the Operator Console on tcp://*:5558.
"""

from __future__ import annotations

import json
import signal
import sys
import time

import yaml
import zmq

from data_models import (
    CHANNELS_SPEC,
    TOPIC_ACK,
    TOPIC_AOA,
    TOPIC_FFT,
    TOPIC_FREQ,
    TOPIC_IQ_RAW,
    decode_message,
    encode_message,
)

# ── Colours ──────────────────────────────────────────────────────────────────
YELLOW = "\033[93m"
BOLD = "\033[1m"
RESET = "\033[0m"
DIM = "\033[2m"
CYAN = "\033[96m"


def load_config(path: str = "config.yaml") -> dict:
    try:
        with open(path) as f:
            return yaml.safe_load(f).get("ce2", {})
    except FileNotFoundError:
        return {}


def get_channel_id(payload: dict) -> int:
    """Determine channel ID (1, 2, or 3) from channel_id or center frequency."""
    if "channel_id" in payload:
        return int(payload["channel_id"])
    freq = payload.get("freq_hz", 2.4e9)
    if freq < 3.5e9:
        return 1
    elif freq < 5.4e9:
        return 2
    else:
        return 3


def main():
    cfg = load_config()
    sub_addr = cfg.get("sub_address", "tcp://localhost:5556")
    dealer_addr = cfg.get("dealer_address", "tcp://localhost:5557")
    pub_addr = cfg.get("pub_address", "tcp://*:5558")
    router_addr = cfg.get("router_address", "tcp://*:5559")

    ctx = zmq.Context()

    # SUB socket ← CE1 data
    sub = ctx.socket(zmq.SUB)
    sub.connect(sub_addr)
    for topic in [TOPIC_IQ_RAW, TOPIC_FREQ, TOPIC_FFT, TOPIC_AOA]:
        sub.setsockopt_string(zmq.SUBSCRIBE, topic)

    # DEALER socket → CE1 config
    dealer = ctx.socket(zmq.DEALER)
    dealer.setsockopt_string(zmq.IDENTITY, "CE2")
    dealer.connect(dealer_addr)

    # PUB socket → Console
    pub = ctx.socket(zmq.PUB)
    pub.setsockopt(zmq.SNDHWM, 2000)
    pub.bind(pub_addr)

    # ROUTER socket ← Console config
    router = ctx.socket(zmq.ROUTER)
    router.bind(router_addr)

    poller = zmq.Poller()
    poller.register(sub, zmq.POLLIN)
    poller.register(dealer, zmq.POLLIN)
    poller.register(router, zmq.POLLIN)

    running = True

    def _shutdown(sig, frame):
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    print(f"{YELLOW}{BOLD}╔══════════════════════════════════════════════════════════════╗{RESET}")
    print(f"{YELLOW}{BOLD}║  CE2 — Processing & Transformation Engine                    ║{RESET}")
    print(f"{YELLOW}{BOLD}╚══════════════════════════════════════════════════════════════╝{RESET}")
    print(f"  • SUB connected to : {sub_addr}")
    print(f"  • PUB bound on     : {pub_addr}")
    print(f"  • Transformations:")
    print(f"     [CH1]  2.4 GHz  →  × 5  =  12.0 GHz  |  Spatial: -5°")
    print(f"     [CH2]  5.1 GHz  →  × 10 =  51.0 GHz  |  Spatial: -10°")
    print(f"     [CH3]  5.8 GHz  →  × 20 = 116.0 GHz  |  Spatial: -20°")
    print()

    msg_count = 0
    while running:
        events = dict(poller.poll(100))

        # ── Receive & Transform from CE1 ─────────────────────────────────────
        if sub in events:
            topic, payload = decode_message(sub.recv_multipart())
            ch_id = get_channel_id(payload)
            spec = CHANNELS_SPEC.get(ch_id, CHANNELS_SPEC[1])

            # 1. FREQ Transformation: multiply center frequency
            if topic == TOPIC_FREQ:
                mult = spec["freq_multiplier"]
                orig_f = payload.get("freq_hz", spec["center_freq_hz"])
                payload["freq_multiplier"] = mult
                payload["multiplied_freq_hz"] = orig_f * mult
                payload["label"] = f"{orig_f/1e9:.1f} GHz (×{mult:.0f} → {payload['multiplied_freq_hz']/1e9:.1f} GHz) + {payload.get('tone_hz', 1e3)/1e3:.0f} kHz tone"

            # 2. AOA Transformation: decrease spatial parameters (Az, El)
            elif topic == TOPIC_AOA:
                shift_az = spec["spatial_shift_az"]
                shift_el = spec["spatial_shift_el"]
                orig_az = payload.get("azimuth_deg", spec["initial_azimuth"])
                orig_el = payload.get("elevation_deg", spec["initial_elevation"])

                shifted_az = (orig_az + shift_az) % 360.0
                shifted_el = max(0.0, min(90.0, orig_el + shift_el))

                payload["shifted_azimuth_deg"] = round(shifted_az, 2)
                payload["shifted_elevation_deg"] = round(shifted_el, 2)
                payload["spatial_shift"] = shift_az

            # 3. FFT: Attach channel & multiplier metadata
            elif topic == TOPIC_FFT:
                payload["freq_multiplier"] = spec["freq_multiplier"]

            # 4. IQ_RAW: Passthrough with channel ID
            elif topic == TOPIC_IQ_RAW:
                pass

            # Forward processed data to Console
            pub.send_multipart(encode_message(topic, payload))
            msg_count += 1

            if msg_count % 30 == 0:
                if topic == TOPIC_AOA:
                    print(
                        f"{YELLOW}[CE2]{RESET} CH{ch_id} ({spec['name']})  "
                        f"Spatial: ({payload.get('azimuth_deg'):.1f}°, {payload.get('elevation_deg'):.1f}°) "
                        f"→ [{spec['spatial_shift_az']:+.0f}°] → "
                        f"({payload.get('shifted_azimuth_deg'):.1f}°, {payload.get('shifted_elevation_deg'):.1f}°)"
                    )
                elif topic == TOPIC_FREQ:
                    print(
                        f"{YELLOW}[CE2]{RESET} CH{ch_id} ({spec['name']})  "
                        f"Freq: {payload.get('freq_hz')/1e9:.1f} GHz × {spec['freq_multiplier']:.0f} "
                        f"→ {payload.get('multiplied_freq_hz')/1e9:.1f} GHz"
                    )

        # ── ACKs from CE1 ────────────────────────────────────────────────────
        if dealer in events:
            frames = dealer.recv_multipart()
            topic_str = frames[0].decode("utf-8") if frames else ""
            print(f"{YELLOW}[CE2]{RESET} ← ACK from CE1: {topic_str}")

        # ── Reconfig from Console ────────────────────────────────────────────
        if router in events:
            frames = router.recv_multipart()
            identity = frames[0]
            topic_str = frames[1].decode("utf-8") if len(frames) > 1 else ""
            payload_raw = frames[2].decode("utf-8") if len(frames) > 2 else "{}"
            try:
                payload = json.loads(payload_raw)
            except json.JSONDecodeError:
                payload = {}

            print(f"{YELLOW}[CE2]{RESET} ← RECONFIG from Console: {topic_str}")
            # Forward to CE1 via DEALER
            dealer.send_multipart([topic_str.encode("utf-8"), json.dumps(payload).encode("utf-8")])
            # ACK back to Console
            ack = json.dumps({"ack": True, "topic": topic_str}).encode("utf-8")
            router.send_multipart([identity, TOPIC_ACK.encode("utf-8"), ack])

    print(f"\n{YELLOW}{BOLD}[CE2]{RESET} Shutting down...")
    sub.close()
    dealer.close()
    pub.close()
    router.close()
    ctx.term()


if __name__ == "__main__":
    main()

"""
dashboard_bridge.py
===================
ZMQ → WebSocket bridge for the real-time dashboard.

Subscribes to:
  CE1 PUB on tcp://localhost:5556  (IQ_RAW, AOA, FFT, FREQ)
  CE2 PUB on tcp://localhost:5558  (TR_DECODED, ADSB_AIS, GNSS, ENROLLMENT, AI_RESULT, DRONE)

Serves:
  WebSocket on ws://localhost:8765
  HTTP on http://localhost:8765  (serves dashboard.html)

All ZMQ messages are forwarded as JSON to connected browser clients.
"""

from __future__ import annotations

import asyncio
import json
import os
import signal
import time
from pathlib import Path

import zmq
import zmq.asyncio
import websockets
from websockets.asyncio.server import serve

# ── Configuration ────────────────────────────────────────────────────────────
def load_config() -> dict:
    try:
        import yaml
        with open(Path(__file__).parent / "config.yaml") as f:
            return yaml.safe_load(f) or {}
    except Exception:
        return {}

_cfg = load_config()
_ce2_cfg = _cfg.get("ce2", {})
_console_cfg = _cfg.get("console", {})

CE1_PUB = os.environ.get("CE1_PUB", _ce2_cfg.get("sub_address", "tcp://localhost:5556"))
CE2_PUB = os.environ.get("CE2_PUB", _console_cfg.get("sub_address", "tcp://localhost:5558"))
WS_HOST = os.environ.get("WS_HOST", "0.0.0.0")
WS_PORT = int(os.environ.get("WS_PORT", "8765"))
HTTP_PORT = int(os.environ.get("HTTP_PORT", "8766"))

DASHBOARD_PATH = Path(__file__).parent / "dashboard.html"

# ── State ────────────────────────────────────────────────────────────────────
clients: set[websockets.ServerProtocol] = set()

# Counters pushed to clients periodically
stats = {
    "ce1_msg_count": 0,
    "ce2_msg_count": 0,
    "iq_per_sec": 0,
    "aoa_per_sec": 0,
    "fft_per_sec": 0,
    "tr_per_sec": 0,
    "adsb_per_sec": 0,
    "gnss_per_sec": 0,
    "enrollment_total": 0,
    "replay_total": 0,
    "drone_alerts": 0,
    "uptime": 0,
}
_rate_counters: dict[str, int] = {}
_start_time = time.time()


async def broadcast(msg: dict):
    """Send a JSON message to all connected WebSocket clients."""
    global clients
    if not clients:
        return
    data = json.dumps(msg)
    dead = set()
    for ws in clients:
        try:
            await ws.send(data)
        except Exception:
            dead.add(ws)
    clients -= dead


async def zmq_subscriber(addr: str, source_label: str):
    """Subscribe to a ZMQ PUB socket and broadcast messages to WebSocket clients."""
    ctx = zmq.asyncio.Context.instance()
    sub = ctx.socket(zmq.SUB)
    sub.connect(addr)
    sub.setsockopt_string(zmq.SUBSCRIBE, "")  # all topics
    print(f"  [BRIDGE] SUB connected to {addr} ({source_label})")

    while True:
        try:
            frames = await sub.recv_multipart()
            topic = frames[0].decode("utf-8")
            payload = json.loads(frames[1].decode("utf-8"))

            # Update counters
            counter_key = f"{source_label}_msg_count"
            stats[counter_key] = stats.get(counter_key, 0) + 1
            _rate_counters[topic] = _rate_counters.get(topic, 0) + 1

            # Track specific stats
            if topic == "ENROLLMENT":
                stats["enrollment_total"] += 1
                if payload.get("is_replay"):
                    stats["replay_total"] += 1
            elif topic == "DRONE":
                stats["drone_alerts"] += 1

            # Broadcast to dashboard
            await broadcast({
                "type": "zmq_message",
                "source": source_label,
                "topic": topic,
                "payload": payload,
                "timestamp": time.time(),
            })

        except asyncio.CancelledError:
            break
        except Exception as e:
            print(f"  [BRIDGE] Error in {source_label} subscriber: {e}")
            await asyncio.sleep(1)

    sub.close()


async def stats_ticker():
    """Push aggregated stats to clients every second."""
    while True:
        await asyncio.sleep(1)
        stats["uptime"] = round(time.time() - _start_time, 1)

        # Compute per-second rates
        stats["iq_per_sec"] = _rate_counters.get("IQ_RAW", 0)
        stats["aoa_per_sec"] = _rate_counters.get("AOA", 0)
        stats["fft_per_sec"] = _rate_counters.get("FFT", 0)
        stats["tr_per_sec"] = _rate_counters.get("TR_DECODED", 0)
        stats["adsb_per_sec"] = _rate_counters.get("ADSB_AIS", 0)
        stats["gnss_per_sec"] = _rate_counters.get("GNSS", 0)

        # Reset rate counters
        _rate_counters.clear()

        await broadcast({
            "type": "stats",
            "stats": stats,
        })


async def ws_handler(websocket):
    """Handle a new WebSocket connection."""
    clients.add(websocket)
    remote = websocket.remote_address
    print(f"  [BRIDGE] Dashboard connected: {remote}")

    # Send initial state
    await websocket.send(json.dumps({
        "type": "init",
        "stats": stats,
        "config": {
            "ce1_pub": CE1_PUB,
            "ce2_pub": CE2_PUB,
        },
    }))

    try:
        async for message in websocket:
            # Dashboard could send reconfig commands here in future
            pass
    except websockets.ConnectionClosed:
        pass
    finally:
        clients.discard(websocket)
        print(f"  [BRIDGE] Dashboard disconnected: {remote}")


def start_http_server(host: str, port: int, directory: Path):
    """Start standard HTTP server in a background thread."""
    import functools
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

    handler = functools.partial(SimpleHTTPRequestHandler, directory=str(directory))
    httpd = ThreadingHTTPServer((host, port), handler)
    httpd.serve_forever()


async def main():
    import threading

    print()
    print("  ╔══════════════════════════════════════════╗")
    print("  ║   ZMQ → WebSocket Dashboard Bridge       ║")
    print("  ╚══════════════════════════════════════════╝")
    print()

    # Start built-in HTTP server in daemon thread
    project_dir = Path(__file__).parent.resolve()
    http_thread = threading.Thread(
        target=start_http_server,
        args=("0.0.0.0", HTTP_PORT, project_dir),
        daemon=True,
    )
    http_thread.start()
    print(f"  [HTTP]   Dashboard web server on http://localhost:{HTTP_PORT}")

    # Start ZMQ subscribers
    tasks = [
        asyncio.create_task(zmq_subscriber(CE1_PUB, "ce1")),
        asyncio.create_task(zmq_subscriber(CE2_PUB, "ce2")),
        asyncio.create_task(stats_ticker()),
    ]

    # Start WebSocket server
    async with serve(ws_handler, WS_HOST, WS_PORT):
        print(f"  [WS]     WebSocket bridge on ws://{WS_HOST}:{WS_PORT}")
        print(f"  [READY]  Open in browser: http://localhost:{HTTP_PORT}")
        print()
        await asyncio.gather(*tasks)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n  [BRIDGE] Shutting down...")

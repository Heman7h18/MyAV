# ZMQ Pipeline: CE1 → CE2 → Operator Console

Real-time signal processing and communication pipeline matching the architecture diagram, built with ZeroMQ pub/sub messaging and an interactive live web UI.

---

## Architecture

```
Hardware Sim → Scheduler (100 Hz) → DSP Main (AOA + FFT) → CE1 PUB [:5556]
                                                                  ↓
                                                            CE2 SUB [:5556]
                                                                  ↓
                                ┌─────────────────────────────────┼─────────────────────────────────┐
                                ↓                                 ↓                                 ↓
                          TR Decoding                       ADS-B + AIS                           GNSS
                         (DSD + TETRA)                        Tracks                          Position Fix
                                ↓                                 ↓                                 ↓
                         Enrollment / AI                   Replay Attacks                   Drone Detection
                                ↓                                 ↓                                 ↓
                                └─────────────────────────────────┼─────────────────────────────────┘
                                                                  ↓
                                                            CE2 PUB [:5558]
                                                                  ↓
                                                          Console SUB [:5558]
                                                                  ↓
                                                        Terminal & Web UI
                                                                  ↓
                                                    Console DEALER [:5559]
                                                    (reconfig / SW_Threshold)
                                                                  ↓
                                                        CE2 ROUTER [:5559]
                                                                  ↓
                                                        CE2 DEALER [:5557]
                                                      (HW_CONFIG / AOA_REG_*)
                                                                  ↓
                                                        CE1 ROUTER [:5557]
```

---

## Sockets & Topology

| Leg | Socket Pair | Direction | Topics / Messages | Policy |
|---|---|---|---|---|
| **CE1 → CE2** | `PUB` (:5556) / `SUB` | Data out | `IQ_RAW`, `AOA`, `FFT`, `FREQ` | High-rate, drop OK |
| **CE2 → CE1** | `DEALER` / `ROUTER` (:5557) | Config | `HW_CONFIG`, `AOA_REG_TRDE`, `AOA_REG_GNSS`, `AOA_SOFT_THRESHOLD` | ACK'd |
| **CE2 → Console** | `PUB` (:5558) / `SUB` | Processed | `TR_DECODED`, `ADSB_AIS`, `GNSS`, `ENROLLMENT`, `AI_RESULT`, `DRONE` | High-rate, drop OK |
| **Console → CE2** | `DEALER` / `ROUTER` (:5559) | Reconfig | `SW_Threshold`, `reconfig_settings` | ACK'd |

---

## Installation

```bash
pip install -r requirements.txt
```

---

## Running

### Option 1: All-in-One Launcher
Starts CE1, CE2, Operator Console, and WebSocket Bridge with color-coded logs:
```bash
python3 run_all.py
```

### Option 2: Individual Terminals
```bash
python3 ce1_node.py           # Terminal 1 (PUB :5556, ROUTER :5557)
python3 ce2_node.py           # Terminal 2 (Connects CE1, PUB :5558, ROUTER :5559)
python3 console_node.py       # Terminal 3 (Connects CE2, interactive CLI)
python3 dashboard_bridge.py   # Terminal 4 (ZMQ -> WebSocket Bridge on :8765)
```

---

## User Interfaces

### 1. Real-Time Web Dashboard (Live Node Inspector)
Open in your browser:
🔗 **`http://localhost:8766/dashboard.html`**

Features:
- **Hardware + Scheduler**: Live I/Q waveform canvas, 360° AOA compass needle with elevation/confidence/frequency, dynamic 48-channel FFT spectrum bar chart.
- **CE1 Main Publisher**: Live feed of published messages and received ROUTER configuration commands with ACKs.
- **CE2 Processing Hub**: Real-time DSD/TETRA trunk radio message log, ML classifier output, dynamic ADS-B / AIS tracking table (callsign, lat/lon, speed, heading), GNSS status, and device enrollment table.
- **Operator Console & Alerts**: Live event feed, GNSS position fixes, animated alert banners for **Replay Attacks** and **Drone Detections**.
- **System Metrics**: Per-second and lifetime message rates across all topics and connection arrow dataflow animations.

### 2. Interactive Console CLI
In `console_node.py`:
- `freq <MHz>`: Reconfigure CE1 center frequency dynamically
- `bw <MHz>`: Reconfigure CE1 bandwidth
- `threshold <val>`: Update AOA soft threshold in DSP processor
- `sw_thresh <val>`: Update software threshold on CE2
- `help` / `quit`
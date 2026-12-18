# Quickstart Guide: ZMQ Pipeline & Dashboard

This guide walks you through starting all pipeline nodes and launching the real-time web dashboard.

---

## 1. Prerequisites & Installation

Ensure you have installed the required dependencies:

```bash
pip install -r requirements.txt
```

*(Installs `pyzmq`, `pyyaml`, and `websockets`)*

---

## 2. Option A: Start Everything with One Command (Recommended)

Run the all-in-one launcher script:

```bash
python3 run_all.py
```

This starts:
1. **CE1** (Data Engine & Publisher on `:5556` / `:5557`)
2. **CE2** (Processing Hub & Publisher on `:5558` / `:5559`)
3. **Operator Console** (Interactive CLI)
4. **Dashboard Bridge** (WebSocket streamer on `ws://localhost:8765`)

To view the dashboard, open a separate terminal and start the static HTTP server:
```bash
python3 -m http.server 8766
```
Then open: **[http://localhost:8766/dashboard.html](http://localhost:8766/dashboard.html)**

---

## 3. Option B: Start Nodes Individually (Separate Terminals)

If you prefer running each node in its own terminal window:

### Terminal 1: Compute Engine 1 (CE1)
```bash
python3 ce1_node.py
```

### Terminal 2: Compute Engine 2 (CE2)
```bash
python3 ce2_node.py
```

### Terminal 3: Operator Console (CLI)
```bash
python3 console_node.py
```

### Terminal 4: Dashboard Bridge & Web Server
```bash
# Start the WebSocket bridge
python3 dashboard_bridge.py
```

In another terminal (or background):
```bash
# Serve the dashboard HTML
python3 -m http.server 8766
```

---

## 4. Viewing the Real-Time Dashboard

Open your browser and navigate to:
👉 **`http://localhost:8766/dashboard.html`**

### What to check:
- **Status Indicator**: Should show `Connected` with a green pulse.
- **Hardware / CE1 Panel**: Live I/Q waveform canvas, AOA compass needle, and 48-bin FFT spectrum.
- **CE2 Panel**: Real-time DSD/TETRA trunk radio logs, ADS-B/AIS tracking table, and AI classifications.
- **Operator Console Panel**: Drone detection popups, replay attack warnings, and GNSS position coordinates.

---

## 5. Reconfiguration Commands (Console CLI)

In the `console_node.py` terminal prompt (`console> `):
- `freq <MHz>` — Change center frequency (e.g. `freq 915`)
- `bw <MHz>` — Change bandwidth (e.g. `bw 5`)
- `threshold <val>` — Update AOA soft threshold (e.g. `threshold 0.8`)
- `sw_thresh <val>` — Update software threshold on CE2 (e.g. `sw_thresh 0.3`)
- `help` / `quit`

---

## 6. Stopping All Processes

- If using `run_all.py`: Press `Ctrl + C` in the terminal to gracefully stop all nodes.
- If running individually: Press `Ctrl + C` in each terminal window.

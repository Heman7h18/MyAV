#!/usr/bin/env python3
"""
SECURECOM - COMBINED SYSTEM 2 + SYSTEM 3 LAUNCHER
===================================================
Runs on PC 2 alongside System 1 (USRP B210 + GNU Radio on PC 1).

Usage:
    python3 run_system2_and_3.py 192.168.1.10
    python3 run_system2_and_3.py --sys1-ip 192.168.1.10

Where 192.168.1.10 is the IP address of PC1 (System 1 / USRP B210 PC).

Data Flow:
  PC1 (System 1 USRP)
    ZMQ PUB :5555 ──► PC2 (System 2 Processor, SUB :5555)
                           Scale IQ 2x/3x/4x
                           Pass-through Az/El metadata
                       PC2 (System 2 Processor, PUB :6666) ──► PC2 (System 3 SUB :6666)
                                                                PC2 (System 3 HTTP :8000)
                                                                PC2 (System 3 WS  :8765)

Unlock Request Flow:
  Browser ──► WS 8765 ──► System 3 ──► REQ :7777 ──► System 2 Forwarder
                                                   ──► REQ :5556 ──► System 1
                                                   ◄── ACK_UNLOCKED_CH4
"""
import argparse
import subprocess
import threading
import time
import signal
import sys
import os

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# Parse System 1 IP from CLI
parser = argparse.ArgumentParser(description="SecureCOM - Run System 2 + System 3 on PC2")
parser.add_argument("sys1_ip", nargs="?", default="127.0.0.1",
                    help="IP address of PC1 (System 1 / USRP B210). Default: 127.0.0.1 (same PC)")
parser.add_argument("--sys1-ip", dest="sys1_ip_flag", default=None,
                    help="IP address of PC1 (System 1 / USRP B210) — flag form")
args = parser.parse_args()
SYS1_IP = args.sys1_ip_flag if args.sys1_ip_flag else args.sys1_ip

print("=" * 60)
print("  SECURECOM — System 2 + System 3 Combined Launcher")
print("=" * 60)
print(f"  System 1 (PC1) IP  : {SYS1_IP}")
print(f"  System 2 Processor : subscribes to {SYS1_IP}:5555")
print(f"  System 2 PUB       : republishes on 0.0.0.0:6666")
print(f"  System 2 Forwarder : REP on 0.0.0.0:7777")
print(f"  System 3 SUB       : subscribes to 127.0.0.1:6666 (local)")
print(f"  System 3 REQ       : unlock via 127.0.0.1:7777 (local)")
print(f"  Web Dashboard      : http://0.0.0.0:8000")
print(f"  WebSocket          : ws://0.0.0.0:8765")
print("=" * 60)

processes = []

def start_process(name, cmd):
    print(f"\n[LAUNCHER] Starting {name}...")
    print(f"           CMD: {' '.join(cmd)}")
    proc = subprocess.Popen(cmd, cwd=SCRIPT_DIR)
    processes.append((name, proc))
    return proc

def monitor_process(name, proc):
    """Monitor a process and log if it exits unexpectedly."""
    proc.wait()
    if proc.returncode is not None and proc.returncode != 0:
        print(f"\n[LAUNCHER] WARNING: {name} exited with code {proc.returncode}")

def shutdown(signum=None, frame=None):
    print("\n[LAUNCHER] Shutting down all systems...")
    for name, proc in processes:
        print(f"[LAUNCHER] Stopping {name} (PID {proc.pid})...")
        proc.terminate()
    time.sleep(1)
    for name, proc in processes:
        if proc.poll() is None:
            proc.kill()
    print("[LAUNCHER] All systems stopped.")
    sys.exit(0)

signal.signal(signal.SIGINT, shutdown)
signal.signal(signal.SIGTERM, shutdown)

# ─── STEP 1: Start System 2 Processor Republisher ─────────────────────────
p2_proc = start_process(
    "System 2 Processor Republisher",
    [sys.executable, os.path.join(SCRIPT_DIR, "system2_processor_republisher.py"), SYS1_IP]
)
threading.Thread(target=monitor_process, args=("System2Processor", p2_proc), daemon=True).start()

# Wait for System 2 to bind its sockets before System 3 connects
time.sleep(2)

# ─── STEP 2: Start System 3 Web Backend ───────────────────────────────────
# System 3 connects to System 2 on localhost (same PC), fallback unlock to System 1
p3_proc = start_process(
    "System 3 Web Backend (HTTP :8000, WS :8765)",
    [sys.executable, os.path.join(SCRIPT_DIR, "system3_web_backend.py"),
     "127.0.0.1",              # System 2 is on localhost (same PC)
     "--sys1-ip", SYS1_IP]    # System 1 is on PC1 (for direct unlock fallback)
)
threading.Thread(target=monitor_process, args=("System3WebBackend", p3_proc), daemon=True).start()

time.sleep(1)

print("\n" + "=" * 60)
print("  ALL SYSTEMS RUNNING")
print(f"  Open browser: http://localhost:8000")
print(f"            OR: http://<THIS_PC_IP>:8000  (from other PCs)")
print("  Press Ctrl+C to stop all systems.")
print("=" * 60 + "\n")

# Keep launcher alive and monitor children
while True:
    time.sleep(5)
    for name, proc in processes:
        if proc.poll() is not None:
            print(f"[LAUNCHER] {name} has stopped (exit code: {proc.returncode}). Restarting...")
            # Simple restart - re-run same command
            new_proc = subprocess.Popen(proc.args, cwd=SCRIPT_DIR)
            processes[processes.index((name, proc))] = (name, new_proc)

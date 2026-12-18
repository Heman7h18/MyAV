"""
run_all.py
==========
Convenience launcher — starts CE1, CE2, and Console as subprocesses
with color-coded, interleaved log output.

Usage:  python3 run_all.py
Stop:   Ctrl-C  (gracefully terminates all children)
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
import time

# ── Colour codes per process ─────────────────────────────────────────────────
COLOURS = {
    "CE1":     "\033[96m",   # cyan
    "CE2":     "\033[93m",   # yellow
    "CONSOLE": "\033[92m",   # green
    "BRIDGE":  "\033[95m",   # magenta
}
RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"

SCRIPTS = [
    ("CE1",     ["python3", "ce1_node.py"]),
    ("CE2",     ["python3", "ce2_node.py"]),
    ("CONSOLE", ["python3", "console_node.py"]),
    ("BRIDGE",  ["python3", "dashboard_bridge.py"]),
]


def stream_output(name: str, proc: subprocess.Popen):
    """Read stdout from *proc* line-by-line and print with a coloured tag."""
    colour = COLOURS.get(name, "")
    try:
        for raw_line in iter(proc.stdout.readline, b""):
            line = raw_line.decode("utf-8", errors="replace").rstrip("\n")
            print(f"{colour}{BOLD}[{name}]{RESET} {line}")
    except Exception:
        pass


def main():
    cwd = os.path.dirname(os.path.abspath(__file__)) or "."
    procs: list[tuple[str, subprocess.Popen]] = []
    threads: list[threading.Thread] = []

    print(f"\n{BOLD}═══ ZMQ Pipeline Launcher ═══{RESET}\n")

    for name, cmd in SCRIPTS:
        colour = COLOURS.get(name, "")
        print(f"{colour}{BOLD}Starting {name}{RESET}  →  {' '.join(cmd)}")
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            cwd=cwd,
            # Merge child stderr into stdout so we capture everything
        )
        procs.append((name, proc))
        t = threading.Thread(target=stream_output, args=(name, proc), daemon=True)
        t.start()
        threads.append(t)
        time.sleep(0.5)   # stagger starts to avoid slow-joiner

    print(f"\n{BOLD}All nodes running.  Press Ctrl-C to stop.{RESET}\n")

    # Wait for Ctrl-C
    try:
        while True:
            # Check if any child died unexpectedly
            for name, proc in procs:
                rc = proc.poll()
                if rc is not None:
                    colour = COLOURS.get(name, "")
                    print(f"\n{colour}{BOLD}[{name}]{RESET} exited with code {rc}")
            time.sleep(1)
    except KeyboardInterrupt:
        pass

    # Graceful shutdown
    print(f"\n{BOLD}Shutting down all nodes...{RESET}")
    for name, proc in reversed(procs):
        colour = COLOURS.get(name, "")
        print(f"{colour}  Stopping {name} (pid {proc.pid}){RESET}")
        proc.send_signal(signal.SIGINT)

    # Wait up to 5 s for clean exit
    deadline = time.time() + 5
    for name, proc in procs:
        remaining = max(0, deadline - time.time())
        try:
            proc.wait(timeout=remaining)
        except subprocess.TimeoutExpired:
            print(f"  Killing {name}")
            proc.kill()

    print(f"{BOLD}Done.{RESET}\n")


if __name__ == "__main__":
    main()

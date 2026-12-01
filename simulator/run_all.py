"""Start the whole SmartAir simulation with one command.

Runs, in this order:
    1. rules/rules_engine.py
    2. simulator/floor_plan.py   (the tile window)
    3. simulator/sim.py

All output appears in this one window, tagged [rules], [plan] or [sim].
Press Ctrl+C, or close the floor-plan window, to stop everything.

Usage (from the repo's top folder):
    py run_all.py                         1 room, real time
    py run_all.py --speed 20              1 room, clock 20x faster
    py run_all.py --rooms 200 --speed 20  200 rooms
    py run_all.py --start 07:25           start the simulated day at 07:25
    py run_all.py --rooms 200 --faults 3  three rooms get a broken fan
    py run_all.py --no-window             skip the floor-plan window
"""

import argparse
import os
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.abspath(__file__))


def start(tag, folder, script, extra_args):
    proc = subprocess.Popen(
        [sys.executable, "-u", script, *extra_args],
        cwd=os.path.join(ROOT, folder),
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, bufsize=1, encoding="utf-8", errors="replace",
    )

    def relay():
        for line in proc.stdout:
            print(f"[{tag}] {line.rstrip()}", flush=True)

    threading.Thread(target=relay, daemon=True).start()
    return proc


def stop_all(procs):
    for _, p in procs:
        if p.poll() is None:
            p.terminate()
    deadline = time.time() + 5
    for _, p in procs:
        try:
            p.wait(timeout=max(0.1, deadline - time.time()))
        except subprocess.TimeoutExpired:
            p.kill()


def main():
    parser = argparse.ArgumentParser(description="Run the SmartAir simulation")
    parser.add_argument("--rooms", type=int, default=1)
    parser.add_argument("--speed", type=float, default=1.0)
    parser.add_argument("--start", default="07:00")
    parser.add_argument("--faults", type=int, default=0, help="rooms with a broken fan")
    parser.add_argument("--no-window", action="store_true", help="do not open the floor-plan window")
    args = parser.parse_args()

    procs = [("rules", start("rules", "rules", "rules_engine.py", []))]
    if not args.no_window:
        procs.append(("plan", start("plan", "simulator", "floor_plan.py", ["--rooms", str(args.rooms)])))
    time.sleep(1.5)  # let the subscribers connect before the first reading
    procs.append(("sim", start("sim", "simulator", "sim.py",
                               ["--rooms", str(args.rooms), "--speed", str(args.speed),
                                "--start", args.start, "--faults", str(args.faults)])))

    print(f"SmartAir running: {args.rooms} room(s), speed {args.speed}x. "
          f"Press Ctrl+C or close the window to stop.", flush=True)
    try:
        while True:
            for tag, p in procs:
                if p.poll() is not None:
                    reason = "window closed" if tag == "plan" else f"{tag} stopped (exit code {p.returncode})"
                    print(f"{reason}, shutting everything down.", flush=True)
                    return
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("Stopping...", flush=True)
    finally:
        stop_all(procs)
        print("All stopped.", flush=True)


if __name__ == "__main__":
    main()

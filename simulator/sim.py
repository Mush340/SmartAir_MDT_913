"""SmartAir room simulator.

Each simulated classroom is its own MQTT client (client ID = room ID).
Every 5 seconds it publishes a reading to metrics/<room>, and it
listens on actuators/<room>/fan for ON/OFF commands.

Usage (from the simulator folder):
    py sim.py                  one room, real time
    py sim.py --speed 20       one room, the clock runs 20x faster
    py sim.py --start 07:20    start the simulated day at 07:20
    py sim.py --rooms 200      R001 to R200, each with its own size, class and timetable
    py sim.py --rooms 200 --faults 3   three rooms (chosen at random, always the same) get a broken fan

Every room is first run silently from 06:00 up to the start time, so a
simulation started mid-day begins with realistic CO2 levels and fan states.

With more than 3 rooms the per-reading lines are switched off and a summary
line is printed every 30 seconds instead.

Broker settings come from the .env file in the repo root:
    MQTT_HOST, MQTT_PORT, ROOM_PASS (optional), MQTT_TLS=1 and MQTT_CA (optional)
"""

import argparse
import asyncio
import json
import os
import sys
import time

import random
import statistics

import aiomqtt
from dotenv import load_dotenv

from room_model import hhmm_to_s, make_room, warm_up


def ca_path():
    """MQTT_CA from .env. A relative path is taken from the repo's top folder."""
    path = os.getenv("MQTT_CA") or None
    if path and not os.path.isabs(path):
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), path)
    return path

INTERVAL_S = 5.0  # real seconds between readings
SUMMARY_EVERY_S = 30

# Counters shared by all rooms, for the summary line
stats = {"connected": 0, "published": 0, "commands": 0, "latencies": []}


class SimClock:
    """Simulated time of day, running `speed` times faster than real time."""

    def __init__(self, start_hhmm, speed):
        self.start_s = hhmm_to_s(start_hhmm)
        self.speed = speed
        self.t0 = time.monotonic()

    def now(self):
        return self.start_s + (time.monotonic() - self.t0) * self.speed


def fmt_clock(sim_s):
    t = int(sim_s) % 86400
    return f"{t // 3600:02d}:{(t % 3600) // 60:02d}"


def load_config():
    load_dotenv()
    tls = None
    if os.getenv("MQTT_TLS") == "1":
        tls = aiomqtt.TLSParameters(ca_certs=ca_path())
    return {
        "host": os.getenv("MQTT_HOST", "localhost"),
        "port": int(os.getenv("MQTT_PORT", "1883")),
        "room_pass": os.getenv("ROOM_PASS") or None,
        "tls": tls,
    }


async def listen_for_commands(client, room, verbose):
    """Apply fan commands as they arrive and log the end-to-end latency."""
    async for msg in client.messages:
        recv_ms = time.time() * 1000
        try:
            cmd = json.loads(msg.payload)
            action = str(cmd.get("cmd", "")).upper()
        except (ValueError, AttributeError):
            print(f"[{room.room_id}] ignored a malformed command: {msg.payload!r}")
            continue
        if action not in ("ON", "OFF"):
            print(f"[{room.room_id}] ignored unknown command: {cmd}")
            continue
        room.fan = 1 if action == "ON" else 0
        stats["commands"] += 1
        ref = cmd.get("ref_ts")
        latency = ""
        if isinstance(ref, (int, float)):
            stats["latencies"].append(recv_ms - ref)
            latency = f", latency {recv_ms - ref:.0f} ms"
        if verbose:
            print(f"[{room.room_id}] fan {action} from {cmd.get('source', '?')}{latency}")


async def publish_readings(client, room, clock, verbose):
    topic = f"metrics/{room.room_id}"
    seq = 0
    last_sim = clock.now()
    next_tick = time.monotonic()
    while True:
        sim_now = clock.now()
        room.step(last_sim, sim_now - last_sim)
        last_sim = sim_now

        seq += 1
        payload = {"room": room.room_id, "ts": int(time.time() * 1000), "seq": seq}
        payload.update(room.reading())
        payload["sim_s"] = int(sim_now) % 86400   # simulated time of day, for plotting
        await client.publish(topic, json.dumps(payload), qos=0)
        stats["published"] += 1

        if verbose:
            print(f"[{room.room_id}] {fmt_clock(sim_now)}  CO2 {payload['co2']:4d} ppm  "
                  f"{payload['temp']:.1f} C  {payload['rh']:.1f} %  "
                  f"students {room.students:2d}  fan {'ON ' if room.fan else 'OFF'}")

        next_tick += INTERVAL_S
        await asyncio.sleep(max(0.0, next_tick - time.monotonic()))


async def run_room(room, cfg, clock, verbose):
    status_topic = f"status/{room.room_id}"
    will = aiomqtt.Will(
        status_topic,
        json.dumps({"room": room.room_id, "state": "offline", "ts": int(time.time() * 1000)}),
        qos=1, retain=True,
    )
    # Spread the rooms over the 5 s interval so they don't all connect and publish at once
    await asyncio.sleep(random.uniform(0, INTERVAL_S) if not verbose else 0)
    while True:
        try:
            async with aiomqtt.Client(
                hostname=cfg["host"], port=cfg["port"], identifier=room.room_id,
                username=room.room_id if cfg["room_pass"] else None,
                password=cfg["room_pass"], will=will, tls_params=cfg["tls"],
            ) as client:
                online = {"room": room.room_id, "state": "online", "ts": int(time.time() * 1000)}
                await client.publish(status_topic, json.dumps(online), qos=1, retain=True)
                await client.subscribe(f"actuators/{room.room_id}/fan", qos=1)
                stats["connected"] += 1
                if verbose:
                    print(f"[{room.room_id}] connected to {cfg['host']}:{cfg['port']}")

                listener = asyncio.create_task(listen_for_commands(client, room, verbose))
                try:
                    await publish_readings(client, room, clock, verbose)
                finally:
                    stats["connected"] -= 1
                    listener.cancel()
                    try:
                        await listener
                    except (asyncio.CancelledError, aiomqtt.MqttError):
                        pass
        except aiomqtt.MqttError as err:
            print(f"[{room.room_id}] connection problem ({err}), retrying in 3 s")
            await asyncio.sleep(3)


async def print_summary(rooms, clock):
    last_published, last_time = 0, time.monotonic()
    while True:
        await asyncio.sleep(SUMMARY_EVERY_S)
        now = time.monotonic()
        rate = (stats["published"] - last_published) / (now - last_time)
        last_published, last_time = stats["published"], now
        fans_on = sum(r.fan for r in rooms)
        lat = stats["latencies"]
        if lat:
            p95 = statistics.quantiles(lat, n=20, method="inclusive")[18] if len(lat) > 1 else lat[0]
            lat_text = (f"median {statistics.median(lat):.0f} ms, p95 {p95:.0f} ms, "
                        f"max {max(lat):.0f} ms (n={len(lat)})")
        else:
            lat_text = "no commands in this interval"
        stats["latencies"] = []
        print(f"{fmt_clock(clock.now())}  rooms connected {stats['connected']}/{len(rooms)}  "
              f"readings/s {rate:.1f}  fans on {fans_on}  fan commands {stats['commands']}  "
              f"latency {lat_text}", flush=True)


async def main():
    parser = argparse.ArgumentParser(description="SmartAir classroom simulator")
    parser.add_argument("--rooms", type=int, default=1, help="number of rooms (default 1)")
    parser.add_argument("--speed", type=float, default=1.0, help="clock speed, 1 = real time")
    parser.add_argument("--start", default="07:00", help="simulated start time HH:MM")
    parser.add_argument("--faults", type=int, default=0,
                        help="number of rooms with a broken fan (default 0)")
    args = parser.parse_args()

    cfg = load_config()
    broken = set()
    if args.faults > 0 and args.rooms > 1:
        candidates = range(2, args.rooms + 1)              # R001 stays the healthy reference room
        broken = set(random.Random(7).sample(candidates, min(args.faults, len(candidates))))
    rooms = [make_room(i, fan_broken=i in broken) for i in range(1, args.rooms + 1)]
    verbose = args.rooms <= 3

    start_s = hhmm_to_s(args.start)
    for room in rooms:
        warm_up(room, start_s)
    if broken:
        print("Rooms with a broken fan: " + ", ".join(f"R{i:03d}" for i in sorted(broken)))
    clock = SimClock(args.start, args.speed)

    print(f"Simulating {len(rooms)} room(s) at {args.speed}x speed, starting {args.start}. "
          f"Press Ctrl+C to stop.")
    tasks = [run_room(r, cfg, clock, verbose) for r in rooms]
    if not verbose:
        tasks.append(print_summary(rooms, clock))
    await asyncio.gather(*tasks)


if __name__ == "__main__":
    if sys.platform.startswith("win"):
        # aiomqtt needs the selector event loop on Windows
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Stopped.")

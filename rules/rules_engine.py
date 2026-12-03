"""SmartAir rules engine (first version).

Subscribes to metrics/+ and, for every reading:
  - CO2 >= 850 ppm and fan off  -> fan ON  + WARNING alert
  - CO2 <= 750 ppm and fan on   -> fan OFF
  - CO2 >= 2000 ppm             -> CRITICAL alert (once, until it drops below 1900)
  - temp > 30 C or RH outside 30-70 % -> comfort WARNING (once, until back in range)
Between 750 and 850 ppm the fan keeps its state (hysteresis).

Manual hold: it also subscribes to actuators/+/fan. A command with
"source": "manual" and cmd ON or OFF (from Node-RED) puts that room on
manual hold, and the fan rules are skipped for it until a manual "AUTO"
command releases the hold. Alerts (CRITICAL, comfort) still run during a
hold, and the start and end of each hold are published as INFO alerts of
type manual_override. Holds are kept in memory only, so restarting the
rules engine returns every room to automatic control.

Device health: it also subscribes to status/+. A room is reported with a
WARNING device_offline alert when its Last Will "offline" status arrives,
or when no reading has arrived for 15 s (three missed readings). Each room
alerts once, and an INFO device_offline alert follows when it comes back.
Retained status messages received at start-up are recorded but not alerted,
so old Last Wills from an earlier run do not raise false alarms.

Usage (from the rules folder):
    py rules_engine.py

Broker settings come from the .env file in the repo root:
    MQTT_HOST, MQTT_PORT, RULES_USER and RULES_PASS (optional), MQTT_TLS=1 and MQTT_CA (optional)
"""

import asyncio
import json
import os
import sys
import time

import aiomqtt
from dotenv import load_dotenv


def ca_path():
    """MQTT_CA from .env. A relative path is taken from the repo's top folder."""
    path = os.getenv("MQTT_CA") or None
    if path and not os.path.isabs(path):
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), path)
    return path

CO2_ON = 850
CO2_OFF = 750
CO2_CRITICAL = 2000
TEMP_MAX = 30.0
RH_MIN, RH_MAX = 30.0, 70.0
RESEND_AFTER_S = 15  # repeat a command if the room still hasn't acted on it
SILENCE_S = 15       # no reading for this long = room offline (3 missed readings)
CHECK_EVERY_S = 5

REQUIRED = ("room", "ts", "co2", "temp", "rh", "occupied", "fan")
# Plausible ranges for a real sensor; anything outside is treated as a bad reading.
LIMITS = {"co2": (250, 10000), "temp": (-10.0, 60.0), "rh": (0.0, 100.0)}


def check_reading(data, topic_room):
    """Return None if the reading is usable, otherwise a short reason."""
    if not isinstance(data, dict):
        return "not a JSON object"
    missing = [k for k in REQUIRED if k not in data]
    if missing:
        return "missing " + ", ".join(missing)
    if data["room"] != topic_room:
        return f"room {data['room']!r} does not match topic {topic_room}"
    for key in ("ts", "co2", "temp", "rh", "occupied", "fan"):
        if isinstance(data[key], bool) or not isinstance(data[key], (int, float)):
            return f"{key} is not a number"
    for key, (low, high) in LIMITS.items():
        if not low <= data[key] <= high:
            return f"{key} {data[key]} outside {low} to {high}"
    for key in ("occupied", "fan"):
        if data[key] not in (0, 1):
            return f"{key} must be 0 or 1"
    return None


def now_ms():
    return int(time.time() * 1000)


class RoomState:
    def __init__(self):
        self.last_cmd = None
        self.last_cmd_time = 0.0
        self.critical = False
        self.comfort = False
        self.manual = None  # None = automatic, "ON" or "OFF" = manual hold
        self.last_seen = None  # monotonic time of the last reading
        self.offline = False
        self.alerted = False   # an offline WARNING was sent and not yet cleared


async def send_alert(client, room, level, kind, value, msg):
    alert = {"room": room, "ts": now_ms(), "level": level, "type": kind, "value": value, "msg": msg}
    await client.publish(f"alerts/{room}", json.dumps(alert), qos=1)
    print(f"[{room}] ALERT {level} {kind}: {msg}")


async def send_fan(client, room, state, action, reason, ref_ts):
    if state.last_cmd == action and time.monotonic() - state.last_cmd_time < RESEND_AFTER_S:
        return False  # already asked, give the room time to respond
    cmd = {"cmd": action, "source": "rules", "reason": reason, "ts": now_ms(), "ref_ts": ref_ts}
    await client.publish(f"actuators/{room}/fan", json.dumps(cmd), qos=1)
    state.last_cmd, state.last_cmd_time = action, time.monotonic()
    print(f"[{room}] fan {action} ({reason})")
    return True


async def handle_reading(client, states, topic_room, data):
    room = data["room"]
    s = states.setdefault(room, RoomState())
    s.last_seen = time.monotonic()
    await mark_online(client, room, s)
    co2, fan = data["co2"], data["fan"]

    if s.manual is not None:
        pass  # manual hold: leave the fan alone, but keep checking the alert rules below
    elif co2 >= CO2_ON and fan == 0:
        if await send_fan(client, room, s, "ON", f"co2>={CO2_ON}", data["ts"]):
            await send_alert(client, room, "WARNING", "co2_high", co2, f"CO2 above {CO2_ON} ppm")
    elif co2 <= CO2_OFF and fan == 1:
        reason = f"co2<={CO2_OFF}, room empty" if data["occupied"] == 0 else f"co2<={CO2_OFF}"
        await send_fan(client, room, s, "OFF", reason, data["ts"])

    if co2 >= CO2_CRITICAL and not s.critical:
        s.critical = True
        await send_alert(client, room, "CRITICAL", "co2_high", co2, f"CO2 above {CO2_CRITICAL} ppm")
    elif co2 < CO2_CRITICAL - 100:
        s.critical = False

    uncomfortable = data["temp"] > TEMP_MAX or not (RH_MIN <= data["rh"] <= RH_MAX)
    if uncomfortable and not s.comfort:
        s.comfort = True
        await send_alert(client, room, "WARNING", "comfort", data["temp"],
                         f"temp {data['temp']} C, RH {data['rh']} %")
    elif not uncomfortable:
        s.comfort = False


async def mark_online(client, room, s):
    s.offline = False
    if s.alerted:
        s.alerted = False
        await send_alert(client, room, "INFO", "device_offline", 0, "Room back online")


async def mark_offline(client, room, s, why):
    s.offline = True
    if not s.alerted:
        s.alerted = True
        await send_alert(client, room, "WARNING", "device_offline", 0, why)


async def handle_status(client, states, room, payload, retained):
    """React to the online/offline status each room publishes (offline = its Last Will)."""
    try:
        state = str(json.loads(payload).get("state", "")).lower()
    except (ValueError, AttributeError):
        return
    s = states.setdefault(room, RoomState())
    if retained:
        s.offline = state == "offline"  # old news from before we started: record it, no alert
    elif state == "offline":
        await mark_offline(client, room, s, "Room disconnected (Last Will)")
    elif state == "online":
        await mark_online(client, room, s)


async def watch_silence(client, states):
    """Every few seconds, flag rooms that have stopped sending readings."""
    while True:
        await asyncio.sleep(CHECK_EVERY_S)
        now = time.monotonic()
        for room, s in list(states.items()):
            if s.last_seen is not None and not s.alerted and now - s.last_seen > SILENCE_S:
                await mark_offline(client, room, s, f"No reading for {SILENCE_S} s")


async def handle_command(client, states, room, payload):
    """Track manual holds from commands published on actuators/<room>/fan."""
    try:
        cmd = json.loads(payload)
        action = str(cmd.get("cmd", "")).upper()
        source = cmd.get("source")
    except (ValueError, AttributeError):
        return  # not ours to report; the room itself ignores malformed commands
    if source != "manual":
        return  # our own rules commands also arrive here
    s = states.setdefault(room, RoomState())
    if action in ("ON", "OFF"):
        s.manual = action
        await send_alert(client, room, "INFO", "manual_override", 1 if action == "ON" else 0,
                         f"Manual hold: fan {action} until released")
    elif action == "AUTO" and s.manual is not None:
        s.manual = None
        s.last_cmd = None  # let the rules act on the very next reading
        await send_alert(client, room, "INFO", "manual_override", 0,
                         "Manual hold released, automatic control resumed")


async def route(client, states, msg):
    """Send each incoming message to the right handler."""
    parts = msg.topic.value.split("/")
    if parts[0] == "actuators":
        await handle_command(client, states, parts[1], msg.payload)
    elif parts[0] == "status":
        await handle_status(client, states, parts[1], msg.payload, msg.retain)
    else:
        topic_room = parts[-1]
        try:
            data = json.loads(msg.payload)
        except ValueError:  # includes an empty message and text that is not UTF-8
            data = None
            problem = "not valid JSON"
        else:
            problem = check_reading(data, topic_room)
        if problem:
            await send_alert(client, topic_room, "INFO", "bad_payload", 0, f"reading rejected: {problem}")
            return
        await handle_reading(client, states, topic_room, data)


async def main():
    load_dotenv()
    tls = aiomqtt.TLSParameters(ca_certs=ca_path()) if os.getenv("MQTT_TLS") == "1" else None
    host = os.getenv("MQTT_HOST", "localhost")
    port = int(os.getenv("MQTT_PORT", "1883"))
    states = {}

    while True:
        try:
            async with aiomqtt.Client(
                hostname=host, port=port, identifier="rules-engine",
                username=os.getenv("RULES_USER") or None, password=os.getenv("RULES_PASS") or None,
                tls_params=tls,
            ) as client:
                await client.subscribe("metrics/+", qos=0)
                await client.subscribe("actuators/+/fan", qos=1)
                await client.subscribe("status/+", qos=1)
                print(f"Rules engine connected to {host}:{port}, watching metrics/+, actuators/+/fan and status/+")
                watchdog = asyncio.create_task(watch_silence(client, states))
                try:
                    async for msg in client.messages:
                        try:
                            await route(client, states, msg)
                        except aiomqtt.MqttError:
                            raise
                        except Exception as err:  # one bad message must never stop the engine
                            print(f"Skipped a message on {msg.topic.value}: {err!r}")
                finally:
                    watchdog.cancel()
        except aiomqtt.MqttError as err:
            print(f"Connection problem ({err}), retrying in 3 s")
            await asyncio.sleep(3)


if __name__ == "__main__":
    if sys.platform.startswith("win"):
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Stopped.")

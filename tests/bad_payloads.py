"""Phase 4 test: how does SmartAir handle invalid payloads?

Sends six bad readings to metrics/R001 (logged in as R001 over TLS) and
prints every alert the system raises for R001 while it runs.
Start the stack and the rules engine first, then from the repo's top folder:
    py tests/bad_payloads.py
"""

import json
import os
import sys
import time

import paho.mqtt.client as mqtt
from dotenv import load_dotenv

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(ROOT, ".env"))
HOST, PORT = os.getenv("MQTT_HOST", "localhost"), int(os.getenv("MQTT_PORT", "8883"))
CA = os.getenv("MQTT_CA") or None
if CA and not os.path.isabs(CA):
    CA = os.path.join(ROOT, CA)


def reading(**changes):
    r = {"room": "R001", "ts": int(time.time() * 1000), "seq": 0, "co2": 600, "temp": 24.0,
         "rh": 50.0, "occupied": 1, "fan": 0}
    r.update(changes)
    return json.dumps(r)


CASES = [
    ("1 Not JSON", lambda: "hello"),
    ("2 JSON but not an object", lambda: "[1, 2, 3]"),
    ("3 Missing fields", lambda: json.dumps({"room": "R001", "ts": int(time.time() * 1000), "co2": 600})),
    ("4 Wrong type (co2 = \"high\")", lambda: reading(co2="high")),
    ("5 Impossible value (co2 = 99999)", lambda: reading(co2=99999)),
    ("6 Empty message", lambda: ""),
]

alerts = []


def client(name, user, password):
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=name)
    c.username_pw_set(user, password)
    if os.getenv("MQTT_TLS") == "1":
        c.tls_set(ca_certs=CA)
    c.connect(HOST, PORT)
    c.loop_start()
    return c


def on_alert(_c, _u, msg):
    alerts.append((time.time(), json.loads(msg.payload)))


watch = client("test-watch", os.getenv("MONITOR_USER", "monitor"), os.getenv("MONITOR_PASS"))
watch.on_message = on_alert
watch.subscribe("alerts/R001", qos=1)
sender = client("test-bad-payloads", "R001", os.getenv("ROOM_PASS"))
time.sleep(1)

print(f"Sending invalid payloads to metrics/R001 on {HOST}:{PORT}\n")
print(f"{'Case':36s} Alert raised by the system")
print("-" * 100)
for label, make in CASES:
    alerts.clear()
    sender.publish("metrics/R001", make(), qos=1).wait_for_publish()
    time.sleep(2)
    got = "; ".join(f"{a['level']} {a['type']}: {a['msg']}" for _, a in alerts) or "(no alert)"
    print(f"{label:36s} {got}")
sender.loop_stop(); watch.loop_stop()
print("\nNow check that the rules engine is still running and R001 still works normally.")

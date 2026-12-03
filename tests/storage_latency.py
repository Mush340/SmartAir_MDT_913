"""Phase 4 test: how long until a reading can be shown in Grafana?

Publishes 10 readings as room R200 (a room that is not being simulated) and,
for each one, polls InfluxDB until the point can be read back. That is the
earliest moment a Grafana panel can show it; Grafana then shows it at its
next refresh (every 5 s), so the time to screen is the stored time plus 0-5 s.
Run from the repo's top folder with the Docker stack running:
    py tests/storage_latency.py
"""

import json
import os
import random
import statistics
import time
import urllib.request

import paho.mqtt.client as mqtt
from dotenv import load_dotenv

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(ROOT, ".env"))
HOST, PORT = os.getenv("MQTT_HOST", "localhost"), int(os.getenv("MQTT_PORT", "8883"))
CA = os.getenv("MQTT_CA") or None
if CA and not os.path.isabs(CA):
    CA = os.path.join(ROOT, CA)
INFLUX = "http://localhost:8086"
ORG, TOKEN = os.getenv("INFLUX_ORG", "smartair"), os.getenv("INFLUX_TOKEN")
ROOM, COUNT, TIMEOUT_S = "R200", 10, 20


def stored(seq):
    flux = (f'from(bucket: "smartair") |> range(start: -15m) '
            f'|> filter(fn: (r) => r._measurement == "room_metrics" and r.room == "{ROOM}" '
            f'and r._field == "seq" and r._value == {seq})')
    req = urllib.request.Request(f"{INFLUX}/api/v2/query?org={ORG}", data=flux.encode(), method="POST",
                                 headers={"Authorization": f"Token {TOKEN}", "Content-Type": "application/vnd.flux",
                                          "Accept": "application/csv"})
    with urllib.request.urlopen(req, timeout=5) as resp:
        return "_result" in resp.read().decode()


client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="test-storage-latency")
client.username_pw_set(ROOM, os.getenv("ROOM_PASS"))
if os.getenv("MQTT_TLS") == "1":
    client.tls_set(ca_certs=CA)
client.connect(HOST, PORT)
client.loop_start()
time.sleep(1)

print(f"Publishing {COUNT} readings as {ROOM} and timing until each is stored in InfluxDB\n")
print(f"{'Reading':>8}  {'Published':>10}  {'Stored after':>13}")
results = []
base = random.randint(1_000_000, 9_000_000)
for i in range(COUNT):
    seq = base + i
    reading = {"room": ROOM, "ts": int(time.time() * 1000), "seq": seq, "co2": 600, "temp": 24.0,
               "rh": 50.0, "occupied": 0, "fan": 0}
    t0 = time.monotonic()
    client.publish(f"metrics/{ROOM}", json.dumps(reading), qos=1).wait_for_publish()
    while time.monotonic() - t0 < TIMEOUT_S and not stored(seq):
        time.sleep(0.1)
    delay = time.monotonic() - t0
    found = delay < TIMEOUT_S
    if found:
        results.append(delay)
    print(f"{i + 1:>8}  {time.strftime('%H:%M:%S'):>10}  {f'{delay:.2f} s' if found else 'NOT STORED':>13}")
    time.sleep(random.uniform(0.5, 2.5))  # spread the readings across Telegraf's 5 s flush cycle
client.loop_stop()

if results:
    print(f"\nStored: {len(results)}/{COUNT}   min {min(results):.2f} s   median {statistics.median(results):.2f} s"
          f"   max {max(results):.2f} s")
    print(f"Time until visible in Grafana = stored time + up to 5 s refresh -> at most about "
          f"{max(results) + 5:.1f} s")

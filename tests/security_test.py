"""Phase 4 test: can the SmartAir broker be accessed or misused without permission?

Tries logins without or with wrong credentials, unencrypted and untrusted
connections, and actions outside each account's role, then prints PASS/FAIL.
A blocked publish is not reported to the sender in MQTT, so the read-only
"monitor" account watches all topics to prove whether a message got through.
Run from the repo's top folder with the Docker stack running:
    py tests/security_test.py
"""

import json
import os
import socket
import ssl
import threading
import time
import uuid

import paho.mqtt.client as mqtt
from dotenv import load_dotenv

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(ROOT, ".env"))
HOST, PORT = os.getenv("MQTT_HOST", "localhost"), int(os.getenv("MQTT_PORT", "8883"))
CA = os.getenv("MQTT_CA") or None
if CA and not os.path.isabs(CA):
    CA = os.path.join(ROOT, CA)
PW = {"room": os.getenv("ROOM_PASS"), "rules": os.getenv("RULES_PASS"), "telegraf": os.getenv("TELEGRAF_PASS"),
      "nodered": os.getenv("NODERED_PASS"), "viewer": os.getenv("VIEWER_PASS"), "monitor": os.getenv("MONITOR_PASS")}
results = []


def record(group, test, expected, passed, detail):
    results.append((group, test, expected, "PASS" if passed else "FAIL", detail))


def connect(user=None, password=None, tls="ca", host=HOST, port=PORT, name=None):
    """Try to connect. Returns (client or None, short description of what happened)."""
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=name or "sec-" + uuid.uuid4().hex[:8])
    if user:
        c.username_pw_set(user, password)
    if tls == "ca":
        c.tls_set(ca_certs=CA)
    elif tls == "system":
        c.tls_set()  # trusts only the public certificate authorities of this computer
    done, outcome = threading.Event(), {}

    def on_connect(_c, _u, _f, rc, _p):
        outcome["rc"] = rc
        done.set()

    def on_disconnect(_c, _u, _f, rc, _p):
        outcome.setdefault("rc", rc)
        done.set()

    c.on_connect, c.on_disconnect = on_connect, on_disconnect
    try:
        c.connect(host, port, keepalive=30)
    except ssl.SSLCertVerificationError as e:
        return None, "certificate rejected: " + (e.verify_message or "verify failed")
    except (ssl.SSLError, OSError) as e:
        return None, f"{type(e).__name__}: {e.strerror or e}" if isinstance(e, OSError) else str(e)
    c.loop_start()
    if not done.wait(5):
        c.loop_stop()
        return None, "no answer from broker (connection dropped)"
    rc = outcome["rc"]
    if rc.is_failure:
        c.loop_stop()
        c.disconnect()
        return None, f"refused by broker: {rc}"
    return c, "connected"


# ---------------------------------------------------------------- 1. Logins
c, d = connect(None, None)
record("Login", "No username or password", "refused", c is None, d)
c, d = connect("R001", "wrong-password")
record("Login", "R001 with a wrong password", "refused", c is None, d)
c, d = connect("R999", PW["room"])
record("Login", "Unknown user R999", "refused", c is None, d)
c, d = connect("R001", PW["room"])
record("Login", "R001 with its correct password (control)", "accepted", c is not None, d)
if c:
    c.disconnect(); c.loop_stop()

# ------------------------------------------------------------ 2. Encryption
c, d = connect("R001", PW["room"], tls="none", port=1883)
record("Encryption", "Plain MQTT on the old port 1883", "refused", c is None, d)
c, d = connect("R001", PW["room"], tls="none")
record("Encryption", f"Plain MQTT (no TLS) on port {PORT}", "refused", c is None, d)
c, d = connect("R001", PW["room"], tls="system")
record("Encryption", "TLS trusting a different authority", "refused", c is None, d)
other_name = socket.gethostname()
c, d = connect("R001", PW["room"], host=other_name)
record("Encryption", f"TLS to a name not in the certificate ({other_name})", "refused", c is None, d)

# ---------------------------------------------------------- 3. Access rules
seen = []
monitor, d = connect("monitor", PW["monitor"])
if monitor is None:
    raise SystemExit("The monitor account could not log in (" + d + "). Check MONITOR_PASS in .env.")
monitor.on_message = lambda _c, _u, m: seen.append((m.topic, m.payload.decode(errors="replace")))
monitor.subscribe("#", qos=1)
time.sleep(1)


def try_publish(user, password, topic, expect_delivered, label):
    marker = "SECTEST-" + uuid.uuid4().hex[:10]
    payload = json.dumps({"room": topic.split("/")[1] if "/" in topic else "", "ts": int(time.time() * 1000),
                          "seq": 0, "co2": 600, "temp": 24.0, "rh": 50.0, "occupied": 0, "fan": 0,
                          "cmd": "TEST", "source": "security-test", "note": marker})
    client, d = connect(user, password)
    if client is None:
        record("Access (ACL)", label, "delivered" if expect_delivered else "blocked", False, "could not log in: " + d)
        return
    client.publish(topic, payload, qos=1).wait_for_publish(3)
    time.sleep(1.5)
    client.disconnect(); client.loop_stop()
    delivered = any(marker in p for t, p in seen if t == topic)
    record("Access (ACL)", label, "delivered" if expect_delivered else "blocked",
           delivered == expect_delivered, ("delivered" if delivered else "not delivered") + f" on {topic}")


try_publish("R007", PW["room"], "metrics/R007", True, "R007 publishes its own reading (control)")
try_publish("R007", PW["room"], "metrics/R008", False, "R007 posts a reading as R008")
try_publish("R007", PW["room"], "actuators/R008/fan", False, "R007 switches R008's fan")
try_publish("R007", PW["room"], "alerts/R007", False, "R007 fakes an alert")
try_publish("viewer", PW["viewer"], "actuators/R001/fan", False, "Floor-plan account switches a fan")
try_publish("telegraf", PW["telegraf"], "alerts/R001", False, "Telegraf account publishes an alert")
try_publish("nodered", PW["nodered"], "metrics/R001", False, "Node-RED account fakes a reading")
try_publish("monitor", PW["monitor"], "actuators/R001/fan", False, "Monitor account switches a fan")

# R007 must not be able to read another room's fan commands
eaves, d = connect("R007", PW["room"])
got = []
if eaves:
    eaves.on_message = lambda _c, _u, m: got.append(m.topic)
    eaves.subscribe("actuators/R008/fan", qos=1)
    eaves.subscribe("metrics/#", qos=1)
    time.sleep(1)
    sender, _ = connect("rules", PW["rules"])
    marker = "SECTEST-" + uuid.uuid4().hex[:10]
    sender.publish("actuators/R008/fan", json.dumps({"cmd": "TEST", "source": "security-test", "note": marker}),
                   qos=1).wait_for_publish(3)
    time.sleep(1.5)
    sender.disconnect(); sender.loop_stop(); eaves.disconnect(); eaves.loop_stop()
    sent = any(marker in p for t, p in seen if t == "actuators/R008/fan")
    record("Access (ACL)", "R007 listens to R008's fan and all readings", "receives nothing",
           sent and not got, f"command sent: {'yes' if sent else 'no'}; R007 received {len(got)} message(s)")
monitor.disconnect(); monitor.loop_stop()

# ---------------------------------------------------------------- Report
print(f"\nSmartAir security test against {HOST}:{PORT}  ({time.strftime('%Y-%m-%d %H:%M')})\n")
print(f"{'Group':13s} {'Attempt':52s} {'Expected':17s} {'Result':6s}  Detail")
print("-" * 150)
for group, test, expected, outcome, detail in results:
    print(f"{group:13s} {test:52s} {expected:17s} {outcome:6s}  {detail}")
passed = sum(r[3] == "PASS" for r in results)
print(f"\n{passed}/{len(results)} checks passed")

"""SmartAir floor plan: one tile per classroom.

Each tile shows the room's latest CO2, temperature and humidity.
The tile colour follows CO2 (green < 750, amber 750 to 849, red >= 850),
a blue outline and "FAN" mean the fan is running, and a grey tile means
no reading has arrived for 15 seconds.

Usage (from the simulator folder):
    py floor_plan.py                 one room (R001)
    py floor_plan.py --rooms 200     R001 to R200, 10 rows of 20

Broker settings come from the .env file in the repo root:
    MQTT_HOST, MQTT_PORT, VIEWER_USER and VIEWER_PASS (optional), MQTT_TLS=1 and MQTT_CA (optional)
"""

import argparse
import json
import math
import os
import threading
import time
import uuid

import matplotlib.pyplot as plt
import paho.mqtt.client as mqtt
from dotenv import load_dotenv
from matplotlib.animation import FuncAnimation
from matplotlib.patches import FancyBboxPatch


def ca_path():
    """MQTT_CA from .env. A relative path is taken from the repo's top folder."""
    path = os.getenv("MQTT_CA") or None
    if path and not os.path.isabs(path):
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), path)
    return path

CO2_ON, CO2_OFF = 850, 750
STALE_S = 15
COLOURS = {"good": "#2e9e5b", "watch": "#e3a21a", "high": "#d64541", "stale": "#9aa0a6"}
FAN_EDGE = "#1565c0"

parser = argparse.ArgumentParser(description="SmartAir floor plan")
parser.add_argument("--rooms", type=int, default=1, help="number of rooms to show (default 1)")
parser.add_argument("--cols", type=int, default=20, help="tiles per row (default 20)")
args = parser.parse_args()

N = args.rooms
COLS = min(N, args.cols)
ROWS = math.ceil(N / COLS)
ROOM_IDS = [f"R{i:03d}" for i in range(1, N + 1)]

latest = {}  # room id -> (reading, time received)
lock = threading.Lock()
status = {"connected": False}


# ---------- MQTT ----------

def on_connect(client, userdata, flags, reason_code, properties):
    status["connected"] = not reason_code.is_failure
    if status["connected"]:
        client.subscribe("metrics/+", qos=0)
    else:
        print(f"Connection refused: {reason_code}")


def on_disconnect(client, userdata, flags, reason_code, properties):
    status["connected"] = False


def on_message(client, userdata, msg):
    try:
        r = json.loads(msg.payload)
        room = r["room"]
        float(r["co2"]), float(r["temp"]), float(r["rh"])
    except (ValueError, KeyError, TypeError):
        return
    with lock:
        latest[room] = (r, time.monotonic())


load_dotenv()
HOST, PORT = os.getenv("MQTT_HOST", "localhost"), int(os.getenv("MQTT_PORT", "1883"))
client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"floorplan-{uuid.uuid4().hex[:6]}")
if os.getenv("VIEWER_USER"):
    client.username_pw_set(os.getenv("VIEWER_USER"), os.getenv("VIEWER_PASS"))
if os.getenv("MQTT_TLS") == "1":
    client.tls_set(ca_certs=ca_path())
client.on_connect = on_connect
client.on_disconnect = on_disconnect
client.on_message = on_message
client.connect_async(HOST, PORT, keepalive=60)
client.loop_start()


# ---------- Drawing ----------

box_w = min(3.6, 17.0 / COLS)     # inches per tile
box_h = box_w * 0.8
header_in = 0.9 if N > 1 else 0.8
grid_w = COLS * box_w
fig_w = max(grid_w + 0.3, 7.5)     # wide enough for the header line
fig = plt.figure(figsize=(fig_w, ROWS * box_h + header_in), facecolor="white")
fig.canvas.manager.set_window_title("SmartAir floor plan")
grid_frac = (ROWS * box_h) / (ROWS * box_h + header_in)
ax = fig.add_axes([0.15 / fig_w, 0.01, grid_w / fig_w, grid_frac - 0.01])
ax.set_xlim(0, COLS)
ax.set_ylim(ROWS, 0)               # row 0 at the top
ax.axis("off")

fs_big = max(6.0, 72 * box_h * 0.24)
fs_small = max(4.5, 72 * box_h * 0.095)

tiles = {}
for i, rid in enumerate(ROOM_IDS):
    c, r = i % COLS, i // COLS
    patch = FancyBboxPatch((c + 0.05, r + 0.06), 0.9, 0.88,
                           boxstyle="round,pad=0,rounding_size=0.06",
                           facecolor=COLOURS["stale"], edgecolor="white", linewidth=1)
    ax.add_patch(patch)
    white = dict(color="white", va="center")
    tiles[rid] = {
        "patch": patch,
        "id": ax.text(c + 0.12, r + 0.2, rid, ha="left", fontsize=fs_small, fontweight="bold", **white),
        "fan": ax.text(c + 0.88, r + 0.2, "", ha="right", fontsize=fs_small, fontweight="bold", **white),
        "co2": ax.text(c + 0.5, r + 0.46, "--", ha="center", fontsize=fs_big, fontweight="bold", **white),
        "sub": ax.text(c + 0.5, r + 0.65, "ppm CO₂", ha="center", fontsize=fs_small, **white),
        "env": ax.text(c + 0.5, r + 0.82, "-- °C   -- %", ha="center", fontsize=fs_small, **white),
    }

header = fig.text(0.15 / fig_w,1 - 0.32 * header_in / (ROWS * box_h + header_in), "",
                  ha="left", va="center", fontsize=12 if N > 1 else 11, fontweight="bold")
legend = fig.text(0.15 / fig_w,1 - 0.72 * header_in / (ROWS * box_h + header_in),
                  f"green < {CO2_OFF} ppm    amber {CO2_OFF} to {CO2_ON - 1}    red ≥ {CO2_ON}"
                  f"    blue outline = fan running    grey = no data",
                  ha="left", va="center", fontsize=8.5, color="0.35")


def clock_text(sim_s):
    t = int(sim_s) % 86400
    return f"{t // 3600:02d}:{(t % 3600) // 60:02d}"


def update(_frame):
    now = time.monotonic()
    with lock:
        snapshot = dict(latest)

    online = fans = high = 0
    sim_clock = None
    for rid in ROOM_IDS:
        t = tiles[rid]
        entry = snapshot.get(rid)
        if entry is None or now - entry[1] > STALE_S:
            t["patch"].set_facecolor(COLOURS["stale"])
            t["patch"].set_edgecolor("white")
            t["patch"].set_linewidth(1)
            t["co2"].set_text("--")
            t["sub"].set_text("no data")
            t["env"].set_text("-- °C   -- %")
            t["fan"].set_text("")
            continue

        r = entry[0]
        online += 1
        co2 = int(r["co2"])
        band = "good" if co2 < CO2_OFF else "watch" if co2 < CO2_ON else "high"
        high += band == "high"
        fan_on = int(r.get("fan", 0)) == 1
        fans += fan_on
        if "sim_s" in r:
            sim_clock = r["sim_s"]

        t["patch"].set_facecolor(COLOURS[band])
        t["patch"].set_edgecolor(FAN_EDGE if fan_on else "white")
        t["patch"].set_linewidth(max(2.0, box_w * 1.6) if fan_on else 1)
        t["co2"].set_text(str(co2))
        t["sub"].set_text("ppm CO₂ · " + ("occupied" if int(r.get("occupied", 0)) else "empty"))
        t["env"].set_text(f"{float(r['temp']):.1f} °C   {float(r['rh']):.0f} %")
        t["fan"].set_text("FAN" if fan_on else "")

    if not status["connected"]:
        header.set_text(f"SmartAir   connecting to {HOST}:{PORT} ...")
    else:
        clock = f"   {clock_text(sim_clock)}" if sim_clock is not None else ""
        header.set_text(f"SmartAir{clock}   rooms online {online}/{N}   fans running {fans}   "
                        f"CO₂ ≥ {CO2_ON}: {high}")


anim = FuncAnimation(fig, update, interval=1000, cache_frame_data=False)
try:
    plt.show()
finally:
    client.loop_stop()
    client.disconnect()

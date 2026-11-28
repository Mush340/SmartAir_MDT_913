# MQTT interface (agreed by both members)

This file is the contract between the device/rules side and the storage/dashboard side.
Change it only after both members agree.

## Broker

| Item | Value |
|---|---|
| Broker | Eclipse Mosquitto |
| Port (local, username/password) | 1883 |
| Port (TLS) | 8883 |

## Topics

`<id>` is the room ID, for example `room101`.

| Topic | Published by | Subscribed by | Purpose |
|---|---|---|---|
| `sensors/<id>/telemetry` | Room node | Rules engine, Telegraf, Node-RED | Sensor readings every 5 s |
| `devices/<id>/status` | Room node | Telegraf, Node-RED | online / offline (retained, Last Will) |
| `actuators/<id>/fan` | Rules engine, Node-RED | Room node | Fan command |
| `alerts/<id>` | Rules engine | Telegraf, Node-RED | Alerts |
| `metrics/<id>` | Rules engine | Telegraf | Latency measurements |

Wildcards such as `sensors/+/telemetry` or `metrics/#` are only used when subscribing, never when publishing.

## Message formats (JSON)

Telemetry (`sensors/<id>/telemetry`):

```json
{"deviceID": "room101", "ts": 1764331200.123, "co2": 980, "temp": 24.5, "rh": 45.0, "occupied": true, "fan": "OFF"}
```

| Field | Unit / type |
|---|---|
| deviceID | string |
| ts | Unix time in seconds (float) |
| co2 | ppm (integer) |
| temp | °C |
| rh | % relative humidity |
| occupied | true / false (PIR) |
| fan | "ON" / "OFF" (current state) |

Fan command (`actuators/<id>/fan`):

```json
{"cmd": "ON", "source": "rules", "ts": 1764331200.140, "ref_ts": 1764331200.123}
```

`source` is "rules" or "manual". `ref_ts` is the ts of the reading that triggered the command (used for latency).

Status (`devices/<id>/status`):

```json
{"deviceID": "room101", "status": "online"}
```

Alert (`alerts/<id>`):

```json
{"deviceID": "room101", "level": "WARNING", "msg": "CO2 above 1000 ppm", "ts": 1764331200.2}
```

## Control rules

| Rule | Condition | Action |
|---|---|---|
| Ventilation on | CO2 > 1000 ppm | Fan ON |
| Ventilation off | CO2 < 800 ppm (hysteresis) | Fan OFF |
| Energy saving | Room empty and CO2 <= 800 ppm | Fan OFF |
| Comfort alert | T > 30 °C or RH outside 30 to 70 % | Alert |
| Device health | No reading for 3 cycles (15 s) | Alert |

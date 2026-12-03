# SmartAir Interface Spec

Dec 1, 2026 · @Musharraf

## Purpose and ownership

This spec fixes the topics, payloads and storage format shared by both halves of SmartAir, so the simulator and the dashboard can be built in parallel. Anything not listed here can be changed freely by its owner.

| Part | Owner | Reads | Writes |
| --- | --- | --- | --- |
| Room simulator (200 rooms, Python) | Musharraf | Fan commands | Telemetry, status |
| Rules engine (Python) | Musharraf | Telemetry | Fan commands, alerts |
| Python floor-plan window | Musharraf | Telemetry | Nothing |
| Mosquitto broker (TLS, ACLs) | Musharraf | All | All |
| Telegraf | Bashayer | Telemetry, alerts | InfluxDB |
| InfluxDB | Bashayer | Telegraf | Grafana queries |
| Grafana dashboard | Bashayer | InfluxDB | Nothing |
| Node-RED manual control | Bashayer | Telemetry | Fan commands |

A change to anything in this document should be agreed by both of us first, since it breaks the other side.

## Room IDs and broker

Rooms are numbered `R001` to `R200`, always three digits, and the same ID is used as the MQTT client ID, the MQTT username, the topic segment and the InfluxDB tag.

The broker is the local Mosquitto container. Every client connects with its own username and password.

| Setting | Value |
| --- | --- |
| Host (inside Docker) | `mosquitto` |
| Host (from the laptop) | `localhost` |
| Port, TLS | 8883 |
| Port, plain (MQTTX testing only, localhost) | 1883 |
| Room usernames | `R001` to `R200` |
| Service usernames | `rules`, `telegraf`, `nodered` |
| CA certificate | `certs/ca.crt` in the repo |

The ACL uses Mosquitto's `%u` pattern, so room `R007` can only publish to its own topics and read its own fan command:

```
pattern write metrics/%u
pattern write status/%u
pattern read actuators/%u/fan
```

The service accounts get wildcard access matching their role in the topics table below.

## MQTT topics

Four topic families carry everything. Publishers always use the full topic with the room ID; wildcards (`+`, `#`) appear only in subscriptions.

| Topic | Publisher | Subscribers | QoS | Retained | Rate |
| --- | --- | --- | --- | --- | --- |
| `metrics/<room>` | Room | Rules engine, Telegraf, Python window, Node-RED (`metrics/+`) | 0 | No | Every 5 s per room |
| `actuators/<room>/fan` | Rules engine, Node-RED | That room only | 1 | No | On change |
| `alerts/<room>` | Rules engine | Telegraf, Node-RED, ntfy bridge (`alerts/+`) | 1 | No | On event |
| `status/<room>` | Room (Last Will on disconnect) | Rules engine, Telegraf (`status/+`) | 1 | Yes | On connect and disconnect |

At 200 rooms this is 40 telemetry messages per second, plus occasional commands and alerts.

## Payload formats

All payloads are flat JSON in UTF-8. Timestamps `ts` are Unix epoch in milliseconds (UTC), and on/off values are integers 0 or 1 rather than booleans, because InfluxDB and Grafana handle numbers more simply.

### Telemetry: `metrics/<room>`

```json
{"room": "R001", "ts": 1764582600123, "seq": 1532, "co2": 812, "temp": 24.6, "rh": 48.2, "occupied": 1, "fan": 0}
```

| Field | Type | Unit | Range |
| --- | --- | --- | --- |
| `room` | string |  | `R001` to `R200` |
| `ts` | integer | ms since epoch |  |
| `seq` | integer |  | Counts up by 1 per message, used to detect lost messages |
| `co2` | integer | ppm | 400 to 5000 |
| `temp` | float, 1 decimal | °C | 15 to 40 |
| `rh` | float, 1 decimal | % | 0 to 100 |
| `occupied` | integer |  | 1 = PIR detects people, 0 = empty |
| `fan` | integer |  | Actual fan state: 1 = running, 0 = off |

`fan` reports what the room is actually doing, so Grafana and Node-RED can show fan state from telemetry alone.

### Fan command: `actuators/<room>/fan`

```json
{"cmd": "ON", "source": "rules", "reason": "co2>=850", "ts": 1764582600187, "ref_ts": 1764582600123}
```

- `cmd`: `"ON"`, `"OFF"` or `"AUTO"`. `AUTO` is sent only by Node-RED, to release a manual hold; rooms ignore it.
- `source`: `"rules"` or `"manual"` (Node-RED)
- `reason`: short free text, for logs
- `ref_ts`: the `ts` of the reading that triggered the command. The room logs the time it receives the command, and the difference gives the end-to-end latency for the Phase 4 test. Node-RED can leave it out.

### Alert: `alerts/<room>`

```json
{"room": "R001", "ts": 1764582600190, "level": "WARNING", "type": "co2_high", "value": 862, "msg": "CO2 above 850 ppm"}
```

- `level`: `INFO`, `WARNING` or `CRITICAL`
- `type`: `co2_high`, `comfort`, `device_offline`, `bad_payload`, `manual_override`
- `value`: the reading that caused it, or 0 if none

### Status: `status/<room>` (retained)

```json
{"room": "R001", "state": "online", "ts": 1764582600000}
```

The room publishes `online` when it connects. It registers a Last Will with `"state": "offline"`, so the broker publishes that if the room drops without disconnecting cleanly.

## Control thresholds

The fan turns ON at 850 ppm and OFF at 750 ppm; these match the Business Model Canvas. Grafana's colour bands should use the same numbers.

| Rule | Condition | Action |
| --- | --- | --- |
| Ventilation ON | CO₂ ≥ 850 ppm | Fan ON, WARNING alert `co2_high` |
| Ventilation OFF | CO₂ ≤ 750 ppm | Fan OFF |
| Critical CO₂ | CO₂ ≥ 2000 ppm | CRITICAL alert `co2_high` |
| Energy saving | Room empty and CO₂ ≤ 750 ppm | Fan OFF |
| Comfort | Temp > 30 °C, or RH < 30 % or > 70 % | WARNING alert `comfort` |
| Manual hold | Node-RED sends `ON` or `OFF` with `source: manual` | Fan rules skipped for that room until Node-RED sends `AUTO`; CRITICAL and comfort alerts still run; INFO alert `manual_override` at the start and end of the hold |
| Device health | No telemetry for 15 s (3 missed readings), or status `offline` | WARNING alert `device_offline` |

Between 750 and 850 ppm the fan keeps its current state, which stops it switching on and off around a single threshold.

## InfluxDB and Grafana

Telegraf stores telemetry and alerts in one bucket, `smartair`, with `room` as a tag so every panel can filter or group by room. The point's timestamp comes from the payload's `ts`, not the arrival time.

| Measurement | Source topic | Tag | Fields |
| --- | --- | --- | --- |
| `room_metrics` | `metrics/+` | `room` | `co2`, `temp`, `rh`, `occupied`, `fan`, `seq` |
| `alerts` | `alerts/+` | `room`, `level`, `type` | `value`, `msg` |
| `room_status` | `status/+` | `room` | `state` |

A starting point for the Telegraf input (one block per measurement):

```
[[inputs.mqtt_consumer]]
  servers = ["ssl://mosquitto:8883"]
  topics = ["metrics/+"]
  username = "telegraf"
  password = "${TELEGRAF_MQTT_PASSWORD}"
  tls_ca = "/etc/telegraf/certs/ca.crt"
  data_format = "json_v2"
  [[inputs.mqtt_consumer.json_v2]]
    measurement_name = "room_metrics"
    timestamp_path = "ts"
    timestamp_format = "unix_ms"
    [[inputs.mqtt_consumer.json_v2.tag]]
      path = "room"
    [[inputs.mqtt_consumer.json_v2.field]]
      path = "co2"
      type = "int"
```

The remaining fields follow the same pattern as `co2`.

### Dashboard panels

| Panel | Type | Notes |
| --- | --- | --- |
| School overview | Stat, one tile per room | Last `co2`; background green < 750, amber 750 to 849, red ≥ 850 |
| Fans running | Stat | Count of rooms whose last `fan` = 1 |
| Active alerts | Stat | Alerts in the last 15 min, split by level |
| Room trend | Time series | `co2` with 750 and 850 as threshold lines; `$room` variable to pick a room |
| Fan history | State timeline | `fan` over time for the selected rooms |
| Device status | Table | Rooms with `state` = offline |

Dashboard refresh is 5 s, matching the sampling interval.

## Testing before the simulator is ready

Grafana can be built against hand-made data. In MQTTX, connect to `localhost:1883` as `R001`, publish a few telemetry messages to `metrics/R001` with different `co2` values and a current `ts`, then repeat as `R002` and `R003`. Each message should appear in InfluxDB as a `room_metrics` point within a few seconds; if not, the Telegraf log usually shows a field or timestamp mismatch.

## Open points

- [x] Bashayer owns the Node-RED manual control
- [x] Manual override: a Node-RED command holds until released with `AUTO` (decided 4 Dec). The rules engine needs read access to `actuators/#` and `status/#` in the ACL.
- [ ] InfluxDB retention period for the demo bucket (suggest 30 days)
- [ ] Where the ntfy push alerts are sent from: rules engine directly, or a Node-RED flow on `alerts/+`

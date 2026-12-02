# SmartAir handover for Musharraf

Prepared by Bashayer, 2 December 2026

Hi Musharraf, this file sums up what I've built on the storage and dashboard side, how to run it, and what I need from you. It's written so you can also upload it to Claude together with `docs/INTERFACE_SPEC.md` and `docs/HANDOVER.md` and ask for help with any step.

Deadlines: final report on **5 December**, presentation and live demo on **6 December**.

## 1. Summary

Everything in section 4 of your handover is done and tested with all 200 rooms:

- **Storage:** Telegraf writes `metrics/+`, `alerts/+` and `status/+` into InfluxDB 2 (bucket `smartair`, 30-day retention).
- **Grafana dashboard:** 16 panels, 5 s refresh, live graphs, history, alerts and device status.
- **Node-RED dashboard:** room picker, live view, alert list and manual FAN ON / FAN OFF buttons.
- **ntfy push alerts:** a Node-RED flow on `alerts/+` pushes CRITICAL alerts to a phone.

In the 200-room run with `--faults 3` (R040, R084, R103), the dashboard showed 200 of 200 rooms reporting. R040 passed 2000 ppm, the Grafana alerts table showed a CRITICAL row, and a push for R040 (2320 ppm) and one for R084 (2003 ppm) arrived on my phone. Nothing was changed in `simulator/`, `rules/` or `broker/`.

## 2. What is in the repo

| File | What it does |
| --- | --- |
| `storage/compose-services.yml` | InfluxDB, Telegraf, Grafana and Node-RED services |
| `storage/telegraf.conf` | Three `mqtt_consumer` inputs with `json_v2`, timestamp from `ts` in ms |
| `storage/env.additions.example` | Extra `.env` lines for the new services and ntfy |
| `dashboards/grafana/provisioning/` | Grafana data source and dashboard loader |
| `dashboards/grafana/dashboards/smartair-overview.json` | The Grafana dashboard |
| `dashboards/nodered/Dockerfile`, `flows.json` | Node-RED with dashboard, fan buttons and ntfy flow |
| `docs/HANDOVER_TO_MUSHARRAF.md` | This file |

I added your `HANDOVER.md` section 3.9 with the same start steps, so the two files agree.

## 3. How to run it

1. Add the lines from `storage/env.additions.example` to your local `.env` and set `INFLUX_TOKEN`, `INFLUX_ADMIN_PASSWORD`, `GRAFANA_ADMIN_PASSWORD` and a hard-to-guess `NTFY_TOPIC`.
2. From the repo's top folder:
   ```
   docker compose -f docker-compose.yml -f storage/compose-services.yml up -d --build
   ```
   `docker ps` should list five containers: mosquitto, influxdb, telegraf, grafana and nodered.
3. Start the simulation as usual (`run_200rooms.bat` or `run_demo.bat`).
4. Open the pages.

| What | Address | Login |
| --- | --- | --- |
| Grafana | http://localhost:3000, folder "SmartAir" | `GRAFANA_ADMIN_USER` / `GRAFANA_ADMIN_PASSWORD` |
| InfluxDB | http://localhost:8086 | `INFLUX_ADMIN_USER` / `INFLUX_ADMIN_PASSWORD` |
| Node-RED dashboard | http://localhost:1880/ui | none |
| Node-RED editor | http://localhost:1880 | none |

To get push alerts, install the ntfy app and subscribe to your `NTFY_TOPIC`. The "Send test push" button on the Node-RED dashboard tests it.

If you change `INFLUX_ADMIN_PASSWORD` after the first start, InfluxDB ignores it. Remove the stored data with `docker compose -f docker-compose.yml -f storage/compose-services.yml down -v` and start again.

## 4. What I need from you

1. **Pull and run it once** on your laptop, with the demo (`run_demo.bat`), to check it works outside my Mac.
2. **Agree the shared-file change.** `docker-compose.yml` is a shared file, so I did not edit it. Either merge the services from `storage/compose-services.yml` into it, or tell me to keep the `-f` command.
3. **Decide the open points** (also in `HANDOVER.md` section 5):
   - Node-RED ownership: I built it and propose to keep it.
   - Manual override (below).
   - Retention: set to 30 days.
   - ntfy: built as a Node-RED flow, so the rules engine is unchanged.
4. **Decide the colour bands.** The spec and your floor-plan window use green below 750, amber 750 to 849 and red from 850 ppm. My Grafana CO2 cells use green below 850, amber from 850 and red from 2000 ppm. Tell me which to use and I will change the dashboard. It takes a few minutes.
5. **Tell me when the broker is secured** (logins, ACL, TLS on 8883). I will then update Telegraf and Node-RED. What your side needs to provide is in section 5.

## 5. When you secure the broker

Anonymous access on 1883 works for everything now. When you switch to logins, ACL and TLS:

- **Service accounts.** Telegraf (`telegraf`) needs read on `metrics/+`, `alerts/+` and `status/+`. Node-RED (`nodered`) needs read on `metrics/+` and `alerts/+`, and write on `actuators/+/fan`.
- **What I will change.** Add `username`, `password` and `tls_ca` to each of the three Telegraf inputs and switch the server to `ssl://mosquitto:8883`. Mount `certs/ca.crt` into the Telegraf and Node-RED containers. Give the Node-RED broker node its credentials. Pass `TELEGRAF_PASS` and `NODERED_PASS` from `.env` through the compose file.
- **What I need from you.** The passwords created in the password file, a CA certificate that lists `mosquitto` as a name (your handover says it already does), and a short message when it is ready.

## 6. Things I noticed on your side

These are observations from the runs, not changes I made.

- **Manual commands are overwritten.** The rules engine decides on every reading, so a Node-RED FAN OFF in a room above 850 ppm is reversed within a few readings, and so is a FAN ON in a room below 750 ppm. The Node-RED page says so. If a manual command should hold until released, it needs a flag in the rules engine, for example ignoring a room for a set time after a command with `source: "manual"`.
- **Repeated warnings.** R001's CO2 settled near 850 ppm and its fan switched on and off repeatedly, sending a WARNING at each cycle. Over 200 rooms this fills the alerts table. A minimum fan run time or a wider band would reduce it, and it supports the discussion section of the report. For now ntfy pushes only CRITICAL alerts, at most once per room and type every 10 minutes.
- **No device-offline alert yet.** The spec lists a `device_offline` alert, but `rules_engine.py` sends only `co2_high`, `comfort` and `bad_payload`. The Grafana "Devices offline" tile and device table use the retained `status/<room>` message, so they work, but no alert is raised.
- **Manual commands have no `ref_ts`.** Node-RED leaves it out, as the spec allows, so they do not appear in your latency figures.

## 7. Notes for Claude (if Musharraf asks you for help)

- `docs/INTERFACE_SPEC.md` is the agreed contract. Do not rename topics, change JSON field names or change the room ID format (`R001` to `R200`).
- InfluxDB layout: bucket `smartair`; measurement `room_metrics` (tag `room`; fields `co2`, `temp`, `rh`, `occupied`, `fan`, `seq`, `sim_s`); `alerts` (tags `room`, `level`, `type`; fields `value` as float, `msg`); `room_status` (tag `room`; field `state`). Timestamps come from `ts` in milliseconds. Telegraf also adds a `topic` tag.
- Inside Docker Compose the broker is `tcp://mosquitto:1883`. From the host it is `localhost:1883`.
- Node-RED fan commands: topic `actuators/<room>/fan`, QoS 1, payload `{"cmd":"ON"|"OFF","source":"manual","reason":"Node-RED manual","ts":...}`.
- The ntfy flow reads `NTFY_URL`, `NTFY_TOPIC` and `NTFY_MIN_LEVEL` from the Node-RED container's environment (set in the compose file from `.env`). It uses the public `ntfy.sh`, so anyone who knows the topic name can read the alerts.
- Grafana loads the dashboard from `dashboards/grafana/dashboards/` automatically. After editing the JSON in place, it reloads within about 10 seconds. Dashboard changes made in the Grafana editor are not written back to the file, so export them with the Share button and replace the file.
- Secrets belong in `.env`, which is git-ignored. Do not commit it.
- Bashayer owns `storage/` and `dashboards/`. Musharraf owns `simulator/`, `rules/` and `broker/`. Shared files are changed together.
- Bashayer works on a Mac. The `.bat` shortcuts are run there as `python3 run_all.py ...` (table in `HANDOVER.md` section 3.9).

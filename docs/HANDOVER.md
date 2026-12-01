# SmartAir handover for Bashayer

Prepared by Musharraf, 1 December 2026

Hi Bashayer, this file sums up what I've done on the simulation side so far and what is left for your side (storage and dashboards). It's written so you can also upload it to Claude together with `docs/INTERFACE_SPEC.md` and ask for help with any step.

Deadlines: final report on **5 December**, presentation and live demo on **6 December**.

## 1. Decisions we've made

- The main simulation is in **Python**, not Wokwi. Wokwi stays as an optional single "showcase room" for the presentation, to be connected later.
- We simulate **200 classrooms**, named `R001` to `R200`. Each room has CO2, temperature, humidity and PIR occupancy sensors plus a fan, and is its own MQTT client.
- Fan control thresholds: **fan ON at 850 ppm, OFF at 750 ppm**. These match the Business Model Canvas. A WARNING alert goes out at 850 and a CRITICAL alert at 2000.
- Graphical output has two parts. My **Python floor-plan window** shows a coloured tile per room. Your **Grafana dashboard** in the browser shows live values, history and alerts.
- `docs/INTERFACE_SPEC.md` is the contract between our two sides. It fixes the topic names, the JSON formats, the InfluxDB layout and the Grafana panels. Please read it first. If you want to change anything in it, let's agree on it before either of us changes code. The older `docs/interface.md` is out of date; follow `INTERFACE_SPEC.md`.

## 2. What is already in the repo

| File | What it does |
| --- | --- |
| `docs/INTERFACE_SPEC.md` | Topics, payloads, thresholds, InfluxDB and Grafana layout |
| `simulator/room_model.py` | The classroom physics (CO2 mass balance, temperature and humidity drift, school timetable) |
| `simulator/sim.py` | Runs the rooms as MQTT clients, publishes to `metrics/<room>` every 5 s, obeys fan commands |
| `simulator/floor_plan.py` | The tile window (1 tile for 1 room, a 10 x 20 grid for 200) |
| `simulator/requirements.txt` | Python libraries needed |
| `rules/rules_engine.py` | Reads every reading, sends fan ON/OFF commands and alerts |
| `run_all.py` | Starts the rules engine, the floor plan and the simulator together |
| `run.bat` | Double-click shortcut for `run_all.py` (1 room, 20x speed) |
| `docker-compose.yml` | The Docker stack. For now it only has the Mosquitto broker |
| `broker/mosquitto.conf` | Mosquitto settings. Anonymous access on port 1883 for now |
| `dashboards/nodered_test_flow.json` | Node-RED test flow: shows readings and alerts, plus manual fan ON/OFF buttons for R001 |
| `.env.example` | Template for the settings file. Copy it to `.env` and fill it in |

**Status:** one room works end to end. I tested it on the public broker `broker.emqx.io`: the rules engine switches the fan at 850/750 and the room reports a command latency of about 3 to 5 ms. I'm installing Docker now so we can move to our own Mosquitto on `localhost:1883`. Logins, the ACL and TLS get switched on later, before the security tests. The next step on my side is varying the 200 rooms (sizes, class sizes, timetables) so they don't all behave the same.

One addition to the spec: each reading also carries `sim_s`, the simulated time of day in seconds, so the plots can follow the school timetable. Telegraf can store it or ignore it.

## 3. How to run it on your laptop

1. Accept the GitHub invite, then in GitHub Desktop click **Fetch origin** and **Pull origin** to get everything.
2. Install **Python 3.10 or newer**, then in a Command Prompt opened from the repo (GitHub Desktop: **Repository → Open in Command Prompt**):
   ```
   cd simulator
   py -m pip install -r requirements.txt
   ```
3. In the repo's top folder, make your own settings file:
   ```
   copy .env.example .env
   ```
   Open `.env` in Notepad and set `MQTT_HOST=broker.emqx.io` (or `localhost` once Docker and Mosquitto are running). Leave all usernames and passwords empty for now. `.env` never goes to GitHub, so each of us keeps our own.
4. Double-click `run.bat`, or run `py run_all.py --speed 20` from the top folder. The floor-plan window opens, and after about a minute the R001 tile turns amber, then red, then gets a blue outline when the fan switches on. Close the window or press Ctrl+C to stop.
5. To watch the raw messages, use MQTTX. Desktop app: `mqtt://broker.emqx.io`, port 1883. Web version at mqttx.app: `wss://broker.emqx.io`, port 8084, path `/mqtt`. Subscribe to `metrics/+`, `actuators/+/fan`, `alerts/+` and `status/+`.

## 4. What you need to do

1. **Install Docker Desktop** (with WSL 2), then from the repo's top folder run `docker compose up -d`. `docker ps` should list `smartair-mosquitto`.
2. **Add InfluxDB, Telegraf and Grafana to `docker-compose.yml`** as new services next to `mosquitto`, so the whole stack starts with one command.
   - InfluxDB 2.x with an organisation, a bucket called `smartair` and an API token. The token goes in `.env` as `INFLUX_TOKEN`, never in the compose file.
   - Telegraf reads `metrics/+`, `alerts/+` and `status/+` and writes to InfluxDB, using the measurements and fields in section "InfluxDB and Grafana" of the spec. Use `json_v2` with the timestamp taken from `ts` in milliseconds.
   - Grafana on port 3000 with InfluxDB as its data source.
3. **Build the Grafana dashboard** with the panels listed in the spec: school overview tiles, fans running, active alerts, room trend with the 750 and 850 lines, fan history and device status. Set the refresh to 5 s. Export it as JSON into `dashboards/` so it's saved in the repo.
4. **Node-RED** (if you're taking it): import `dashboards/nodered_test_flow.json` to check the data, then build the manual fan control from it.
5. **Commit small and often**, and only inside your own folders (`storage/`, `dashboards/`). Changes to shared files (`docker-compose.yml`, the spec, the README) we agree on first.

You can build and test Grafana before the 200 rooms are ready. Run `run.bat` for one room, or publish a few hand-made readings from MQTTX to `metrics/R002`, `metrics/R003` and so on, in the format shown in the spec.

## 5. Open points to decide together

- Do you own Node-RED, or should I take it?
- Manual override: if someone switches the fan from Node-RED, should it hold until released, or can the rules engine change it on the next reading? Right now the rules engine overrides it.
- InfluxDB retention for the demo bucket (30 days is enough).
- Who sends the ntfy push alerts: the rules engine directly, or a Node-RED flow on `alerts/+`?

## 6. Notes for Claude (if Bashayer asks you for help)

- `docs/INTERFACE_SPEC.md` is the agreed contract. Do not rename topics, change JSON field names or change the room ID format (`R001` to `R200`). The simulator and rules engine depend on them.
- On/off values (`fan`, `occupied`) are integers 0 or 1, not booleans. `ts` is Unix time in milliseconds.
- Inside Docker Compose, services reach the broker by its service name: Telegraf and Node-RED should use `tcp://mosquitto:1883`, not `localhost`. From the Windows host, the scripts and MQTTX use `localhost:1883`.
- The broker currently allows anonymous connections on 1883 only. The TLS listener on 8883, the password file and the `%u` pattern ACL described in the spec come later, so leave TLS settings out of Telegraf for now.
- Secrets (passwords, the InfluxDB token) belong in `.env`, which is git-ignored. `docker-compose.yml` can read them as `${VARIABLE}`.
- Bashayer owns `storage/` and `dashboards/`. Musharraf owns `simulator/`, `rules/` and `broker/`.

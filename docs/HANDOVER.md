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
| `simulator/room_model.py` | The classroom physics (CO2 mass balance, temperature and humidity drift) and the generator that gives each of the 200 rooms its own size, class sizes, timetable and fan |
| `simulator/sim.py` | Runs the rooms as MQTT clients, publishes to `metrics/<room>` every 5 s, obeys fan commands |
| `simulator/floor_plan.py` | The tile window (1 tile for 1 room, a 10 x 20 grid for 200) |
| `simulator/requirements.txt` | Python libraries needed |
| `rules/rules_engine.py` | Reads every reading, sends fan ON/OFF commands and alerts |
| `run_all.py` | Starts the rules engine, the floor plan and the simulator together |
| `run_1room.bat` | Double-click: R001 only, 20x speed |
| `run_200rooms.bat` | Double-click: all 200 rooms, 5x speed, starting 08:40 |
| `run_demo.bat` | Double-click: the live demo setup, 200 rooms in real time from 09:20 with 3 broken fans |
| `watch.bat` | Double-click to see every raw MQTT message on the local broker |
| `docker-compose.yml` | The Docker stack. For now it only has the Mosquitto broker |
| `broker/mosquitto.conf` | Mosquitto settings. Anonymous access on port 1883 for now |
| `dashboards/nodered_test_flow.json` | Node-RED test flow: shows readings and alerts, plus manual fan ON/OFF buttons for R001 |
| `.env.example` | Template for the settings file. Copy it to `.env` and fill it in |

**Status:** all 200 rooms run end to end on our own Mosquitto broker, in Docker on `localhost:1883`. In testing, all 200 clients stayed connected, the broker carried 40 readings per second as the spec predicts, and fan command latency was a median of 3 ms with a worst case of 24 ms, far inside the 500 ms target. Logins, the ACL and TLS get switched on later, before the security tests.

How the 200 rooms differ, so the data isn't 200 copies of one room:

| Property | Variation |
| --- | --- |
| Volume | 150 to 220 m3 |
| Class size | 18 to 30 students, ±2 between lessons |
| Timetable | Seven lesson slots, about one free period in five per room |
| Bell schedule | Each room's timetable shifted by 0 to 40 minutes, so rooms don't all start lessons together |
| Lesson activity | Seated (70 %), group work (20 %, 1.2x the CO2) or just after PE (10 %, 1.5x) |
| Leakage with the fan off | 0.6 to 1.5 air changes per hour |
| Fan capacity | Sized to hold the room's largest class just below 750 ppm. About 1 room in 20 has an undersized fan and stays amber or red even with the fan on |

Two more features matter for your dashboard:
- **Warm start.** Before connecting, every room runs silently from 06:00 to the chosen start time, so a run starting at 09:20 begins with realistic CO2 levels and fans already running.
- **Broken fans (`--faults N`).** N rooms accept fan commands and report the fan as ON, but move no air, so their CO2 keeps rising to the CRITICAL alert at 2000 ppm. The simulator prints which rooms at start-up, for example `Rooms with a broken fan: R040, R084, R103`. The same N always gives the same rooms. These are good test cases for the alert panels.

R001 is kept as a fixed reference classroom (180 m3, 23 to 26 students, the original timetable, never a broken fan), so the one-room test always behaves the same.

One addition to the spec: each reading also carries `sim_s`, the simulated time of day in seconds, so the plots can follow the school timetable. Telegraf can store it or ignore it.

## 3. First-time setup on your laptop

All commands below run in a Command Prompt opened from the repo's top folder. In GitHub Desktop: **Repository → Open in Command Prompt**.

### 3.1 Get the code and the Python libraries

1. Accept the GitHub invite, then in GitHub Desktop click **Fetch origin** and **Pull origin** to get everything.
2. If the repo is inside OneDrive, right-click the repo folder in File Explorer and choose **Always keep on this device**. Docker can't read files that OneDrive keeps online only.
3. Install **Python 3.10 or newer**, then:
   ```
   cd simulator
   py -m pip install -r requirements.txt
   cd ..
   ```

### 3.2 Install Docker Desktop

1. Download **Docker Desktop for Windows** from docker.com and run the installer. Keep **Use WSL 2** ticked. It needs administrator rights and usually a restart.
2. If it complains about virtualization, it has to be enabled in the BIOS.
3. Open Docker Desktop and wait until the engine shows as running (green, bottom left).
4. Optional: **Settings → General → Start Docker Desktop when you sign in**, so you don't have to open it every time.

### 3.3 Start the Mosquitto broker

1. Check that `broker\mosquitto.conf` exists as a **file**:
   ```
   dir broker
   ```
   You should see `mosquitto.conf` with a size of about 500 bytes. If it shows `<DIR>` next to it, or is missing, see "If something goes wrong" below.
2. Start the broker:
   ```
   docker compose up -d
   ```
   The first time, this downloads the `eclipse-mosquitto:2` image.
3. Check it's running:
   ```
   docker ps
   ```
   You should see `smartair-mosquitto` with `0.0.0.0:1883->1883/tcp`. It also appears in Docker Desktop under **Containers** with a green dot.

### 3.4 Make your settings file

```
copy .env.example .env
```

Open `.env` in Notepad and make sure it has `MQTT_HOST=localhost` and `MQTT_PORT=1883`. Leave all usernames and passwords **empty** for now. `.env` is git-ignored, so it never goes to GitHub and each of us keeps our own. Editing it won't show up as a change in GitHub Desktop, which is correct.

### 3.5 Run the one-room test

1. Double-click **`watch.bat`**. It opens a window that prints every MQTT message on the broker. It waits quietly until data arrives.
2. Double-click **`run_1room.bat`** (or run `py run_all.py --speed 20`).

What you should see:
- The simulator's first line says `[R001] connected to localhost:1883`.
- The floor-plan window shows the R001 tile. About a minute in, the lesson starts and the tile goes amber, then red, then gets a blue outline and "FAN" when the fan switches on, then back to green.
- The watch window shows a `metrics/R001` reading every 5 s, `status/R001` online at the start, and `actuators/R001/fan` and `alerts/R001` when the fan switches.
- In Docker Desktop, click the container to see its log. Each client appears as it connects: `R001`, `rules-engine`, `floorplan-...`, and an `auto-...` client for `watch.bat`. Windows programs show the address `172.18.0.1`, which is how Docker sees the host.

To stop, close the floor-plan window or press Ctrl+C. The broker keeps running in the background. `docker compose down` stops it.

### 3.6 Run all 200 rooms

Double-click **`run_200rooms.bat`** for a quick look at 5x speed, or **`run_demo.bat`** for the real-time demo with 3 broken fans. The floor plan becomes a 10 x 20 grid. With more than 3 rooms the simulator stops printing every reading and prints a summary every 30 s instead:

```
09:20  rooms connected 200/200  readings/s 40.0  fans on 83  fan commands 27  latency median 3 ms, max 6 ms
```

`watch.bat` works unchanged but scrolls fast with 200 rooms. To follow one room, edit it and change `"metrics/#"` to, for example, `"metrics/R007"`.

All the shortcuts call `run_all.py`, which you can also run directly with your own options:

| Option | Meaning | Default |
| --- | --- | --- |
| `--rooms N` | Number of rooms, R001 to RN | 1 |
| `--speed X` | Clock speed, 1 = real time | 1 |
| `--start HH:MM` | Simulated start time (rooms are warmed up to it) | 07:00 |
| `--faults N` | Rooms with a broken fan | 0 |
| `--no-window` | Run without the floor-plan window | off |

Starting before about 08:30 gives a mostly green grid, because the first lessons have only just begun. For anything you want to look busy, start mid-morning.

For MQTTX, use the **desktop app** with `mqtt://localhost`, port 1883. The web version (mqttx.app) can't connect to the local broker, because Mosquitto has no WebSocket listener yet.

### 3.7 After restarting the laptop

1. Open Docker Desktop and wait for it to show running. The Mosquitto container starts by itself.
2. Pull any new changes in GitHub Desktop.
3. Double-click one of the run shortcuts (and `watch.bat` if you want the raw messages).

If the simulator keeps printing "connection problem", the broker isn't up. Run `docker compose up -d` from the top folder.

### 3.8 If something goes wrong

| Problem | Cause and fix |
| --- | --- |
| `docker compose up` fails with "not a directory: Are you trying to mount a directory onto a file" | `broker\mosquitto.conf` was missing, so Docker created an empty **folder** with that name. Run `docker compose down`, then `rmdir broker\mosquitto.conf`, put the real file back (pull it from GitHub), check with `dir broker`, then `docker compose up -d` again. Don't commit the folder if it appears in GitHub Desktop. |
| The file shows as `mosquitto.conf.txt` | Windows added `.txt`. Run `ren broker\mosquitto.conf.txt mosquitto.conf`. |
| `docker` is not recognized | Close the Command Prompt and open a new one. The installer only updates the PATH for new windows. |
| Port 1883 is already in use | Something else on the laptop uses it, often Mosquitto installed directly on Windows. Stop that service. |
| `watch.bat` says the container isn't running | Docker Desktop isn't open yet, or the broker was stopped. Open Docker Desktop, or run `docker compose up -d`. |
| `protocol error` lines in the Mosquitto log | Something connected to port 1883 with WebSocket instead of plain MQTT, for example MQTTX set to `ws://`. Harmless, the broker just refuses it. |
| `sim.py: error: unrecognized arguments: --faults 0` | `simulator\sim.py` is an old version while `run_all.py` is new. Pull the latest from GitHub. If you copied files by hand, the browser probably saved the new download as `sim (1).py`. Check with `findstr /c:"--faults" simulator\sim.py` (must print a line) and `findstr /c:"def warm_up" simulator\room_model.py` (same). Copy the new download over the old file with `copy /y "%USERPROFILE%\Downloads\sim (1).py" simulator\sim.py`, using the actual file name. `sim.py` and `room_model.py` must always be updated together. |
| `ImportError: cannot import name 'make_room'` or `'warm_up'` | Same cause: `room_model.py` is older than `sim.py`. Update it as above. |

## 4. What you need to do

1. **Get the broker running on your laptop** by following section 3 above, and run the one-room test so you can see the data your side will receive.
2. **Add InfluxDB, Telegraf and Grafana to `docker-compose.yml`** as new services next to `mosquitto`, so the whole stack starts with one command.
   - InfluxDB 2.x with an organisation, a bucket called `smartair` and an API token. The token goes in `.env` as `INFLUX_TOKEN`, never in the compose file.
   - Telegraf reads `metrics/+`, `alerts/+` and `status/+` and writes to InfluxDB, using the measurements and fields in section "InfluxDB and Grafana" of the spec. Use `json_v2` with the timestamp taken from `ts` in milliseconds.
   - Grafana on port 3000 with InfluxDB as its data source.
3. **Build the Grafana dashboard** with the panels listed in the spec: school overview tiles, fans running, active alerts, room trend with the 750 and 850 lines, fan history and device status. Set the refresh to 5 s. Export it as JSON into `dashboards/` so it's saved in the repo.
4. **Node-RED** (if you're taking it): import `dashboards/nodered_test_flow.json` to check the data, then build the manual fan control from it.
5. **Commit small and often**, and only inside your own folders (`storage/`, `dashboards/`). Changes to shared files (`docker-compose.yml`, the spec, the README) we agree on first.

Start with `run_1room.bat` while you set up Telegraf and the first panels, since one room is easy to follow. Then switch to `run_200rooms.bat` to check the school overview and the counters, and `run_demo.bat` to see the CRITICAL alerts from the broken-fan rooms.

## 5. Open points to decide together

- Do you own Node-RED, or should I take it?
- Manual override: if someone switches the fan from Node-RED, should it hold until released, or can the rules engine change it on the next reading? Right now the rules engine overrides it.
- InfluxDB retention for the demo bucket (30 days is enough).
- Who sends the ntfy push alerts: the rules engine directly, or a Node-RED flow on `alerts/+`?

## 6. Notes for Claude (if Bashayer asks you for help)

- `docs/INTERFACE_SPEC.md` is the agreed contract. Do not rename topics, change JSON field names or change the room ID format (`R001` to `R200`). The simulator and rules engine depend on them.
- On/off values (`fan`, `occupied`) are integers 0 or 1, not booleans. `ts` is Unix time in milliseconds.
- Inside Docker Compose, services reach the broker by its service name: Telegraf and Node-RED (if run in Docker) should use `tcp://mosquitto:1883`, not `localhost`. From the Windows host, the Python scripts and MQTTX use `localhost:1883`.
- The current `docker-compose.yml` has one service, `mosquitto` (image `eclipse-mosquitto:2`, container name `smartair-mosquitto`, port 1883, config bind-mounted read-only from `./broker/mosquitto.conf`, data in the named volume `mosquitto-data`, `restart: unless-stopped`). New services are added alongside it in the same file.
- The repo lives inside OneDrive on Musharraf's laptop. Bind-mounted files must exist locally ("Always keep on this device"), or Docker mounts fail.
- The broker currently allows anonymous connections on 1883 only. The TLS listener on 8883, the password file and the `%u` pattern ACL described in the spec come later, so leave TLS settings out of Telegraf for now.
- Secrets (passwords, the InfluxDB token) belong in `.env`, which is git-ignored. `docker-compose.yml` can read them as `${VARIABLE}`.
- Bashayer owns `storage/` and `dashboards/`. Musharraf owns `simulator/`, `rules/` and `broker/`.
- Telemetry also carries `sim_s` (simulated seconds since midnight). It is not in the spec's field list and can be ignored by Telegraf. Grafana should plot against `ts`, the real time.
- With `--speed` above 1, `ts` is still real wall-clock time while `sim_s` runs faster, so a Grafana time axis shows real minutes, not the simulated school day.
- A broken-fan room reports `fan` = 1 while its CO2 keeps rising. That is intended test data, not a bug in the payload.

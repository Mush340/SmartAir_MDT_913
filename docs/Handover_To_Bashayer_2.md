# SmartAir handover for Bashayer (2)

Prepared by Musharraf, 4 December 2026

Hi Bashayer, this file sums up everything that changed since your handover on 2 December: the secured broker, the decisions on your open points, the changes I made in your files, the Phase 4 test results and the report. Please read section 4 before you start Docker, because the old start command no longer works. Like your handover, the last section is written for Claude, so you can upload this file with `docs/SmartAir Interface Spec.md` if you want help.

Deadlines: final report on **5 December**, presentation and live demo on **6 December**.

## 1. Summary

- **The broker is secured.** Only MQTT over TLS on port **8883**; port 1883 is closed. Every client logs in with its own account, and an ACL limits what each account can do.
- **One compose file.** Your services are merged into `docker-compose.yml`. Plain `docker compose up -d` starts all five containers.
- **Your open points are decided** (section 2), and I made the matching changes in Node-RED, Telegraf and Grafana (section 3).
- **All Phase 4 tests are done** (section 6). They found three real faults, which are fixed.
- **The report is at `docs/Smart_Air_V4.docx`** (section 7), with Sections 4.2, 4.3, 5 and 6 written.

## 2. Decisions on your open points

| Your question | Decision |
| --- | --- |
| Merge your services into `docker-compose.yml`, or keep the `-f` command? | **Merged.** `storage/compose-services.yml` is now empty on purpose (`services: {}`), so an old `-f` command does nothing harmful. |
| Who owns Node-RED? | **You.** I only made the small changes in section 3, because they had to match the rules engine. |
| Manual override: does it hold, or can the rules engine override it? | **It holds until released.** FAN ON / FAN OFF puts the room on manual hold; the new **AUTO** button releases it. Alerts still run during a hold. |
| Grafana colours vs the floor plan | **One scheme everywhere:** green below 750, amber 750 to 849, red 850 to 1999, dark red from 2000 (CRITICAL). |
| Where push alerts come from | **Your Node-RED flow**, unchanged. It is described that way in report Section 3.9. |

## 3. What changed, and in whose files

### In your files

| File | Change | Why |
| --- | --- | --- |
| `docker-compose.yml` | Your four services merged in; Mosquitto now on 8883 with certificates, passwords and ACL | One start command; secured broker |
| `storage/telegraf.conf` | All three inputs use `username`, `password` and `tls_ca` over `ssl://mosquitto:8883` | Secured broker (your handover section 5) |
| `storage/telegraf.conf` | The `status/+` input no longer uses `timestamp_path` | **Bug fix.** A room's Last Will is prepared when it connects, so its `ts` is older than its "online" message. Stored at `ts`, dead rooms showed as online in Grafana. Status is now stored at arrival time. |
| `storage/telegraf.conf` | New `[[processors.starlark]]` filter on `room_metrics` | **Bug fix.** A test reading of 99,999 ppm was stored and stretched every chart. Readings outside CO₂ 250 to 10,000, temp −10 to 60, RH 0 to 100 are now dropped before InfluxDB. |
| `dashboards/nodered/flows.json` | Broker node on 8883 with TLS (`tls-config` node, CA at `/certs/ca.crt`); **AUTO** button; command function sends `AUTO`; new note text | Secured broker; manual hold |
| `dashboards/nodered/flows_cred.json` (new) | Holds only `${NODERED_USER}` and `${NODERED_PASS}` | Node-RED reads the real password from the container's environment, so no password is in the public repo |
| `dashboards/nodered/settings.js` (new) | `credentialSecret: false` | Keeps `flows_cred.json` as plain placeholders instead of encrypting them |
| `dashboards/grafana/dashboards/smartair-overview.json` | Overview table CO₂ column and Average CO₂ tile use 750 / 850 / 2000 | Agreed colour scheme |

### In my files and shared files

| File | Change |
| --- | --- |
| `broker/mosquitto.conf`, `broker/acl` | TLS listener on 8883 (TLS 1.2 minimum; in practice clients negotiate TLS 1.3), no anonymous access, password file, ACL |
| `broker/setup_security.py` (new) | Creates the certificates, random passwords in `.env` and the password file. **You need to run it once** (section 4). |
| `rules/rules_engine.py` | Manual hold (`AUTO`, `manual_override` alerts); device-health check (Last Will and 15 s silence, `device_offline` alerts); full reading validation; one bad message can no longer stop the engine |
| `simulator/sim.py`, `floor_plan.py` | TLS settings from `.env`; `MQTT_CA` can be relative to the repo; summary line now shows the 95th percentile |
| `tests/` (new) | `bad_payloads.py`, `storage_latency.py`, `security_test.py` (section 6) |
| `docs/SmartAir Interface Spec.md` | `cmd` can be `AUTO`; new alert type `manual_override`; both your open points ticked |
| `watch.bat`, `.env.example`, `.gitignore` | Watch traffic as the read-only `monitor` account; new settings template; certificate keys and password file ignored |

## 4. How to get it running on your Mac

1. **Pull** in GitHub Desktop **before** you open the Node-RED editor. If you deploy from an older copy in the editor, it overwrites the AUTO button and the TLS settings.
2. **Stop your old stack** (one last time with the old command):
   ```
   docker compose -f docker-compose.yml -f storage/compose-services.yml down
   ```
3. **Create your certificates and passwords** from the repo's top folder:
   ```
   python3 broker/setup_security.py
   ```
   It adds the MQTT settings and new random passwords to your `.env` and builds `broker/passwd`. Your InfluxDB, Grafana and ntfy settings are kept.
   Because the private keys are not in the repo, it also makes **your own** certificates, so GitHub Desktop will show `broker/certs/ca.crt` and `server.crt` as changed. **Do not commit those two files**; untick them when you commit.
4. **Start everything:**
   ```
   docker compose up -d --build --force-recreate
   ```
5. **Check the logins:**
   ```
   docker logs --tail 10 smartair-mosquitto
   docker logs --tail 5 smartair-nodered
   docker logs --tail 5 smartair-telegraf
   ```
   Mosquitto should show your services connecting on port 8883 with TLS; Node-RED `Connected to broker: ...mqtts://mosquitto:8883`; Telegraf three times `Connected [ssl://mosquitto:8883]`.
6. **Run the simulation.** The `.bat` shortcuts are Windows-only; on the Mac use the same commands directly:
   ```
   python3 run_all.py --rooms 200 --speed 5 --start 08:40              # like run_200rooms.bat
   python3 run_all.py --rooms 200 --speed 1 --start 09:20 --faults 3   # like run_demo.bat
   ```
7. **Watch the raw traffic** (the Mac version of `watch.bat`):
   ```
   docker exec -it smartair-mosquitto mosquitto_sub -h localhost -p 8883 --cafile /mosquitto/certs/ca.crt -u monitor -P "$(grep '^MONITOR_PASS=' .env | cut -d= -f2)" -v -t '#'
   ```

The dashboard addresses and logins are the same as in your handover.

## 5. Security in short

| Account | Used by | Can do |
| --- | --- | --- |
| `R001` to `R200` | Room simulator | Publish its own `metrics/` and `status/`; read its own fan command |
| `rules` | Rules engine | Read readings, status and fan commands; send fan commands and alerts |
| `telegraf` | Telegraf | Read readings, alerts and status |
| `nodered` | Node-RED | Read readings and alerts; send fan commands |
| `viewer` | Floor-plan window | Read readings |
| `monitor` | `watch.bat`, MQTTX, tests | Read everything; publish nothing |

All passwords live only in `.env`, which is git-ignored. To use MQTTX now: host `localhost`, port `8883`, SSL/TLS on, CA file `broker/certs/ca.crt`, user `monitor` with `MONITOR_PASS` from `.env`.

## 6. Phase 4 tests and results

All tests ran on my laptop with the full stack and the secured broker. Screenshots are in `docs/screenshots/Phase_4/`.

| Test | Result |
| --- | --- |
| Connectivity and data accuracy (3 rooms) | Pass. Same values in the simulator, broker, floor plan, Node-RED and Grafana; no lost messages |
| Invalid payload (`tests/bad_payloads.py`) | **Fault found:** CO₂ sent as text crashed the rules engine, stopping control for every room. Fixed; all six bad readings now rejected with a reason. Second fault: 99,999 ppm reached InfluxDB; fixed with the Telegraf filter. |
| Network delay (broker paused 10 s) | Pass. Readings delivered after the pause; 3.7 s latency, then back to 6 to 10 ms with no restart |
| Device disconnect | Pass after a fix. Alerts worked; Grafana showed dead rooms as online until the Telegraf status fix |
| Latency, reading to fan command (10 rooms) | Pass. Median 6 to 8 ms, p95 at most 10 ms, max 11 ms (target 500 ms) |
| Latency, reading to Grafana (`tests/storage_latency.py`) | Stored in 3.6 s median, 4.3 s max; visible in Grafana within about 9 s |
| Security (`tests/security_test.py`) | Pass, 17 of 17 |
| Scaling, 10 / 50 / 100 / 200 rooms | All connected; 2 / 10 / 20 / 40 readings per second; p95 at 200 rooms 33 to 48 ms, max 113 ms |

## 7. The report

`docs/Smart_Air_V4.docx` is the current version (V1 to V3 are older). Since V2 it has:

- your sections 3.6 to 3.9 and 4.1 with a language pass (shorter sentences, British spelling); facts unchanged, except that the Node-RED alert list shows the last 15 alerts from **all** rooms, not only the selected room
- the security, validation and status-timing details added to Sections 2 and 3
- new **Figs. 4 and 5** (taken today with the new colours) and **Table 10** updated to match; Fig. 7 (your phone screenshot) is described as being from your run on 2 December
- an updated **Fig. 1** (floor-plan window added; alerts travel through the broker; "e-mail" removed)
- **4.2 Test results** and **4.3 Scalability** with Tables 11 and 12 and Figures 8 to 14
- **Section 5 Discussion** and **Section 6 Conclusion**, and reference [15] (Telegraf Starlark processor)

**Please read** Sections 3.6 to 3.9 and 4.1 to check that they still describe your work correctly, and Sections 5 and 6 overall. I am adding the header and footer now.

## 8. Things to know

- **Restart Node-RED after pulling `flows.json`.** The file is mounted into the container, so run `docker compose restart nodered` and reload the page.
- **Do not type passwords into the Node-RED broker node.** Leave the user and password fields as `${NODERED_USER}` and `${NODERED_PASS}`.
- **Docker memory.** On Windows, Docker's Linux VM took most of my RAM during the 200-room runs; I capped it at 4 GB. On a Mac you can set the limit in Docker Desktop → Settings → Resources.
- **Old status rows.** I deleted `room_status` history from before the fix on my InfluxDB. If your Device status panel shows rooms as "online since" an old time, you can do the same:
  ```
  docker exec smartair-influxdb sh -c "influx delete --org \$DOCKER_INFLUXDB_INIT_ORG --token \$DOCKER_INFLUXDB_INIT_ADMIN_TOKEN --bucket smartair --start 2026-12-01T00:00:00Z --stop 2026-12-03T22:15:00Z --predicate '_measurement=\"room_status\"'"
  ```
- **`docs/HANDOVER.md` and `docs/interface.md` are out of date** where they mention port 1883 or `run.bat`. The current contract is `docs/SmartAir Interface Spec.md`.

## 9. Notes for Claude (if Bashayer asks you for help)

- The broker accepts only MQTT over TLS on **8883** with a login; never suggest port 1883 or anonymous access. Inside Docker the broker is `mosquitto:8883` (`ssl://mosquitto:8883` for Telegraf, `mqtts` in Node-RED); from the host it is `localhost:8883` with `MQTT_CA=broker/certs/ca.crt`.
- Secrets live only in `.env` (git-ignored). Never put passwords in `flows.json`, `flows_cred.json`, `telegraf.conf` or `docker-compose.yml`; Node-RED uses `${NODERED_USER}` / `${NODERED_PASS}` with `credentialSecret: false`.
- Do not rename topics or JSON fields; `docs/SmartAir Interface Spec.md` is the contract. Fan commands may be `ON`, `OFF` or `AUTO`; alert types include `manual_override`, `device_offline` and `bad_payload`.
- Telegraf stores readings and alerts at their payload `ts`, but `room_status` at arrival time (on purpose). The Starlark processor drops implausible readings.
- Colour bands everywhere: green < 750, amber 750 to 849, red 850 to 1999, dark red ≥ 2000.
- New accounts must be added to both `broker/acl` and `broker/setup_security.py`, then `docker compose up -d --force-recreate mosquitto`.

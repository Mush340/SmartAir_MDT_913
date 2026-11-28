# SmartAir

Smart classroom ventilation system for the MDT913 IoT project.
Simulated room nodes measure CO2, temperature, humidity and occupancy, publish over MQTT, and the system switches a ventilation fan automatically.

Team: Musharraf, Bashayer

## Folders

| Folder | Owner | Contents |
|---|---|---|
| simulator/ | Musharraf | Python room node simulators |
| rules/ | Musharraf | Python rules engine (fan control, alerts) |
| broker/ | Musharraf | Mosquitto configuration, users, ACLs, TLS |
| storage/ | Bashayer | Telegraf and InfluxDB configuration |
| dashboards/ | Bashayer | Grafana dashboards, Node-RED flows, ntfy alerts |
| docs/ | Both | Design document, test report, screenshots |

The shared MQTT topics and message format are in docs/interface.md. Do not change them without telling the other person.

## Rules

- Pull before you start working, commit and push when you finish.
- Only edit files in your own folders. Shared files (this README, docs/interface.md, docker-compose.yml) are changed together.
- Never commit passwords. Put them in .env, which is ignored by Git. .env.example shows which values are needed.

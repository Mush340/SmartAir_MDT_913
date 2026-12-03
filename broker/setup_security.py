"""Create the SmartAir broker security files on this computer.

Run from the repo's top folder (or anywhere, it finds the repo itself):
    py broker/setup_security.py

What it does:
  1. .env: sets the broker connection to TLS on localhost:8883 and fills in
     any missing MQTT password with a new random one. Existing passwords are
     kept, so running it again does not lock anyone out.
  2. broker/passwd: Mosquitto password file for R001-R200 and the service
     accounts (rules, telegraf, nodered, viewer, monitor), built from .env.
  3. broker/certs/: a SmartAir certificate authority and a server certificate
     for "localhost" and "mosquitto", unless they already exist
     (add --new-certs to replace them). Needs the openssl command.

.env, broker/passwd and the *.key files are git-ignored. ca.crt and
server.crt are public and are committed.
Restart the broker afterwards: docker compose up -d --force-recreate mosquitto
"""

import argparse
import base64
import hashlib
import os
import secrets
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV = os.path.join(ROOT, ".env")
BROKER = os.path.join(ROOT, "broker")
CERTS = os.path.join(BROKER, "certs")

FIXED = {"MQTT_HOST": "localhost", "MQTT_PORT": "8883", "MQTT_TLS": "1", "MQTT_CA": "broker/certs/ca.crt",
         "RULES_USER": "rules", "TELEGRAF_USER": "telegraf", "NODERED_USER": "nodered",
         "VIEWER_USER": "viewer", "MONITOR_USER": "monitor"}
PASSWORDS = ["ROOM_PASS", "RULES_PASS", "TELEGRAF_PASS", "NODERED_PASS", "VIEWER_PASS", "MONITOR_PASS"]
SERVICES = {"rules": "RULES_PASS", "telegraf": "TELEGRAF_PASS", "nodered": "NODERED_PASS",
            "viewer": "VIEWER_PASS", "monitor": "MONITOR_PASS"}


def is_placeholder(value):
    return value.strip() == "" or "change" in value.lower() or "put-a" in value.lower()


def update_env():
    lines = open(ENV, encoding="utf-8").read().splitlines() if os.path.exists(ENV) else []
    values = {}
    for line in lines:
        if "=" in line and not line.lstrip().startswith("#"):
            key, val = line.split("=", 1)
            values[key.strip()] = val.strip()
    wanted = dict(FIXED)
    created = []
    for key in PASSWORDS:
        if is_placeholder(values.get(key, "")):
            wanted[key] = secrets.token_urlsafe(18)
            created.append(key)
        else:
            wanted[key] = values[key]
    out, done = [], set()
    for line in lines:
        key = line.split("=", 1)[0].strip() if "=" in line and not line.lstrip().startswith("#") else None
        if key in wanted:
            if key in done:
                continue  # drop duplicate lines for the same key
            out.append(f"{key}={wanted[key]}")
            done.add(key)
        else:
            out.append(line)
    missing = [k for k in wanted if k not in done]
    if missing:
        out += ["", "# MQTT broker (written by broker/setup_security.py)"]
        out += [f"{k}={wanted[k]}" for k in missing]
    open(ENV, "w", encoding="utf-8").write("\n".join(out) + "\n")
    return wanted, created


def mosquitto_hash(password):
    """Same format as mosquitto_passwd in Mosquitto 2: PBKDF2-SHA512, 101 rounds."""
    salt = secrets.token_bytes(12)
    digest = hashlib.pbkdf2_hmac("sha512", password.encode("utf-8"), salt, 101, 64)
    return "$7$101$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(digest).decode()


def write_passwd(env, rooms):
    lines = [f"R{i:03d}:{mosquitto_hash(env['ROOM_PASS'])}" for i in range(1, rooms + 1)]
    lines += [f"{user}:{mosquitto_hash(env[var])}" for user, var in SERVICES.items()]
    with open(os.path.join(BROKER, "passwd"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    return len(lines)


def make_certs(force):
    have_all = all(os.path.exists(os.path.join(CERTS, n)) for n in ("ca.crt", "server.crt", "server.key"))
    if have_all and not force:
        return "kept existing certificates"
    openssl = shutil.which("openssl") or r"C:\Program Files\Git\usr\bin\openssl.exe"
    if not os.path.exists(openssl) and not shutil.which(openssl):
        sys.exit("openssl not found. Install Git for Windows, or run this from Git Bash.")
    os.makedirs(CERTS, exist_ok=True)

    def run(*args):
        subprocess.run([openssl, *args], cwd=CERTS, check=True, capture_output=True)

    run("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "3650", "-keyout", "ca.key", "-out", "ca.crt",
        "-subj", "/CN=SmartAir MDT913 CA/O=SmartAir")
    run("req", "-newkey", "rsa:2048", "-nodes", "-keyout", "server.key", "-out", "server.csr",
        "-subj", "/CN=mosquitto/O=SmartAir")
    with open(os.path.join(CERTS, "server.ext"), "w") as f:
        f.write("subjectAltName=DNS:localhost,DNS:mosquitto,IP:127.0.0.1\nbasicConstraints=CA:FALSE\n"
                "keyUsage=digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\n")
    run("x509", "-req", "-in", "server.csr", "-CA", "ca.crt", "-CAkey", "ca.key", "-CAcreateserial",
        "-days", "730", "-sha256", "-extfile", "server.ext", "-out", "server.crt")
    for name in ("server.csr", "server.ext", "ca.srl"):
        try:
            os.remove(os.path.join(CERTS, name))
        except OSError:
            pass
    return "created a new CA and server certificate (localhost, mosquitto)"


def main():
    parser = argparse.ArgumentParser(description="Create SmartAir broker certificates and passwords")
    parser.add_argument("--rooms", type=int, default=200, help="number of room accounts (default 200)")
    parser.add_argument("--new-certs", action="store_true", help="replace existing certificates")
    args = parser.parse_args()

    env, created = update_env()
    print(".env: TLS settings written; " + (f"new passwords for {', '.join(created)}" if created else "existing passwords kept"))
    print(f"broker/passwd: {write_passwd(env, args.rooms)} accounts (R001-R{args.rooms:03d} + 5 services)")
    print("broker/certs: " + make_certs(args.new_certs))
    print("Next: docker compose up -d --force-recreate")


if __name__ == "__main__":
    main()

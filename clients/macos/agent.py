#!/usr/bin/env python3
"""macOS launch agent. Python standard library only, no offline queue."""
import argparse
import ipaddress
import json
import subprocess
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

SERVICE = "jobcan-reminder-api"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def validate_url(value):
    u = urlsplit(value)
    if u.scheme not in ("http", "https") or u.username or u.password or u.query or u.fragment or u.path not in ("", "/"):
        raise ValueError("API URL must contain only scheme, LAN IP and optional port")
    address = ipaddress.ip_address(u.hostname)
    networks = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8", "::1/128", "fc00::/7")]
    if not any(address.version == n.version and address in n for n in networks):
        raise ValueError("API must be a private IP address")
    return value.rstrip("/")


def request(config, path, body):
    secret = subprocess.run(["/usr/bin/security", "find-generic-password", "-s", SERVICE,
                             "-a", config["device_id"], "-w"], capture_output=True, text=True, check=True).stdout.strip()
    req = urllib.request.Request(validate_url(config["url"]) + path, data=json.dumps(body).encode(),
          headers={"Authorization": "Bearer " + secret, "Content-Type": "application/json"}, method="POST")
    # Ignore environment proxies and do not follow redirects with the API token.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with opener.open(req, timeout=25 if path.endswith("/claim") else 4) as response:
        return json.load(response) if response.status == 200 else None


def notify(reminder):
    if datetime.fromisoformat(reminder["expires_at"]) <= datetime.now(timezone.utc):
        return
    # argv carries text; never interpolate server text into AppleScript source.
    script = '''on run argv
        display notification (item 2 of argv) with title (item 1 of argv) sound name "Glass"
    end run'''
    subprocess.run(["/usr/bin/osascript", "-e", script, reminder["title"],
                    reminder["body"] + " ジョブカンを開いて確認してください。"], check=True, timeout=5)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("config")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    config = json.loads(Path(args.config).read_text())
    validate_url(config["url"])
    while True:
        try:
            request(config, "/v1/devices", {"device_id": config["device_id"], "platform": "macos"})
            reminder = request(config, "/v1/reminders/claim", {"device_id": config["device_id"]})
            if reminder:
                notify(reminder)
        except Exception:
            # VPN off / API down / unknown attendance: no notification or saved request.
            pass
        if args.once:
            break
        time.sleep(20)


if __name__ == "__main__":
    main()

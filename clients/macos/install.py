#!/usr/bin/env python3
import getpass
import json
import os
import plistlib
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

from agent import SERVICE, validate_url


def main():
    if sys.platform != "darwin":
        raise SystemExit("Run this installer on the Mac")
    url = validate_url(input("Linux API URL (e.g. http://192.168.1.100:8080): ").strip())
    token = getpass.getpass("API_TOKEN: ")
    if len(token) < 32:
        raise SystemExit("Token must be at least 32 characters")
    root = Path.home() / "Library/Application Support/JobcanReminder"
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    config_file = root / "config.json"
    old = json.loads(config_file.read_text()) if config_file.exists() else {}
    device_id = old.get("device_id", "mac-" + uuid.uuid4().hex)
    subprocess.run(["/usr/bin/security", "add-generic-password", "-U", "-s", SERVICE,
                    "-a", device_id, "-w", token], check=True, capture_output=True)
    config_file.write_text(json.dumps({"url": url, "device_id": device_id}))
    config_file.chmod(0o600)
    shutil.copy2(Path(__file__).with_name("agent.py"), root / "agent.py")
    target = Path.home() / "Library/LaunchAgents/jp.local.jobcan-reminder.plist"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(plistlib.dumps({
        "Label": "jp.local.jobcan-reminder", "RunAtLoad": True, "KeepAlive": True,
        "ThrottleInterval": 30,
        "ProgramArguments": [sys.executable, str(root / "agent.py"), str(config_file)],
        "StandardOutPath": "/dev/null", "StandardErrorPath": "/dev/null",
    }))
    domain = f"gui/{os.getuid()}"
    subprocess.run(["launchctl", "bootout", domain, str(target)], capture_output=True)
    subprocess.run(["launchctl", "bootstrap", domain, str(target)], check=True)
    print("Installed. Allow notifications from Script Editor/osascript in macOS settings if requested.")


if __name__ == "__main__":
    main()

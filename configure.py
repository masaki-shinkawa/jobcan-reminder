#!/usr/bin/env python3
"""Generate first-run LAN settings, without printing the API secret."""
import argparse
import ipaddress
import secrets
from pathlib import Path


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--lan-ip", required=True)
    parser.add_argument("--allow-cidr", required=True)
    args=parser.parse_args()
    address=ipaddress.ip_address(args.lan_ip)
    network=ipaddress.ip_network(args.allow_cidr, strict=True)
    if address.version != 4 or not any(address in ipaddress.ip_network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")):
        parser.error("LAN IP must be an RFC1918 IPv4 address")
    from jobcan_reminder.settings import Settings
    token=secrets.token_urlsafe(32)
    Settings(token,allowed_cidrs=(str(network),))
    text=Path(".env.example").read_text().replace("CHANGE_ME_TO_A_RANDOM_TOKEN_OF_AT_LEAST_32_CHARS",token)
    text=text.replace("LAN_BIND_IP=192.168.1.100",f"LAN_BIND_IP={address}")
    text=text.replace("ALLOWED_CIDRS=192.168.1.0/24",f"ALLOWED_CIDRS={network}")
    # Exclusive create: never replace previously configured secrets.
    import os
    fd=os.open(".env",os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"w") as f: f.write(text)
    print("Created .env. Provider is unconfigured until the real page is verified.")


if __name__=="__main__":
    main()

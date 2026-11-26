import ipaddress
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from .domain import DEFAULT_SLOTS, Slot


@dataclass
class Settings:
    token: str
    allowed_cidrs: tuple[str, ...] = ("127.0.0.1/32",)
    db_path: str = "data/reminder.sqlite3"
    provider: str = "unconfigured"
    selectors_path: str = "config/jobcan.json"
    slots: tuple[Slot, ...] = DEFAULT_SLOTS
    days_off: frozenset[str] = field(default_factory=frozenset)
    jobcan_url: str = "https://id.jobcan.jp/users/sign_in"
    fcm_enabled: bool = False

    def __post_init__(self):
        if len(self.token) < 32 or self.token.startswith("CHANGE"):
            raise ValueError("API_TOKEN must be a random string of at least 32 characters")
        if self.provider not in ("unconfigured", "demo", "playwright"):
            raise ValueError("invalid JOBCAN_PROVIDER")
        for cidr in self.allowed_cidrs:
            network = ipaddress.ip_network(cidr, strict=True)
            private = [ipaddress.ip_network(n) for n in (
                "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
                "127.0.0.0/8", "::1/128", "fc00::/7",
            )]
            if not any(network.version == n.version and network.subnet_of(n) for n in private):
                raise ValueError("ALLOWED_CIDRS must be within LAN, VPN ULA, or loopback ranges")
        if not self.allowed_cidrs:
            raise ValueError("at least one allowed CIDR required")
        if len({s.time for s in self.slots}) != len(self.slots):
            raise ValueError("duplicate reminder times")

    @classmethod
    def from_env(cls):
        schedule_path = Path(os.getenv("SCHEDULE_FILE", "config/schedule.json"))
        schedule = json.loads(schedule_path.read_text()) if schedule_path.exists() else {}
        return cls(
            token=os.environ["API_TOKEN"],
            allowed_cidrs=tuple(x.strip() for x in os.getenv("ALLOWED_CIDRS", "127.0.0.1/32").split(",") if x.strip()),
            db_path=os.getenv("DB_PATH", "data/reminder.sqlite3"),
            provider=os.getenv("JOBCAN_PROVIDER", "unconfigured"),
            selectors_path=os.getenv("JOBCAN_SELECTORS", "config/jobcan.json"),
            slots=tuple(Slot(**s) for s in schedule["slots"]) if "slots" in schedule else DEFAULT_SLOTS,
            days_off=frozenset(schedule.get("days_off", [])),
            fcm_enabled=os.getenv("FCM_ENABLED", "false").lower() == "true",
        )

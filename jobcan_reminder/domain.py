from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

JST = ZoneInfo("Asia/Tokyo")


class State(StrEnum):
    NOT_STARTED = "not_started"
    WORKING = "working"
    FINISHED = "finished"
    LEAVE = "leave"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Attendance:
    day: date
    state: State


@dataclass(frozen=True)
class Slot:
    time: str
    action: str

    def __post_init__(self):
        datetime.strptime(self.time, "%H:%M")
        if self.action not in ("clock_in", "clock_out"):
            raise ValueError("invalid slot action")


@dataclass(frozen=True)
class Reminder:
    event_id: str
    action: str
    title: str
    body: str
    expires_at: str
    url: str


DEFAULT_SLOTS = (
    Slot("09:55", "clock_in"), Slot("10:05", "clock_in"),
    Slot("16:55", "clock_out"), Slot("17:05", "clock_out"),
)


def current_slot(now: datetime, slots: tuple[Slot, ...]) -> Slot | None:
    local = now.astimezone(JST)
    return next((s for s in slots if s.time == local.strftime("%H:%M")), None)


def decide(now, attendance, slots, is_holiday, days_off, url):
    local = now.astimezone(JST)
    day = local.date()
    if day.weekday() >= 5 or day.isoformat() in days_off or is_holiday(day):
        return None
    slot = current_slot(local, slots)
    if slot is None or attendance.day != day:
        return None
    expected = State.NOT_STARTED if slot.action == "clock_in" else State.WORKING
    if attendance.state != expected:
        return None
    label = "出勤" if slot.action == "clock_in" else "退勤"
    expires = local.replace(second=0, microsecond=0) + timedelta(minutes=1)
    return Reminder(
        f"{day.isoformat()}/{slot.time}/{slot.action}", slot.action,
        f"ジョブカン：{label}打刻の確認", f"{label}打刻がまだ確認できていません。",
        expires.isoformat(), url,
    )

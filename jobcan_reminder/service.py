import asyncio
import logging
import time
from dataclasses import replace
from datetime import datetime

from .domain import JST, State, current_slot, decide

log = logging.getLogger(__name__)


class Busy(Exception):
    pass


class Service:
    def __init__(self, settings, provider, store, holiday, clock=None):
        self.settings, self.provider, self.store = settings, provider, store
        self.holiday = holiday
        self.clock = clock or (lambda: datetime.now(JST))
        self.lock = asyncio.Lock()
        self.cached = None
        self.cached_at = 0.0

    async def attendance(self):
        day = self.clock().astimezone(JST).date()
        if self.cached and self.cached.day == day and time.monotonic() - self.cached_at < 8:
            return self.cached
        if self.lock.locked():
            raise Busy()
        async with self.lock:
            try:
                async with asyncio.timeout(22):
                    result = await self.provider.read(day)
            except Exception:
                # Browser exceptions can include login-field values. Do not log them.
                log.warning("Attendance read failed; reminders suppressed")
                self.cached = None
                raise Busy() from None
            self.cached, self.cached_at = result, time.monotonic()
            return result

    async def reminder(self):
        now = self.clock().astimezone(JST)
        s = self.settings
        if (now.weekday() >= 5 or self.holiday(now.date())
                or now.date().isoformat() in s.days_off or current_slot(now, s.slots) is None):
            return None
        attendance = await self.attendance()
        # No catch-up: if login crosses the minute boundary, drop this slot.
        after = self.clock().astimezone(JST)
        if after.strftime("%Y-%m-%d %H:%M") != now.strftime("%Y-%m-%d %H:%M"):
            return None
        reminder = decide(after, attendance, s.slots, self.holiday, s.days_off, s.jobcan_url)
        if reminder and s.provider == "demo":
            reminder = replace(reminder, title="【デモ】" + reminder.title)
        return reminder

    async def claim(self, device_id, event_id=None):
        if not self.store.registered(device_id):
            raise KeyError(device_id)
        reminder = await self.reminder()
        if not reminder or (event_id is not None and event_id != reminder.event_id):
            return None
        return reminder if self.store.claim(device_id, reminder.event_id, "display", self.clock()) else None

    async def dispatch(self, sender):
        devices = self.store.android_devices()
        if not devices:
            return
        reminder = await self.reminder()
        if reminder is None:
            return
        for device_id, token in devices:
            if self.clock() >= datetime.fromisoformat(reminder.expires_at):
                return
            # Claim before send: a timeout never causes a duplicate push retry.
            if self.store.claim(device_id, reminder.event_id, "fcm", self.clock()):
                try:
                    await asyncio.to_thread(sender.send, token, reminder)
                except Exception:
                    log.warning("FCM send failed; this event will not be retried")


class FcmSender:
    def __init__(self):
        import firebase_admin
        self.app = firebase_admin.initialize_app(options={"httpTimeout": 3})

    def send(self, token, reminder):
        from datetime import timedelta
        from firebase_admin import messaging
        # Data only: Android verifies LAN/API + current attendance BEFORE displaying.
        message = messaging.Message(
            token=token, data={"event_id": reminder.event_id},
            android=messaging.AndroidConfig(priority="high", ttl=timedelta(0)),
        )
        messaging.send(message, app=self.app)

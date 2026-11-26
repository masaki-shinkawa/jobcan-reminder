import asyncio
import importlib.util
import tempfile
import unittest
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import httpx
from jpholiday import JPHoliday

from jobcan_reminder.app import create_app
from jobcan_reminder.domain import Attendance, DEFAULT_SLOTS, JST, State, decide
from jobcan_reminder.service import Busy, Service
from jobcan_reminder.settings import Settings
from jobcan_reminder.store import Store

TOKEN = "test-token-" + "x" * 32
HOLIDAY = JPHoliday().is_holiday


def at(value="2026-11-26T09:55:10+09:00"):
    return datetime.fromisoformat(value)


class FakeProvider:
    def __init__(self, state=State.NOT_STARTED, day=None):
        self.state, self.day, self.calls = state, day, 0

    async def read(self, day):
        self.calls += 1
        return Attendance(self.day or day, self.state)


class DomainTests(unittest.TestCase):
    def reminder(self, now=at(), state=State.NOT_STARTED, day=None, days_off=frozenset()):
        return decide(now, Attendance(day or now.astimezone(JST).date(), state), DEFAULT_SLOTS, HOLIDAY, days_off, "https://id.jobcan.jp/users/sign_in")

    def test_morning_pending_and_expiry(self):
        r = self.reminder()
        self.assertEqual(r.action, "clock_in")
        self.assertEqual(r.expires_at, "2026-11-26T09:56:00+09:00")

    def test_completed_or_unknown_morning_suppressed(self):
        for state in (State.WORKING, State.FINISHED, State.LEAVE, State.UNKNOWN):
            with self.subTest(state=state): self.assertIsNone(self.reminder(state=state))

    def test_evening_only_working(self):
        now = at("2026-11-26T17:05:20+09:00")
        for state in State:
            with self.subTest(state=state):
                self.assertEqual(self.reminder(now=now, state=state) is not None, state == State.WORKING)

    def test_weekend_holiday_and_day_off(self):
        for d in ("2026-11-28", "2026-11-29", "2026-11-23", "2027-01-11"):
            with self.subTest(day=d): self.assertIsNone(self.reminder(at(d+"T09:55:00+09:00")))
        self.assertIsNone(self.reminder(days_off={"2026-11-26"}))

    def test_old_attendance_suppressed(self):
        self.assertIsNone(self.reminder(day=date(2026,11,25)))

    def test_no_catch_up(self):
        for value in ("09:54:59", "09:56:00", "10:00:00", "10:06:00"):
            self.assertIsNone(self.reminder(at("2026-11-26T"+value+"+09:00")))

    def test_utc_converted_to_japan(self):
        self.assertIsNotNone(self.reminder(now=at().astimezone(timezone.utc)))

    def test_distinct_before_after_events(self):
        self.assertNotEqual(self.reminder().event_id, self.reminder(at("2026-11-26T10:05:10+09:00")).event_id)

    def test_cidr_and_secret_validation(self):
        for cidr in ("0.0.0.0/0", "8.8.8.8/32", "192.0.0.0/8", "::/0", "100.64.0.0/10"):
            with self.subTest(cidr=cidr), self.assertRaises(ValueError): Settings(TOKEN, allowed_cidrs=(cidr,))
        with self.assertRaises(ValueError): Settings("short")
        Settings(TOKEN, allowed_cidrs=("192.168.1.0/24", "fd00::/64"))


class ApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.now = at()
        self.provider = FakeProvider()
        self.settings = Settings(TOKEN, db_path=str(Path(self.temp.name)/"db.sqlite3"))
        self.app = create_app(self.settings, self.provider, holiday=HOLIDAY, clock=lambda:self.now, scheduler=False)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app, client=("127.0.0.1",1)), base_url="http://test", headers={"Authorization":"Bearer "+TOKEN})
        self.service = self.app.state.service

    async def asyncTearDown(self):
        await self.client.aclose()
        self.temp.cleanup()

    async def register(self, name="mac1", platform="macos"):
        body = {"device_id":name,"platform":platform}
        if platform=="android": body["fcm_token"]="fake-fcm-token"
        r = await self.client.post("/v1/devices",json=body)
        self.assertEqual(r.status_code,204)

    async def claim(self, name="mac1", event=None):
        body = {"device_id":name}
        if event: body["event_id"]=event
        return await self.client.post("/v1/reminders/claim", json=body)

    async def test_auth_rejected_before_state_read(self):
        r = await self.client.get("/v1/status",headers={"Authorization":"Bearer wrong"})
        self.assertEqual(r.status_code,401)
        self.assertEqual(self.provider.calls,0)

    async def test_public_ip_denied_even_with_forged_forwarded(self):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app,client=("8.8.8.8",1)),base_url="http://test",headers={"Authorization":"Bearer "+TOKEN,"X-Forwarded-For":"127.0.0.1"}) as c:
            self.assertEqual((await c.get("/health")).status_code,403)

    async def test_unregistered_device(self):
        self.assertEqual((await self.claim()).status_code,404)
        self.assertEqual(self.provider.calls,0)

    async def test_once_per_device_per_slot(self):
        await self.register()
        r = await self.claim()
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.headers["cache-control"],"no-store")
        self.assertEqual((await self.claim()).status_code,204)
        await self.register("mac2")
        self.assertEqual((await self.claim("mac2")).status_code,200)
        self.now = at("2026-11-26T10:05:00+09:00")
        self.assertEqual((await self.claim()).status_code,200)

    async def test_no_notification_after_reconnect(self):
        await self.register()
        self.now = at("2026-11-26T09:56:00+09:00")
        self.assertEqual((await self.claim()).status_code,204)
        self.assertEqual(self.provider.calls,0)

    async def test_expired_fcm_event_rejected(self):
        await self.register("android1","android")
        self.now = at("2026-11-26T10:05:00+09:00")
        self.assertEqual((await self.claim("android1","2026-11-26/09:55/clock_in")).status_code,204)
        self.assertEqual((await self.claim("android1","2026-11-26/10:05/clock_in")).status_code,200)

    async def test_unknown_state_silent(self):
        await self.register()
        self.provider.state=State.UNKNOWN
        self.assertEqual((await self.claim()).status_code,204)

    async def test_provider_error_is_not_exposed(self):
        async def fail(day): raise ValueError("secret_password")
        self.provider.read=fail
        await self.register()
        with self.assertLogs("jobcan_reminder.service",level="WARNING") as logs:
            r = await self.claim()
        self.assertEqual(r.status_code,503)
        self.assertNotIn("secret_password",r.text+str(logs.output))

    async def test_login_crossing_slot_drops_notification(self):
        async def late(day):
            self.now=at("2026-11-26T09:56:00+09:00")
            return Attendance(day,State.NOT_STARTED)
        self.provider.read=late
        await self.register()
        self.assertEqual((await self.claim()).status_code,204)

    async def test_concurrent_claims_only_one_display(self):
        await self.register()
        self.service.cached=Attendance(self.now.date(),State.NOT_STARTED)
        import time
        self.service.cached_at=time.monotonic()
        results = await asyncio.gather(*(self.claim() for _ in range(8)))
        self.assertEqual([r.status_code for r in results].count(200),1)

    async def test_busy_provider_does_not_queue(self):
        async with self.service.lock:
            self.assertEqual((await self.client.get("/v1/status")).status_code,503)
        self.assertEqual(self.provider.calls,0)

    async def test_deleted_device_cannot_claim(self):
        await self.register()
        await self.client.delete("/v1/devices/mac1")
        self.assertEqual((await self.claim()).status_code,404)

    async def test_restart_keeps_deduplication(self):
        await self.register()
        self.assertEqual((await self.claim()).status_code,200)
        store2 = Store(self.settings.db_path)
        self.assertFalse(store2.claim("mac1","2026-11-26/09:55/clock_in","display",self.now))

    async def test_fcm_send_once_and_no_retry_after_failure(self):
        await self.register("android1","android")
        class Sender:
            calls=0
            def send(self,*args): self.calls+=1; raise RuntimeError("offline")
        sender=Sender()
        with self.assertLogs("jobcan_reminder.service",level="WARNING"):
            await self.service.dispatch(sender)
        await self.service.dispatch(sender)
        self.assertEqual(sender.calls,1)
        # FCM transport and client display use separate deduplication keys.
        self.assertEqual((await self.claim("android1")).status_code,200)


class MacUrlTests(unittest.TestCase):
    def test_lan_url_validation(self):
        path=Path(__file__).parents[1]/"clients/macos/agent.py"
        spec=importlib.util.spec_from_file_location("macagent",path)
        module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        self.assertEqual(module.validate_url("http://192.168.1.100:8080/"),"http://192.168.1.100:8080")
        for url in ("http://example.com", "http://8.8.8.8", "http://user:pass@192.168.1.1", "http://192.168.1.1/path", "file:///etc/passwd"):
            with self.subTest(url=url), self.assertRaises(ValueError): module.validate_url(url)


if __name__ == "__main__":
    unittest.main()

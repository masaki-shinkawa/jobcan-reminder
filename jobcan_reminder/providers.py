import asyncio
import json
import os
from datetime import datetime
from urllib.parse import urlsplit

from .domain import Attendance, JST, State


class UnconfiguredProvider:
    async def read(self, day):
        return Attendance(day, State.UNKNOWN)


class DemoProvider:
    async def read(self, day):
        return Attendance(day, State(os.getenv("DEMO_STATE", "not_started")))


class PlaywrightProvider:
    """Read-only adapter. Selectors must be verified against the user's own page.

    No cookie persistence, clicks only login/navigation selectors, no punch function.
    Errors propagate; the service suppresses reminders on unknown state.
    """

    def __init__(self, path):
        self.config = json.loads(open(path).read())
        for key in ("login_url", "status_url", "login_fields", "login_submit",
                    "ready_selector", "date_selector", "date_format", "state_selector", "state_text",
                    "day_type_selector", "day_type_text"):
            if key not in self.config or not self.config[key]:
                raise ValueError(f"missing browser configuration: {key}")
        if "REPLACE" in json.dumps(self.config):
            raise ValueError("replace example browser configuration before enabling playwright")
        for key in ("login_url", "status_url"):
            u = urlsplit(self.config[key])
            if u.scheme != "https" or not u.hostname or not (u.hostname == "jobcan.jp" or u.hostname.endswith(".jobcan.jp")) or u.username or u.password:
                raise ValueError("browser URLs must be HTTPS Jobcan URLs")
        required = {s.value for s in State if s != State.UNKNOWN}
        if set(self.config["state_text"]) != required:
            raise ValueError("state_text must specify not_started, working, finished, leave")
        texts = list(self.config["state_text"].values())
        if any(not t for t in texts) or len(set(texts)) != len(texts):
            raise ValueError("state text mappings must be nonempty and distinct")
        types = self.config["day_type_text"]
        if set(types) != {"workday", "day_off", "leave"} or any(not v for v in types.values()) or len(set(types.values())) != 3:
            raise ValueError("day_type_text requires distinct workday, day_off and leave text")
        for field in self.config["login_fields"]:
            if not field.get("selector") or not os.getenv(field["env"]):
                raise ValueError("missing login field or server credential")

    def parse(self, date_text, state_text, day_type_text):
        c = self.config
        observed_day = datetime.strptime(date_text.strip(), c["date_format"]).date()
        types = c["day_type_text"]
        if day_type_text.strip() in (types["day_off"], types["leave"]):
            state = State.LEAVE
        elif day_type_text.strip() == types["workday"]:
            state = next((State(k) for k, v in c["state_text"].items() if state_text.strip() == v), State.UNKNOWN)
        else:
            state = State.UNKNOWN
        return Attendance(observed_day, state)

    async def read(self, day):
        from playwright.async_api import async_playwright
        c = self.config
        # Every read uses a new context and a new login; secrets stay on Linux.
        async with asyncio.timeout(20):
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True, args=["--disable-dev-shm-usage"])
                try:
                    context = await browser.new_context(timezone_id="Asia/Tokyo", locale="ja-JP")
                    page = await context.new_page()
                    page.set_default_timeout(6000)
                    await page.goto(c["login_url"], wait_until="domcontentloaded")
                    for field in c["login_fields"]:
                        await page.locator(field["selector"]).fill(os.environ[field["env"]])
                    await page.locator(c["login_submit"]).click()
                    await page.locator(c["ready_selector"]).wait_for(state="visible")
                    await page.goto(c["status_url"], wait_until="domcontentloaded")
                    date_text = (await page.locator(c["date_selector"]).inner_text()).strip()
                    raw = (await page.locator(c["state_selector"]).inner_text()).strip()
                    day_type = (await page.locator(c["day_type_selector"]).inner_text()).strip()
                    return self.parse(date_text, raw, day_type)
                finally:
                    await browser.close()


def make_provider(settings):
    if settings.provider == "playwright":
        return PlaywrightProvider(settings.selectors_path)
    if settings.provider == "demo":
        return DemoProvider()
    return UnconfiguredProvider()

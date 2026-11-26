import asyncio
import contextlib
import hmac
import ipaddress
import logging
from contextlib import asynccontextmanager
from dataclasses import asdict

from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .providers import make_provider
from .service import Busy, FcmSender, Service
from .settings import Settings
from .store import Store


class Device(BaseModel):
    device_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    platform: str = Field(pattern=r"^(macos|android)$")
    fcm_token: str | None = Field(default=None, max_length=4096)


class Claim(BaseModel):
    device_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    event_id: str | None = Field(default=None, max_length=100)


def create_app(settings=None, provider=None, holiday=None, clock=None, scheduler=True, sender=None):
    settings = settings or Settings.from_env()
    if holiday is None:
        from jpholiday import JPHoliday
        holiday = JPHoliday().is_holiday
    store = Store(settings.db_path)
    service = Service(settings, provider or make_provider(settings), store, holiday, clock)
    networks = [ipaddress.ip_network(n) for n in settings.allowed_cidrs]

    async def run_scheduler(push):
        while True:
            try:
                await service.dispatch(push)
            except Exception:
                logging.getLogger(__name__).warning("Notification check failed; no catch-up scheduled")
            await asyncio.sleep(10)

    @asynccontextmanager
    async def lifespan(app):
        task = None
        if scheduler and settings.fcm_enabled:
            push = sender or FcmSender()
            task = asyncio.create_task(run_scheduler(push))
        yield
        if task:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    app = FastAPI(title="Jobcan Reminder", version="0.1.0", lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)
    app.state.service = service

    @app.middleware("http")
    async def access_control(request: Request, call_next):
        try:
            address = ipaddress.ip_address(request.client.host)
            if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
                address = address.ipv4_mapped
            allowed = any(address.version == n.version and address in n for n in networks)
        except (ValueError, AttributeError):
            allowed = False
        if not allowed:
            return Response(status_code=403)
        expected = "Bearer " + settings.token
        actual = request.headers.get("authorization", "")
        if not hmac.compare_digest(actual.encode(), expected.encode()):
            return Response(status_code=401)
        if request.headers.get("content-length", "0").isdigit() and int(request.headers.get("content-length", "0")) > 8192:
            return Response(status_code=413)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(Busy)
    async def busy(request, exc):
        return Response(status_code=503)

    @app.get("/health")
    async def health():
        return {"ok": True, "provider": settings.provider, "fcm": settings.fcm_enabled}

    @app.get("/v1/status")
    async def status():
        a = await service.attendance()
        return {"date": a.day.isoformat(), "state": a.state.value, "provider": settings.provider}

    @app.post("/v1/devices", status_code=204)
    async def register(device: Device):
        if device.platform == "android" and not device.fcm_token:
            raise HTTPException(422, "FCM token required")
        store.register(device.device_id, device.platform, device.fcm_token, service.clock())
        return Response(status_code=204)

    @app.delete("/v1/devices/{device_id}", status_code=204)
    async def delete(device_id: str):
        store.delete(device_id)
        return Response(status_code=204)

    @app.post("/v1/reminders/claim")
    async def claim(body: Claim):
        try:
            result = await service.claim(body.device_id, body.event_id)
        except KeyError:
            raise HTTPException(404, "Device not registered") from None
        return asdict(result) if result else Response(status_code=204)

    return app

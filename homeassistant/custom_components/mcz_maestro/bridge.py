"""Bridge between Home Assistant and the ESP: commands out, frames in, state in memory."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime, timedelta
import hmac
import logging
from typing import Any

from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from . import protocol as p
from .catalog import is_technician_write, parameter_pages
from .const import EVENT_FRAME, REPLY_TIMEOUT, SERVICE_COMMAND, SERVICE_TECHNICIAN

_LOGGER = logging.getLogger(__name__)


class MczError(HomeAssistantError):
    """Raised for refused or unanswered commands."""


class MczBridge:
    """One stove, reached through one ESP running the mcz_maestro component."""

    def __init__(self, hass: HomeAssistant, node: str, device_id: str | None, pin: str,
                 technician_minutes: int) -> None:
        self.hass = hass
        self.node = node
        self.device_id = device_id
        self._pin = pin
        self._technician_minutes = technician_minutes
        self.technician_until: datetime | None = None
        self._relock = None

        # Latest decoded data, keyed like the sources of the catalog
        self.data: dict[str, Any] = {
            "info": {}, "params": {}, "extra": {}, "chrono": {}, "alarms": [], "versions": {},
            "database_names": {}, "probes": {}, "pages": {},
        }
        self.last_frame: datetime | None = None
        self.log: list[dict] = []  # last frames, for the terminal page
        self._pending: dict[str, list[asyncio.Future]] = {}
        self._listeners: list[Callable[[set[str]], None]] = []
        self._lock = asyncio.Lock()
        self._unsub = None

    # ------------------------------------------------------------------ lifecycle
    async def async_start(self) -> None:
        self._unsub = self.hass.bus.async_listen(EVENT_FRAME, self._on_event)

    async def async_stop(self) -> None:
        if self._unsub:
            self._unsub()
        if self._relock:
            self._relock()
        for futures in self._pending.values():
            for fut in futures:
                fut.cancel()

    @property
    def available(self) -> bool:
        return self.last_frame is not None and dt_util.utcnow() - self.last_frame < timedelta(minutes=2)

    @property
    def technician(self) -> bool:
        return self.technician_until is not None and dt_util.utcnow() < self.technician_until

    def add_listener(self, listener: Callable[[set[str]], None]) -> Callable[[], None]:
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    def _notify(self, changed: set[str]) -> None:
        for listener in list(self._listeners):
            listener(changed)

    # ------------------------------------------------------------------ frames
    @callback
    def _on_event(self, event: Event) -> None:
        data = event.data
        if self.device_id and data.get("device_id") not in (None, self.device_id):
            return
        frame_text, command = data.get("frame", ""), data.get("command", "")
        now = dt_util.utcnow()
        self.last_frame = now
        self.log.append({"time": now.isoformat(), "command": command, "frame": frame_text})
        del self.log[:-100]
        try:
            frame = p.parse_frame(frame_text)
        except p.ProtocolError:
            # Probe replies and acknowledgements are not typed frames
            self._resolve(command, None)
            return

        changed = self._store(frame, command)
        self._resolve(command, frame)
        if changed:
            self._notify(changed)

    def _store(self, frame: p.Frame, command: str) -> set[str]:
        kind = frame.type
        if kind == p.TYPE_INFO:
            info = p.decode_info(frame)
            self.data["info"] = info.as_dict()
            self.data["info_raw"] = info.raw
            return {"info"}
        if kind == p.TYPE_DATABASE:
            if command.startswith("C|RecuperoBancaDati|"):
                page = int(command.rsplit("|", 1)[1])
                self.data["pages"][page] = p.decode_database(frame)
                return {f"page.{page}"}
            return set()
        if kind == p.TYPE_PARAMS:
            self.data["params"] = p.decode_params(frame)
            return {"params"}
        if kind == p.TYPE_EXTRA:
            self.data["extra"] = p.decode_extra(frame)
            return {"extra"}
        if kind == p.TYPE_CHRONO:
            self.data["chrono"] = p.decode_chrono(frame)
            return {"chrono"}
        if kind == p.TYPE_ALARMS:
            self.data["alarms"] = p.decode_alarms(frame)
            return {"alarms"}
        if kind == p.TYPE_VERSIONS:
            self.data["versions"] = p.decode_versions(frame)
            return {"versions"}
        if kind == p.TYPE_DATABASE_NAMES:
            self.data["database_names"] = p.decode_database_names(frame)
            return {"database_names"}
        if kind == p.TYPE_PROBES:
            self.data["probes"] = p.decode_probes(frame)
            return {"probes"}
        return set()

    def _resolve(self, command: str, frame: p.Frame | None) -> None:
        for fut in self._pending.pop(command, []):
            if not fut.done():
                fut.set_result(frame)

    # ------------------------------------------------------------------ commands
    async def async_send(self, command: str, wait: bool = True) -> p.Frame | None:
        """Send one command through the ESP and wait for its reply."""
        try:
            p.validate_command(command)
        except p.ProtocolError as err:
            raise MczError(str(err)) from err
        if p.is_protected(command) and not self.technician:
            raise MczError("This command needs the technician mode (PIN)")

        async with self._lock:
            fut: asyncio.Future = self.hass.loop.create_future()
            self._pending.setdefault(command, []).append(fut)
            try:
                await self.hass.services.async_call(
                    "esphome", f"{self.node}_{SERVICE_COMMAND}", {"command": command}, blocking=True)
            except Exception as err:
                futures = self._pending.get(command, [])
                if fut in futures:
                    futures.remove(fut)
                raise MczError(f"ESP action failed: {err}") from err
            if not wait:
                return None
            try:
                return await asyncio.wait_for(fut, REPLY_TIMEOUT)
            except TimeoutError as err:
                raise MczError(f"No reply to {command}") from err
            finally:
                futures = self._pending.get(command, [])
                if fut in futures:
                    futures.remove(fut)

    async def async_refresh(self, what: str = "all") -> None:
        """Read the frames the ESP does not poll by itself."""
        reads = []
        if what in ("all", "settings"):
            reads += [p.CMD_PARAMS, p.CMD_EXTRA, p.CMD_PROBES]
        if what in ("all", "chrono"):
            reads.append(p.CMD_CHRONO)
        if what in ("all", "alarms"):
            reads.append(p.CMD_ALARMS)
        if what in ("all", "versions"):
            reads += [p.CMD_VERSIONS, p.CMD_DATABASE_NAMES]
        if what in ("all", "pages"):
            reads += [p.read_database(page) for page in parameter_pages()]
        if what.startswith("page."):
            reads.append(p.read_database(int(what.split(".")[1])))
        if what == "info":
            reads.append(p.CMD_INFO)
        for command in reads:
            try:
                await self.async_send(command)
            except MczError as err:
                _LOGGER.debug("Refresh %s: %s", command, err)

    async def async_write(self, write: dict, value: Any = None) -> None:
        """Execute a write of the catalog with the given value."""
        if is_technician_write(write) and not self.technician:
            raise MczError("This setting needs the technician mode (PIN)")
        if write.get("set_time"):
            command = p.set_date_time(dt_util.now())
        elif "diag" in write:
            command = p.diagnostics(write["diag"], int(write.get("value", value)))
        elif "cell" in write:
            command = p.write_database(write["cell"], write.get("bytes", 1), int(value))
        elif "command" in write:
            command = write["command"]
        else:
            if "value" in write:
                value = write["value"]
            elif "value_from" in write:
                value = self.resolve(write["value_from"])
            elif "on" in write:
                value = write["on"] if value else write["off"]
            if value is None:
                raise MczError("No value")
            number = float(value) * write.get("scale", 1) + write.get("offset", 0)
            command = p.write_parameter(write["param"], int(round(number)))
        await self.async_send(command, wait=False)
        # The mainboard answers parameter writes with the information frame; the database
        # and the chrono frame are read again
        if "cell" in write:
            await asyncio.sleep(0.5)
            await self.async_send(p.CMD_EXTRA)

    async def async_write_page_field(self, page: int, index: int, value: int) -> None:
        fields = {f["index"]: f for f in parameter_pages()[page]["fields"]}
        spec = fields.get(index)
        if spec is None:
            raise MczError(f"No field {index} on page {page}")
        if parameter_pages()[page]["read_only"]:
            raise MczError("This page is read-only until its unit is verified")
        if not spec["min"] <= value <= spec["max"]:
            raise MczError(f"{value} is outside {spec['min']}-{spec['max']}")
        await self.async_send(p.write_database(spec["cell"], spec["bytes"], int(value)), wait=False)
        await asyncio.sleep(0.5)
        await self.async_send(p.read_database(page))

    async def async_write_chrono_day(self, day: int, slots: list[int]) -> None:
        await self.async_send(p.write_chrono_day(day, slots), wait=False)
        await asyncio.sleep(0.5)
        await self.async_send(p.CMD_CHRONO)

    # ------------------------------------------------------------------ technician mode
    async def async_unlock(self, pin: str) -> None:
        if not hmac.compare_digest(str(pin), str(self._pin)):
            raise MczError("Wrong PIN")
        await self.hass.services.async_call(
            "esphome", f"{self.node}_{SERVICE_TECHNICIAN}", {"state": True}, blocking=True)
        self.technician_until = dt_util.utcnow() + timedelta(minutes=self._technician_minutes)
        if self._relock:
            self._relock()
        self._relock = async_call_later(self.hass, self._technician_minutes * 60, self._expire)
        self._notify({"technician"})

    async def async_lock(self) -> None:
        self.technician_until = None
        if self._relock:
            self._relock()
            self._relock = None
        try:
            await self.hass.services.async_call(
                "esphome", f"{self.node}_{SERVICE_TECHNICIAN}", {"state": False}, blocking=True)
        finally:
            self._notify({"technician"})

    async def _expire(self, _now) -> None:
        self._relock = None
        await self.async_lock()

    # ------------------------------------------------------------------ helpers
    def resolve(self, source: str | None) -> Any:
        """Value of a catalog source such as info.puffer_setpoint or info.hours_power.2."""
        if not source:
            return None
        value: Any = self.data
        for part in source.split("."):
            if isinstance(value, dict):
                value = value.get(part)
            elif isinstance(value, list) and part.isdigit() and int(part) < len(value):
                value = value[int(part)]
            else:
                return None
        return value

    def snapshot(self) -> dict:
        return {
            "data": self.data,
            "available": self.available,
            "technician": self.technician,
            "technician_until": self.technician_until.isoformat() if self.technician_until else None,
            "last_frame": self.last_frame.isoformat() if self.last_frame else None,
            "log": self.log[-30:] if self.technician else [],
        }

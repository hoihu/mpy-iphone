# MicroPython GPS API talking to gpsd.py (/run/gps.json and /run/gps.cmd).
# Safe to use from main.py or any script while gpsd.py owns /dev/cdc-wdm0.
#
# Sync API:
#   import gps
#   gps.status()                   # dict (state, fix, lat, lon, alt, speed, sats_seen, sats_used, updated)
#   gps.position()                 # (lat, lon, alt) when fixed, else None
#   gps.has_fix() / gps.is_running()
#   gps.start() / gps.stop() / gps.reset()
#   gps.wait_fix(timeout=60)
#
# Asyncio API:
#   import asyncio, gps
#   async def run():
#       async with gps.GPS() as g:          # starts on enter, stops on exit
#           fix = await g.wait_fix(30)
#           async for s in g.updates():     # yields each fresh status dict
#               ...
#   # or module-level: await gps.astart(), await gps.astop(), await gps.areset(),
#   #                  await gps.await_fix(30), async for s in gps.updates(): ...
import asyncio
import json
import os
import time

STATUS = "/run/gps.json"
CMD = "/run/gps.cmd"


def status():
    """Latest state dict from gpsd.py, or None if unavailable."""
    try:
        with open(STATUS) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def has_fix():
    s = status()
    return bool(s and s.get("fix") and s.get("lat") is not None)


def is_running():
    s = status()
    return bool(s and s.get("state") in ("searching", "fix"))


def position():
    """Return (lat, lon, alt) if a fix is available, else None."""
    s = status()
    if s and s.get("fix") and s.get("lat") is not None:
        return (s["lat"], s["lon"], s.get("alt"))
    return None


def _write_cmd(cmd):
    tmp = CMD + ".tmp"
    with open(tmp, "w") as f:
        f.write(cmd + "\n")
    os.rename(tmp, CMD)


def _send(cmd, expect=None, timeout=5.0):
    _write_cmd(cmd)
    if not expect:
        return status()
    deadline = time.time() + timeout
    while time.time() < deadline:
        s = status()
        if s and s.get("state") in expect:
            return s
        time.sleep_ms(100)
    return status()


async def _asend(cmd, expect=None, timeout=5.0):
    _write_cmd(cmd)
    if not expect:
        return status()
    deadline = time.time() + timeout
    while time.time() < deadline:
        s = status()
        if s and s.get("state") in expect:
            return s
        await asyncio.sleep_ms(100)
    return status()


def start(wait=True, timeout=5.0):
    """Enable the GPS engine and start auto-tracking."""
    return _send("start", ("searching", "fix") if wait else None, timeout)


def stop(wait=True, timeout=5.0):
    """Stop tracking and disable the GPS engine."""
    return _send("stop", ("off",) if wait else None, timeout)


def reset(wait=True, timeout=5.0):
    """Restart the GPS tracking session and clear the cached fix."""
    return _send("reset", ("searching", "fix") if wait else None, timeout)


def wait_fix(timeout=60, poll_ms=500):
    """Block until a GPS fix is acquired or timeout (seconds) expires."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        s = status()
        if s and s.get("fix") and s.get("lat") is not None:
            return s
        time.sleep_ms(poll_ms)
    return None


async def astart(wait=True, timeout=5.0):
    """Async: enable the GPS engine and start auto-tracking."""
    return await _asend("start", ("searching", "fix") if wait else None, timeout)


async def astop(wait=True, timeout=5.0):
    """Async: stop tracking and disable the GPS engine."""
    return await _asend("stop", ("off",) if wait else None, timeout)


async def areset(wait=True, timeout=5.0):
    """Async: restart the GPS tracking session and clear the cached fix."""
    return await _asend("reset", ("searching", "fix") if wait else None, timeout)


async def await_fix(timeout=60, poll_ms=500):
    """Async: wait until a GPS fix is acquired or timeout (seconds) expires."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        s = status()
        if s and s.get("fix") and s.get("lat") is not None:
            return s
        await asyncio.sleep_ms(poll_ms)
    return None


class _Updates:
    """Async iterator yielding each fresh status dict from gpsd.py."""

    def __init__(self, poll_ms=500, fix_only=False):
        self.poll_ms = poll_ms
        self.fix_only = fix_only
        self.last_updated = None

    def __aiter__(self):
        return self

    async def __anext__(self):
        while True:
            s = status()
            if s:
                upd = s.get("updated")
                if upd != self.last_updated:
                    self.last_updated = upd
                    if not self.fix_only or (s.get("fix") and s.get("lat") is not None):
                        return s
            await asyncio.sleep_ms(self.poll_ms)


def updates(poll_ms=500, fix_only=False):
    """Return an async iterator over GPS status updates."""
    return _Updates(poll_ms=poll_ms, fix_only=fix_only)


class GPS:
    """Asyncio GPS controller. Supports `async with GPS() as g:`."""

    def __init__(self, stop_on_exit=True):
        self.stop_on_exit = stop_on_exit

    async def __aenter__(self):
        await self.start()
        return self

    async def __aexit__(self, *exc):
        if self.stop_on_exit:
            await self.stop()

    def status(self):
        return status()

    def position(self):
        return position()

    def has_fix(self):
        return has_fix()

    def is_running(self):
        return is_running()

    async def start(self, wait=True, timeout=5.0):
        return await astart(wait=wait, timeout=timeout)

    async def stop(self, wait=True, timeout=5.0):
        return await astop(wait=wait, timeout=timeout)

    async def reset(self, wait=True, timeout=5.0):
        return await areset(wait=wait, timeout=timeout)

    async def wait_fix(self, timeout=60, poll_ms=500):
        return await await_fix(timeout=timeout, poll_ms=poll_ms)

    def updates(self, poll_ms=500, fix_only=False):
        return updates(poll_ms=poll_ms, fix_only=fix_only)

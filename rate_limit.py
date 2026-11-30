"""Brick 35: simple rate limits, to slow down password guessing and mass sign-ups.

The counts are kept in memory, so they start again when the server restarts, and each server process has
its own counts. That is fine for one server. When we go online (Brick 37), the hosting platform should add its own limit too.
"""
import ipaddress
import math
import os
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request


class RateLimiter:
    """Allows at most `max_events` events per `window_seconds` for each key (a sliding window)."""

    def __init__(self, max_events: int, window_seconds: int, clock=time.monotonic):
        self.max_events, self.window, self.clock = max_events, window_seconds, clock
        self.events = defaultdict(deque)

    def _forget_old(self, key: str) -> None:
        events = self.events[key]
        while events and events[0] <= self.clock() - self.window:
            events.popleft()
        if not events:
            self.events.pop(key, None)

    def wait_seconds(self, key: str) -> int:
        """0 if this key may go on. Otherwise how many seconds it must wait."""
        self._forget_old(key)
        events = self.events.get(key)
        if events is None or len(events) < self.max_events:
            return 0
        return max(1, math.ceil(events[0] + self.window - self.clock()))

    def hit(self, key: str) -> None:
        self.events[key].append(self.clock())

    def reset(self, key=None) -> None:
        if key is None:
            self.events.clear()
        else:
            self.events.pop(key, None)


login_failures = RateLimiter(max_events=5, window_seconds=15 * 60)     # 5 wrong passwords in 15 minutes
signups = RateLimiter(max_events=10, window_seconds=60 * 60)           # 10 sign-ups an hour from one address


# def client_ip(request: Request) -> str:
#     return request.client.host if request.client else "unknown"

def client_ip(request: Request) -> str:
    """Behind a hosting proxy the socket address is the proxy, the same for everybody. CLIENT_IP_HEADER names the header
    the host fills with the real address (on Render: cf-connecting-ip). Only set it when ALL traffic comes through that host,
    because otherwise a visitor could write that header himself. A value that is not an IP address is ignored."""
    header = os.getenv("CLIENT_IP_HEADER", "").strip().lower()
    if header:
        value = request.headers.get(header, "").split(",")[0].strip()
        try:
            return str(ipaddress.ip_address(value))
        except ValueError:
            pass
    return request.client.host if request.client else "unknown"


def login_key(request: Request, email: str) -> str:
    """Address plus email: one person's mistakes do not lock another person out."""
    return f"{client_ip(request)}|{email.lower()}"


def refuse_if_blocked(limiter: RateLimiter, key: str) -> None:
    wait = limiter.wait_seconds(key)
    if wait:
        minutes = math.ceil(wait / 60)
        raise HTTPException(status_code=429, detail=f"Too many tries. Try again in {minutes} minute(s).",
                            headers={"Retry-After": str(wait)})

"""Everything that talks to the Frankfurter exchange-rate API.

Frankfurter is free and needs no API key: https://frankfurter.dev
Rates are daily reference rates (central-bank data), not live bank quotes.
"""
import datetime as dt
import logging
import os
import re

import requests

from .cache import TTLCache

API_URL = os.getenv("FRANKFURTER_URL", "https://api.frankfurter.dev/v2")
CACHE_TTL = int(os.getenv("CACHE_TTL_SECONDS", "3600"))   # 1 hour by default

_rate_cache = TTLCache(CACHE_TTL)
_history_cache = TTLCache(CACHE_TTL)

logger = logging.getLogger(__name__)

CODE_PATTERN = re.compile(r"^[A-Z]{3}$")


class RateError(Exception):
    """Something went wrong while getting a rate.
    `status` is the HTTP status code the web API should answer with."""

    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


def today() -> dt.date:
    return dt.datetime.now(dt.timezone.utc).date()


def clean_code(code: str) -> str:
    code = (code or "").strip().upper()
    if not CODE_PATTERN.match(code):
        raise RateError(f"'{code}' is not a 3-letter currency code (example: CAD).", 400)
    return code


def clear_caches() -> None:
    _rate_cache.clear()
    _history_cache.clear()


def _call_api(path: str, params: dict | None = None):
    """GET one address of the Frankfurter API and return the JSON reply."""
    try:
        response = requests.get(f"{API_URL}{path}", params=params, timeout=15)
    except requests.exceptions.RequestException as e:
        logger.warning("Frankfurter request failed: %s", e)      # full details go to the server log
        raise RateError("Could not reach the exchange-rate service. "
                        "Check the internet connection and try again.", 502)

    if response.status_code != 200:
        try:
            message = response.json().get("message", response.text)
        except ValueError:
            message = response.text
        status = 400 if response.status_code in (400, 404, 422) else 502
        raise RateError(f"Exchange-rate service said {response.status_code}: {message}", status)

    try:
        return response.json()
    except ValueError:
        raise RateError("The exchange-rate service sent a reply that could not be read.", 502)


def get_rate(base: str, target: str) -> dict:
    """Latest rate for one pair. Uses the cache first."""
    base, target = clean_code(base), clean_code(target)
    key = (base, target, today())

    cached = _rate_cache.get(key)
    if cached is not None:
        return {**cached, "cached": True}

    data = _call_api(f"/rate/{base}/{target}")
    try:
        rate = float(data["rate"])
    except (KeyError, TypeError, ValueError):
        raise RateError("The exchange-rate service sent an unexpected reply.", 502)

    result = {
        "base": base,
        "target": target,
        "rate": rate,
        "rate_date": data.get("date", "latest"),
        "source": "Frankfurter",
    }
    _rate_cache.set(key, result)
    return {**result, "cached": False}


def convert_amount(amount: float, base: str, target: str) -> dict:
    info = get_rate(base, target)
    return {**info, "amount": amount, "result": round(amount * info["rate"], 2)}


def get_history(base: str, target: str, days: int) -> dict:
    """Daily rates for the last `days` days (for the chart). Uses the cache first."""
    base, target = clean_code(base), clean_code(target)
    if not 2 <= days <= 365:
        raise RateError("days must be between 2 and 365.", 400)

    key = (base, target, days, today())
    cached = _history_cache.get(key)
    if cached is not None:
        return {**cached, "cached": True}

    start = today() - dt.timedelta(days=days)
    rows = _call_api("/rates", {"from": start.isoformat(), "to": today().isoformat(),
                                "base": base, "quotes": target})

    # The API returns a list like: [{"date": "2026-12-01", "base": "CAD", "quote": "NPR", "rate": 101.9}, ...]
    if not isinstance(rows, list):
        raise RateError("The exchange-rate service sent an unexpected reply.", 502)
    points = []
    for row in rows:
        try:
            if row["quote"] == target:
                points.append({"date": row["date"], "rate": float(row["rate"])})
        except (KeyError, TypeError, ValueError):
            continue
    points.sort(key=lambda p: p["date"])
    if not points:
        raise RateError(f"No history found for {base} to {target}.", 404)

    values = [p["rate"] for p in points]
    first, last = values[0], values[-1]
    result = {
        "base": base,
        "target": target,
        "days": days,
        "points": points,
        "first": first,
        "last": last,
        "min": min(values),
        "max": max(values),
        "change_percent": round((last - first) / first * 100, 2),
    }
    _history_cache.set(key, result)
    return {**result, "cached": False}

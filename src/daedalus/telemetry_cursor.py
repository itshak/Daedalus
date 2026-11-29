"""Bounded opaque page tokens. Scope checks are additional to account authorization."""
from __future__ import annotations

import base64
import hashlib
import json
import re

from daedalus.telemetry_contract import integer, utc_seconds


def scope_key(*parts: str) -> str:
    return hashlib.sha256("\0".join(parts).encode()).hexdigest()[:20]


def encode_cursor(scope: str, observed_at: float, tie: int, source: str = "task") -> str:
    value = json.dumps([1, scope, observed_at, tie, source], separators=(",", ":"))
    return base64.urlsafe_b64encode(value.encode()).decode().rstrip("=")


def decode_cursor(token: str, scope: str, sources=("task",)) -> tuple[float, int, str]:
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,160}", token):
        raise ValueError("Invalid telemetry cursor")
    try:
        value = json.loads(base64.urlsafe_b64decode(token + "="*(-len(token)%4)))
        if (not isinstance(value, list) or len(value) != 5 or value[0] != 1
                or value[1] != scope or not utc_seconds(value[2])
                or not integer(value[3], 1, 2**53-1) or value[4] not in sources):
            raise ValueError
        return value[2], value[3], value[4]
    except (ValueError, TypeError, UnicodeError) as exc:
        raise ValueError("Invalid telemetry cursor") from exc

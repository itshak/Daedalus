"""Optional bounded process-local observation ring, no game I/O or task policy.

The managed IPC parent reads copies of shared-memory slots; a torn/overwritten
slot is a detectable gap. CLI sessions never receive the ring. Observations
are best effort and cannot change an operation's return value or exception.
"""
import json
import multiprocessing
import threading
import time

CAPACITY = 64
SLOT_BYTES = 2048


class EventRing:
    def __init__(self):
        self.data = multiprocessing.Array("B", CAPACITY * SLOT_BYTES, lock=False)
        self.slots = multiprocessing.Array("q", CAPACITY, lock=False)
        self.head = multiprocessing.Array("q", 2, lock=False)
        self._lock = None

    def attach(self):
        self._lock = threading.Lock()

    def emit(self, kind, data, correlation=None):
        if self._lock is None or not self._lock.acquire(blocking=False):
            self.head[1] = 1
            return None
        try:
            sequence = self.head[0]+1
            event = {"seq": sequence, "at": time.time(),
                     "mono_ms": int(time.monotonic()*1000),
                     "kind": kind, "correlation": correlation or sequence,
                     "data": data}
            encoded = json.dumps(event, separators=(",", ":"), allow_nan=False).encode()
            if len(encoded) >= SLOT_BYTES:
                self.head[1] = 1
                return None
            slot = (sequence-1) % CAPACITY
            start = slot*SLOT_BYTES
            self.slots[slot] = 0
            self.data[start:start+SLOT_BYTES] = encoded.ljust(SLOT_BYTES, b"\0")
            self.slots[slot] = sequence
            self.head[0] = sequence
            return event["correlation"]
        except Exception:
            self.head[1] = 1
            return None
        finally:
            self._lock.release()

    def page(self, after, limit):
        latest = self.head[0]
        first = max(after+1, latest-CAPACITY+1, 1)
        gap = bool(self.head[1]) or first > after+1
        events = []
        end = min(latest, first+limit-1)
        for sequence in range(first, end+1):
            slot = (sequence-1) % CAPACITY
            if self.slots[slot] != sequence:
                gap = True
                continue
            start = slot*SLOT_BYTES
            encoded = bytes(self.data[start:start+SLOT_BYTES]).split(b"\0",1)[0]
            if self.slots[slot] != sequence:
                gap = True
                continue
            try:
                event = json.loads(encoded)
                if event["seq"] != sequence:
                    raise ValueError
            except (ValueError, KeyError, TypeError):
                gap = True
                continue
            events.append(event)
        return {"events": events, "latest_seq": latest, "gap": gap,
                "next_after": max(after, end)}


def enabled(session):
    return isinstance(getattr(session, "_daedalus_task_telemetry", None), EventRing)


def emit(session, kind, data, correlation=None):
    try:
        if enabled(session):
            return session._daedalus_task_telemetry.emit(kind, data, correlation)
    except Exception:
        # Observation failure may not affect an upstream game operation.
        pass
    return None


def shipment(session, kind, source, destination, resources, ships, freighters, correlation=None):
    if not enabled(session):
        return None
    try:
        data = {"source_city_id": int(source),
                "destination_city_id": int(destination) if destination is not None else None,
                "resources": list(resources), "ships": int(ships), "freighters": bool(freighters)}
        return emit(session, kind, data, correlation)
    except Exception:
        session._daedalus_task_telemetry.head[1] = 1
        return None


def construction(session, kind, city, position, level, correlation=None):
    if not enabled(session):
        return None
    try:
        return emit(session, kind, {"city_id": int(city), "position": int(position),
                                    "level": int(level)}, correlation)
    except Exception:
        session._daedalus_task_telemetry.head[1] = 1
        return None


def recruitment(session, kind, city, troops, units, correlation=None):
    if not enabled(session):
        return None
    try:
        return emit(session, kind, {"city_id": int(city), "troops": bool(troops),
                    "units": [[int(row["unit_type_id"]), int(row["train"])] for row in units]},
                    correlation)
    except Exception:
        session._daedalus_task_telemetry.head[1] = 1
        return None


def observed_wait(session, reason, wait_fn, seconds):
    correlation = emit(session, "wait_enter", {"reason": reason})
    result = wait_fn(seconds)
    # An interrupted wait intentionally has no end observation.
    if correlation is not None:
        emit(session, "wait_exit", {"reason": reason}, correlation)
    return result

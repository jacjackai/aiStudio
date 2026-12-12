#!/usr/bin/env python3
"""Persistent, cross-process wake-event store — R5 adapter contract v0.

NUC-COLLAB-SKILL-004: durable EVENT_ID deduplication for the task-pool wake
chain, so a scheduler tick, a timeout or a process restart can never blindly
re-send a wake.

States and allowed transitions::

    PENDING_SEND      -> SENT_UNCONFIRMED | FAILED
    SENT_UNCONFIRMED  -> READBACK_CONFIRMED | FAILED
                       | PENDING_SEND   (resend: only when the resend window
                                         elapsed AND attempts < max_attempts)
    READBACK_CONFIRMED (terminal — duplicate triggers are absorbed forever)
    FAILED            -> PENDING_SEND (retry) | GAVE_UP
    GAVE_UP            (terminal for this EVENT_ID)

Storage is an append-only JSONL file: one line per transition. The current
state of an EVENT_ID is the last valid line for that event. Corrupted lines
are skipped AND counted (stats() makes them visible — never silent). Writes
are append + flush + fsync under an O_EXCL lockfile so concurrent processes
on one machine serialise.

Retention: prune() rewrites the file without records older than
retention_days (default 30).
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

STATES = ("PENDING_SEND", "SENT_UNCONFIRMED", "READBACK_CONFIRMED", "FAILED", "GAVE_UP")
ALLOWED = {
    "PENDING_SEND": {"PENDING_SEND", "SENT_UNCONFIRMED", "FAILED"},
    "SENT_UNCONFIRMED": {"READBACK_CONFIRMED", "FAILED", "PENDING_SEND"},
    "FAILED": {"PENDING_SEND", "GAVE_UP"},
    "READBACK_CONFIRMED": set(),
    "GAVE_UP": set(),
}
TERMINAL = {"READBACK_CONFIRMED", "GAVE_UP"}


class InvalidTransition(ValueError):
    """Raised when a state transition is not allowed by the state machine."""


def _utcnow() -> float:
    return time.time()


class WakeEventStore:
    """Append-only JSONL store with a replayed per-EVENT_ID state machine."""

    def __init__(self, path, resend_window_sec: float = 330.0,
                 max_attempts: int = 2, retention_days: float = 30.0,
                 now_fn=None, lock_timeout: float = 10.0):
        self.path = Path(path)
        self.resend_window_sec = float(resend_window_sec)
        self.max_attempts = int(max_attempts)
        self.retention_days = float(retention_days)
        self._now = now_fn or _utcnow
        self._lock_timeout = float(lock_timeout)

    # ── low-level ────────────────────────────────────────────────────────

    def _lock_path(self) -> Path:
        return self.path.with_suffix(self.path.suffix + ".lock")

    class _Lock:
        def __init__(self, path: Path, timeout: float):
            self.path = path
            self.timeout = timeout
            self.fd = None

        def __enter__(self):
            deadline = time.time() + self.timeout
            while True:
                try:
                    self.fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                    os.write(self.fd, str(os.getpid()).encode())
                    return self
                except FileExistsError:
                    try:
                        age = time.time() - os.stat(self.path).st_mtime
                        if age > self.timeout:  # stale lock from a dead writer
                            os.unlink(self.path)
                            continue
                    except FileNotFoundError:
                        continue
                    if time.time() > deadline:
                        raise TimeoutError(f"wake event store lock busy: {self.path}")
                    time.sleep(0.05)

        def __exit__(self, *exc):
            if self.fd is not None:
                os.close(self.fd)
            try:
                os.unlink(self.path)
            except FileNotFoundError:
                pass
            return False

    def _append_unlocked(self, record: dict) -> None:
        """Caller must already hold the store lock (no re-entrant locking)."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def load_all(self) -> tuple[list[dict], int]:
        """Return (valid_records, corrupted_line_count)."""
        if not self.path.exists():
            return [], 0
        valid: list[dict] = []
        corrupted = 0
        for line in self.path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
                if not isinstance(rec, dict) or "event_id" not in rec or "to" not in rec:
                    corrupted += 1
                    continue
                valid.append(rec)
            except json.JSONDecodeError:
                corrupted += 1
        return valid, corrupted

    def _snapshot(self, records: list[dict], event_id: str) -> dict | None:
        snap = None
        for rec in records:
            if rec.get("event_id") != event_id:
                continue
            if snap is None:
                snap = {"event_id": event_id, "state": None, "attempts": 0,
                        "first_seen_at": rec.get("ts"), "last_update": rec.get("ts"),
                        "detail": rec.get("detail") or {}}
            snap["state"] = rec.get("to")
            snap["last_update"] = rec.get("ts")
            snap["attempts"] = max(snap["attempts"], int(rec.get("attempts") or 0))
            if rec.get("detail"):
                snap["detail"].update(rec["detail"])
        return snap

    # ── public API ───────────────────────────────────────────────────────

    def load(self, event_id: str) -> dict | None:
        records, _ = self.load_all()
        return self._snapshot(records, event_id)

    def stats(self) -> dict:
        records, corrupted = self.load_all()
        events = {r.get("event_id") for r in records}
        return {"records": len(records), "events": len(events),
                "corrupted_lines": corrupted}

    def begin(self, event_id: str, detail: dict | None = None) -> dict:
        """Idempotent entry point before sending. Returns a snapshot dict;
        when snapshot['skip'] is set the caller must NOT send."""
        with self._Lock(self._lock_path(), self._lock_timeout):
            records, corrupted = self.load_all()
            if corrupted:
                return {"event_id": event_id, "state": None, "attempts": 0,
                        "skip": True, "skip_reason": "store_corrupted_lines",
                        "corrupted_lines": corrupted}
            snap = self._snapshot(records, event_id)
            now = self._now()
            detail = detail or {}
            if snap is None:
                rec = {"ts": now, "event_id": event_id, "from": None,
                       "to": "PENDING_SEND", "attempts": 1, "detail": detail}
                self._append_unlocked(rec)
                return {"event_id": event_id, "state": "PENDING_SEND",
                        "attempts": 1, "skip": False, "skip_reason": None}
            state = snap.get("state")
            attempts = int(snap.get("attempts") or 0)
            if state == "READBACK_CONFIRMED":
                return {**snap, "skip": True, "skip_reason": "already_readback_confirmed"}
            if state == "GAVE_UP":
                return {**snap, "skip": True, "skip_reason": "gave_up"}
            if state == "SENT_UNCONFIRMED":
                age = now - float(snap.get("last_update") or now)
                if age < self.resend_window_sec:
                    return {**snap, "skip": True,
                            "skip_reason": "sent_unconfirmed_within_window",
                            "age_sec": round(age, 1)}
                if attempts >= self.max_attempts:
                    self._append_unlocked({"ts": now, "event_id": event_id,
                                  "from": "SENT_UNCONFIRMED", "to": "GAVE_UP",
                                  "attempts": attempts,
                                  "detail": {"why": "max_attempts_exceeded"}})
                    return {**snap, "state": "GAVE_UP", "skip": True,
                            "skip_reason": "max_attempts_exceeded"}
                self._append_unlocked({"ts": now, "event_id": event_id,
                              "from": "SENT_UNCONFIRMED", "to": "PENDING_SEND",
                              "attempts": attempts + 1,
                              "detail": {"why": "resend_window_elapsed"}})
                return {"event_id": event_id, "state": "PENDING_SEND",
                        "attempts": attempts + 1, "skip": False,
                        "skip_reason": None}
            if state == "FAILED":
                if attempts >= self.max_attempts:
                    self._append_unlocked({"ts": now, "event_id": event_id,
                                  "from": "FAILED", "to": "GAVE_UP",
                                  "attempts": attempts,
                                  "detail": {"why": "max_attempts_exceeded"}})
                    return {**snap, "state": "GAVE_UP", "skip": True,
                            "skip_reason": "max_attempts_exceeded"}
                self._append_unlocked({"ts": now, "event_id": event_id,
                              "from": "FAILED", "to": "PENDING_SEND",
                              "attempts": attempts + 1,
                              "detail": {"why": "retry_after_failure"}})
                return {"event_id": event_id, "state": "PENDING_SEND",
                        "attempts": attempts + 1, "skip": False,
                        "skip_reason": None}
            if state == "PENDING_SEND":
                age = now - float(snap.get("last_update") or now)
                if age < self.resend_window_sec:
                    # Another process may be mid-send; do not double-fire.
                    return {**snap, "skip": True,
                            "skip_reason": "pending_within_window",
                            "age_sec": round(age, 1)}
                if attempts >= self.max_attempts:
                    self._append_unlocked({"ts": now, "event_id": event_id,
                                  "from": "PENDING_SEND", "to": "GAVE_UP",
                                  "attempts": attempts,
                                  "detail": {"why": "max_attempts_exceeded",
                                             "source": "stale_pending_recovery"}})
                    return {**snap, "state": "GAVE_UP", "skip": True,
                            "skip_reason": "max_attempts_exceeded"}
                self._append_unlocked({"ts": now, "event_id": event_id,
                              "from": "PENDING_SEND", "to": "PENDING_SEND",
                              "attempts": attempts + 1,
                              "detail": {"why": "stale_pending_recovery"}})
                return {"event_id": event_id, "state": "PENDING_SEND",
                        "attempts": attempts + 1, "skip": False,
                        "skip_reason": None}
            return {**snap, "skip": True, "skip_reason": f"unknown_state_{state}"}

    def transition(self, event_id: str, to_state: str,
                   detail: dict | None = None) -> dict:
        if to_state not in STATES:
            raise InvalidTransition(f"unknown state: {to_state}")
        with self._Lock(self._lock_path(), self._lock_timeout):
            records, _ = self.load_all()
            snap = self._snapshot(records, event_id)
            current = snap.get("state") if snap else None
            if to_state not in ALLOWED.get(current or "", set()):
                raise InvalidTransition(
                    f"{current} -> {to_state} not allowed for {event_id}")
            attempts = (int(snap.get("attempts") or 0)) if snap else 1
            self._append_unlocked({"ts": self._now(), "event_id": event_id,
                          "from": current, "to": to_state,
                          "attempts": max(attempts, 1),
                          "detail": detail or {}})
            return {"event_id": event_id, "state": to_state,
                    "attempts": max(attempts, 1), "skip": False}

    def prune(self) -> int:
        """Drop records older than retention_days. Returns removed count."""
        cutoff = self._now() - self.retention_days * 86400.0
        with self._Lock(self._lock_path(), self._lock_timeout):
            records, corrupted = self.load_all()
            keep = [r for r in records if float(r.get("ts") or 0) >= cutoff]
            removed = len(records) - len(keep) + corrupted  # corrupted lines dropped too
            tmp = self.path.with_suffix(self.path.suffix + ".tmp")
            with tmp.open("w", encoding="utf-8") as f:
                for r in keep:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
            return removed

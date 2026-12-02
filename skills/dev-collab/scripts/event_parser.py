#!/usr/bin/env python3
"""Unified task event parser — Issue #73.

Side-effect-free parser for [NOVELUNI_GITHUB_EVENT] envelopes, shared by
DSH task scanner and planner inbox watchdog.

Validates according to upstream dev-collab coordination/UNIFIED_TASK_EVENT_CONTRACT.md v1.

Fail-closed: rejects malformed, ambiguous, or incomplete events.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

# Contract version
CONTRACT_VERSION = 1

# Field enums
VALID_RECIPIENT_ROLES = {"CHATGPT_PLANNER", "DSH_EXECUTOR"}
VALID_PLANNER_ACTION_REQUIRED = {"YES", "NO"}
VALID_SEVERITY = {"INFO", "DECISION_REQUIRED", "BLOCKED"}

VALID_EVENTS = {
    # Task events (DSH_EXECUTOR)
    "TASK_DISCOVERED", "TASK_CLAIMED", "TASK_COMPLETED", "PR_READY", "REPORT_READY",
    # Planner events (CHATGPT_PLANNER)
    "ACTION_REQUIRED", "VERDICT", "PLANNER_ACKNOWLEDGED", "SESSION_CHANGED",
    # ACK events (both)
    "ACK",
}

VALID_STATUSES = {
    "DISCOVERED", "CLAIMED", "COMPLETED", "REVIEW_REQUIRED", "OPEN",
    "READY_FOR_REVIEW", "PENDING", "URGENT", "PASS", "FAIL", "UNCERTAIN",
    "ACKNOWLEDGED", "MIGRATED", "CONFIRMED",
}

# EVENT → valid STATUS mapping
EVENT_STATUS_MAP = {
    "TASK_DISCOVERED": {"DISCOVERED"},
    "TASK_CLAIMED": {"CLAIMED"},
    "TASK_COMPLETED": {"COMPLETED", "REVIEW_REQUIRED"},
    "PR_READY": {"OPEN", "READY_FOR_REVIEW"},
    "REPORT_READY": {"PENDING"},
    "ACTION_REQUIRED": {"PENDING", "URGENT"},
    "VERDICT": {"PASS", "FAIL", "UNCERTAIN"},
    "PLANNER_ACKNOWLEDGED": {"ACKNOWLEDGED"},
    "SESSION_CHANGED": {"MIGRATED"},
    "ACK": {"CONFIRMED"},
}

# Events requiring TASK_ID
TASK_ID_REQUIRED_EVENTS = {
    "TASK_DISCOVERED", "TASK_CLAIMED", "TASK_COMPLETED", "PR_READY", "ACTION_REQUIRED", "VERDICT",
}

# Required fields
REQUIRED_FIELDS = {
    "VERSION", "EVENT_ID", "RECIPIENT_ROLE", "PLANNER_ACTION_REQUIRED",
    "EVENT", "STATUS", "ISSUE_URL", "ACTION", "SEVERITY",
}

# Conditional fields
CONDITIONAL_FIELDS = {"TASK_ID", "ACK_FOR_EVENT_ID"}

# All known fields
KNOWN_FIELDS = REQUIRED_FIELDS | CONDITIONAL_FIELDS

# Canonical GitHub URL regex
CANONICAL_URL_RE = re.compile(
    r"^https://github\.com/jacjackai/novelUni/(issues|pull)/\d+$"
)

# Envelope markers
ENVELOPE_START = "[NOVELUNI_GITHUB_EVENT]"
ENVELOPE_END = "[/NOVELUNI_GITHUB_EVENT]"


@dataclass
class ParseError:
    """Structured parse failure."""
    reason: str
    detail: str = ""

    def __str__(self) -> str:
        return f"{self.reason}: {self.detail}" if self.detail else self.reason


@dataclass
class ParsedEvent:
    """Successfully parsed event."""
    version: int
    event_id: str
    recipient_role: str
    planner_action_required: str
    event: str
    status: str
    issue_url: str
    action: str
    severity: str
    task_id: str | None = None
    ack_for_event_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        d = {
            "VERSION": self.version,
            "EVENT_ID": self.event_id,
            "RECIPIENT_ROLE": self.recipient_role,
            "PLANNER_ACTION_REQUIRED": self.planner_action_required,
            "EVENT": self.event,
            "STATUS": self.status,
            "ISSUE_URL": self.issue_url,
            "ACTION": self.action,
            "SEVERITY": self.severity,
        }
        if self.task_id is not None:
            d["TASK_ID"] = self.task_id
        if self.ack_for_event_id is not None:
            d["ACK_FOR_EVENT_ID"] = self.ack_for_event_id
        return d


def parse_event(text: str) -> tuple[ParsedEvent | None, ParseError | None]:
    """Parse a [NOVELUNI_GITHUB_EVENT] envelope.

    Returns (event, None) on success, (None, error) on failure.

    Validation order (fail-closed):
    1. Envelope structure (start/end markers, single envelope)
    2. Field presence (all required fields present)
    3. Field format (non-empty strings, URL, enum values)
    4. Field consistency (EVENT/STATUS match, conditional fields)
    5. Unknown fields allowed (forward compatibility)
    6. No duplicate fields
    7. URL canonical form
    8. ACK validity (if EVENT is ACK)
    """
    # Step 1: Envelope structure
    start_idx = text.find(ENVELOPE_START)
    if start_idx == -1:
        return None, ParseError("missing_envelope_start", "no [NOVELUNI_GITHUB_EVENT] marker")

    end_idx = text.find(ENVELOPE_END, start_idx)
    if end_idx == -1:
        return None, ParseError("missing_envelope_end", "no [/NOVELUNI_GITHUB_EVENT] marker")

    # Check for multiple envelopes
    if text.find(ENVELOPE_START, end_idx) != -1:
        return None, ParseError("multiple_envelopes", "more than one [NOVELUNI_GITHUB_EVENT] block")

    # Extract envelope body
    body = text[start_idx + len(ENVELOPE_START):end_idx].strip()

    # Step 6: Parse fields and check for duplicates
    fields: dict[str, str] = {}
    for line in body.splitlines():
        line = line.strip()
        if not line:
            continue
        if ":" not in line:
            return None, ParseError("malformed_field", f"line without colon: {line[:50]}")
        key, _, value = line.partition(":")
        key = key.strip()
        value = value.strip()

        if key in fields:
            return None, ParseError("duplicate_field", f"field {key} appears multiple times")
        fields[key] = value

    # Step 5: Check for unknown fields (RELAXED: allow unknown fields for forward compatibility)
    # Unknown fields are stored but not validated
    unknown = set(fields.keys()) - KNOWN_FIELDS
    # No longer reject unknown fields

    # Step 2: Check required fields
    missing = REQUIRED_FIELDS - set(fields.keys())
    if missing:
        return None, ParseError("missing_required_fields", f"missing: {', '.join(sorted(missing))}")

    # Step 3: Validate field formats
    # VERSION
    try:
        version = int(fields["VERSION"])
        if version != CONTRACT_VERSION:
            return None, ParseError("unknown_version", f"VERSION {version} != {CONTRACT_VERSION}")
    except ValueError:
        return None, ParseError("invalid_version", "VERSION must be integer")

    # EVENT_ID (non-empty string, format-agnostic — any stable dedup key)
    event_id = fields["EVENT_ID"]
    if not event_id:
        return None, ParseError("invalid_event_id", "EVENT_ID must be non-empty")

    # RECIPIENT_ROLE
    recipient_role = fields["RECIPIENT_ROLE"]
    if recipient_role not in VALID_RECIPIENT_ROLES:
        return None, ParseError("invalid_recipient_role", f"must be one of {VALID_RECIPIENT_ROLES}")

    # PLANNER_ACTION_REQUIRED
    planner_action_required = fields["PLANNER_ACTION_REQUIRED"]
    if planner_action_required not in VALID_PLANNER_ACTION_REQUIRED:
        return None, ParseError(
            "invalid_planner_action_required",
            f"must be one of {VALID_PLANNER_ACTION_REQUIRED}",
        )

    # EVENT
    event = fields["EVENT"]
    if event not in VALID_EVENTS:
        return None, ParseError("unknown_event", f"EVENT {event} not in {VALID_EVENTS}")

    # STATUS
    status = fields["STATUS"]
    if status not in VALID_STATUSES:
        return None, ParseError("unknown_status", f"STATUS {status} not in {VALID_STATUSES}")

    # SEVERITY
    severity = fields["SEVERITY"]
    if severity not in VALID_SEVERITY:
        return None, ParseError("invalid_severity", f"must be one of {VALID_SEVERITY}")

    # ACTION
    action = fields["ACTION"]
    if not action or len(action) > 500:
        return None, ParseError("invalid_action", "ACTION must be 1-500 chars")

    # Step 7: ISSUE_URL canonical form
    issue_url = fields["ISSUE_URL"]
    if not CANONICAL_URL_RE.match(issue_url):
        return None, ParseError(
            "invalid_issue_url",
            f"must match canonical form: {CANONICAL_URL_RE.pattern}",
        )

    # Step 4: Field consistency
    # EVENT/STATUS match
    valid_statuses = EVENT_STATUS_MAP.get(event, set())
    if status not in valid_statuses:
        return None, ParseError(
            "event_status_mismatch",
            f"EVENT {event} requires STATUS in {valid_statuses}, got {status}",
        )

    # TASK_ID conditional requirement
    task_id = fields.get("TASK_ID")
    if event in TASK_ID_REQUIRED_EVENTS and task_id is None:
        return None, ParseError(
            "missing_task_id",
            f"EVENT {event} requires TASK_ID field",
        )
    if task_id is not None and not re.match(r"^TASK-\d+$", task_id):
        return None, ParseError("invalid_task_id", "TASK_ID must match ^TASK-\\d+$")

    # ACK_FOR_EVENT_ID conditional requirement
    ack_for_event_id = fields.get("ACK_FOR_EVENT_ID")
    if event == "ACK" and ack_for_event_id is None:
        return None, ParseError(
            "missing_ack_for_event_id",
            "EVENT ACK requires ACK_FOR_EVENT_ID field",
        )
    if ack_for_event_id is not None:
        if not ack_for_event_id:
            return None, ParseError("invalid_ack_for_event_id", "ACK_FOR_EVENT_ID must be non-empty")
        if event != "ACK":
            return None, ParseError(
                "unexpected_ack_for_event_id",
                "ACK_FOR_EVENT_ID only valid when EVENT is ACK",
            )

    # Step 8: ACK validity (semantic check, not just format)
    # Note: Full ACK validation (checking if ACK_FOR_EVENT_ID references a
    # previously discovered event) requires external state and is done by the
    # caller. This parser only validates format.

    # Success
    return ParsedEvent(
        version=version,
        event_id=event_id,
        recipient_role=recipient_role,
        planner_action_required=planner_action_required,
        event=event,
        status=status,
        issue_url=issue_url,
        action=action,
        severity=severity,
        task_id=task_id,
        ack_for_event_id=ack_for_event_id,
    ), None


def is_planner_wake_event(event: ParsedEvent) -> bool:
    """Check if event should wake the planner.

    Per GPT verdict round 1 (2026-10-23), planner wake requires ALL:
    1. Event passes full parser validation (caller ensures this)
    2. RECIPIENT_ROLE: CHATGPT_PLANNER
    3. PLANNER_ACTION_REQUIRED: YES
    4. EVENT_ID is valid (parser ensures this)
    5. Event STATUS allows processing (not terminal)
    """
    if event.recipient_role != "CHATGPT_PLANNER":
        return False
    if event.planner_action_required != "YES":
        return False
    # Terminal statuses that should not trigger wake
    if event.status in {"COMPLETED", "ACKNOWLEDGED", "MIGRATED", "CONFIRMED"}:
        return False
    return True


def is_dsh_task_event(event: ParsedEvent) -> bool:
    """Check if event is a DSH task (not planner wake).

    Route isolation: DSH tasks must not enter planner inbox, and planner
    events must not be treated as DSH tasks.
    """
    if event.recipient_role != "DSH_EXECUTOR":
        return False
    if event.planner_action_required != "NO":
        return False
    # Task events
    return event.event in {
        "TASK_DISCOVERED", "TASK_CLAIMED", "TASK_COMPLETED", "PR_READY", "REPORT_READY",
    }

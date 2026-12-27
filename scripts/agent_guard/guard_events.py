"""Normalizované události agentů → volání jádra strážce (shodné pro všechny agenty)."""

from __future__ import annotations

from pathlib import Path

from guard_agent_types import Adapter, Decision, Event, Parsed
from guard_checks_secrets import check_read
from guard_git import to_abs
from guard_session import Guard
from guard_state import cleanup_states


def apply_event(guard: Guard, event: Event, cwd: Path) -> Decision:
    """Jedna normalizovaná událost → volání jádra."""
    path = to_abs(event.path, cwd) if event.path else None
    decision = Decision()
    if event.kind == "pre_edit" and path:
        decision = guard.pre_edit(path, event.text)
    elif event.kind == "pre_write" and path:
        decision = guard.pre_edit(path, event.text, event.text)
    elif event.kind == "pre_bash":
        decision = guard.pre_bash(event.command, cwd, event.call_id)
    elif event.kind == "pre_read" and path:
        decision = check_read(path)
    elif event.kind == "post_read" and path:
        guard.post_read(path, event.ref)
    elif event.kind == "post_skill":
        guard.post_skill(event.text)
    elif event.kind == "post_edit" and path:
        decision = guard.post_edit(path)
    elif event.kind == "post_bash":
        decision = guard.post_bash(event.command, event.call_id, cwd)
    elif event.kind == "bash_failed":
        guard.state["snapshots"].pop(event.call_id, None)
        guard.activity_end(event.call_id)
    elif event.kind == "bash_pending":
        item = {"command": event.command, "call_id": event.call_id, "ref": event.ref}
        guard.state.setdefault("pending", []).append({**item, "cwd": str(cwd)})
    elif event.kind == "compacted":
        decision = guard.compacted()
    elif event.kind == "stop":
        cleanup_states()
        decision = guard.stop(event.stop_active)
    return decision


def resolve_pending(guard: Guard, parsed: Parsed) -> list[tuple[Event, Path]]:
    """Odložené příkazy, jejichž výsledek už agent zná, jako post_bash/bash_failed.

    Na konci práce (final) se nevyřešený výsledek bere jako úspěch, stejně
    jako u agentů, kteří exit kód nepředají vůbec.
    """
    final = any(e.kind == "stop" for e in parsed.events)
    resolved: list[tuple[Event, Path]] = []
    keep: list[dict[str, str]] = []
    for item in guard.state.get("pending", []):
        code = parsed.exit_code(item["ref"]) if parsed.exit_code else None
        if code is None and not final:
            keep.append(item)
            continue
        kind = "post_bash" if code in (0, None) else "bash_failed"
        event = Event(kind, command=item["command"], call_id=item["call_id"])
        resolved.append((event, Path(item["cwd"])))
    guard.state["pending"] = keep
    return resolved


def apply_events(guard: Guard, adapter: Adapter, parsed: Parsed, cwd: Path) -> Decision:
    """Všechny události jednoho hooku; první zamítnutí rozhoduje.

    Nejdřív se dořeší odložené příkazy z dřívějších hooků (bash_pending).
    Zpětnou vazbu po nástroji, kterou agent neumí předat, jádro odloží
    a předá před dalším voláním modelu (událost before_model).
    """
    events = resolve_pending(guard, parsed)
    events += [(e, cwd) for e in parsed.events]
    decision = Decision()
    for event, event_cwd in events:
        if event.kind == "before_model":
            deferred = guard.state.pop("deferred", [])
            if deferred:
                decision = Decision(context="agent-guard:\n" + "\n\n".join(deferred))
            continue
        result = apply_event(guard, event, event_cwd)
        if result.action == "feedback" and not adapter.post_feedback:
            guard.state.setdefault("deferred", []).append(result.reason)
            result = Decision(user_message=result.user_message, context=result.context)
        if decision.action == "allow":
            decision = result
    return decision

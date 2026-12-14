"""Stav sessions strážce v `${XDG_STATE_HOME:-~/.local/state}/agent-guard/`."""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

STATE_TTL_DAYS = 14


def state_dir() -> Path:
    """Adresář se stavem sessions."""
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return Path(base) / "agent-guard"


def empty_state() -> dict[str, Any]:
    """Výchozí stav session."""
    return {
        "seq": 0,
        "reads": {},
        "read_log": [],
        "edits": {},
        "verify_runs": {},
        "snapshots": {},
        "stop_blocks": 0,
        "pushes": {},
    }


@contextlib.contextmanager
def session_state(session_id: str) -> Iterator[dict[str, Any]]:
    """Načte stav session pod zámkem a po skončení ho uloží."""
    directory = state_dir()
    directory.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", session_id or "unknown")
    path = directory / f"{safe}.json"
    with open(directory / f"{safe}.lock", "a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = empty_state()
        if path.exists():
            with contextlib.suppress(json.JSONDecodeError, OSError):
                state.update(json.loads(path.read_text(encoding="utf-8")))
        yield state
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state), encoding="utf-8")
        tmp.replace(path)


def cleanup_states() -> None:
    """Smaže stav sessions starších než STATE_TTL_DAYS."""
    limit = time.time() - STATE_TTL_DAYS * 86400
    with contextlib.suppress(OSError):
        for item in state_dir().iterdir():
            if item.stat().st_mtime < limit:
                item.unlink(missing_ok=True)


def next_seq(state: dict[str, Any]) -> int:
    """Pořadové číslo události v session."""
    state["seq"] += 1
    return int(state["seq"])

"""Selhání CI v přípravě prostředí runneru, které agent nemůže spustit znovu."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

from guard_git import run_tool

# Úroveň práv k repozitáři, se kterou jde běh spustit znovu (gh run rerun).
RERUN_PERMISSIONS = frozenset({"ADMIN", "MAINTAIN", "WRITE"})
# Krok, který jen připravuje prostředí runneru (balíky, nástroje, checkout).
# Selže-li jen on, analýza ani sestavení kódu neproběhly: chyba je
# v infrastruktuře (např. apt: 403 z packages.microsoft.com), ne v commitu.
SETUP_STEP = re.compile(
    r"(?i)\b(?:install\w*|dependenc\w*|set\s*up|setup\w*|checkout|download\w*|cache|apt|brew)\b"
)


def can_rerun(top: Path) -> bool:
    """Smí uživatel spustit běhy CI repozitáře znovu? Při chybě se předpokládá ano."""
    try:
        result = run_tool(
            ["gh", "repo", "view", "--json", "viewerPermission", "-q", ".viewerPermission"], top
        )
    except (OSError, subprocess.SubprocessError):
        return True
    if result.returncode != 0:
        return True
    return result.stdout.strip() in RERUN_PERMISSIONS


def failed_steps(top: Path, run: dict[str, Any]) -> list[str] | None:
    """První selhaný krok každé selhané úlohy běhu; None, když nejde zjistit."""
    try:
        result = run_tool(["gh", "run", "view", str(run.get("databaseId")), "--json", "jobs"], top)
        jobs = json.loads(result.stdout or "{}").get("jobs", []) if result.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError, AttributeError):
        return None
    if not isinstance(jobs, list):
        return None
    steps: list[str] = []
    for job in jobs:
        if not isinstance(job, dict) or job.get("conclusion") != "failure":
            continue
        failed = [
            step
            for step in job.get("steps") or []
            if isinstance(step, dict) and step.get("conclusion") == "failure"
        ]
        steps.append(str(failed[0].get("name", "")) if failed else "")
    return steps


def infra_failure(top: Path, run: dict[str, Any]) -> str:
    """Název kroku, když běh selhal jen v přípravě runneru a znovu ho spustit nejde.

    Prázdný řetězec znamená skutečné selhání, které agent má řešit.
    """
    if run.get("conclusion") != "failure" or can_rerun(top):
        return ""
    steps = failed_steps(top, run)
    if not steps or not all(SETUP_STEP.search(step) for step in steps):
        return ""
    return ", ".join(sorted(set(steps)))

"""Stav CI (GitHub Actions) pushnutých commitů pro strážce skillů."""

from __future__ import annotations

import json
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from guard_ci_infra import infra_failure
from guard_ci_workflows import has_push_workflows
from guard_git import run_tool

# Stav běhů CI, který se počítá za úspěch (gh run list, pole conclusion).
CI_OK = frozenset({"success", "skipped", "neutral"})
# Běh čeká na schválení správcem cizího repozitáře (první příspěvek z forku).
# Agent ho neschválí a oprava ani nový push na tom nic nezmění, proto
# konec práce neblokuje; agent to ohlásí uživateli (skill cekani-na-ci).
CI_AWAITING_APPROVAL = frozenset({"action_required"})
CI_FIELDS = "databaseId,workflowName,workflowDatabaseId,status,conclusion"
# Workflow, který stejně selhal i u tolika posledních běhů jiných commitů, je
# rozbitý v repozitáři (např. upstream workflow pro Dependabot končí
# startup_failure u každého PR). Oprava ani nový push na tom nic nezmění,
# proto konec práce neblokuje; agent to ohlásí uživateli (skill cekani-na-ci).
BROKEN_WORKFLOW_MIN_RUNS = 5
BROKEN_WORKFLOW_SAMPLE = 20
# Vyčerpaný limit GitHub API: další dotazy do jeho obnovení selžou a každé
# zablokování konce práce by agenta vedlo k dalším. Stav CI se proto odloží
# (push zůstane v evidenci) a konec práce se neblokuje; uživatel dostane
# hlášení, že CI je třeba ověřit po obnovení limitu (skill cekani-na-ci).
RATE_LIMIT_MARKERS = ("rate limit exceeded", "secondary rate limit")
DEFERRED = "odloženo: "
# Běh selhal jen v přípravě runneru cizího repozitáře a agent ho nemůže
# spustit znovu (guard_ci_infra). Konec práce neblokuje, push z evidence
# odebere a uživateli to ohlásí (skill cekani-na-ci).
INFRA = "infrastruktura: "


def ci_status(top: Path, push: dict[str, Any], settle_seconds: int) -> str:
    """Stav CI pushnutého commitu: prázdný řetězec, když je hotovo, jinak popis."""
    sha = str(push["sha"])
    if has_push_workflows(top, sha) is False:
        return ""
    runs, error = fetch_ci_runs(top, sha)
    if error and rate_limited(error):
        return f"{DEFERRED}limit GitHub API je vyčerpaný, CI commitu {sha[:7]} ověř po obnovení"
    if error:
        return f"stav CI commitu {sha[:7]} nejde zjistit: {error}"
    if not runs and time.time() - float(push["time"]) < settle_seconds:
        return f"CI commitu {sha[:7]} se ještě nespustilo; počkej a zkontroluj gh run list"
    return describe_runs(
        sha,
        runs,
        lambda run: workflow_broken_elsewhere(top, sha, run),
        lambda run: infra_failure(top, run),
    )


def rate_limited(error: str) -> bool:
    """Hlásí chyba gh vyčerpaný limit GitHub API?"""
    text = error.lower()
    return any(marker in text for marker in RATE_LIMIT_MARKERS)


def fetch_ci_runs(top: Path, sha: str) -> tuple[list[dict[str, Any]], str]:
    """Běhy CI commitu z `gh run list`, nebo popis chyby."""
    try:
        result = run_tool(
            ["gh", "run", "list", "--commit", sha, "--json", CI_FIELDS, "--limit", "50"], top
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return [], str(exc)
    if result.returncode != 0:
        return [], result.stderr.strip()[:200]
    try:
        runs = json.loads(result.stdout or "[]")
    except json.JSONDecodeError:
        return [], "gh vrátil neplatný výstup"
    return [r for r in runs if isinstance(r, dict)], ""


def workflow_broken_elsewhere(top: Path, sha: str, run: dict[str, Any]) -> bool:
    """Selhal workflow stejně i u posledních běhů jiných commitů repozitáře?"""
    workflow = run.get("workflowDatabaseId")
    if not workflow:
        return False
    try:
        result = run_tool(
            [
                "gh",
                "run",
                "list",
                "--workflow",
                str(workflow),
                "--json",
                "headSha,status,conclusion",
                "--limit",
                str(BROKEN_WORKFLOW_SAMPLE),
            ],
            top,
        )
        others = json.loads(result.stdout or "[]") if result.returncode == 0 else []
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
        return False
    done = [
        r
        for r in others
        if isinstance(r, dict) and r.get("headSha") != sha and r.get("status") == "completed"
    ]
    return len(done) >= BROKEN_WORKFLOW_MIN_RUNS and all(
        r.get("conclusion") == run.get("conclusion") for r in done
    )


def describe_runs(
    sha: str,
    runs: list[dict[str, Any]],
    broken_elsewhere: Callable[[dict[str, Any]], bool] = lambda _run: False,
    infra: Callable[[dict[str, Any]], str] = lambda _run: "",
) -> str:
    """Popis běžících nebo neúspěšných běhů; prázdný, když vše skončilo úspěchem.

    Selhání jen v přípravě runneru, které nejde spustit znovu, vrátí
    s předponou INFRA, není-li žádné skutečné selhání.
    """
    running = [r for r in runs if r.get("status") != "completed"]
    if running:
        names = ", ".join(f"{r.get('workflowName')} ({r.get('databaseId')})" for r in running)
        return f"CI commitu {sha[:7]} běží: {names}; počkej: gh run watch <id> --exit-status"
    failed = [
        r
        for r in runs
        if r.get("conclusion") not in CI_OK | CI_AWAITING_APPROVAL and not broken_elsewhere(r)
    ]
    setup = {id(r): infra(r) for r in failed}
    real = [r for r in failed if not setup[id(r)]]
    if real:
        names = ", ".join(
            f"{r.get('workflowName')} ({r.get('databaseId')}: {r.get('conclusion')})" for r in real
        )
        return f"CI commitu {sha[:7]} selhalo: {names}; oprav a pushni znovu"
    if failed:
        names = ", ".join(
            f"{r.get('workflowName')} ({r.get('databaseId')}, krok {setup[id(r)]})" for r in failed
        )
        return (
            f"{INFRA}CI commitu {sha[:7]} selhalo jen v přípravě runneru: {names}; "
            f"znovu ho spustí jen správce repozitáře"
        )
    return ""

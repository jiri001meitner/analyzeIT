"""Spustí push commitu nějaký workflow GitHub Actions?"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from guard_git import git_output

# Adresář workflow GitHub Actions v repozitáři.
WORKFLOWS_DIR = ".github/workflows"
# Spouštěče, které push nikdy nespustí: ruční spuštění, volání z jiného
# workflowu, plán a událost z API. Repozitář jen s nimi CI po pushi nemá
# (mordecAI: jediný workflow `oznamit-vyhledavacum.yml` má jen
# workflow_dispatch a strážce na jeho běh čekal marně).
NOT_ON_PUSH = frozenset({"workflow_dispatch", "workflow_call", "schedule", "repository_dispatch"})


def has_push_workflows(top: Path, sha: str) -> bool | None:
    """Má commit workflow, který může spustit push? None, když to git nezjistí.

    Bez takového workflowu se CI po pushi nespustí, takže se na něj nečeká.
    Workflow, který nejde přečíst, se počítá jako spouštěný pushem.
    """
    listing = git_output(top, "ls-tree", "--name-only", sha, f"{WORKFLOWS_DIR}/")
    if listing is None:
        return None
    names = [n for n in listing.splitlines() if n.endswith((".yml", ".yaml"))]
    return any(_runs_on_push(git_output(top, "show", f"{sha}:{name}")) for name in names)


def _runs_on_push(text: str | None) -> bool:
    """Může workflow s tímto obsahem spustit push (nebo PR)?"""
    if text is None:
        return True
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        return True
    if not isinstance(data, dict):
        return True
    # YAML 1.1 čte holý klíč `on` jako True.
    triggers: Any = data.get("on", data.get(True))
    if isinstance(triggers, str):
        triggers = [triggers]
    if isinstance(triggers, dict):
        triggers = list(triggers)
    if not isinstance(triggers, list) or not triggers:
        return True
    return any(str(t) not in NOT_ON_PUSH for t in triggers)

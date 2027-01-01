"""Kontrola CI a nasazení na test po pushi (pravidlo `ci_after_push`)."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from guard_ci_status import DEFERRED, INFRA, ci_status
from guard_ci_workflows import has_push_workflows
from guard_core import GuardBase
from guard_deploy import deploy_status, has_test_deploy
from guard_git import effective_dirs, git_output
from guard_outgoing import has_github_remote, runs_push
from guard_rules import CiRule


class CiChecks(GuardBase):
    """Evidence pushnutých commitů a stav jejich CI."""

    def ci_rule(self) -> CiRule | None:
        """Pravidlo čekání na CI, má-li ho některý skill projektu."""
        return next((s.ci for s in self.skills if s.ci), None)

    def _agent_map(self, key: str) -> dict[str, Any]:
        """Evidence tohoto agenta ve stavu session (`pushes`, `deploys`)."""
        found: dict[str, Any] = self.state.setdefault(key, {}).setdefault(self.agent, {})
        return found

    def forget_pushes(self) -> None:
        """Zapomene sledované pushe a nasazení (agent vyčerpal strop zablokování)."""
        for key in ("pushes", "deploys"):
            self._agent_map(key).clear()

    def record_push(self, command: str, cwd: Path) -> str:
        """Zapíše pushnutý commit; vrátí upozornění, když push nejde sledovat."""
        if not runs_push(command) or self.ci_rule() is None:
            return ""
        pushes = self._agent_map("pushes")
        found = False
        notes = []
        for directory in effective_dirs(command, cwd):
            top = git_output(directory, "rev-parse", "--show-toplevel")
            head = git_output(directory, "rev-parse", "HEAD")
            if top is None or head is None:
                continue
            found = True
            top, head = top.strip(), head.strip()
            if has_test_deploy(Path(top), head):
                self._agent_map("deploys")[top] = head
            if not has_github_remote(directory):
                continue
            if has_push_workflows(Path(top), head) is False:
                notes.append(
                    f"Repozitář {top} nemá v commitu {head[:7]} žádný workflow "
                    f"v .github/workflows spouštěný pushem, CI se nespustí. Na nic "
                    f"nečekej a uživateli ohlas, že repozitář CI nemá."
                )
                continue
            pushes[top] = {"sha": head, "time": time.time()}
        if found:
            return " ".join(notes)
        return (
            "Strážce nepozná, do kterého repozitáře push šel (cesta v proměnné nebo "
            "ve skriptu), a CI za tebe nepohlídá. Počkej na výsledek CI každého "
            "pushnutého commitu sám: gh run list --commit <sha>, gh run watch <id> "
            "--exit-status."
        )

    def ci_problems(self, rule: CiRule) -> tuple[list[str], list[str], list[str]]:
        """Pushe, jejichž CI běží nebo selhalo, pushe s odloženým ověřením
        a pushe, jejichž CI selhalo jen v přípravě runneru.

        Hotové a selhané v přípravě runneru z evidence odebere, odložené
        (vyčerpaný limit API) v ní nechá.
        """
        pushes: dict[str, dict[str, Any]] = self.state.get("pushes", {}).get(self.agent, {})
        if not pushes:
            return [], [], []
        items = sorted(pushes.items())
        with ThreadPoolExecutor(max_workers=len(items)) as pool:
            results = list(
                pool.map(lambda item: ci_status(Path(item[0]), item[1], rule.settle_seconds), items)
            )
        problems: list[str] = []
        deferred: list[str] = []
        infra: list[str] = []
        for (top, _), result in zip(items, results, strict=True):
            if result.startswith(DEFERRED):
                deferred.append(f"- {top}: {result.removeprefix(DEFERRED)}")
            elif result.startswith(INFRA):
                infra.append(f"- {top}: {result.removeprefix(INFRA)}")
                del pushes[top]
            elif result:
                problems.append(f"- {top}: {result}")
            else:
                del pushes[top]
        return problems, deferred, infra

    def deploy_problems(self, rule: CiRule) -> list[str]:
        """Pushnuté změny webu, které nejsou na testu. Dokud CI commitu
        neskončilo, nehlásí se: nasazuje se až po zeleném CI."""
        deploys = self._agent_map("deploys")
        waiting = self._agent_map("pushes")
        problems = []
        for top in sorted(set(deploys) - set(waiting)):
            missing = deploy_status(Path(top), deploys[top], rule.deploy_paths)
            if missing:
                problems.append(f"  - {top}: {missing}")
            else:
                del deploys[top]
        if problems:
            problems.insert(0, "- Změna webu není na testu, uživatel ji nemá kde zkontrolovat:")
        return problems

    def ci_missing(self) -> tuple[list[str], str]:
        """Řádky hlášení, když CI pushnutých commitů neskončilo úspěchem,
        a hlášení uživateli o odloženém ověření (vyčerpaný limit API)
        a o selhání v přípravě runneru, které agent nemůže spustit znovu."""
        rule = self.ci_rule()
        ci, deferred, infra = self.ci_problems(rule) if rule else ([], [], [])
        notes = []
        if deferred:
            notes.append(
                "agent-guard: CI nejde teď ověřit, ověř ho po obnovení limitu "
                "GitHub API (gh api rate_limit):\n" + "\n".join(deferred)
            )
        if infra:
            notes.append(
                "agent-guard: CI selhalo mimo kód, v přípravě runneru; bez práva "
                "zápisu ho nejde spustit znovu:\n" + "\n".join(infra)
            )
        note = "\n".join(notes)
        if rule is None:
            return [], note
        undeployed = self.deploy_problems(rule)
        if not ci:
            return undeployed, note
        head = (
            "- CI pushnutých commitů ještě neskončilo úspěchem"
            + (f" ({rule.message})" if rule.message else "")
            + ":"
        )
        return [head] + [f"  {line}" for line in ci] + undeployed, note

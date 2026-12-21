"""Společný základ testů čekání na CI po pushi."""

from __future__ import annotations

import json
import os
from typing import Any

from guard_case import GuardCase, Session
from guard_module import git, set_env

SKILL_CI = """---
name: ci-skill
description: Čekání na CI po pushi.
metadata:
  guard:
    commands: ['\\bgit\\b[^;&|\\n]*?\\spush\\b']
    ci_after_push:
      settle_seconds: {settle}
      message: "počkej na CI"
---

# CI skill
"""

FAKE_GH = """#!/bin/sh
# Podvržené gh: vypíše běhy CI ze souboru a skončí zadaným kódem; na dotaz
# --workflow vypíše historii běhů workflowu (prázdnou, není-li zadaná), na
# repo view práva k repozitáři a na run view úlohy běhu.
case " $* " in
  *" --workflow "*) cat "$FAKE_GH_HISTORY" 2>/dev/null || echo "[]"; exit 0 ;;
  *" repo view "*) echo "$FAKE_GH_PERMISSION"; exit 0 ;;
  *" run view "*) cat "$FAKE_GH_JOBS" 2>/dev/null || echo '{"jobs": []}'; exit 0 ;;
esac
cat "$FAKE_GH_RUNS"
echo "$FAKE_GH_STDERR" >&2
exit "$FAKE_GH_RC"
"""


class CiCase(GuardCase):
    """Projekt se skillem čekání na CI, GitHub remote a podvrženým gh."""

    def setUp(self) -> None:
        super().setUp()
        (self.project / "skills" / "ci-skill").mkdir()
        self.set_settle(3600)
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        (bin_dir / "gh").write_text(FAKE_GH, encoding="utf-8")
        (bin_dir / "gh").chmod(0o755)
        self.runs_file = self.tmp / "runs.json"
        set_env(
            self,
            PATH=f"{bin_dir}:{os.environ['PATH']}",
            FAKE_GH_RUNS=str(self.runs_file),
            FAKE_GH_HISTORY=str(self.tmp / "history.json"),
            FAKE_GH_JOBS=str(self.tmp / "jobs.json"),
            FAKE_GH_PERMISSION="WRITE",
            FAKE_GH_RC="0",
            FAKE_GH_STDERR="",
        )
        git(self.project, "remote", "add", "origin", "https://github.com/me/proj.git")
        self.set_workflows(present=True)
        self.session = Session(self.project)
        self.session.read("skills/ci-skill/SKILL.md")

    def set_workflows(self, *, present: bool, trigger: str = "push") -> None:
        """Commitne repozitář s workflow GitHub Actions (spouštěč `on`), nebo bez něj."""
        workflow = self.project / ".github" / "workflows" / "ci.yml"
        if present:
            workflow.parent.mkdir(parents=True, exist_ok=True)
            workflow.write_text(f"on: {trigger}\n", encoding="utf-8")
            git(self.project, "add", ".github")
            git(self.project, "commit", "-qm", "workflow")
        else:
            git(self.project, "rm", "-q", "-r", ".github")
            git(self.project, "commit", "-qm", "bez workflow")

    def set_settle(self, seconds: int) -> None:
        """Nastaví ve skillu, jak dlouho se čeká na spuštění CI."""
        (self.project / "skills" / "ci-skill" / "SKILL.md").write_text(
            SKILL_CI.replace("{settle}", str(seconds)), encoding="utf-8"
        )

    def set_runs(self, *runs: tuple[str, str]) -> None:
        """Běhy CI, které vrátí podvržené gh: (status, conclusion)."""
        data = [
            {
                "databaseId": i,
                "workflowName": f"wf{i}",
                "workflowDatabaseId": 100 + i,
                "status": st,
                "conclusion": co,
            }
            for i, (st, co) in enumerate(runs, start=1)
        ]
        self.runs_file.write_text(json.dumps(data), encoding="utf-8")

    def push(self) -> dict[str, Any]:
        """Agent pushne; vrátí výstup hooku po příkazu."""
        pre, post = self.session.bash("git push origin main")
        self.assert_allowed(pre)
        return post

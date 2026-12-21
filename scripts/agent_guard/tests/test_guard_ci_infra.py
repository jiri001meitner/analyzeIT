"""Testy strážce skillů: CI selhané v přípravě runneru a strop zablokování."""

from __future__ import annotations

import json
import os

from guard_ci_case import CiCase
from guard_module import guard_session, set_env


def jobs(*steps: str) -> str:
    """Úlohy běhu pro podvržené gh: každá selhala v zadaném kroku."""
    return json.dumps(
        {
            "jobs": [
                {
                    "conclusion": "failure",
                    "steps": [
                        {"name": "Set up job", "conclusion": "success"},
                        {"name": step, "conclusion": "failure"},
                    ],
                }
                for step in steps
            ]
        }
    )


class InfraFailureTest(CiCase):
    """Selhání v přípravě runneru cizího repozitáře konec neblokuje."""

    def setUp(self) -> None:
        super().setUp()
        self.jobs_file = self.tmp / "jobs.json"
        self.set_runs(("completed", "success"), ("completed", "failure"))

    def test_setup_step_without_rerun_right_does_not_block(self) -> None:
        """Krok instalace bez práva zápisu: neblokuje, uživatel se to dozví."""
        set_env(self, FAKE_GH_PERMISSION="READ")
        self.jobs_file.write_text(jobs("Install dependencies"), encoding="utf-8")
        self.push()
        out = self.session.stop()
        self.assertNotIn("decision", out)
        self.assertIn("přípravě runneru", out["systemMessage"])
        self.assertIn("Install dependencies", out["systemMessage"])
        self.assertFalse(self.session.stop())

    def test_rerun_right_blocks(self) -> None:
        """S právem zápisu má agent běh spustit znovu sám, konec se blokuje."""
        self.jobs_file.write_text(jobs("Install dependencies"), encoding="utf-8")
        self.push()
        self.assertEqual(self.session.stop().get("decision"), "block")

    def test_code_step_blocks(self) -> None:
        """Selhání v sestavení nebo testu je chyba kódu, i v cizím repozitáři."""
        set_env(self, FAKE_GH_PERMISSION="READ")
        self.jobs_file.write_text(jobs("Install dependencies", "Build"), encoding="utf-8")
        self.push()
        out = self.session.stop()
        self.assertEqual(out.get("decision"), "block")
        self.assertIn("selhalo: wf2 (2: failure)", out["reason"])

    def test_unknown_jobs_block(self) -> None:
        """Když úlohy běhu nejde zjistit, selhání se bere jako skutečné."""
        set_env(self, FAKE_GH_PERMISSION="READ")
        self.push()
        self.assertEqual(self.session.stop().get("decision"), "block")


class StopLimitTest(CiCase):
    """Strop zablokování konce: čtení počítadlo nenuluje, změna ano."""

    def test_read_only_commands_keep_counter(self) -> None:
        """Dotazy na stav mezi pokusy o konec agenta po stropu pustí."""
        self.set_runs(("completed", "failure"))
        self.push()
        for _ in range(guard_session.STOP_BLOCK_LIMIT):
            self.assertEqual(self.session.stop(active=True).get("decision"), "block")
            self.session.bash("gh run list --commit abc")
        self.assertNotIn("decision", self.session.stop(active=True))

    def test_change_resets_counter(self) -> None:
        """Příkaz, který změní soubor, dává agentovi nové pokusy."""
        self.set_runs(("completed", "failure"))
        self.push()
        for _ in range(guard_session.STOP_BLOCK_LIMIT):
            self.assertEqual(self.session.stop(active=True).get("decision"), "block")
        target = self.project / "poznamka.txt"

        def write() -> None:
            target.write_text("x", encoding="utf-8")

        self.session.bash("echo x > poznamka.txt", effect=write)
        self.assertEqual(self.session.stop(active=True).get("decision"), "block")
        self.assertTrue(os.path.exists(target))

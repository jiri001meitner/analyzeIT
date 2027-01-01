"""Testy strážce skillů: pushnutá změna webu musí být na testu."""

from __future__ import annotations

from guard_ci_case import CiCase
from guard_module import git, guard_git, guard_session

COMMON = """cil_odkazu() {
  [[ "$1" == test ]] || return 2
  cat "$FAKE_RELEASE"
}
"""


class DeployCase(CiCase):
    """Web se skripty nasazení, na testu je výchozí commit."""

    def setUp(self) -> None:
        super().setUp()
        skill = self.project / "skills" / "ci-skill" / "SKILL.md"
        text = skill.read_text(encoding="utf-8")
        skill.write_text(
            text.replace("      message:", '      deploy_paths: ["src/**"]\n      message:'),
            encoding="utf-8",
        )
        self.session.read("skills/ci-skill/SKILL.md")
        self.release = self.tmp / "release"
        self.commit("scripts/nasadit.sh", "#!/bin/bash\n")
        common = COMMON.replace("$FAKE_RELEASE", str(self.release))
        self.commit("scripts/nasazeni-spolecne.sh", common)
        self.deploy()
        self.set_runs(("completed", "success"))

    def commit(self, rel: str, text: str) -> None:
        """Commitne soubor projektu."""
        path = self.project / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        git(self.project, "add", rel)
        git(self.project, "commit", "-qm", rel)

    def deploy(self) -> None:
        """Na testu je současný commit."""
        sha = (guard_git.git_output(self.project, "rev-parse", "--short", "HEAD") or "").strip()
        self.release.write_text(f"20270101-005832-{sha}\n", encoding="utf-8")


class DeployTest(DeployCase):
    """Konec práce po pushi změny webu."""

    def test_web_change_blocks_until_deployed(self) -> None:
        """Změna webu blokuje, dokud není na testu."""
        self.commit("src/a.astro", "a")
        self.push()
        out = self.session.stop()
        self.assertEqual(out.get("decision"), "block")
        self.assertIn("není na testu", out["reason"])
        self.assertIn("src/a.astro", out["reason"])
        self.deploy()
        self.assertFalse(self.session.stop())

    def test_does_not_wait_for_ci(self) -> None:
        """Nasazení se žádá hned, uživatel zkouší test souběžně s CI."""
        self.commit("src/a.astro", "a")
        self.set_runs(("in_progress", ""))
        self.push()
        self.assertIn("není na testu", self.session.stop()["reason"])
        self.deploy()
        self.assertNotIn("není na testu", self.session.stop()["reason"])
        self.set_runs(("completed", "success"))
        self.assertFalse(self.session.stop())

    def test_other_files_do_not_block(self) -> None:
        """Dokumentace a rozvoz skillů nasazení nevyžadují."""
        self.commit("README.md", "text")
        self.push()
        self.assertFalse(self.session.stop())

    def test_repo_without_ci(self) -> None:
        """Web bez CI po pushi se na test nasadit musí také."""
        self.set_workflows(present=False)
        self.commit("src/a.astro", "a")
        self.push()
        self.assertIn("není na testu", self.session.stop()["reason"])

    def test_newer_release_is_enough(self) -> None:
        """Na testu je novější commit, který pushnutý obsahuje."""
        self.commit("src/a.astro", "a")
        self.push()
        self.commit("src/b.astro", "b")
        self.deploy()
        self.assertFalse(self.session.stop())

    def test_unknown_release_blocks(self) -> None:
        """Nedostupný server nebo chybějící vydání není důkaz nasazení."""
        self.commit("src/a.astro", "a")
        self.push()
        self.release.write_text("", encoding="utf-8")
        self.assertIn("žádné vydání", self.session.stop()["reason"])
        self.release.unlink()
        self.assertIn("nejde zjistit", self.session.stop()["reason"])

    def test_limit_forgets_deploy(self) -> None:
        """Po stropu zablokování se to dozví uživatel a agent skončí."""
        self.commit("src/a.astro", "a")
        self.push()
        for _ in range(guard_session.STOP_BLOCK_LIMIT):
            self.assertEqual(self.session.stop(active=True).get("decision"), "block")
        self.assertIn("není na testu", self.session.stop(active=True)["systemMessage"])
        self.assertFalse(self.session.stop())

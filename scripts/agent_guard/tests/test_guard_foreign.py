"""Testy strážce skillů: Akce do cizích repozitářů."""

from __future__ import annotations

from guard_case import GuardCase, Session, decision, reason
from guard_fixtures import (
    foreign_repo,
)
from guard_module import (
    git,
)


class ForeignRepoTest(GuardCase):
    """Commity, pushe a zápisy do cizích repozitářů."""

    def test_own_repo_commit_needs_nothing(self) -> None:
        """Commit do vlastního repozitáře strážce nehlídá."""
        repo = foreign_repo(self.tmp, "me")
        pre, _ = Session(self.project).bash(
            f"cd {repo} && git commit --allow-empty -qm x", run=False
        )
        self.assertEqual(decision(pre), "allow")

    def test_foreign_commit_requires_skill_and_clean_text(self) -> None:
        """Commit do cizího repozitáře: skill, zakázané texty, žádný dotaz na uživatele."""
        repo = foreign_repo(self.tmp, "upstream")
        session = Session(self.project)
        pre, _ = session.bash(f"git -C {repo} commit --allow-empty -qm fix", run=False)
        self.assert_denied(pre)
        session.read("skills/foreign-skill/SKILL.md")
        message = "fix\n\nCo-Authored-By: Claude Opus <noreply@anthropic.com>"
        pre, _ = session.bash(f"git -C {repo} commit --allow-empty -qm '{message}'", run=False)
        self.assert_denied(pre)
        self.assertIn("Co-Authored-By: Claude", reason(pre))
        pre, _ = session.bash(f"git -C {repo} commit --allow-empty -qm fix", run=False)
        self.assertEqual(decision(pre), "allow")

    def test_foreign_push_checks_unpushed_commits(self) -> None:
        """Push do cizího repozitáře kontroluje zprávy neodeslaných commitů a ptá se."""
        repo = foreign_repo(self.tmp, "upstream")
        session = Session(self.project)
        session.read("skills/foreign-skill/SKILL.md")
        git(repo, "commit", "--allow-empty", "-qm", "x\n\nGenerated with [Claude Code](u)")
        pre, _ = session.bash("git push fork main", cwd=repo, run=False)
        self.assert_denied(pre)
        git(repo, "commit", "--amend", "--allow-empty", "-qm", "x")
        pre, _ = session.bash("git push fork main", cwd=repo, run=False)
        self.assertEqual(decision(pre), "ask")

    def test_foreign_amend_checks_only_message_sent(self) -> None:
        """Amend s novou zprávou smí odstranit zakázaný text ze zprávy HEAD."""
        repo = foreign_repo(self.tmp, "upstream")
        session = Session(self.project)
        session.read("skills/foreign-skill/SKILL.md")
        git(repo, "commit", "--allow-empty", "-qm", "x\n\nCo-Authored-By: Claude <a@b>")
        for keep in ("--amend", "--amend --no-edit", "--amend --no-edit -m y"):
            pre, _ = session.bash(f"git -C {repo} commit {keep}", run=False)
            self.assert_denied(pre)
        pre, _ = session.bash(f"git -C {repo} commit --amend -qm x", run=False)
        self.assertEqual(decision(pre), "allow")
        message = self.tmp / "msg.txt"
        message.write_text("x\n", encoding="utf-8")
        pre, _ = session.bash(f"git -C {repo} commit --amend -F {message}", run=False)
        self.assertEqual(decision(pre), "allow")

    def test_foreign_pr_body_file(self) -> None:
        """Tělo PR ze souboru se kontroluje; proměnná v cestě se odmítne."""
        session = Session(self.project)
        session.read("skills/foreign-skill/SKILL.md")
        body = self.tmp / "body.md"
        body.write_text(
            "Popis\n\n🤖 Generated with [Claude Code](https://claude.com)\n", encoding="utf-8"
        )
        cmd = f"gh pr create -R upstream/x --title t --body-file {body}"
        pre, _ = session.bash(cmd, run=False)
        self.assert_denied(pre)
        body.write_text("Popis\n", encoding="utf-8")
        pre, _ = session.bash(cmd, run=False)
        self.assertEqual(decision(pre), "ask")
        pre, _ = session.bash("gh pr create -R upstream/x --body-file $S/b.md", run=False)
        self.assert_denied(pre)
        self.assertIn("$S/b.md", reason(pre))

    def test_gh_api_write_vs_read(self) -> None:
        """`gh api` do cizího repa: zápis se hlídá, čtení ne."""
        session = Session(self.project)
        pre, _ = session.bash("gh api repos/upstream/x/pulls/1 -q .body", run=False)
        self.assertEqual(decision(pre), "allow")
        pre, _ = session.bash("gh api -X PATCH repos/upstream/x/pulls/1 -f body=x", run=False)
        self.assert_denied(pre)
        pre, _ = session.bash("gh api -X PATCH repos/me/x/pulls/1 -f body=x", run=False)
        self.assertEqual(decision(pre), "allow")

"""Testy strážce skillů: Úpravy, čtení skillů, sessions a příkazy v shellu."""

from __future__ import annotations

from guard_case import GuardCase, Session, reason
from guard_fixtures import (
    SKILL_EDIT,
    append,
)
from guard_module import (
    git,
    guard,
)


class EditAndReadTest(GuardCase):
    """Úpravy souborů, čtení skillů a sessions."""

    def test_edit_requires_skill_until_read(self) -> None:
        """Úprava souboru pod skillem projde až po jeho načtení."""
        session = Session(self.project)
        out = session.edit("conf/a.conf")
        self.assert_denied(out)
        self.assertIn("skills/edit-skill/SKILL.md", reason(out))
        session.read("skills/edit-skill/SKILL.md")
        self.assert_allowed(session.edit("conf/a.conf"))

    def test_unrelated_edit_and_read_pass(self) -> None:
        """Soubor mimo spouštěče se upravuje volně; čtení se nehlídá."""
        session = Session(self.project)
        self.assertEqual(session.edit("inventory/plain.yml"), {})
        out = session.send(
            "PreToolUse",
            tool_name="Read",
            tool_input={"file_path": str(self.project / "conf/a.conf")},
        )
        self.assertEqual(out, {})

    def test_contains_qualifier(self) -> None:
        """Spouštěč s `contains` platí podle obsahu souboru nebo nového textu."""
        session = Session(self.project)
        self.assert_denied(session.edit("inventory/special.yml", post=False))
        self.assert_allowed(session.edit("inventory/plain.yml", post=False))
        self.assert_denied(session.edit("inventory/plain.yml", new="special_block: 1", post=False))

    def test_compaction_resets_reads(self) -> None:
        """Po zhuštění kontextu je potřeba skill načíst znovu."""
        session = Session(self.project)
        session.read("skills/edit-skill/SKILL.md")
        out = session.send("SessionStart", source="compact")
        self.assertIn("zhuštěn", out["hookSpecificOutput"]["additionalContext"])
        self.assert_denied(session.edit("conf/a.conf"))

    def test_sessions_and_subagents_are_separate(self) -> None:
        """Načtení platí jen pro tutéž session a téhož (sub)agenta."""
        Session(self.project).read("skills/edit-skill/SKILL.md")
        self.assert_allowed(Session(self.project).edit("conf/a.conf", post=False))
        self.assert_denied(Session(self.project, "s2").edit("conf/a.conf", post=False))
        self.assert_denied(Session(self.project, agent_id="sub1").edit("conf/a.conf", post=False))

    def test_broken_skill_fails_open_with_message(self) -> None:
        """Chybný skill akci nezablokuje, ale uživatel se to dozví."""
        (self.project / "skills" / "bad").mkdir()
        (self.project / "skills" / "bad" / "SKILL.md").write_text(
            "---\nname: bad\ndescription: x\n---\n", encoding="utf-8"
        )
        out = Session(self.project).edit("conf/a.conf", post=False)
        self.assertIn("agent-guard nefunguje", out["systemMessage"])
        self.assertIn("chybí blok metadata.guard", out["systemMessage"])

    def test_invalid_json_is_ignored(self) -> None:
        """Neplatný vstup hooku nic neudělá."""
        self.assertFalse(guard.run("claude", "není json", self.project))


class BashTest(GuardCase):
    """Příkazy shellu: spouštěče a úpravy souborů zjištěné po běhu."""

    def test_command_trigger_and_read_via_cat(self) -> None:
        """Příkaz se spouštěčem projde až po načtení skillu (i přes cat)."""
        session = Session(self.project)
        pre, _ = session.bash("echo deploy-tool")
        self.assert_denied(pre)
        session.bash("cat skills/edit-skill/SKILL.md >/dev/null")
        pre, _ = session.bash("echo deploy-tool")
        self.assert_allowed(pre)

    def test_bash_edit_detected_after_the_fact(self) -> None:
        """Úprava souboru z shellu se zjistí po běhu a agent dostane zpětnou vazbu."""
        session = Session(self.project)
        _, post = session.bash(
            "echo z >> conf/a.conf", effect=append(self.project / "conf" / "a.conf")
        )
        self.assertEqual(post.get("decision"), "block")
        self.assertIn("conf/a.conf", post["reason"])
        _, post = session.bash(
            "echo z >> inventory/plain.yml", effect=append(self.project / "inventory" / "plain.yml")
        )
        self.assertEqual(post, {})

    def test_bash_edit_in_subproject(self) -> None:
        """Podprojekt s vlastním skills/ uvnitř repozitáře: cesty z gitu sedí."""
        sub = self.project / "sub"
        (sub / "skills" / "edit-skill").mkdir(parents=True)
        (sub / "skills" / "edit-skill" / "SKILL.md").write_text(SKILL_EDIT, encoding="utf-8")
        (sub / "conf").mkdir()
        (sub / "conf" / "a.conf").write_text("x\n", encoding="utf-8")
        git(self.project, "add", ".")
        git(self.project, "commit", "-qm", "sub")
        session = Session(sub)
        conf = sub / "conf" / "a.conf"
        _, post = session.bash("echo z >> conf/a.conf", cwd=sub, effect=append(conf))
        self.assertEqual(post.get("decision"), "block")
        self.assertIn("conf/a.conf", post["reason"])
        _, post = session.bash("echo z >> conf/a.conf", cwd=self.project, effect=append(conf))
        self.assertNotIn("sub/conf", post.get("reason", ""))

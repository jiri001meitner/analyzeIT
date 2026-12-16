"""Testy strážce skillů: Nativní načtení skillů, symlinky a povinné soubory."""

from __future__ import annotations

from guard_case import GuardCase, Session, reason
from guard_fixtures import (
    SKILL_REQUIRES,
    TOOL_DIRS,
    foreign_repo,
    link_skill_dirs,
)
from guard_module import set_env


class NativeSkillTest(GuardCase):
    """Nativní načítání skillů nástrojem Skill a přes symlinky."""

    def test_read_through_symlink_counts(self) -> None:
        """Čtení SKILL.md přes symlink se počítá stejně jako přes skills/."""
        link_skill_dirs(self.project)
        for tool_dir in TOOL_DIRS:
            with self.subTest(tool_dir=tool_dir):
                session = Session(self.project, f"read{tool_dir}")
                session.read(f"{tool_dir}/skills/edit-skill/SKILL.md")
                self.assert_allowed(session.edit("conf/a.conf", post=False))

    def test_cat_through_symlink_counts(self) -> None:
        """`cat` na SKILL.md přes symlink se počítá jako načtení."""
        link_skill_dirs(self.project)
        for tool_dir in TOOL_DIRS:
            with self.subTest(tool_dir=tool_dir):
                session = Session(self.project, f"cat{tool_dir}")
                session.bash(f"cat {tool_dir}/skills/edit-skill/SKILL.md >/dev/null")
                pre, _ = session.bash("echo deploy-tool", run=False)
                self.assert_allowed(pre)

    def test_edit_through_symlink_needs_own_skill(self) -> None:
        """Úprava skriptu skillu přes symlink vyžaduje jeho SKILL.md."""
        link_skill_dirs(self.project)
        (self.project / "skills" / "edit-skill" / "run.sh").write_text("x", encoding="utf-8")
        session = Session(self.project)
        self.assert_denied(session.edit(".claude/skills/edit-skill/run.sh", post=False))
        session.read(".agents/skills/edit-skill/SKILL.md")
        self.assert_allowed(session.edit(".claude/skills/edit-skill/run.sh", post=False))

    def test_native_skill_tool_counts(self) -> None:
        """Úspěšné nativní načtení nástrojem Skill odemkne akci."""
        session = Session(self.project)
        session.skill("edit-skill")
        self.assert_allowed(session.edit("conf/a.conf"))

    def test_native_skill_does_not_unlock_other_skill(self) -> None:
        """Načtení skillu A neodemkne akci, která vyžaduje skill B."""
        session = Session(self.project)
        session.skill("foreign-skill")
        self.assert_denied(session.edit("conf/a.conf", post=False))
        other = Session(self.project, "s2")
        other.skill("edit-skill")
        repo = foreign_repo(self.tmp, "upstream")
        pre, _ = other.bash(f"git -C {repo} commit --allow-empty -qm x", run=False)
        self.assert_denied(pre)

    def test_native_skill_failure_or_unknown_does_not_count(self) -> None:
        """Neúspěšné volání, neznámý název ani PreToolUse skill neodemknou."""
        session = Session(self.project)
        session.skill("edit-skill", event="PreToolUse")
        session.skill("edit-skill", event="PostToolUseFailure")
        session.skill("neexistuje")
        session.skill("anthropic-skills:edit-skill")
        session.skill("edit-skill", success=False)
        self.assert_denied(session.edit("conf/a.conf", post=False))

    def test_other_file_in_skill_dir_does_not_count(self) -> None:
        """Přečtení jiného souboru ze složky skillu není načtení skillu."""
        link_skill_dirs(self.project)
        refs = self.project / "skills" / "edit-skill" / "references"
        refs.mkdir()
        (refs / "x.md").write_text("x", encoding="utf-8")
        session = Session(self.project)
        session.read("skills/edit-skill/references/x.md")
        session.read(".claude/skills/edit-skill/references/x.md")
        session.bash("cat skills/edit-skill/references/x.md >/dev/null")
        self.assert_denied(session.edit("conf/a.conf", post=False))

    def test_compaction_resets_native_skill(self) -> None:
        """Zhuštění kontextu vynuluje i skill načtený nástrojem Skill."""
        session = Session(self.project)
        session.skill("edit-skill")
        session.send("SessionStart", source="compact")
        self.assert_denied(session.edit("conf/a.conf", post=False))


class RequiresTest(GuardCase):
    """Skill s povinnými soubory (`requires`)."""

    def setUp(self) -> None:
        super().setUp()
        home = self.tmp / "home"
        set_env(self, HOME=str(home))
        home.mkdir()
        self.home_file = home / "kb-home.md"
        self.home_file.write_text("x", encoding="utf-8")
        (self.project / "kb").mkdir()
        (self.project / "kb" / "pravidla.md").write_text("x", encoding="utf-8")
        (self.project / "web").mkdir()
        (self.project / "web" / "i.html").write_text("x", encoding="utf-8")
        (self.project / "skills" / "req-skill").mkdir()
        (self.project / "skills" / "req-skill" / "SKILL.md").write_text(
            SKILL_REQUIRES, encoding="utf-8"
        )

    def test_requires_needs_skill_and_files(self) -> None:
        """Akce projde až po načtení skillu i všech povinných souborů."""
        session = Session(self.project)
        session.skill("req-skill")
        out = session.edit("web/i.html", post=False)
        self.assert_denied(out)
        self.assertIn("kb/pravidla.md", reason(out))
        self.assertIn("~/kb-home.md", reason(out))
        self.assertNotIn("skills/req-skill/SKILL.md", reason(out))
        session.read("kb/pravidla.md")
        self.assert_denied(session.edit("web/i.html", post=False))
        session.read(self.home_file)
        self.assert_allowed(session.edit("web/i.html", post=False))

    def test_requires_via_symlink_and_cat(self) -> None:
        """Povinný soubor se uzná i přes symlink a přes `cat` v shellu."""
        (self.project / "odkaz").symlink_to("kb")
        session = Session(self.project)
        session.read("skills/req-skill/SKILL.md")
        session.read("odkaz/pravidla.md")
        session.bash("cat ~/kb-home.md >/dev/null")
        self.assert_allowed(session.edit("web/i.html", post=False))

    def test_requires_outside_path_into_project(self) -> None:
        """Soubor přes symlink mimo projekt hlášení ukáže i cestou v projektu."""
        self.home_file.unlink()
        (self.project / "kb" / "doma.md").write_text("x", encoding="utf-8")
        self.home_file.symlink_to(self.project / "kb" / "doma.md")
        session = Session(self.project)
        session.read("skills/req-skill/SKILL.md")
        session.read("kb/pravidla.md")
        out = session.edit("web/i.html", post=False)
        self.assertIn("~/kb-home.md = kb/doma.md", reason(out))
        session.read("kb/doma.md")
        self.assert_allowed(session.edit("web/i.html", post=False))

    def test_requires_reset_by_compaction(self) -> None:
        """Po zhuštění kontextu je potřeba povinné soubory přečíst znovu."""
        session = Session(self.project)
        session.read("skills/req-skill/SKILL.md")
        session.read("kb/pravidla.md")
        session.read(self.home_file)
        session.send("SessionStart", source="compact")
        session.read("skills/req-skill/SKILL.md")
        self.assert_denied(session.edit("web/i.html", post=False))

    def test_requires_missing_file_is_config_error(self) -> None:
        """Neexistující povinný soubor je chyba konfigurace (strážce akci propustí a ohlásí)."""
        (self.project / "kb" / "pravidla.md").unlink()
        out = Session(self.project).edit("web/i.html", post=False)
        self.assertIn("requires kb/pravidla.md neexistuje", out["systemMessage"])

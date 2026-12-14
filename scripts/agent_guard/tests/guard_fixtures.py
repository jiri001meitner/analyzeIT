"""Společné přípravky testů strážce: skilly a dočasné projekty."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from guard_module import git

SKILL_EDIT = """---
name: edit-skill
description: "Úprava konfigurace: vzor s dvojtečkou v popisu."
metadata:
  guard:
    paths:
      - "conf/*.conf"
      - {glob: "inventory/*.yml", contains: "special_block"}
    commands: ['\\bdeploy-tool\\b']
    verify:
      - paths: ["conf/*.conf"]
        commands: ['check_conf\\.sh']
        message: "spusť check_conf.sh"
      - paths: ["ui/*.html"]
        reads: ["**/*.png"]
        message: "prohlédni snímky"
---

# Edit skill
"""

SKILL_FOREIGN = """---
name: foreign-skill
description: Příspěvky do cizích projektů.
metadata:
  guard:
    foreign_repos:
      own_owners: [me]
      forbid: ['Co-Authored-By:\\s*Claude', 'Generated with \\[?Claude Code']
      confirm: true
---

# Foreign skill
"""

SKILL_REQUIRES = """---
name: req-skill
description: Skill s povinnými soubory.
metadata:
  guard:
    paths: ["web/*.html"]
    requires: ["kb/pravidla.md", "~/kb-home.md"]
---

# Req skill
"""

SKILL_ISOLATE = """---
name: isolate-skill
description: Náročné testy jen přes obal.
metadata:
  guard:
    isolate:
      commands: ['(?:^|[;&|(]\\s*)heavy\\b']
      wrapper: 'wrap\\.sh'
      message: "přes wrap.sh"
---

# Isolate skill
"""

TOOL_DIRS = (".claude", ".agents")


def make_project(root: Path) -> Path:
    """Projekt se dvěma skilly v gitu."""
    for name, text in (("edit-skill", SKILL_EDIT), ("foreign-skill", SKILL_FOREIGN)):
        (root / "skills" / name).mkdir(parents=True)
        (root / "skills" / name / "SKILL.md").write_text(text, encoding="utf-8")
    (root / "conf").mkdir()
    (root / "conf" / "a.conf").write_text("x\n", encoding="utf-8")
    (root / "inventory").mkdir()
    (root / "inventory" / "plain.yml").write_text("a: 1\n", encoding="utf-8")
    (root / "inventory" / "special.yml").write_text("special_block: |\n", encoding="utf-8")
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "commit", "-qm", "init")
    return root


def foreign_repo(base: Path, owner: str) -> Path:
    """Repozitář s originem na GitHubu daného vlastníka a jedním commitem."""
    repo = base / f"repo-{owner}"
    repo.mkdir()
    git(repo, "init", "-q")
    git(repo, "remote", "add", "origin", f"https://github.com/{owner}/x.git")
    (repo / "f").write_text("1", encoding="utf-8")
    git(repo, "add", "f")
    git(repo, "commit", "-qm", "první")
    return repo


def append(path: Path, text: str = "z\n") -> Callable[[], None]:
    """Účinek příkazu `echo z >> soubor`."""

    def effect() -> None:
        with path.open("a", encoding="utf-8") as handle:
            handle.write(text)

    return effect


def link_skill_dirs(root: Path) -> None:
    """Symlinky `.claude/skills` a `.agents/skills` jako v repozitáři."""
    for tool_dir in TOOL_DIRS:
        (root / tool_dir).mkdir(exist_ok=True)
        (root / tool_dir / "skills").symlink_to("../skills")

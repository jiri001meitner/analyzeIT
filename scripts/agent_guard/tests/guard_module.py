"""Moduly strážce pro testy (adresář strážce na `sys.path`, nejsou to balíčky)
a sdílené pomůcky."""

from __future__ import annotations

import importlib.util
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from unittest import mock


def load_module(name: str, path: Path) -> ModuleType:
    """Načte skript jako modul a zaregistruje ho v `sys.modules`."""
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"{path} nejde načíst jako modul")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses hledají modul v sys.modules
    spec.loader.exec_module(module)
    return module


_GUARD_DIR = Path(__file__).resolve().parents[1]
# Moduly strážce se importují navzájem jménem jako skripty z jejich adresáře.
if str(_GUARD_DIR) not in sys.path:
    sys.path.insert(0, str(_GUARD_DIR))
guard = importlib.import_module("guard")
guard_activity = importlib.import_module("guard_activity")
guard_agents = importlib.import_module("guard_agents")
guard_agent_codex = importlib.import_module("guard_agent_codex")
guard_config = importlib.import_module("guard_config")
guard_frontmatter = importlib.import_module("guard_frontmatter")
guard_git = importlib.import_module("guard_git")
guard_heredoc = importlib.import_module("guard_heredoc")
guard_outgoing = importlib.import_module("guard_outgoing")
guard_command_position = importlib.import_module("guard_command_position")
guard_outside = importlib.import_module("guard_outside")
guard_rules = importlib.import_module("guard_rules")
guard_session = importlib.import_module("guard_session")
guard_state = importlib.import_module("guard_state")

# Kořen repozitáře, ve kterém strážce leží (scripts/agent_guard/tests/…).
REPO = Path(__file__).resolve().parents[3]


def temp_dir(test: unittest.TestCase) -> Path:
    """Soukromý dočasný adresář, který zanikne s koncem testu."""
    path = Path(tempfile.mkdtemp(prefix="agent-guard-test-")).resolve()
    test.addCleanup(shutil.rmtree, path, ignore_errors=True)
    return path


def set_env(test: unittest.TestCase, **values: str) -> None:
    """Nastaví proměnné prostředí jen po dobu testu."""
    test.enterContext(mock.patch.dict(os.environ, values))


def isolate_git_env(test: unittest.TestCase) -> None:
    """Po dobu testu odstraní proměnné `GIT_*` z prostředí.

    Git je předává hookům (`GIT_INDEX_FILE`, `GIT_DIR`…). Testy spuštěné
    z pre-commit by s nimi v dočasných repozitářích pracovaly s indexem
    nadřazeného repozitáře.
    """
    test.enterContext(mock.patch.dict(os.environ))
    for name in [n for n in os.environ if n.startswith("GIT_")]:
        del os.environ[name]


def git(cwd: Path, *args: str) -> None:
    """Spustí git v adresáři s pevnou identitou autora; selhání je chyba testu."""
    result = guard_git.run_tool(["git", "-c", "user.name=T", "-c", "user.email=t@e", *args], cwd)
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {result.stderr.strip()}")

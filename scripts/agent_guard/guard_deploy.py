"""Je pushnutá změna webu nasazená na test?

Web s `scripts/nasadit.sh` a `scripts/nasazeni-spolecne.sh` drží na serveru
vydání `<čas>-<commit>` a odkaz `test`. Co je na testu, se zjišťuje funkcí
`cil_odkazu` projektu přímo ze serveru: samotné spuštění nasazení nic
nedokazuje (může selhat, běžet na pozadí nebo proběhnout v jiné session).
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path, PurePosixPath

from guard_git import git_output, run_tool
from guard_rules import PathRule

DEPLOY_SCRIPT = "scripts/nasadit.sh"
DEPLOY_COMMON = "scripts/nasazeni-spolecne.sh"
TEST_RELEASE = f"source {DEPLOY_COMMON} && cil_odkazu test"
RELEASE_COMMIT = re.compile(r"-([0-9a-f]{7,40})$")
# Celý hook má limit 20 s (rozvoz_hooks.py); utnutý hook by konec nezablokoval.
SSH_TIMEOUT = 8
SHOWN_FILES = 3


def has_test_deploy(top: Path, sha: str) -> bool:
    """Umí commit nasadit na test a zjistit, co na něm je?"""
    if git_output(top, "cat-file", "-e", f"{sha}:{DEPLOY_SCRIPT}") is None:
        return False
    common = git_output(top, "show", f"{sha}:{DEPLOY_COMMON}") or ""
    return "cil_odkazu()" in common


def test_release(top: Path) -> tuple[str, str]:
    """Název vydání, na které míří `test`, a popis chyby."""
    try:
        result = run_tool(["bash", "-c", TEST_RELEASE], top, SSH_TIMEOUT)
    except subprocess.TimeoutExpired:
        return "", "server neodpověděl včas"
    except (OSError, subprocess.SubprocessError) as exc:
        return "", str(exc)
    if result.returncode != 0:
        lines = result.stderr.strip().splitlines()
        return "", lines[-1][:200] if lines else f"kód {result.returncode}"
    return result.stdout.strip(), ""


def web_changes(top: Path, old: str, new: str, paths: tuple[PathRule, ...]) -> list[str] | None:
    """Soubory webu, které se mezi commity liší; None, když to git nezjistí."""
    out = git_output(top, "diff", "--name-only", "--no-renames", "-z", old, new, "--")
    if out is None:
        return None
    return [
        name
        for name in out.split("\0")
        if name and any(PurePosixPath(name).full_match(rule.glob) for rule in paths)
    ]


def deploy_status(top: Path, sha: str, paths: tuple[PathRule, ...]) -> str:
    """Prázdný řetězec, když je změna webu na testu, jinak popis, co chybí."""
    release, error = test_release(top)
    if error:
        return f"nejde zjistit, které vydání je na testu: {error}"
    match = RELEASE_COMMIT.search(release)
    deployed = match.group(1) if match else ""
    changed: list[str] | None = None
    if deployed:
        if git_output(top, "merge-base", "--is-ancestor", sha, deployed) is not None:
            return ""
        changed = web_changes(top, deployed, sha, paths)
    if changed == []:
        return ""
    what = f"na testu je {release or 'žádné vydání'}, commit {sha[:7]} tam není"
    if changed:
        more = " …" if len(changed) > SHOWN_FILES else ""
        what += f" (mění {', '.join(changed[:SHOWN_FILES])}{more})"
    return f"{what}; spusť {DEPLOY_SCRIPT}"

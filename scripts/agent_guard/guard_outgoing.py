"""Odchozí akce příkazů (commit, push, PR, komentář, zápis přes `gh api`).

Cíle a vlastníci vzdálených repozitářů a texty, které příkaz odešle.
"""

from __future__ import annotations

import re
from pathlib import Path

from guard_git import effective_dirs, file_text, git_output, to_abs

GIT_OUTGOING = re.compile(r"\bgit\b[^;&|\n]*?\s(commit|push)\b")
GH_OUTGOING = re.compile(
    r"\bgh\s+(?:(?:pr|issue)\s+(?:create|comment|edit|review|close|reopen|merge)"
    r"|repo\s+fork|release\s+create)\b"
)
GH_API = re.compile(r"\bgh\s+api\b[^;&|\n]*")
GH_API_WRITE = re.compile(
    r"(?:-X|--method)\s*['\"]?(?:POST|PATCH|PUT|DELETE)|\s(?:-f|-F|--field|--raw-field)\s"
)
GH_API_REPO = re.compile(r"\brepos/([^/\s'\"]+)/([^/\s'\"]+)")
GH_REPO_ARG = re.compile(r"(?:-R|--repo)[=\s]+['\"]?([^/\s'\"]+)/([^\s'\"]+)")
BODY_FILES = re.compile(
    r"(?:--body-file|--file|-F\s+body=@|--field\s+body=@|\bcommit\b[^;&|\n]*?\s-F)"
    r"[=\s]*(\"[^\"]+\"|'[^']+'|[^\s;&|]+)"
)
NEW_MESSAGE = re.compile(r"\bcommit\b[^;&|\n]*?\s(?:-[a-zA-Z]*[mF]|--message|--file)(?=[=\s'\"]|$)")
GITHUB_OWNER = re.compile(r"github\.com[:/]+([^/]+)/")
GIT_PUSH = re.compile(r"\bgit\b[^;&|\n]*?\spush\b")


def remote_owners(directory: Path) -> set[str]:
    """Vlastníci vzdálených repozitářů (u ne-GitHubu celý host)."""
    out = git_output(directory, "remote", "-v") or ""
    owners = set()
    for line in out.splitlines():
        match line.split():
            case [_, url, *_]:
                owner = url_owner(url)
                if owner:
                    owners.add(owner)
    return owners


def has_github_remote(directory: Path) -> bool:
    """Má repozitář vzdálený repozitář na GitHubu (jen tam umí `gh` zjistit CI)?"""
    out = git_output(directory, "remote", "-v") or ""
    return any(GITHUB_OWNER.search(line) for line in out.splitlines())


def url_owner(url: str) -> str:
    """Vlastník repozitáře z adresy remote (u ne-GitHubu host), jinak prázdný řetězec."""
    match = GITHUB_OWNER.search(url)
    if match:
        return match.group(1).lower()
    if "://" in url or re.match(r"^[^/]+@[^/]+:", url):
        return re.sub(r"^[a-z+]+://|^[^@]+@", "", url).split("/")[0].split(":")[0]
    return ""


def api_writes(command: str) -> str:
    """Zapisující volání `gh api` (POST, PATCH, pole -f/-F), jinak prázdný řetězec."""
    api = GH_API.search(command)
    if api and GH_API_WRITE.search(api.group(0)):
        return api.group(0)
    return ""


def publishes(command: str) -> bool:
    """Zveřejní příkaz něco mimo stanici (push, PR, komentář, zápis přes API)?"""
    return bool(GIT_PUSH.search(command) or GH_OUTGOING.search(command) or api_writes(command))


def outgoing_targets(command: str, cwd: Path, own: frozenset[str]) -> list[str]:
    """Cizí cíle, kam příkaz zapisuje (commit, push, PR, komentáře)."""
    owners: set[str] = set()
    git_out = bool(GIT_OUTGOING.search(command))
    gh_out = bool(GH_OUTGOING.search(command))
    api = api_writes(command)
    api_write = bool(api)
    if api_write:
        owners |= {m[0].lower() for m in GH_API_REPO.findall(api)}
    if gh_out:
        owners |= {m[0].lower() for m in GH_REPO_ARG.findall(command)}
    if git_out or ((gh_out or api_write) and not owners):
        for directory in effective_dirs(command, cwd):
            owners |= remote_owners(directory)
    return sorted(owners - own)


def outgoing_texts(command: str, cwd: Path) -> tuple[list[str], list[str]]:
    """Texty, které příkaz odešle: příkaz sám, soubory s tělem, zprávy commitů."""
    texts = [command]
    unresolved = []
    base = effective_dirs(command, cwd)[-1]
    for raw in BODY_FILES.findall(command):
        arg = raw.strip("'\"")
        if "$" in arg or "`" in arg:
            unresolved.append(arg)
            continue
        path = to_abs(arg, base)
        if path.is_file():
            texts.append(file_text(path))
        elif arg != "-":
            unresolved.append(arg)
    if GIT_OUTGOING.search(command):
        for directory in effective_dirs(command, cwd):
            texts += pending_commit_messages(directory, amend_mode(command))
    return texts, unresolved


def amend_mode(command: str) -> str:
    """`keep`: amend převezme zprávu HEAD; `replace`: dá jí novou; `""`: bez amend."""
    if "--amend" not in command:
        return ""
    if "--no-edit" in command or not NEW_MESSAGE.search(command):
        return "keep"
    return "replace"


def pending_commit_messages(directory: Path, amend: str) -> list[str]:
    """Zprávy commitů, které ještě nejsou na žádném vzdáleném repozitáři.

    Amend s novou zprávou nahrazuje HEAD, jeho stará zpráva se neodešle.
    """
    if amend == "keep":
        args = ["log", "-1", "--format=%B%x00", "HEAD"]
    else:
        tip = "HEAD^" if amend == "replace" else "HEAD"
        args = ["log", "--format=%B%x00", tip, "--not", "--remotes"]
    out = git_output(directory, *args) or ""
    return [m for m in out.split("\0") if m.strip()]

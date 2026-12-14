"""Lhůta revize pravidel, na kterých skill stojí (`metadata.guard.revision`).

Pravidla, která popisují stav vnějšího světa (např. podporu funkcí
v prohlížečích), zastarávají. Soubor pravidel nese datum, do kdy se musí
revidovat; po něm strážce akce pod skillem zamítne a ukáže postup revize.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from guard_paths import required_path
from guard_rules import RevisionRule


def revision_due(rule: RevisionRule, root: Path, today: date | None = None) -> str | None:
    """Důvod, proč pravidla čekají na revizi; None, když lhůta neuplynula."""
    try:
        text = Path(required_path(rule.file, root)).read_text(encoding="utf-8")
    except OSError as exc:
        return f"{rule.file} nejde přečíst ({exc.strerror})"
    found = rule.pattern.search(text)
    if not found:
        return f"v {rule.file} chybí datum revize (regex {rule.pattern.pattern})"
    try:
        deadline = date.fromisoformat(found.group(1))
    except ValueError:
        return f"v {rule.file} je neplatné datum revize {found.group(1)!r}"
    if deadline >= (today or date.today()):
        return None
    return f"lhůta revize {rule.file} uplynula {deadline.isoformat()}"

"""Image kontejnerů v souborech projektu a jejich nejnovější tag.

Hledá `FROM` v Dockerfilech, `image:` v compose (i šablonách `.j2`)
a proměnné `*_image:` v YAML (role, inventář). Tag porovná s nejvyšším
stabilním tagem téže varianty v registru: `26-alpine3.24` → `26-alpine3.25`,
`1.25-alpine` → `1.27-alpine`. Plovoucí tagy (`latest`, `alpine`) verzi
nenesou; aktuálnost běžících kontejnerů hlídá `image_stav.py` v linuxadm.
"""

from __future__ import annotations

import re
import urllib.error
from dataclasses import dataclass
from pathlib import Path

from versions_registry import Registry, parse_ref

FROM = re.compile(r"^\s*FROM\s+(?:--\S+\s+)*(\S+)(?:\s+AS\s+(\S+))?", re.IGNORECASE | re.MULTILINE)
ARG = re.compile(r"^\s*ARG\s+(\w+)=(\S+)", re.MULTILINE)
YAML_IMAGE = re.compile(r"^\s*-?\s*([\w-]*image):\s*['\"]?([^'\"\s#]+)", re.MULTILINE)
VAR = re.compile(r"\$\{(\w+)(?::?-([^}]*))?\}")
IMAGE_REF = re.compile(r"^[a-z0-9][a-z0-9._/:-]*(?:@sha256:[0-9a-f]{64})?$")
PICTURE = re.compile(r"\.(?:webp|png|jpe?g|gif|svg|avif|ico)$", re.IGNORECASE)
TAG = re.compile(r"^(v?)(\d+(?:\.\d+)*)(.*)$")
PRERELEASE = re.compile(r"(?i)(?:rc|beta|alpha|dev|preview|nightly|snapshot|pre)\d*|\d[ab]\d")
NUMBER = re.compile(r"\d+")
# Tagy podle data (alpine:20251224) nejsou verze; od tohoto čísla se řada nemíchá.
DATE_TAG = 1000


@dataclass(frozen=True)
class Tag:
    """Tag rozložený na verzi a variantu (`26-alpine3.25` → (26,), `-alpine#`, (3, 25))."""

    prefix: str
    version: tuple[int, ...]
    family: str
    variant: tuple[int, ...]
    text: str


def split_tag(text: str) -> Tag | None:
    """Rozloží tag s verzí; None pro plovoucí tag bez verze (`latest`, `alpine`)."""
    match = TAG.match(text)
    if not match:
        return None
    prefix, version, rest = match.groups()
    numbers = tuple(int(part) for part in version.split("."))
    family = re.sub(r"\d+(?:\.\d+)*", "#", rest)
    variant = tuple(int(part) for part in NUMBER.findall(rest))
    return Tag(prefix, numbers, family, variant, text)


def newer_tag(used: str, tags: list[str]) -> str | None:
    """Nejvyšší stabilní tag téže varianty, je-li novější než `used`; jinak None."""
    mine = split_tag(used)
    if mine is None:
        return None
    candidates = [
        tag
        for text in tags
        if not PRERELEASE.search(text)
        and (tag := split_tag(text))
        and (tag.prefix, tag.family) == (mine.prefix, mine.family)
        and (tag.version[0] >= DATE_TAG) == (mine.version[0] >= DATE_TAG)
    ]
    if not candidates:
        return None
    depth = len(mine.version)
    best = max(tag.version[:depth] for tag in candidates)
    same = [tag for tag in candidates if tag.version == best]
    if not same:
        same = [tag for tag in candidates if tag.version[:depth] == best]
    top = max(same, key=lambda tag: (tag.variant, -len(tag.version)))
    if mine.version[:depth] < best or (best == mine.version and mine.variant < top.variant):
        return top.text
    return None


def resolve(text: str, args: dict[str, str]) -> str | None:
    """Dosadí `${X}` z ARG a `${X:-výchozí}`; None, když hodnotu nejde zjistit."""
    resolved = VAR.sub(lambda m: args.get(m.group(1), m.group(2) or "\0"), text)
    unknown = "\0" in resolved or "{{" in resolved
    if unknown or not IMAGE_REF.match(resolved) or PICTURE.search(resolved):
        return None
    return resolved


def image_refs(path: Path) -> list[str]:
    """Odkazy na image v souboru (bez etap buildu, `scratch` a šablonových proměnných)."""
    text = path.read_text(encoding="utf-8", errors="replace")
    if path.name.startswith("Dockerfile"):
        args = dict(ARG.findall(text))
        stages: set[str] = set()
        refs = []
        for image, stage in FROM.findall(text):
            ref = resolve(image, args)
            if ref and ref != "scratch" and ref not in stages:
                refs.append(ref)
            stages.add(stage.lower())
        return refs
    compose = "compose" in path.name
    return [
        ref
        for key, image in YAML_IMAGE.findall(text)
        if (key == "image" and compose) or key.endswith("_image")
        if (ref := resolve(image, {}))
    ]


def check_images(path: Path, registry: Registry) -> list[str]:
    """Zastaralé a neověřitelné image v souboru."""
    problems = []
    for text in image_refs(path):
        ref = parse_ref(text)
        try:
            tags = registry.tags(ref)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            problems.append(f"{path}: {text}: nejnovější verzi nejde zjistit")
            continue
        if tags is None:
            continue  # místní nebo soukromý image: verze se neurčuje z registru
        newer = newer_tag(ref.tag, tags)
        if newer:
            problems.append(f"{path}: {text} je zastaralá, nejnovější je {newer}")
    return problems

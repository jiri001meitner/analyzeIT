"""Testy kontroly image (versions_images.py, versions_registry.py) bez sítě.

Registr je podvržený: vrací pevné seznamy tagů. Soubor je shodný ve všech
repozitářích se strážcem.
"""

from __future__ import annotations

import json
import unittest
import urllib.error
from email.message import Message
from typing import TYPE_CHECKING
from unittest import mock

from guard_module import temp_dir
from versions_images import check_images, image_refs, newer_tag
from versions_registry import Ref, Registry, parse_ref

if TYPE_CHECKING:
    from pathlib import Path

TAGS = {
    "library/node": [
        "24-alpine3.24",
        "26-alpine3.24",
        "26-alpine3.25",
        "26-alpine",
        "27.0.0-alpha.1-alpine",
    ],
    "library/golang": [
        "1.25-alpine",
        "1.27-alpine",
        "1.27.5-alpine",
        "1.28rc1-alpine",
        "1.27-trixie",
    ],
    "library/alpine": ["3.24", "3.25", "20251224", "edge", "latest"],
    "library/postgres": ["16-alpine", "19-alpine", "19.0-alpine", "20beta1-alpine"],
    "dxflrs/garage": ["v2.4.1", "v2.6.0"],
}


class FakeRegistry(Registry):
    """Registr s pevnými tagy; neznámý repozitář je místní image."""

    def tags(self, ref: Ref) -> list[str] | None:
        """Tagy z tabulky TAGS."""
        return TAGS.get(ref.repo)


class NewerTagTest(unittest.TestCase):
    """Výběr nejvyššího stabilního tagu téže varianty."""

    def test_cases(self) -> None:
        """Hlavní verze, varianta Alpine, přesnost tagu, data a předběžné verze."""
        cases = {
            ("node", "24-alpine3.24"): "26-alpine3.25",
            ("node", "26-alpine3.24"): "26-alpine3.25",
            ("node", "26-alpine3.25"): None,
            ("node", "26-alpine"): None,
            ("golang", "1.25-alpine"): "1.27-alpine",
            ("golang", "1.27-alpine"): None,
            ("alpine", "3.24"): "3.25",
            ("alpine", "latest"): None,
            ("postgres", "16-alpine"): "19-alpine",
        }
        for (repo, used), expected in cases.items():
            with self.subTest(repo=repo, used=used):
                self.assertEqual(newer_tag(used, TAGS[f"library/{repo}"]), expected)
        self.assertEqual(newer_tag("v2.4.1", TAGS["dxflrs/garage"]), "v2.6.0")


class ParseRefTest(unittest.TestCase):
    """Rozbor odkazu na image."""

    def test_refs(self) -> None:
        """Docker Hub, oficiální image, jiný registr, port, digest."""
        self.assertEqual(str(parse_ref("node:26-alpine")), "docker.io/library/node:26-alpine")
        self.assertEqual(str(parse_ref("alpine/socat")), "docker.io/alpine/socat:latest")
        self.assertEqual(str(parse_ref("ghcr.io/o/r:1@sha256:00")), "ghcr.io/o/r:1")
        self.assertEqual(str(parse_ref("localhost:5000/x:1")), "localhost:5000/x:1")


class DigestTest(unittest.TestCase):
    """Digest tagu z registry API."""

    def test_head_with_token(self) -> None:
        """Po 401 se vyžádá token a digest se čte dotazem HEAD (nečerpá limit)."""
        calls: list[tuple[str, str]] = []

        def read(url: str, method: str, headers: dict[str, str]) -> tuple[Message, bytes]:
            calls.append((method, headers.get("Authorization", "")))
            answer = Message()
            if "Authorization" not in headers:
                answer["WWW-Authenticate"] = 'Bearer realm="https://auth/token",service="r"'
                raise urllib.error.HTTPError(url, 401, "", answer, None)
            answer["Docker-Content-Digest"] = "sha256:aa"
            return answer, b""

        token = mock.mock_open(read_data=json.dumps({"token": "t"}))
        with (
            mock.patch("versions_registry._read", read),
            mock.patch("versions_registry.vnejsi_web.fetch", token),
        ):
            self.assertEqual(Registry().digest(parse_ref("node:26")), "sha256:aa")
        self.assertEqual(calls, [("HEAD", ""), ("HEAD", "Bearer t")])


class FilesTest(unittest.TestCase):
    """Hledání image v souborech a hlášení zastaralých."""

    def setUp(self) -> None:
        self.tmp = temp_dir(self)

    def write(self, name: str, text: str) -> Path:
        """Zapíše soubor do dočasného adresáře."""
        path = self.tmp / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_dockerfile(self) -> None:
        """Etapy buildu, ARG a scratch se nehlásí jako samostatné image."""
        path = self.write(
            "Dockerfile",
            "ARG GO=1.25-alpine\nFROM golang:${GO} AS build\nFROM build AS test\n"
            "FROM --platform=linux/amd64 node:26-alpine3.25\nFROM scratch\n",
        )
        self.assertEqual(image_refs(path), ["golang:1.25-alpine", "node:26-alpine3.25"])

    def test_compose_and_vars(self) -> None:
        """`image:` v compose, `*_image:` v YAML; šablony a obrázky se přeskočí."""
        compose = self.write(
            "docker-compose.yml",
            "services:\n  db:\n    image: postgres:${PG:-16-alpine}\n"
            '  app:\n    image: "{{ app_image }}"\n  web:\n    image: x/a.webp\n',
        )
        self.assertEqual(image_refs(compose), ["postgres:16-alpine"])
        defaults = self.write("main.yml", 'db_image: "postgres:19-alpine"\nimage: nic:1\n')
        self.assertEqual(image_refs(defaults), ["postgres:19-alpine"])

    def test_check_images(self) -> None:
        """Zastaralý image se nahlásí, místní (mimo registr) ne."""
        path = self.write(
            "docker-compose.yml",
            "services:\n  a:\n    image: dxflrs/garage:v2.4.1\n  b:\n    image: moje-app:current\n",
        )
        problems = check_images(path, FakeRegistry())
        self.assertEqual(
            problems, [f"{path}: dxflrs/garage:v2.4.1 je zastaralá, nejnovější je v2.6.0"]
        )


if __name__ == "__main__":
    unittest.main()

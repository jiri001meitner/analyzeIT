"""Registry kontejnerových image: rozbor odkazu, tagy a digest.

Tagy (`tags/list`) i digest tagu (HEAD na manifest) se čtou z registry API v2
s anonymním tokenem; ani jedno se na Docker Hubu nepočítá do limitu stahování.
Digest soukromého image zjišťuje `docker buildx imagetools inspect`, které
použije přihlášení z `docker login`, ale na Docker Hubu limit čerpá.
Používá `versions_images.py` a `image_stav.py`.
"""

from __future__ import annotations

import json
import re
import subprocess
import urllib.error
import urllib.parse
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import vnejsi_web

if TYPE_CHECKING:
    from email.message import Message

DOCKER_HUB = "docker.io"
API_HOST = {DOCKER_HUB: "registry-1.docker.io"}
BEARER = re.compile(r'(\w+)="([^"]*)"')
NEXT_LINK = re.compile(r"<([^>]+)>;\s*rel=\"?next\"?")
TIMEOUT = 30.0
UNAUTHORIZED = 401
NOT_AVAILABLE = (401, 403, 404)
DOCKER = "/usr/bin/docker"
MANIFEST_TYPES = (
    "application/vnd.oci.image.index.v1+json, "
    "application/vnd.docker.distribution.manifest.list.v2+json, "
    "application/vnd.oci.image.manifest.v1+json, "
    "application/vnd.docker.distribution.manifest.v2+json"
)


@dataclass(frozen=True)
class Ref:
    """Odkaz na image rozložený na registr, repozitář a tag."""

    registry: str
    repo: str
    tag: str

    @property
    def api(self) -> str:
        """Adresa repozitáře v registry API v2."""
        return f"https://{API_HOST.get(self.registry, self.registry)}/v2/{self.repo}"

    def __str__(self) -> str:
        """Plný odkaz `registr/repozitář:tag`."""
        return f"{self.registry}/{self.repo}:{self.tag}"


def parse_ref(text: str) -> Ref:
    """`node:26-alpine` → docker.io/library/node:26-alpine; digest (`@sha256:`) se zahodí."""
    name = text.split("@", 1)[0]
    first, _, rest = name.partition("/")
    if rest and ("." in first or ":" in first or first == "localhost"):
        registry, name = first, rest
    else:
        registry = DOCKER_HUB
    repo, tag = name.rsplit(":", 1) if ":" in name.rsplit("/", 1)[-1] else (name, "")
    if registry == DOCKER_HUB and "/" not in repo:
        repo = f"library/{repo}"
    return Ref(registry, repo, tag or "latest")


def _read(url: str, method: str, headers: dict[str, str]) -> tuple[Message, bytes]:
    via = vnejsi_web.opener(method=method)
    with vnejsi_web.fetch(url, headers=headers, timeout=TIMEOUT, via=via) as response:
        return response.headers, response.read()


def _private_digest(text: str) -> str | None:
    """Digest soukromého image s přihlášením z `docker login`."""
    argv = [DOCKER, "buildx", "imagetools", "inspect", text, "--format", "{{json .Manifest}}"]
    try:
        result = subprocess.run(argv, capture_output=True, text=True, timeout=TIMEOUT, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    digest = json.loads(result.stdout).get("digest")
    return str(digest) if digest else None


@dataclass
class Registry:
    """Dotazy na registry s pamětí (každý repozitář jen jednou)."""

    tag_cache: dict[tuple[str, str], list[str] | None] = field(default_factory=dict)
    digest_cache: dict[str, str | None] = field(default_factory=dict)

    def _token(self, challenge: str, repo: str) -> str | None:
        """Anonymní token podle hlavičky `WWW-Authenticate: Bearer …`."""
        params = dict(BEARER.findall(challenge))
        if "realm" not in params:
            return None
        query = {"service": params.get("service", ""), "scope": f"repository:{repo}:pull"}
        url = f"{params['realm']}?{urllib.parse.urlencode(query)}"
        with vnejsi_web.fetch(url, timeout=TIMEOUT) as response:
            data = json.load(response)
        token = data.get("token") or data.get("access_token")
        return str(token) if token else None

    def _request(self, ref: Ref, url: str, method: str) -> tuple[Message, bytes]:
        """Dotaz na API registru (po 401 znovu s tokenem); vrátí hlavičky a tělo."""
        headers = {"Accept": MANIFEST_TYPES} if method == "HEAD" else {}
        try:
            return _read(url, method, headers)
        except urllib.error.HTTPError as error:
            challenge = error.headers.get("WWW-Authenticate", "")
            error.close()
            if error.code != UNAUTHORIZED or not challenge.startswith("Bearer"):
                raise
            token = self._token(challenge, ref.repo)
            if not token:
                raise
        return _read(url, method, headers | {"Authorization": f"Bearer {token}"})

    def tags(self, ref: Ref) -> list[str] | None:
        """Všechny tagy repozitáře; None, když v registru není nebo je soukromý."""
        key = (ref.registry, ref.repo)
        if key not in self.tag_cache:
            found: list[str] = []
            url = f"{ref.api}/tags/list?n=10000"
            try:
                while url:
                    headers, body = self._request(ref, url, "GET")
                    found.extend(str(tag) for tag in json.loads(body).get("tags") or [])
                    match = NEXT_LINK.search(headers.get("Link", ""))
                    url = urllib.parse.urljoin(ref.api, match.group(1)) if match else ""
            except urllib.error.HTTPError as error:
                if error.code not in NOT_AVAILABLE:
                    raise
                self.tag_cache[key] = None
            else:
                self.tag_cache[key] = found
        return self.tag_cache[key]

    def digest(self, ref: Ref) -> str | None:
        """Digest, na který tag v registru právě ukazuje; None, když nejde zjistit."""
        text = str(ref)
        if text not in self.digest_cache:
            digest: str | None = None
            try:
                headers = self._request(ref, f"{ref.api}/manifests/{ref.tag}", "HEAD")[0]
                digest = headers.get("Docker-Content-Digest")
            except urllib.error.HTTPError as error:
                if error.code in NOT_AVAILABLE:
                    digest = _private_digest(text)
            except OSError:
                digest = None
            self.digest_cache[text] = digest
        return self.digest_cache[text]

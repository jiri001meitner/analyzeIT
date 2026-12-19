---
name: aktualni-verze
description: "Zápis nebo změna verze čehokoli (akce GitHub Actions `uses: …@vN`, `requirements*.txt`, image, kolekce, balíky) a povýšení zastaralé verze na nejvyšší dostupnou. Použij při úpravě workflowů a `requirements*.txt`, při zakládání závislosti i když narazíš na hlášku „Node.js 20 is deprecated“, „je zastaralá, nejnovější je“ nebo „nejnovější verzi nejde zjistit“ ze `scripts/agent_guard/versions.py`."
metadata:
  guard:
    paths:
      - ".github/workflows/*.yml"
      - ".github/workflows/*.yaml"
      - ".github/dependabot.yml"
      - "**/requirements*.txt"
    verify:
      - paths: [".github/workflows/*.yml", ".github/workflows/*.yaml", "**/requirements*.txt"]
        commands: ['agent_guard/versions\.py']
        message: "spusť scripts/agent_guard/versions.py a povyš vše zastaralé"
---

# Nejvyšší dostupná verze

Pravidlo (AGENTS.md, kapitola 8): všechno, co se v projektu používá, je
**k aktuálnímu datu v nejvyšší dostupné stabilní verzi**. Když se zjistí,
že verze aktuální není, **povýší se na nejvyšší dostupnou**, nečeká se
na jinou příležitost.

## 1. Zjisti nejnovější verzi u zdroje, ne z paměti

Znalosti modelu jsou staré. Verzi ověř v okamžiku zápisu:

- **akce GitHub Actions:**
  `gh api repos/<vlastník>/<akce>/releases/latest -q .tag_name`
- **balík Pythonu:** `python3 -m pip index versions <balík>` (první řádek)
- **image:** `versions.py` (oddíl 3); postup povýšení a záloha databáze jsou
  ve skillu `povyseni-image-docker`
- **kolekce Ansible:** `ansible-galaxy collection list`, Galaxy; povýšení
  `ansible-galaxy collection install <kolekce> --upgrade` (AGENTS.md, kap. 3)
- **npm:** `npm view <balík> version`

Akce piš v plovoucí hlavní verzi (`actions/checkout@v7`); připnuté SHA
musí být commitem nejnovějšího vydání.

## 2. Před povýšením hlavní verze

Projdi poznámky k vydání každé přeskočené hlavní verze
(`gh api repos/<o>/<r>/releases`) a hledej rozbíjející změny: odebrané
vstupy, změněné chování, závislosti mezi akcemi (např. `upload-pages-artifact`
a `deploy-pages`). Dotčené použití uprav ve stejném commitu.

## 3. Ověření

```bash
scripts/agent_guard/versions.py               # workflowy, requirements*.txt, image
scripts/agent_guard/versions.py <soubor>...   # jen vybrané soubory
```

Kód 0 = vše v nejnovější verzi. Zastaralé povyš, nezjistitelné (síť, `gh`
bez přihlášení) vyřeš, jinak práce není hotová. Strážce po úpravě
workflowu nebo `requirements*.txt` nepustí konec práce bez úspěšného
běhu skriptu.

Pak testy a CI projektu (skill `cekani-na-ci`). Varování v anotacích běhu
(např. „Node.js 20 is deprecated“) je stejná chyba jako zastaralá verze.

## 4. Aby verze nezastarávaly

- Repozitář s workflowy má `.github/dependabot.yml` (`github-actions`
  týdně, u Pythonu i `pip`). PR od Dependabotu se slučuje po zeleném CI.
- Skript kontroluje akce, `==` v `requirements*.txt` a tagy image
  (`FROM`, `image:` v compose, proměnné `*_image`). Kolekce a npm zatím
  ověřuj podle seznamu v oddílu 1 ručně.
- Z jakých image kontejnery na serverech skutečně běží, ukáže
  `~/linuxadm/scripts/image_stav.py`.

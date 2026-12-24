---
name: modularita
description: "Soubor programu má nejvýše 200 řádků; delší se rozdělí na moduly. Použij, když píšeš nový soubor programu, když soubor přesáhl limit, nebo když strážce hlásí „měl … řádků (limit 200“, „… řádků, limit 200; rozděl na moduly“ či „Soubor výjimek z limitu délky … upravuje jen uživatel osobně“. Platí ve všech projektech; výjimky schvaluje jen uživatel."
metadata:
  guard:
    max_lines:
      limit: 200
      exceptions: "modularita-vyjimky.txt"
      message: "Výjimku nezapisuj, navrhni ji uživateli."
      paths:
        - "**/*.py"
        - "**/*.py.j2"
        - "**/*.sh"
        - "**/*.sh.j2"
        - "**/*.bash"
        - "**/*.ts"
        - "**/*.tsx"
        - "**/*.js"
        - "**/*.js.j2"
        - "**/*.jsx"
        - "**/*.mjs"
        - "**/*.cjs"
        - "**/*.vue"
        - "**/*.svelte"
        - "**/*.astro"
        - "**/*.css"
        - "**/*.css.j2"
        - "**/*.scss"
        - "**/*.html.j2"
        - "**/*.php"
        - "**/*.php.j2"
        - "**/templates/**/*.typ"
        - "**/*.go"
        - "**/*.rs"
        - "**/*.lua"
      exclude: ["**/vendor/**", "**/node_modules/**", "**/third_party/**", "**/dist/**", "**/.astro/**", "**/.venv/**", "**/__pycache__/**", "collections/**", "**/*.min.*"]
---

# Modularita: soubor programu nejvýše 200 řádků

Velký soubor („nudle“) se špatně čte, reviduje i testuje a agent ho nepřečte
celý. Platí proto ve všech projektech: **soubor programu má nejvýše 200
řádků**. Menší, úzce zaměřené moduly mají přednost.

## Co se počítá

- Vlastní kód a šablony podle `metadata.guard.max_lines.paths` (Python,
  shell, TypeScript/JavaScript, Vue, Astro, CSS, PHP, šablony
  `*.py.j2`, `*.html.j2` …). Počítá se jako `wc -l`.
- Soubory `.html` se nepočítají: bývají to stažené nebo vygenerované
  dokumenty. Šablony HTML (`*.html.j2`) a komponenty se počítají.
- Typst jen jako program: šablony a jejich moduly v adresáři `templates/`
  (např. `~/bin/typst_to_pdf/templates/`). Dokumenty v Typstu (smlouvy,
  dopisy, podání, životopisy), které šablonu jen importují, jsou obsah,
  ne program, a limit pro ně neplatí.
- Nepočítají se jen soubory, které nejsou naše a přejímají se, jak jsou:
  `vendor/`, `node_modules/`, `third_party/`, kolekce Ansible Galaxy
  (`collections/`), minifikované soubory a generovaný výstup (`dist/`,
  `.astro/`). Data (`.json`, `.yml`) a dokumentace se nepočítají.
- Kopie strážce a sdílených skillů z linuxadm (`scripts/agent_guard/rozvoz.py`)
  jsou naše: limit splňují už v linuxadm.

## Jak to vynucuje strážce

- Úpravu nebo zápis souboru, po kterém by soubor měl víc řádků než limit
  a nebyl menší než předtím, strážce zamítne.
- Úprava, která soubor nad limitem zmenšuje, projde: jinak by ho nešlo
  rozdělit.
- Upravený soubor nad limitem (i změněný příkazem v shellu) nepustí do
  konce práce: dotčenou nudli rozděl v téže práci.

## Jak rozdělit

1. Najdi samostatné odpovědnosti (datové typy, načítání konfigurace,
   jednotlivé kontroly, adaptéry, I/O). Každá dostane vlastní modul.
1. Veřejné rozhraní nech na původní cestě (vstupní bod, fasáda), díly dej
   do sousedních modulů se společnou předponou nebo do podadresáře.
1. Testy rozděl stejně: sdílené pomůcky do vlastního modulu, testovací
   třídy podle oblasti do souborů `test_<oblast>.py`.
1. Dlouhý text (nápověda, manuál) patří do dokumentace nebo datového
   souboru, ne do programu.
1. Po rozdělení spusť lintery a testy projektu. Chování se nemění.

## Výjimky schvaluje jen uživatel

Výjimky jsou v souboru `modularita-vyjimky.txt` v kořeni projektu, jedna
na řádek:

```text
# glob  limit  # důvod, kdo a kdy schválil
roles/x/files/api.py  450  # generovaný klient API, schválil uživatel 2026-12-01
```

Slovo `zdroj` místo limitu povoluje zdrojový JavaScript (skill
[typescript](../typescript/SKILL.md)); limit délky pro něj platí dál.

Soubor upravuje **jen uživatel osobně**. Strážce agentovi jeho úpravu
zamítne a změnu příkazem nepustí do konce práce. Když rozdělení nedává
smysl, navrhni uživateli výjimku i s důvodem a nech ho, ať ji zapíše sám.

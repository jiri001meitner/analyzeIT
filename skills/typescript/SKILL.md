---
name: typescript
description: "Vlastní kód pro prohlížeč i Node je v TypeScriptu; soubory `.js`, `.mjs`, `.cjs` a `.jsx` smí vzniknout jen při sestavení (ignorované gitem) nebo jako převzatý cizí soubor. Použij, když zakládáš skript nebo klientský kód, převádíš JavaScript na TypeScript, měníš `tsconfig.json`, nebo když strážce hlásí „takový soubor smí vzniknout jen při sestavení“ či „smí vzniknout jen při sestavení (v .gitignore)“."
metadata:
  guard:
    paths:
      - "**/tsconfig*.json"
    generated_only:
      paths:
        - "**/*.js"
        - "**/*.mjs"
        - "**/*.cjs"
        - "**/*.jsx"
        - "**/*.js.j2"
      message: "Napiš ho v TypeScriptu (.ts); JavaScript nech vytvořit sestavením do adresáře ignorovaného gitem."
---

# TypeScript místo JavaScriptu

Pravidlo je v `~/weby/knowledge/standardy/architektura-a-vykon.md` (oddíl
Vykreslování a JavaScript) a platí i pro skripty a nástroje mimo weby. Tento
skill je postup.

## Kde smí být JavaScript

- Výstup sestavení v adresáři, který git ignoruje (`dist/`, `build/`).
  Nepíše se ručně a necommituje se.
- Převzaté cizí soubory (`vendor/`, `node_modules/`, minifikované knihovny;
  seznam `exclude` ve skillu `modularita`).

- Soubor, který uživatel **osobně** schválil v `modularita-vyjimky.txt`
  slovem `zdroj` (např. zmrazená kopie původního webu). Agent výjimku jen
  navrhne, soubor výjimek mu strážce nedovolí změnit:

  ```text
  # glob  zdroj  # důvod, kdo a kdy schválil
  site.js  zdroj  # zmrazená reference, schválil uživatel 2026-12-24
  ```

Nic jiného. Umí-li nástroj číst konfiguraci jen v `.js`, navrhni uživateli
postup, soubor nezakládej.

## Skript pro Node

Node spouští `.ts` přímo, bez sestavení: `node scripts/x.ts`. Platí to
v každém projektu na Node pro skripty, testy i server v kontejneru
(`CMD ["node", "src/server.ts"]`). Ke spouštění `.ts` nepoužívej `ts-node`,
`tsx` ani překlad do `dist/`; najdeš-li je, navrhni převod. Proto:

- jen odstranitelný zápis (`erasableSyntaxOnly`): žádné `enum`,
  `namespace` ani parametry konstruktoru s modifikátorem,
- importy s příponou `./modul.ts`, typy přes `import type`,
- projekt je ES modul (`"type": "module"`), `import.meta.dirname` místo
  `__dirname`, `import.meta.main` místo `require.main === module`,
- v `tsconfig.json`: `module: nodenext`, `erasableSyntaxOnly`,
  `verbatimModuleSyntax`, `allowImportingTsExtensions`, `noEmit`,
- v compose `init: true`: node jako PID 1 bez vlastní obsluhy ignoruje
  `SIGTERM` a zastavení kontejneru trvá 10 s,
- balíky bez vlastních typů: `@types/…`, jinak malé rozhraní jen s tím, co se
  používá. Nikdy `any` ani `@ts-ignore`.

## Kód pro prohlížeč

Prohlížeč `.ts` nespustí. V projektu s Astrem nebo esbuildem ho přeloží
sestavení. Kde sestavení není, přeloží ho `tsc` (z každého `.ts` jeden `.js`)
na stroji, odkud se nasazuje, nikdy na cílovém serveru.

## Kontrola typů

- `strict` a `noUncheckedIndexedAccess`; kontrola (`tsc --noEmit`,
  `astro check`) je v ověření projektu a v jeho CI nebo pre-commit hooku.
- Projekt bez vlastního `package.json` používá sdílený nástroj
  `scripts/typescript/` z linuxadm (`nastroje = ["typescript"]`
  v `projekty.toml`): `tsc.sh` je překladač v zamčené verzi,
  `kontrola.sh` ověří každý `tsconfig.json`, který rozšiřuje
  `tsconfig.zaklad.json`, a `sestav.sh <tsconfig> <cíl>` přeloží zdroje
  a přepíše jen změněné soubory (časy ostatních zůstanou).
- Role v linuxadm mají zdroje v `roles/<role>/ts/` a překládá je úloha role
  na řídicím stroji. Výstup v `files/` je v `.gitignore`.

## Převod z JavaScriptu

1. Přejmenuj soubor (`git mv x.mjs x.ts`), oprav importy a všechna volání
   (`rg -n 'x\.mjs'` včetně `package.json`, CI, skillů a dokumentace).
1. Doplň typy na hranicích: parametry, návratové hodnoty, data z JSON a API.
   Hodnotu z DOM ověř (`instanceof`), nepřetypovávej ji naslepo.
1. Chování neměň. Chybu, kterou typy odhalí, oprav a uveď zvlášť.
1. Spusť kontrolu typů, testy projektu a převedený skript naostro.

## Co dělá strážce

Zápis `.js`, `.mjs`, `.cjs` a `.jsx` nástrojem zamítne. Soubor vytvořený
příkazem nepustí do konce práce, pokud ho git neignoruje, a pre-commit ho
nepustí do commitu.

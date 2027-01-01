# Katalog skillů — index

Rozcestník postupů. Odpovídá-li zadání položce, načti její `SKILL.md` dřív,
než začneš provádět změny.

- [aktualni-verze/](aktualni-verze/SKILL.md): Zapisuješ nebo měníš verzi
  čehokoli (akce `uses: …@vN`, `requirements*.txt`, image, kolekce, balíky),
  nebo zjistíš zastaralou verzi („Node.js 20 is deprecated“). Vždy nejvyšší
  dostupná verze k dnešku, ověřená u zdroje, ne z paměti; zastaralé se hned
  povýší; ověření `scripts/agent_guard/versions.py` vyžaduje strážce.
- [cekani-na-ci/](cekani-na-ci/SKILL.md): Chystáš `git push` (i do jiného
  projektu, rozvoz strážce) nebo čekáš na výsledek CI. Před pushem kontroly cíle
  (`scripts/check.sh`), push s doslovnou cestou, po pushi
  `gh run watch <id> --exit-status` každého běhu; strážce nepustí konec práce,
  dokud CI neskončí úspěchem („CI commitu … běží“, „… selhalo“). Změna webu
  jde pak hned bez ptaní na test („Změna webu není na testu“).
- [modularita/](modularita/SKILL.md): Píšeš nebo upravuješ soubor programu (kód,
  šablona, CSS, HTML), nebo strážce hlásí „měl … řádků (limit 200“, „Soubor
  přesahuje limit délky“. Soubor programu má nejvýše 200 řádků, delší se rozdělí
  na moduly; platí ve všech projektech kromě převzatých cizích souborů
  (`vendor/`, `node_modules/`). Výjimky v `modularita-vyjimky.txt` zapisuje jen
  uživatel osobně. Vynucuje strážce (`max_lines`) a `.githooks/pre-commit`.
  Sdílený skill, kopie ve všech projektech.
- [povyseni-image-docker/](povyseni-image-docker/SKILL.md): Ptáš se, zda jsou
  image v Dockeru aktuální a zda z nich kontejnery skutečně běží, měníš
  `Dockerfile` nebo `docker-compose*.yml`, povyšuješ Alpine, Node nebo databázi
  (PostgreSQL, MariaDB, Redis), nebo vidíš „běží starší artefakt než v registru“
  či `database files are incompatible with server`. Kontrola tagů
  (`versions.py`) a běžících kontejnerů (`scripts/image_stav.py`), ověřená
  záloha, přechod hlavní verze do nového svazku, porovnání počtů řádků. Sdílený
  skill.
- [typescript/](typescript/SKILL.md): Zakládáš skript nebo klientský kód,
  převádíš JavaScript, měníš `tsconfig.json`, nebo strážce hlásí „takový soubor
  smí vzniknout jen při sestavení“. Vlastní kód je v TypeScriptu; `.js`, `.mjs`,
  `.cjs` a `.jsx` jen jako výstup sestavení ignorovaný gitem nebo převzatý
  soubor. Sdílený skill, kopie ve všech projektech.

---
name: cekani-na-ci
description: "Push do repozitáře, čekání na výsledek CI (GitHub Actions) a nasazení změny webu na test. Použij vždy před `git push` a po něm, i u pushe do jiného projektu (rozvoz strážce, kopie skillů). Strážce nepustí konec práce, dokud CI pushnutého commitu neskončí úspěchem; hlásí „CI pushnutých commitů ještě neskončilo úspěchem“, „CI commitu … běží“, „CI commitu … selhalo“ , „Strážce nepozná, do kterého repozitáře push šel“ nebo „Změna webu není na testu“."
metadata:
  guard:
    commands: ['\bgit\b(?:(?!\bgit\b)[^;&|\n])*?\spush\b']
    ci_after_push:
      settle_seconds: 90
      deploy_paths:
        - "src/**"
        - "public/**"
        - "media-original/**"
        - "brand/fonts/**"
        - "brand/logo/**"
        - "brand/tokens.json"
        - "astro.config.*"
        - "package-lock.json"
        - "scripts/build-*"
        - "scripts/postbuild*"
      message: "sleduj běhy do konce (skill cekani-na-ci)"
---

# Push a čekání na CI

Push není konec práce. Hotovo je, až CI pushnutého commitu skončí úspěchem.
Pravidlo je v `AGENTS.md` („Ověřování podle dopadu změny“), tento skill je
postup a strážce (`scripts/agent_guard`) ho vynucuje.

## 1. Před pushem

- Lokálně projdou kontroly cílového repozitáře. Má-li `scripts/check.sh`,
  spusť ho. U jiného projektu platí jeho pravidla, ne pravidla linuxadm
  (přečti jeho `AGENTS.md`).
- Poslední CI na větvi je zelené. Na červené CI nepushuj nový commit,
  který s opravou nesouvisí: nejdřív oprav selhání.

## 2. Push

- Pushuj tak, aby strážce poznal repozitář: z pracovního adresáře
  repozitáře, přes `cd <cesta> && git push` nebo `git -C <cesta> push`
  s doslovnou cestou. Cestu v proměnné nebo push uvnitř skriptu strážce
  nevystopuje a CI za tebe nepohlídá (ohlásí to hned po pushi).
- Více repozitářů pushuj klidně najednou, každý ale doslovnou cestou.

## 3. Po pushi

Nejdřív zjisti, jestli repozitář CI vůbec má. Strážce to ohlásí hned ve
výsledku pushe („… nemá v commitu … žádný workflow … spouštěný pushem,
CI se nespustí“); pak oddíl 3 končí a uživateli hlas „repozitář nemá CI“.
Workflow jen s `workflow_dispatch`, `workflow_call`, `schedule` nebo
`repository_dispatch` push nespustí, strážce na něj nečeká.

```bash
sha=$(git rev-parse HEAD)
# prázdné nebo jen ruční/plánované workflowy = bez CI
git ls-tree --name-only "$sha" .github/workflows/
gh run list --commit "$sha"            # běhy se objeví do pár desítek sekund
gh run watch <id> --exit-status --interval 60   # každý běh do konce
gh run list --commit "$sha" --json workflowName,conclusion
```

- **Šetři limit GitHub API** (5000 dotazů za hodinu, sdílený všemi
  nástroji a agenty uživatele). `gh run watch` se bez `--interval` ptá
  každé 3 s; pouštěj ho s `--interval 60` a nikdy ne víc souběžně. Na
  více běhů (víc PR, víc repozitářů) čekej jedním dotazem za minutu,
  např. `gh run list --commit "$sha" --json status,conclusion` ve smyčce
  se `sleep 60`. Vzniklo po vyčerpání limitu šesti souběžnými
  `gh run watch` (ImageMagick #9126 až #9128): hodinu nešel žádný dotaz.

- **Vyčerpaný limit** (`API rate limit exceeded`): nezkoušej dotazy znovu,
  čas obnovení ukáže `gh api rate_limit --jq .resources.core.reset`.
  Uživateli ohlas, do kdy CI nejde ověřit, a ověř ho po obnovení jedním
  dotazem.

- Běhy se nemusí objevit hned. Workflow, který se změny netýká (filtr
  `paths`), se nespustí vůbec; repozitář bez běhů po 90 s strážce bere jako
  repozitář bez CI.

- **Varování** v anotacích běhu (`gh run view <id>`, oddíl ANNOTATIONS),
  např. „Node.js 20 is deprecated“, se řeší jako selhání, i když je běh
  `success` (AGENTS.md, kapitola 8, skill `aktualni-verze`). Strážce
  varování zatím nehlídá.

- **`action_required`** u pushe do cizího repozitáře není selhání: běh čeká,
  až ho schválí správce (první příspěvek z forku). Neopravuj nic a nepushuj
  znovu; uživateli ohlas, že CI čeká na schválení, a výsledek zkontroluj,
  až proběhne (skill `prispivani-do-cizich-projektu`, oddíl 3, bod 3).

- **Workflow rozbitý v repozitáři** (stejný závěr i u posledních nejméně
  5 dokončených běhů jiných commitů, např. upstream „Auto approve Dependabot
  PRs“ se `startup_failure` u každého PR) není selhání tvého commitu: oprava
  ani push nic nezmění. Strážce ho neblokuje; uživateli ho ohlas jako fakt.

- **Selhání v přípravě runneru** cizího repozitáře (krok instalace,
  setup, checkout; např. apt `403 Forbidden` z `packages.microsoft.com`
  u CodeQL v ImageMagick #9128) není selhání tvého commitu. Máš-li
  k repozitáři právo zápisu, spusť běh znovu (`gh run rerun <id> --failed`).
  Bez něj (`gh run rerun` hlásí „cannot be rerun“) ho spustí jen správce:
  prázdný commit kvůli novému běhu nepushuj, uživateli to ohlas. Strážce
  ho v tom případě neblokuje.

- **Selhání** oprav, commitni a pushni znovu, pak sleduj nový commit.
  Logy čti filtrem (`skills/cteni-logu-bez-tajemstvi`).

- Uživateli hlas výsledek CI (který workflow, `success`/`failure`), ne jen
  „pushnuto“.

## 4. Web: po pushi hned na test

Platí pro web s vydáními na serveru (`scripts/nasadit.sh`
a `scripts/vydat.sh`).

- Každou pushnutou změnu webu nasaď **hned po pushi** na test, bez ptaní:
  `scripts/nasadit.sh`. Na CI ani na ostatní testy nečekej (rozhodl uživatel
  2027-01-01): hned mu napiš, že je verze na testu, ať ji zkouší souběžně
  s tebou. Před pushem stačí, že se web sestaví a projdou rychlé kontroly
  změny; zbytek povinných testů pusť až potom, co jde, přímo proti testu.
  Selže-li něco, oprav to, pushni a nasaď znovu. Verze, kterou jsi otestoval a o
  které uživateli píšeš, musí být na testu, jinak ji nemá kde zkontrolovat
  a práce není hotová. „Zatím nenasazovat“ znamená ostrý web.
- `scripts/nasadit.sh` nejdřív sestaví, nahraje a přepne test a až pak pustí
  povinné kontroly. Vydání, které jimi prošlo, dostane odkaz `test-overeny`
  a jen takové přepne `scripts/vydat.sh` na ostrý web. Hlášku „NA TESTU“
  předej uživateli hned, nečekej na konec skriptu.
- `scripts/nasadit.sh` po přepnutí testu ověří i mezipaměť a blikání obrázků
  (`spust_mezipamet.sh`, skill `web-uprava`, oddíl 4). Selže-li, oprava patří
  do sestavení nebo role Caddy, ne do kontroly.
- Uživateli napiš adresu testu a co si na ní má prohlédnout.
- Ostrý web se jen přepne na vydání z testu (`scripts/vydat.sh`), nic se
  nesestavuje, a to jen na pokyn uživatele, po zeleném CI a všech povinných
  testech. Ptej se na to, až když je
  verze na testu.

Vzniklo na galerie.meitner.cz: agent verzi ověřil místně, nabídl vydání na
ostrý web a na testu přitom byla stará.

## 5. Co dělá strážce

Po úspěšném `git push` si zapíše repozitář a pushnutý commit (`HEAD`).
Při konci práce se zeptá `gh run list --commit <sha>`. Konec zablokuje,
když běh ještě běží, selhal, stav nejde zjistit (např. `gh` není
přihlášené), nebo když se CI do 90 s od pushe nespustilo. Běh ve stavu
`action_required` (čeká na schválení správcem), workflow, který stejně
selhává i u jiných commitů (`gh run list --workflow <id>`), ani běh selhaný
jen v přípravě runneru bez práva zápisu k repozitáři konec
neblokuje. Commit bez workflow v `.github/workflows` nehlídá vůbec. Nový
push téhož repozitáře nahradí sledovaný commit. Při vyčerpaném limitu
GitHub API konec neblokuje: push nechá v evidenci a uživateli ohlásí, že
CI je třeba ověřit po obnovení limitu. Po třech zablokováních za sebou
agenta pustí a uživateli zobrazí, co chybí. Počítadlo vynuluje jen
úprava souboru nebo push; dotazy na stav (`gh run list`) mezi pokusy ne.
Sledují se jen repozitáře s remote na GitHubu.

Nezávisle na CI zjistí ze serveru, které vydání je na testu. Chybí-li tam
pushnutá změna souborů webu (`deploy_paths`), konec zablokuje hláškou „Změna
webu není na testu“. Dokumentace, skilly ani strážce nasazení nevyžadují.
Web bez funkce `cil_odkazu` v `scripts/nasazeni-spolecne.sh` nehlídá, pravidlo
pro něj ale platí také.

Push strážce pozná jako podpříkaz gitu. U příkazu s víc než 32 voláními
gitu (např. skript v heredocu pro `bash`) push předpokládá a zapíše
`HEAD`; když se nic nepushnulo, CI se do 90 s nespustí a strážce repozitář
vezme jako bez CI.

# Strážce skillů (`agent_guard`)

Skilly a pravidla v `AGENTS.md` fungují, jen když je agent opravdu použije.
Text pokynu to nezaručí. Strážce to vynutí na úrovni prostředí:

1. **Skill před akcí.** Úprava souboru nebo příkaz, který odpovídá spouštěči
   skillu, se zamítne, dokud agent v této session `SKILL.md` nenačetl.
   Zhuštění kontextu stav vynuluje: obsah skillu už v kontextu není, takže
   ho agent musí načíst znovu.
1. **Ověření před koncem.** Po úpravě souborů, ke kterým skill předepisuje
   ověření, nejde práci ukončit, dokud ověření úspěšně neproběhne.
1. **Cizí repozitáře.** Commit, push, PR nebo komentář do repozitáře, jehož
   vzdálený repozitář nepatří vlastníkům z `own_owners`, vyžaduje skill
   `prispivani-do-cizich-projektu`. Odesílaný text nesmí obsahovat zakázané
   vzory a odeslání ven musí schválit uživatel.
1. **Nejvyšší dostupné verze.** Po úpravě workflowu nebo `requirements*.txt`
   nejde práci ukončit bez úspěšného `versions.py` (skill `aktualni-verze`,
   běžné ověření `verify`).
1. **CI po pushi.** Po `git push` nejde práci ukončit, dokud CI pushnutého
   commitu neskončí úspěchem (skill `cekani-na-ci`, klíč `ci_after_push`).
   Nemá-li commit workflow v `.github/workflows`, strážce to agentovi ohlásí
   hned ve výsledku pushe, aby na CI nečekal.
1. **Modularita.** Soubor programu má nejvýše 200 řádků (skill `modularita`,
   klíč `max_lines`). Zápis, po kterém by soubor limit překročil a nebyl
   menší než předtím, se zamítne; upravený soubor nad limitem (i příkazem
   v shellu) nepustí konec práce. Výjimky smí zapsat jen uživatel osobně
   (`modularita-vyjimky.txt`); úpravu tohoto souboru agentem strážce zamítne.
   Stejnou kontrolu dělá `.githooks/pre-commit` pro soubory v commitu
   (`guard_max_lines.py`).
1. **TypeScript.** Soubory `.js`, `.mjs`, `.cjs` a `.jsx` smí vzniknout jen při
   sestavení (skill `typescript`, klíč `generated_only`). Zápis nástrojem se
   zamítne; soubor vytvořený příkazem, který git neignoruje a který není
   převzatý (`exclude` pravidla `max_lines`), nepustí konec práce ani commit.
   Výjimku zapíše jen uživatel do `modularita-vyjimky.txt` jako
   `<glob> zdroj # důvod`.
1. **Tajemství natvrdo.** Čtení souboru s heslem, tokenem nebo klíčem
   (v shellu `cat`, `head`, `grep`…, u Claude Code i nástroj Read) se
   zamítne předem, protože výpis by ho prozradil modelu; projde jen rourou
   přes `bezpecny_log.sh`. Upravený soubor s tajemstvím, který git
   neignoruje, nepustí konec práce ani commit (`guard_checks_secrets.py`,
   rozpoznání `guard_secrets.py`). Hlášení uvádí řádek a název, nikdy
   hodnotu. Nevidí čtení interpretem, přes ssh, z historie gitu ani
   `grep -r` adresáře; testy, `.example` a `.env.ci` se nekontrolují.
1. **Úklid po testech.** Na konci práce strážce vypíše opuštěné procesy
   testů (prohlížeč bez okna nebo testovací server, jehož rodič zanikl
   a převzal ho init či `systemd --user`) a nepustí konec, dokud je agent
   neukončí (`guard_orphans.py`). Test, který je nechal, se opraví, aby
   uklidil i při přerušení.

Strážce nic nerozhoduje „podle uvážení“. Pravidla jsou v blocích
`metadata.guard` ve frontmatteru skillů a jejich dodržení se dá otestovat.

## Blok `metadata.guard` ve `SKILL.md`

Povinný v každém skillu, i prázdný (`guard: {}` pod `metadata:`), aby se při
psaní skillu spouštěče vždy promyslely.

Skilly načítají nativně i nástroje (Claude Code, Codex, Gemini/agy) přes
symlinky `.claude/skills` a `.agents/skills`. Frontmatter proto musí odpovídat
[specifikaci Agent Skills](https://agentskills.io/specification): platný YAML
(popis s dvojtečkou a mezerou dej do uvozovek) a na nejvyšší úrovni jen `name`,
`description`,
`license`, `compatibility`, `metadata` a `allowed-tools`. Validátor
`skills-ref` jiná pole odmítá, proto je blok strážce pod `metadata`. Strážce
`guard` na nejvyšší úrovni odmítne jako chybu konfigurace.

```yaml
metadata:
  guard:
    paths:                       # úprava souboru vyžaduje načtení skillu
      - "roles/*/templates/**/Caddyfile*.j2"     # glob relativně ke kořeni
      - {glob: "inventory/**/*.yml", contains: "caddy_extra_config"}
      - "~/docker/icinga/**"                       # mimo repozitář
    commands:                    # regexy na příkaz v shellu
      - '\bansible-playbook\b'
    requires:                    # soubory, které se musí přečíst se skillem
      - "~/weby/knowledge/standardy/zakladni-pravidla.md"
    verify:                      # po úpravě souborů z paths musí proběhnout
      - paths: ["roles/*/templates/**/Caddyfile*.j2"]
        commands: ['check_caddy_format\.py']   # úspěšný příkaz (stačí jeden)
        reads: ["**/*.png"]                    # nebo přečtení souboru
        message: "spusť check_caddy_format.py"
    foreign_repos:               # jen skill pro přispívání do cizích projektů
      own_owners: [jiri001meitner]
      forbid: ['Co-Authored-By:\s*Claude']     # regexy, bez ohledu na velikost
      # push, PR i komentář schválí uživatel
      confirm: true
    ci_after_push:               # jen skill cekani-na-ci
      settle_seconds: 90                       # bez běhů do té doby: bez CI
      deploy_paths: ["src/**"]                 # změna musí být i na testu
      message: "sleduj běhy do konce"
    max_lines:                   # jen skill modularita: limit délky souborů
      limit: 200
      paths: ["**/*.py"]                       # na které soubory se vztahuje
      exclude: ["**/vendor/**"]                # převzaté cizí soubory
      exceptions: "modularita-vyjimky.txt"     # výjimky zapisuje jen uživatel
      message: "navrhni výjimku uživateli"
    generated_only:              # jen skill typescript: jen výstup sestavení
      paths: ["**/*.js"]
      message: "napiš ho v TypeScriptu"
    revision:                    # lhůty revize pravidel (mapa, nebo seznam map)
      - file: "~/weby/knowledge/standardy/INDEX.md"
        pattern: 'Revize nejpozději: (\d{4}-\d{2}-\d{2})'   # skupina = datum
        message: "postup revize"
    isolate:                     # náročný příkaz jen přes obal s limity
      commands: ['(?:^|[;&|(]\s*)magick\b']   # regexy na příkaz
      # obal, který musí příkaz spouštět
      wrapper: 'skills/izolovane-testy/scripts/izolovane\.sh'
      message: "proč a jak"
```

`requires` doplní spouštěče skillu o povinné soubory: akce pod skillem
projde, až když agent od posledního zhuštění kontextu načetl skill a přečetl
i každý uvedený soubor (nástrojem Read nebo `cat`/`sed`/`head`, i přes
symlink). Slouží pro závazná pravidla, která leží mimo skill, např. sdílené
standardy webů v `knowledge/weby/standardy/`. Neexistující soubor je chyba
konfigurace.

`revision` (jedna lhůta nebo seznam) zastaví akce pod skillem, když datum
zachycené regexem `pattern` v souboru `file` už uplynulo (nebo chybí či je
neplatné), a ukáže `message` s postupem revize. Kontroluje se až po načtení
skillu a povinných souborů. Slouží pro pravidla, která popisují měnící se stav
světa (např. podporu funkcí v prohlížečích, skill `revize-standardu-webu`).
Neexistující soubor je chyba konfigurace.

`isolate` zamítne příkaz, který odpovídá `commands` a nespouští ho `wrapper`,
i když agent skill načetl. Slouží k vynucení limitů u příkazů, které mohou
vyčerpat paměť nebo disk (skill `izolovane-testy`). Obal se počítá jen na
začátku příkazu, ne v `echo`, komentáři, přiřazení ani v textu datového
heredocu. Začátek příkazu (`guard_command_position.py`) je týž pro obal i pro
náročný příkaz: za oddělovačem, `then`/`do`/`else`, `-exec` a prefixy `sudo`,
`env`, `nice`, `timeout`, `time`, `ionice`, `xargs`, `parallel`, `systemd-run`,
`bash` a dalšími i s jejich přepínači (`sudo -u x`, `nice -n 19`, `xargs -I{}`),
za přiřazeními proměnných a cestou (`"$ROOT"/`, `$(pwd)/`). Vzor ve skillu
`izolovane-testy` začíná právě tímto výrazem (hlídá
`tests/test_repo_isolate.py`). Neověřuje se, že náročný příkaz běží právě pod
obalem: `izolovane.sh -- true; magick …` projde.

`commands` se hledají i v textu heredoců, takže zamítnutí platí i pro soubor
zapisovaný heredocem nebo zprávu commitu, kde řádek začíná slovem jako `convert`
nebo `compare` (i odsazený, za `(`, `|`, `{`). Takový text zapiš nástrojem pro
zápis souborů a commit předej přes `git commit -F <soubor>`. Vzor pozná
i `sh -c '…'`, zpětné apostrofy, jméno v uvozovkách a názvy binárek distribucí
(`magick-im7.q16`); `command -v magick` nic nespouští a projde. Vzor nepozná
volání přes proměnnou (`M=magick; $M`), interpret (`subprocess.run`) ani
rozložené jméno (`ma"gick"`).

Úprava souboru v `skills/<nazev>/` (skripty skillu), i přes symlink, vyžaduje
načtení `skills/<nazev>/SKILL.md` automaticky. Přečtení jiného souboru ze
složky skillu (např. `references/`) se za načtení skillu nepočítá.

`ci_after_push` sleduje úspěšné `git push` v repozitářích s remote na GitHubu:
zapíše si kořen repozitáře a `HEAD` (cestu bere z pracovního adresáře, `cd`
a `git -C`). Při `Stop` se pro každý sledovaný commit zeptá
`gh run list --commit <sha>` a konec zablokuje, když běh běží, selhal, stav
nejde zjistit, nebo se CI do `settle_seconds` od pushe nespustilo. Commit, který
nemá v `.github/workflows` workflow spouštěný pushem, CI spustit nemůže, takže
na něj nečeká. Za spouštěný pushem se nepočítá workflow jen se spouštěči
`workflow_dispatch`, `workflow_call`, `schedule` a `repository_dispatch`
(`guard_ci_workflows.py`). Hotové commity z evidence vyřadí, nový push téhož
repozitáře nahradí starý. Neblokuje běh, který selhal jen v přípravě runneru
(první selhaný krok každé selhané úlohy je instalace, setup, checkout, stažení
nebo cache), když uživatel nemá k repozitáři právo zápisu
(`gh repo view --json viewerPermission`) a běh tedy nemůže spustit znovu
(`guard_ci_infra.py`). Commit vyřadí z evidence a uživateli to ohlásí. S právem
zápisu blokuje dál: agent má běh spustit znovu (`gh run rerun --failed`). Push
s cestou v proměnné nebo ve skriptu nevystopuje a hned to agentovi ohlásí.

`deploy_paths` (v `ci_after_push`) hlídá, že pushnutá změna webu je na testu
(`guard_deploy.py`). Platí pro repozitář, který má `scripts/nasadit.sh`
a v `scripts/nasazeni-spolecne.sh` funkci `cil_odkazu`. Po zeleném CI (nebo
hned, když CI není) se při `Stop` zeptá serveru, na které vydání
`<čas>-<commit>` míří odkaz `test`. Konec zablokuje, když tam pushnutý commit
není a liší se od nasazeného v souborech z `deploy_paths`, nebo když to nejde
zjistit. Ostatní weby (`kovarstvikucera.cz`) nehlídá.

`contains` se vyhodnocuje proti současnému obsahu souboru i proti novému textu
úpravy. Globy používají `**` pro libovolný počet adresářů
(`PurePath.full_match`).

## Jak strážce pozná, co agent udělal

- čtení souboru (Read, nebo `cat`/`sed`/`head` na `skills/*/SKILL.md`), i přes
  symlink `.claude/skills` či `.agents/skills` (porovnává se skutečná cesta):
  skill je načtený
- úspěšné nativní načtení nástrojem `Skill` (`PostToolUse`, jen skill projektu):
  skill je načtený
- úprava nástrojem (Edit, Write, MultiEdit, NotebookEdit): soubor upravený
- příkaz v shellu: před a po běhu se porovná `git status` projektu; změněné
  soubory se počítají jako upravené a agent dostane zpětnou vazbu, pokud spadají
  pod nenačtený skill
- úspěšný příkaz odpovídající `verify.commands`: ověření proběhlo (neúspěšný se
  nepočítá)
- úspěšný `git push` (je-li skill s `ci_after_push`): repozitář a pushnutý
  commit; při konci práce se ověří jeho CI
- zhuštění kontextu: načtené skilly se vynulují

Spouštěče příkazů (`commands`) a náročné příkazy pravidla `isolate` se
hledají v celém příkazu, i v textu heredoců. Rozbor shellu nepozná všechno
(víceřádkové `( … ) | bash`, pokračování `\`, alias gitu s `!sh`,
předefinovaná funkce `cat`, skript zapsaný a spuštěný v jednom příkazu),
a chyba by tu znamenala obejití skillu; falešný poplach jen zdrží.

Ověření (`verify.commands`), čtení `SKILL.md` příkazem, obal `isolate`
a evidence pushe se hledají v příkazu bez těla heredoců, které jsou podle
rozboru jen data (`guard_heredoc.py`): heredoc pro `cat`, `tee`, `git`
a `gh`, text `$(cat <<EOF …)` jako argument `git` nebo `gh`, bez roury,
`<(`/`>(` a zpětných apostrofů na řádku. `<<` v uvozovkách, komentáři
a `$((…))` není heredoc; oddělovač je celé slovo. Zapsaný příkaz ověření tak
nic neověří.

Evidence pushe kvůli CI bere `push` jen jako podpříkaz gitu
(`guard_git_words.py`): `git -C "$(…)" push`, `git $OPTS push`, `git 2>&1 push`,
`` `git push` ``, `` git -C `pwd` push ``, `bash -c 'git push'`, `\git push`, ne
`git stash push`. Push ze skriptu, který příkaz zapíše heredocem a pak spustí,
se záměrně neeviduje: text heredocu jako `git push` v poznámce by jinak spouštěl
čekání na CI, které nepřijde (a toto omezení zná i skill `cekani-na-ci`, oddíl
2). Rozbor jde po slovech bez zpětného vracení a rekurze; nad 32 voláními gitu
v jednom příkazu nebo nad 24 slovy před podpříkazem se push předpokládá
(bezpečný směr: nanejvýš zbytečné čekání na CI). Kontrola akcí do cizích
repozitářů a spouštěč skillu `cekani-na-ci` zůstávají záměrně volné.

Vzory spouštěčů se pouštějí na každý příkaz, proto nesmí být kvadratické:
místo `git[^;]*?push` temperovaný token `git(?:(?!git)[^;])*?push`, místo
`\S*/` segmenty cesty `(?:[^\s/;&|(]*/)*`; slova a segmenty nesmí
obsahovat znaky, kterými začíná další příkaz. Hlídá to
`tests/test_guard_regex_speed.py` nad všemi skilly repozitáře, rozborem
heredoců a gitu i obalem `isolate`. Rozvoz kopíruje i tento test, takže
selže i na pomalém spouštěči vlastního skillu cílového projektu.

Stav je pro každou session a každého subagenta zvlášť
v `${XDG_STATE_HOME:-~/.local/state}/agent-guard/` a po 14 dnech se maže.

Zablokování konce práce má strop: po třech po sobě jdoucích pokusech
strážce agenta pustí a uživateli zobrazí, které ověření chybí. Bez stropu by
se agent zacyklil, kdyby ověření nešlo provést (např. nedostupný host).
Počítadlo vynuluje jen úprava souboru, příkaz, který změnil soubory projektu,
nebo `git push`. Příkaz, který jen čte nebo se ptá na stav (`gh run list`),
ho nechá; jinak by agent, který mezi pokusy ověřuje, že selhání opravit nejde,
strop nikdy nedosáhl.

## Napojení na agenty

Jádro (`Guard` v `guard_session.py`) je jedno pro všechny agenty. Agenti se liší
jen formátem hooků: adaptér `guard_agent_<agent>.py` (seznam
v `guard_agents.py`) převede událost agenta na normalizovanou `Event`
(`pre_edit`, `pre_bash`, `post_read`, `post_bash`, `bash_failed`,
`bash_pending`, `compacted`, `stop`…) a rozhodnutí jádra zpět do formátu agenta.
Adaptér neobsahuje žádnou politiku, takže se strážce v jednotlivých agentech
nemůže chovat jinak. `tests/test_agents.py` posílá stejné scénáře ve formátu
každého agenta a vyžaduje stejný výsledek; nový adaptér bez testů shody test
odmítne.

- Claude Code
  - Hooky: `.claude/settings.json`
  - Volání: `guard.py claude`
  - Poznámky: `PreToolUse`, `PostToolUse`, `PostToolUseFailure`, `SessionStart`
    (compact), `Stop`
- Codex CLI
  - Hooky: `.codex/hooks.json`
  - Volání: `guard.py codex`
  - Poznámky: úpravy jdou přes `apply_patch` (cesty z patche), skilly čte
    shellem; exit kód příkazu není v `PostToolUse`, adaptér ho čte z konce
    transcriptu; obrázky otevřené přes `view_image` (i uvnitř `exec`) hook
    nevolají, adaptér je při každém hooku bere z položek `ImageView`
    v transcriptu jako čtení (ověření `reads`), každé jen jednou; `ask` Codex
    nepodporuje, strážce místo něj zamítne s prosbou o souhlas uživatele;
    projektové hooky je třeba v Codexu jednou schválit (`/hooks`), po změně
    souboru znovu
- Antigravity (`agy`)
  - Hooky: `.agents/hooks.json`
  - Volání: `guard.py antigravity`
  - Poznámky: nástroje `read_file`, `edit_file`, `write_file`, `run_command`
    (parametr `Path`; názvy z dokumentace IDE `view_file`, `*_file_content` se
    přijímají také); `PostToolUse` neumí předat zprávu modelu, jádro ji odloží
    a předá v `PreInvocation`; exit kód příkazu `PostToolUse` nenese (`error` je
    prázdné i při selhání) a do transcriptu ho agy zapíše až po hooku, proto se
    výsledek dořeší při dalším hooku (`bash_pending`); opakovaný `Stop` pozná
    podle `executionNum` (`continuationActive` je vždy `false`); událost
    zhuštění kontextu agy nemá, takže se načtené skilly po zhuštění nevynulují
- Copilot CLI
  - Hooky: `.github/hooks/agent-guard.json`
  - Volání: `guard.py copilot <událost>`
  - Poznámky: payload neobsahuje název události, předává ho příkaz; `preToolUse`
    nemá kanál pro zprávu o vnitřní chybě
- Orchestrátor (lokální agenti, Ollama)
  - Hooky: `.orchestrator-hooks.json`
  - Volání: `guard.py orchestrator`
  - Poznámky: orchestrátor (`~/bin/orchestrator_go`) volá strážce sám před a po
    svých nástrojích (`read_file`, `write_file`, `edit_file`, `delete_file`,
    `execute_command`), `stop` na konci smyčky nástrojů a `compacted` při ořezu
    kontextu; `ask` neumí, zamítne; externí agenty (Claude Code, Codex, agy)
    orchestrátor spouští s jejich vlastními hooky

### Souběžní agenti ve stejném stromu

Změny, které příkaz udělal, strážce zjistí porovnáním `git status` před ním
a po něm. Pracuje-li ve stejném stromu souběžně jiný agent, jeho změny by se
přičetly cizímu příkazu (a ten by pak musel ověřovat cizí práci). Každá
session proto zapisuje okna svých akcí do sdíleného deníku
`~/.local/state/agent-guard/activity.json` (záznamy starší 2 h se mažou)
a změněný soubor se přičte (`guard_activity.py`):

1. úpravě nástrojem (`Edit`, `apply_patch`…), která si cestu nárokovala a jejíž
   okno obsahuje čas změny (mtime, nejdřív začátek zjišťující akce);
1. jinak příkazu, jehož okno čas změny obsahuje: přednost mají příkazy, které
   soubor zmiňují (cestou nebo názvem), pak nejužší okno;
1. jinak session, která změnu zjistila (např. úprava v editoru).

Cizí změny strážce ohlásí („udělala souběžně jiná session … nepřičítají se
ti“) a ověření za ně nevyžaduje. Přesně se autor pozná jen u úprav nástrojem;
body 2 a 3 jsou úsudek (souběžné příkazy shellu, které soubor nezmiňují,
rozhodne šířka okna).

Bod 3 by příkazu, který čekal hodiny (např. `cp` s dotazem na přepsání),
přičetl všechny cizí změny z té doby, i když na projekt nesáhl. Proto příkaz,
který začíná `cd` na absolutní cestu mimo projekt, každé další `cd` vede také
mimo něj a kořen projektu (absolutně, přes `~` ani proměnnou) ani název
změněného souboru nezmiňuje, nedostane žádnou změnu v projektu
(`guard_outside.py`, hlášení „nastaly během příkazu, který běžel jen mimo
projekt“).

Soubory s hooky Codexu, Antigravity, Copilotu a orchestrátoru se generují
z adaptérů (`config()`); `rozvoz.py` je zapisuje a `tests/test_repo_skills.py`
hlídá, že se v repozitáři shodují s adaptéry. Hooky volají strážce z kořene gitu
(`git rev-parse --show-toplevel`).

Ověření v reálném běhu (2026-11-29): Codex CLI 0.172 zamítl úpravu pod
nenačteným skillem, po načtení ji pustil a zablokoval konec práce bez
ověření. Antigravity CLI 1.5.19: zamítnutí úpravy pod nenačteným skillem,
uznání načtení přes `read_file`, zpětná vazba po úpravě shellem
v `PreInvocation`, blokace konce bez ověření, neuznání selhaného ověření
(exit kód z transcriptu) a strop blokací. Formáty v `tests/test_agents.py`
odpovídají zachyceným událostem. Copilot CLI na stanici není, adaptér je jen
podle dokumentace a živě neověřený. Copilot podle dokumentace čte
i `.claude/settings.json`, takže může strážce volat dvakrát; jádro je vůči
tomu odolné (rozhodnutí je stejné), jen se dřív vyčerpá strop blokací konce.

Při vnitřní chybě (např. neplatný blok `guard`) strážce akci propustí
a uživateli zobrazí `agent-guard nefunguje…`. Kdyby v takové situaci
blokoval, agent by nemohl pracovat ani chybu opravit.

## Omezení

- Změny z shellu se poznají jen v rámci gitu projektu. Soubory mimo
  repozitář hlídá jen Edit/Write.
- Spouštěč příkazu je regex na text příkazu. Příkaz skrytý ve skriptu
  nebo v proměnné ho mine.
- Ověření typu `reads` dokládá, že agent soubor otevřel, ne že ho opravdu
  prohlédl.

## Testy a kontrola kódu

```bash
scripts/agent_guard/check.sh   # ruff, mypy --strict, pylint 10/10, unit testy
```

`check.sh` pouští nástroje v izolovaném prostředí (`~/.cache/agent-guard/`)
s pevnými verzemi z `requirements-dev.txt`. Pravidla ruffu (`ruff.toml`) jsou
společný základ všech projektů (`ruff_zaklad.toml`) a navíc pravidla
nejpřísnějšího cíle rozvozu (docker-compose-apt-repo), aby kopie prošly CI všech
cílů; `ruff.toml` se do cílů nekopíruje. `ruff_zaklad.toml` se rozváží: každá
konfigurace ruff projektu (`ruff.toml`, `.ruff.toml`, `pyproject.toml`) ho
převezme přes `extend` a smí jen přidat pravidla a nastavit povolené klíče
(skill `zakladani-repozitare`, oddíl 3). Že to tak je, kontroluje
`guard_ruff_config.py` v `check.sh` projektu i v `rozvoz.py --check`; každý
`noqa` musí mít řádek v registru `ruff-vyjimky.txt`, který upravuje jen uživatel
(`guard_ruff_noqa.py`). Ruff běží ve verzi z `requirements-dev.txt` i v kontrole
projektu (`guard_tools.pinned`), ne v systémové. Strážce potřebuje Python 3.13
(`PurePath.full_match`).

Testy jsou psané pro `unittest` (`self.assert…`), ne holým `assert`:
Python s `-O` holé asserty vypustí a test pak nic neověří (ruff `S101`).
Spustí je `python3 -m unittest discover -s tests` i pytest. Testy nespouštějí
shell: změnu souborů, kterou by udělal příkaz, provede test sám mezi hookem
před příkazem a po něm.

Každý soubor má nejvýše 200 řádků (skill `modularita`). Moduly:

- `guard.py`: vstupní bod hooků (`run`, `main`)
- `guard_rules.py`, `guard_frontmatter.py`, `guard_config.py`: datové typy
  pravidel, frontmatter, načtení `metadata.guard`
- `guard_paths.py`, `guard_state.py`: cesty a globy, stav sessions
- `guard_core.py`, `guard_session.py`: základ jádra (načtené skilly) a události
  session
- `guard_checks_*.py`, `guard_command_position.py`: kontroly: cizí repozitáře
  a `isolate` (začátek příkazu), CI, `verify`, `max_lines`,
  `generated_only`, přiřazení změn
  (`activity`)
- `guard_activity.py`: sdílený deník aktivity sessions (přiřazení změn autorovi)
- `guard_outside.py`: příkaz, který běží jen mimo projekt (cizí změny mu
  nepatří)
- `guard_events.py`: normalizované události → volání jádra
- `guard_agent_types.py`, `guard_agent_*.py`, `guard_agents.py`: typy událostí,
  adaptéry agentů, jejich seznam
- `guard_git.py`, `guard_git_words.py`, `guard_ci_status.py`,
  `guard_outgoing.py`: git a spouštění programů, stav CI, odchozí akce
- `guard_deploy.py`: je pushnutá změna webu na testu
- `guard_orphans.py`: opuštěné procesy testů na konci práce
- `guard_max_lines.py`: kontrola délky a druhu souborů z příkazové řádky
  (pre-commit)
- `guard_project_check.py`, `guard_markdown.py`: společný základ
  `scripts/check.sh` projektů: lintery změněných souborů, limit délky a mdl nad
  `skills/*/SKILL.md` bez YAML hlavičky (styl z `.mdlrc`, jinak `.mdl_style.rb`;
  kopie sdílených skillů jen v linuxadm)
- `guard_ruff_config.py`, `ruff_zaklad.toml`: společný základ pravidel ruff
  a kontrola, že ho konfigurace projektu (i vnořené) přebírají, neoslabují
  a nevracejí pravidla, která základ vypíná
- `guard_ruff_noqa.py`: každý `noqa` s kódem a se schváleným řádkem
  v `ruff-vyjimky.txt`
- `guard_tools.py`: izolované prostředí s nástroji v pevných verzích (`pinned`)
- `vnejsi_web.py`: stahování v linuxadm (`fetch`: jen HTTPS a HTTP na loopback,
  bez přesměrování z venku na loopback, tajné hlavičky jen na původní adresu);
  rozváží se jen s nástrojem `akademicke_prace`
- `guard_shared.py`: seznam sdílených skillů pro rozvoz i kontroly, poznání
  kanonického repozitáře
- `rozvoz.py`, `rozvoz_source.py`, `rozvoz_sync.py`, `rozvoz_hooks.py`,
  `rozvoz_index.py`, `projekty.py`: rozvoz do cílů a evidence projektů (jen
  linuxadm)

Programy (git, gh) strážce spouští `run_tool` v `guard_git.py`: seznam
argumentů, bez shellu, program z `PATH`. Výjimku z linteru strážce nemá;
`S603` vypíná společný základ (`ruff_zaklad.toml`, rozhodl uživatel
16\. 12. 2026).

- `tests/test_guard_*.py`
  - Co testuje: jádro a adaptér Claude Code na umělých skillech (podle oblasti)
  - Shodný všude: ano
- `tests/test_agents.py`
  - Co testuje: shoda adaptérů: stejné scénáře ve formátu všech agentů
  - Shodný všude: ano
- `tests/test_repo_skills.py`
  - Co testuje: skilly repozitáře: blok guard, frontmatter podle specifikace,
    symlinky, hooky v `.claude/settings.json` a soubory s hooky ostatních agentů
  - Shodný všude: ano
- `tests/test_repo_triggers.py`
  - Co testuje: spouštěče konkrétních skillů repozitáře
  - Shodný všude: ne (volitelný)
- `tests/test_guard_ruff_config.py`
  - Co testuje: kontrola konfigurace ruff proti základu
  - Shodný všude: ano
- `tests/test_guard_ruff_noqa.py`
  - Co testuje: `noqa` jen s kódem a schváleným řádkem registru
  - Shodný všude: ano
- `tests/test_vnejsi_web.py`
  - Co testuje: stahování jen HTTPS a z loopbacku, odmítnutí přesměrování na
    loopback, tajné hlavičky jen na původní adresu
  - Shodný všude: ano
- `tests/test_versions.py`
  - Co testuje: kontrola verzí (`versions.py`) s podvrženými zdroji
  - Shodný všude: ano
- `tests/test_versions_images.py`
  - Co testuje: tagy image: výběr nejnovějšího, hledání v souborech, digest
    z registru
  - Shodný všude: ano
- `tests/test_rozvoz.py`
  - Co testuje: rozvoz do cílů
  - Shodný všude: ne (jen linuxadm)
- `tests/test_projekty.py`
  - Co testuje: evidence projektů (`projekty.py`, `projekty.toml`)
  - Shodný všude: ne (jen linuxadm)
- `tests/guard_module.py`, `tests/guard_fixtures.py`, `tests/guard_case.py`,
  `tests/guard_drivers*.py`
  - Co testuje: načtení modulů, přípravky, session a ovladače agentů pro testy
  - Shodný všude: ano

`.githooks/pre-commit` pouští `check.sh` nad obsahem indexu při změně strážce,
skillu, symlinků skillů, hooků agentů (`.claude/settings.json`, `.codex/`,
`.agents/`, `.github/hooks/`) nebo evidence projektů (`projekty.toml`).

## Strážce v dalších repozitářích

Kanonická verze je v `linuxadm/scripts/agent_guard`, stejně jako sdílené
skilly `web-uprava`, `web-zalozeni` a `web-overeni` v `linuxadm/skills/`.
Do ostatních projektů je kopíruje `rozvoz.py`. Cíle bere z evidence
projektů `projekty.toml` v kořeni linuxadm (jediný seznam všech projektů,
modul `projekty.py`); nový projekt se do ní zapíše hned při založení (skill
`zakladani-repozitare`).

Rozváží se jen commitnutý a pushnutý stav (`rozvoz_source.py`): když
`HEAD` není v upstreamu, rozvoz odmítne běžet; necommitnuté změny ve
`scripts/` a `skills/` (třeba rozpracovaná práce jiného agenta) se
nerozvezou, zdrojem je export commitu `HEAD`.

```bash
scripts/agent_guard/rozvoz.py --check   # jen rozdíly, kód 1 při rozdílu
scripts/agent_guard/rozvoz.py           # srovná všechny cíle
scripts/agent_guard/rozvoz.py --only ~/docker/novy   # jen jeden projekt
scripts/agent_guard/rozvoz.py --verify  # kontroly ve všech cílech i bez rozdílů
# navíc celé kontroly cílů (check.sh), jen na pokyn uživatele
scripts/agent_guard/rozvoz.py --cele
```

Webovým projektům (`web = true`) navíc doplní do `.orchestrator-sandbox.json`
cestu `~/weby/knowledge` jen pro čtení (`rozvoz_hooks.orchestrator_sandbox`):
povinné soubory skillů `web-*` leží mimo projekt a lokální agenti
orchestrátoru by je v sandboxu jinak nepřečetli. Ostatní obsah souboru
(vlastní schopnosti projektu) zůstane.

Kromě rozdílů vypíše, co projektu chybí ze základu podle skillu
`zakladani-repozitare` (`AGENTS.md` a symlinky na něj, `SECURITY.md`,
`ARCHITECTURE.md`, `knowledge/INDEX.md`, `skills/INDEX.md`, `.gitignore`,
`.githooks/pre-commit`, zapnutý `core.hooksPath`), a vlastní repozitáře na
stanici, které v evidenci nejsou (hledá v `[hledani]`; klony, zálohy a forky
patří do `[[ignorovat]]` s důvodem). Základ rozvoz nevytváří, obsah těch
souborů je věc projektu; doplní ho agent podle skillu.

Skript zkopíruje strážce a soubory označené „shodný všude“, sdílené skilly
(`aktualni-verze`, `cekani-na-ci` a `modularita` do všech cílů, `web-*` do
webových) a jejich řádky v `skills/INDEX.md`, sdílené nástroje podle pole
`nastroje` v `projekty.toml` (`SHARED_TOOLS` v `rozvoz_sync.py`, např.
`akademicke_prace` do PRAVO; jen kód a testy, skill projektu zůstává), zajistí
symlinky skillů, hooky v `.claude/settings.json` (cizí hooky zachová), soubory
s hooky ostatních agentů (soubor s cizími hooky odmítne přepsat) a krok
v `.githooks/pre-commit` (zastaralý krok nahradí). Soubor strážce, který
v linuxadm už není, v cíli smaže. Po změně cíle (a s `--verify` vždy) testuje
v cíli jen rozvezené soubory: testy strážce a testy sdílených skriptů skillů
(`skills/*/scripts/tests`). Celé kontroly cíle (`scripts/check.sh`, jinak
`npm run build`; u webů úplné ověření s prohlížeči a čtečkou) spustí jen
s `--cele`, a to jen na výslovný pokyn uživatele; cíl bez nich ohlásí. Kontroly
cílů běží souběžně (cíl = vlákno, nejvýše počet CPU) a výstup každého cíle se
vypíše vcelku, až doběhne. Selhání ohlásí a vrátí kód 1, takový cíl se
necommituje. Po commitu a pushi cíle se čeká na výsledek jeho CI (AGENTS.md,
„Ověřování podle dopadu změny“). Změnu strážce nebo sdíleného skillu dělej
v linuxadm a pak spusť rozvoz; kopie neupravuj samostatně. Spouštěče
projektových skillů (`metadata.guard`) rozvoz neřeší.

Podprojekt s vlastním `skills/` uvnitř repozitáře (např. `~/bin/typst_to_pdf`)
kopii nepotřebuje: jeho `.claude/settings.json` volá strážce nadřazeného
repozitáře a kořenem je `CLAUDE_PROJECT_DIR`, tedy adresář podprojektu.
Ostatní agenti `CLAUDE_PROJECT_DIR` nemají, kořenem je pro ně repozitář, ve
kterém strážce leží; skilly podprojektu tam strážce nevynucuje.

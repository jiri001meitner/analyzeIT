---
name: povyseni-image-docker
description: "Kontrola aktuálnosti image v Dockeru a jejich povýšení: bázový image (Alpine, Debian, Node, Go, Python) i databáze (PostgreSQL, MariaDB, Redis) včetně zálohy, přechodu na novou hlavní verzi a návratu. Použij při úpravě `Dockerfile` nebo `docker-compose*.yml`, na otázku „máme nejnovější image?“, „běží nejnovější artefakt?“, při hlášce „běží starší artefakt než v registru“ nebo „tag je zastaralý“ z `image_stav.py`, a u chyb `database files are incompatible with server`, `in 18+, these Docker images are configured to store database data`."
metadata:
  guard:
    paths: ["**/Dockerfile*", "**/*compose*.yml", "**/*compose*.yaml", "**/*compose*.yml.j2"]
---

# Kontrola a povýšení image v Dockeru

Aktuální musí být dvě různé věci: **tag v repozitáři** a **artefakt, ze
kterého kontejner skutečně běží**. Správný tag `latest` nebo `19-alpine`
nic neříká o tom, kdy ho host naposledy stáhl.

## 1. Zjisti stav

```bash
scripts/agent_guard/versions.py                 # tagy v souborech projektu
~/linuxadm/scripts/image_stav.py                # běžící kontejnery, všechny hosty
~/linuxadm/scripts/image_stav.py -l vps.wg      # jen vybraný host
```

- **„tag je zastaralý“**: změna v repozitáři, oddíl 2 nebo 4.
- **„běží starší artefakt než v registru“**: tag je v pořádku, stačí postup
  nasazení projektu (pull a nové kontejnery); `docker compose restart` nový
  image nepoužije.
- **„nedostupný, neověřeno“** (kód 2): o hostu nic nevíme, v hlášení ho
  uveď. Kód 0 = ověřeno vše.

Co nástroje nevidí: místní image sestavené na hostu (zjisti, z jakého
`FROM` a kdy vznikly), image připnuté digestem, nové kódové jméno Debianu
(`trixie`) a zastavené kontejnery.

## 2. Bázový image (Alpine, Debian, Node, Go, Python)

1. Projdi poznámky k vydání každé přeskočené hlavní verze.
1. Změň tag v `Dockerfile`, verzi srovnej i jinde (`.nvmrc`, `engines`,
   `go.mod`, workflowy, komentáře a dokumentace).
1. Sestav image s `--pull` a testy pusť **v tomto image**, ne na stanici.
1. Vydej a nasaď postupem projektu, pak oddíl 5.

## 3. Záloha databáze

Před každou změnou image databáze, i v rámci stejné hlavní verze:

1. Záloha je dump nástrojem databáze (`pg_dump -Fc`,
   `mariadb-dump --single-transaction --routines --events`), ne kopie běžícího
   svazku.
1. **Ověř ji zkušební obnovou** do dočasné databáze a porovnej počty řádků.
   Neověřená záloha se za zálohu nepočítá.
1. Před změnou hlavní verze zastav vše, co do databáze zapisuje, a udělej
   konečnou zálohu až potom.
1. Zapiš si počty řádků ostré databáze, v oddílu 5 se s nimi porovnává.

Má-li projekt zálohovací skript, použij ho (vzor:
`~/docker/vouchers/scripts/db-backup.sh`).

## 4. Povýšení databáze

**Nejdřív ověř, kterou verzi aplikace podporuje** (dokumentace Nextcloudu,
Matoma, Icingy). Je-li podporovaná verze nižší než nejnovější, nepovyšuj
a předlož to uživateli k rozhodnutí.

- **PostgreSQL, stejná hlavní verze:** pull a nový kontejner.
- **PostgreSQL, nová hlavní verze:** server starý datový adresář nenačte.
  Nový svazek pro každou hlavní verzi (`db_pg19`), do něj obnova dumpu.
  Od verze 18 se svazek připojuje na `/var/lib/postgresql`, ne na `…/data`.
  Vzor: `~/docker/vouchers/scripts/db-major-upgrade.sh`.
- **MariaDB, nová hlavní verze:** převádí se na místě, s
  `MARIADB_AUTO_UPGRADE=1`. Zpět to nejde, návrat je jen obnova dumpu do
  prázdného svazku staré verze.
- **Redis:** novější verze starší data načte, naopak ne. Zjisti, zda drží
  jen cache, nebo i trvalá data.

Pasti:

- **Prázdný svazek se tváří jako úspěch.** Databáze nad ním nastartuje,
  aplikace si založí prázdné schéma a vše je `healthy`. Přechod proto musí
  proběhnout dřív, než se spustí nový kontejner databáze.
- **`deploy.sh`, který dělá `git pull`, dál běží ve staré verzi.** Krok
  přidaný týmž commitem se neprovede. Skript se po pullu, který ho změnil,
  musí spustit znovu; pokud to neumí, nasaď nejdřív jeho opravu.
- **Kódy chyb se mění.** PostgreSQL od 18 hlásí porušení `ON DELETE RESTRICT`
  jako `23001`, ne `23503`.
- Starý svazek nemaž. Smaže ho uživatel po ověření provozu.

Pořadí: lokální instance, celá sada testů nad novou verzí, jeden server,
ostatní servery.

## 5. Ověření po nasazení

1. Verze **uvnitř** kontejneru (`postgres --version`, `node --version`).
1. **Počty řádků** proti hodnotám před změnou. Stav `healthy` ani
   odpověď 200 ztrátu dat neodhalí.
1. `~/linuxadm/scripts/image_stav.py -l <host>` bez nálezu u změněných
   kontejnerů.
1. Výstup nasazení obsahuje všechny očekávané kroky, i přechod databáze.

Návrat u PostgreSQL: vrátit image a svazek v compose, odstranit kontejner
databáze a nasadit. Data zapsaná po přechodu ve starém svazku nejsou.

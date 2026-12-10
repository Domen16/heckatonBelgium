# Handover: market-party sources and plant ownership

Andraz, 2026-12-10. Base commit `14ebf72`. Nothing is committed, pushed, deployed or approved.

## What was achieved

- **15 market parties** are tracked: entities 49–63 in the local database.
- **20 official sources** were proposed by `andraz` (registry ids 4–23), all still `proposed`.
  - They cover **13 of 15 companies**. ORES and Flexcity have none; see blockers.
  - Each source records whether it was published by the company itself, a subsidiary or a parent company.
- **A portable manifest** (`common/market_party_sources.json`) and a `company import` command rebuild the same
  proposals on any database through the normal checks: domain fence, robots.txt, validator, preview, `proposed`.
  Re-running it adds nothing new.
- **`common/asset_owners.json` version 3** has 42 units (35 operating, 7 closed) in 7 company groups.
  - Ownership is kept separate from operation, and every row cites its sources.
  - 18 rows carry flags, and an `unresolved` list records what is still open.
  - Nuclear ownership comes from Commission Decision (EU) 2025/2370:
    - **Doel 4 and Tihange 3:** the *direct* owners are BE-NUC (89.807%) and Luminus (10.193%). BE-NUC is a joint venture,
      50% Electrabel and 50% Belgian State, so ENGIE has **no direct stake**. Its **indirect, economic share is 44.9035%**
      (50% of 89.807%), the same as the State's. Electrabel *operates* both plants, which is separate from owning them.
    - **Tihange 1:** Electrabel 50%, EDF Belgium 50%, held directly. It is therefore *not* counted as a Luminus unit.
    - **Doel 1–3 and Tihange 2:** closed, with their historical shares.
  - Luminus's parent is EDF Belgium with 68.63%, per Implementing Decision (EU) 2025/477.
- **Three things kept apart** in the data, the code and the brief text:
  - **Direct ownership:** `ownership` lists only the legal holders of a unit. A holder is tagged with a company
    (`group`) only when it is that company or its wholly-owned operating company (Electrabel for ENGIE).
  - **Indirect, economic ownership:** a joint venture or project company is a holder with no company tag, and its
    shareholders are listed under `holder_owned_by`. `briefs.ownership_of()` multiplies through and returns the direct,
    indirect and economic shares (economic is left empty when a share is not stated). The file stores the same result
    as `economic_shares_pct`, and a test checks the two agree.
  - **Operational responsibility:** `operator` and `operational_responsibility`.
  - A meeting brief now says, for example: *"DOEL 4 … operated by Electrabel (ENGIE); owned by BE-NUC 89.807%, Luminus
    10.193%; ENGIE holds no direct stake, 44.9035% indirect through BE-NUC (economic share 44.9035%)"*.
- **Other jointly owned plants, checked for the same error:**

  | Plant | Direct owner(s) | Economic share | Operator |
  |---|---|---|---|
  | Doel 3, Tihange 2 (closed) | Electrabel 89.807%, Luminus 10.193% | the same (direct) | Electrabel |
  | Tihange 1 (closed) | Electrabel 50%, EDF Belgium 50% | the same (direct); not a Luminus plant | Electrabel |
  | Zandvliet Power | Zandvliet Power NV 100% | ENGIE 50% and BASF Antwerpen 50%, both **indirect** (previously recorded as direct shares) | Electrabel |
  | T-Power | T-Power NV 100% | Tessenderlo 100% indirect | T-Power NV |
  | Marcinelle | Marcinelle Energie (Direct Energie) 100% | TotalEnergies 100% indirect, **as of 2018 (inferred)**; the brief says so | Marcinelle Energie |
  | Rentel | Rentel NV 100% | Otary's share **not stated**; the brief says so rather than guessing | Otary |
  | EStor-Lux | BSTOR 75%, the other 25% not named | no share claimed for EStor-Lux, the project company and operator | EStor-Lux / BSTOR |

- **No double counting:** for every plant, the direct holders add up to at most 100%, as do each vehicle's
  shareholders and the tracked companies' economic shares. The capacity credited to companies never exceeds the
  plant's capacity. For example, ENGIE's economic share of Doel 4 is about 460.7 MW of 1,026 MW, not 921 MW.
- **Correction to my earlier handover:** I wrote that "Doel 4 gives ENGIE 89.807%". That was wrong. The data tagged BE-NUC as
  ENGIE, and the earlier test asserted 89.807%. It passed only because 89.807 + 10.193 = 100, which hid the State's
  44.9035%. A mutation check puts that error back: 15 checks now fail on it.
- **Name matching fixes in `briefs.py`:**
  - Accents, case and spacing no longer matter (`DOEL4`, `Flémalle`).
  - A short name no longer matches a longer word (`COO` does not match `COOLING`).
  - Three false matches are gone: "total capacity" matched TotalEnergies, "EDF French nuclear" matched Luminus, and "SERAING …" matched Luminus.
- **ORES encoding:** found the cause and wrote a patch with a regression test (kept separate). With the patch, ORES news reads cleanly.
- **An independent approval checklist** covers all 20 proposed sources. No approver is named.

## Remaining blockers

| Item | Why | Next step |
|---|---|---|
| Flexcity (3 URLs) | Every host answers **403**, including robots.txt and the sitemap | Ask Flexcity or Veolia for a feed or permission |
| ORES news | The collector misreads the page encoding (the site declares none) | Merge patch 3, then run `company import … --only ORES` |
| ORES consultations | The content is PDFs on `media.umbraco.io`, an outside domain | An approver decides whether to allow that domain |
| Parkwind | `parkwind.eu/news` redirects to jnbp.com, which is already proposed (a duplicate) | none |
| Nuclear ownership | The State–ENGIE talks on a takeover have a **12 Dec 2026** deadline | Re-check after that date |
| Marcinelle | The 2026 decree says Direct Energie, and TOTAL's 2018 subsidiary list shows Marcinelle Energie at 100%. The current TotalEnergies link is inferred (totalenergies.com answered 403) | Find a current TotalEnergies source |
| EStor-Lux | BSTOR held 75% in March 2024; the other 25% is not named. The Socofe page failed its TLS check | Use a newer source |
| Rentel | Rentel NV has eight Belgian shareholders, including DEME, Otary and Elicio; the full list and their shares are not public in the sources read | none |
| Live Elia outage names | No outages are stored locally, the ENTSO-E token answers 401, and Elia's robots.txt blocks the collector | Renew the token, or run the approved Elia source |
| Not read, not bypassed | news.belgium.be (403), totalenergies.com (403), eur-lex.europa.eu (a bot check that answers 202 with an empty page; the same decisions were read through the EU Publications Office API) | none |

**Outage names checked locally (no network):** `collector/collector/fixtures/elia_outages_sample.json` holds 6 real
Elia records. The plant name `Marcinelle Energie (Carsid)` correctly matches TotalEnergies. The three grid-element
names (e.g. `GRAMM380 9 RIMIE`) match no plant. Both are now tests.

**My process errors, disclosed:**
- I downloaded the decree once from ejustice `/cgi/`, which its robots.txt disallows. I deleted the copy and used etaamb instead.
- I once wrote that the robots.txt standard treats a 403 robots.txt as "disallow". That was wrong; see below.

## robots.txt: corrected explanation and recommended policy

Under RFC 9309, a robots.txt that answers **4xx, including 401 and 403**, means the crawler **may** fetch everything.
A **5xx** answer, or no answer at all, means it should **assume everything is disallowed**.

Today's collector allows everything for any non-2xx answer:
- On 401/403 that is RFC-compliant.
- On 5xx it does **not** follow the RFC.

**Recommendation** (in `review/collector-charset/README.md`, not applied): treat 401/403 as *disallow everything*,
a stricter rule than the RFC, and 5xx as *disallow*, as the RFC says. Review it first, because it can stop sources that run today.

## Changed files, as four independent patches (`review/diffs/`)

Each patch applies cleanly to an untouched copy of HEAD, alone or all four in order. Applied together they reproduce the working tree exactly.

| Patch | Files | Owner |
|---|---|---|
| `1-assignment.patch` | `common/asset_owners.json`, `agent/agent/briefs.py`, `agent/agent/selftest_briefs.py` (the Flémalle assertion), new `agent/agent/selftest_asset_owners.py`, new `common/market_party_sources.json` | this assignment |
| `2-shared-collector-importer.patch` | `collector/collector/company.py` (the new `company import`) | shared collector: team review |
| `3-shared-collector-charset.patch` | `collector/collector/web.py`, new `selftest_charset.py` (**not applied** in the working tree) | shared collector: team review |
| `4-infrastructure-db-port.patch` | `docker-compose.yml`: the database port is bound to 127.0.0.1 only | infrastructure: team review |

Also in `review/`:
- `market-party-sources-approval-checklist.md`
- `asset-owners-build.py`, which regenerates `asset_owners.json`
- `collector-charset/README.md`
- this file

Left untouched for separate review: the API image's missing `pypdf`, the CREG classification, and other infrastructure.

## Tests

| Run | Result |
|---|---|
| `agent.selftest_asset_owners` | **259/259** with the Elia fixture mounted; 255/255 without it (the 4 Elia checks are skipped). Also passes on a clean HEAD copy with the patches applied |
| `agent.selftest_all` | **14/19**. The original code gives 13/18. The new test passes, and the same 5 tests fail both ways |
| collector `selftest_charset` (patch 3) | 10/10 with the patch; 6/10 without it, so the test catches the bug |
| other collector selftests | identical with and without patch 3 |
| `company import --dry-run` | 20 already exist, 1 rejected (ORES, encoding), 5 not registered |
| database after testing | unchanged: 40 docs, 30 claims, 102 chunks; registry 3 approved, 20 proposed |

**The five failing tests** fail the same way on unmodified HEAD. Four of them need data from the shared team
database, which this local copy (30 claims) does not have:

| Test | Failure | Cause |
|---|---|---|
| `estimate` 13/16 | "0 cards" | no estimate cards in the local data |
| `news` | `TypeError` in `sum(results)` at line 121, after "ranking has stories (0)" | no ranked stories locally, plus a bug in the test: `results` mixes ints and lists |
| `offline` | `IndexError` at line 17, `rows[1]` | expects two specific team claims (780.8 and 700.0) |
| `routing` | `TypeError` at line 73, `wrong[0]` is `None` | expects a specific team claim |
| `topics` 18/19 | "17 Dec flexibility deadline is upcoming" got `[]` | that deadline document is not in the local data |

## Reproduce

```bash
# tests (no network, no database writes)
docker compose run --rm --no-deps -T -v $PWD/collector/collector/fixtures:/app/collector/fixtures:ro \
  --entrypoint python agent -m agent.selftest_asset_owners
docker compose run --rm --no-deps -T --entrypoint python agent -m agent.selftest_all
# regenerate the ownership file (deterministic)
python3 -I review/asset-owners-build.py common/asset_owners.json
# the API caches the file and imports briefs.py at start-up: restart it to load the new version
docker compose restart api
```

## Import into the team demonstration database, then approval and collection

1. **Prerequisites** on the demo database:
   - migrations 52–56 applied;
   - patch 2 merged (the importer). The collector code is mounted live, so no rebuild is needed;
   - patch 3 merged if ORES should be included.
2. **Companies** (safe to re-run): `docker compose exec -T db psql -U radar -d market_radar < scripts/add_market_parties.sql`
3. **Proposer account** (if missing; needs `propose` and `onboard`):
   `docker compose run --rm collector user onboard <proposer> --pack bsp-am --access proposer --as <admin>`
4. **Dry run, then import:**
   ```bash
   docker compose run --rm collector company import /app/common/market_party_sources.json --as <proposer> --dry-run
   docker compose run --rm collector company import /app/common/market_party_sources.json --as <proposer>
   docker compose run --rm collector company sources        # check: new rows are 'proposed'
   ```
   The ids on the demo database will differ from the local ids 4–23.
5. **Independent approval:**
   - Done by a different person with the approve permission. The database refuses the proposer (four-eyes rule).
   - The reviewer works through `review/market-party-sources-approval-checklist.md` per source: robots, terms page, content, who is speaking.
   - Commands:
   ```bash
   docker compose run --rm collector validate <id>
   docker compose run --rm collector registry approve <id> --as <approver> --reason "checked: robots, terms, content, relation"
   docker compose run --rm collector registry reject  <id> --as <approver> --reason "..."
   ```
6. **Collection** (only approved sources run):
   ```bash
   docker compose run --rm collector collect <id> [<id> …]        # the ones just approved
   docker compose run --rm collector collect companies --force    # or the whole 'companies' group now
   ```
   After that, the daily `collect due` picks them up on their schedule.

# Knowledge graph, entity wiki and graph quality (ontology v1, 2026-12-08)

One evidence-backed knowledge layer on the existing database and API: no new service, no second graph.
The other agents (strategic impact, geopolitics, technology, companies, markets) read it through the views and
endpoints below.

## 1. What is stored where

| Layer | Where | Written by |
|---|---|---|
| Entities and facts (lines) | `entities`, `relations` (existing) | graph agent (extraction), resolver |
| Ontology: 25 entity types, 16 relation types | `entity_types`, `relation_types`, `predicate_relation_types` (46_ontology.sql) | seed |
| Entity type, country, canonical id | `entity_classifications` (append-only) → view `current_entity_classes` | `ontology-agent` (rules), approvers (method `review`) |
| Other names (multilingual) | `entity_aliases` (+ `lang`) | ontology-agent |
| Graph as the ontology sees it | views `kg_entities`, `kg_relations` | (views) |
| Quality runs | `graph_quality_runs` (append-only) | `python -m agent graph check` |
| Wiki page versions | `entity_wiki_versions` (append-only) | `python -m agent graph wiki` |

The rules live in one Python module shared by the agent and the API: `common/ontology.py`.

### Entity types (family → types)

- **actor**: company, organisation (unclassified), tso, dso, regulator, eu_institution, government_body,
  association, market_operator, media, research_body
- **place**: country (ISO code), region (EU, BE-VLG, BE-WAL, BE-BRU, North Sea, Baltic Sea, CWE, Core, Nordics)
- **market**: market, market_product
- **thing**: commodity, technology, infrastructure_project
- **rule**: regulation (has a reference number: `2019/943`), regulatory_document (named, or a decision or consultation)
- **information**: document
- **signal**: event, risk, opportunity

Countries and regions are **kept and typed**, in EN/FR/NL/DE (Belgique, België, Belgien → `country:BE`).
E-mail addresses, URLs, file names, cookie, privacy and legal pages, and generic roles ("Member States",
"the operator", "stakeholders") are **not entities**: `ontology.not_an_entity()` refuses them, and the existing
graph-quality flags hide them (reversibly).

### Canonical ids

`country:BE`, `region:BE-VLG`, `org:elia` (all actors share one space, so a regulator and a company cannot both be
"Elia"), `regulation:2019/943`, `regulation:2019/943#art16`, `<type>:<slug>`. Legal forms (SA, NV, GmbH …) and
"EU/European" prefixes are dropped; curated synonyms (`SAME_AS`) map "DSO Entity" and "European DSO Entity" →
`org:eu-dso-entity`, "Elia Transmission Belgium" → `org:elia`. Long document titles get a hash suffix, so two
editions of one report stay two documents.

Two names with **different reference numbers** (`2019/943` vs `2024/1789`) are different documents: the resolver
never proposes them as duplicates (`refs_conflict`).

### Relation types and verification status

Required types: SUPPLIES, PRODUCES, DEPENDS_ON, LOCATED_IN, OPERATES_IN, CONNECTED_TO, INVESTS_IN, REGULATED_BY,
AFFECTS, OWNS, PARTICIPATES_IN, USES_TECHNOLOGY, PUBLISHED_BY, SUPPORTED_BY (plus ABOUT and MENTIONS).
The older predicates map onto them (`publishes` → PUBLISHED_BY read backwards, `decides_on/approves/consults_on/fines`
→ REGULATED_BY, `applies_to` → AFFECTS). The extractor now also asks for the new ones (lower-case predicates in
`relations`).

| Status | Meaning | Confidence |
|---|---|---|
| confirmed | written by code from a structured source (`by_code`) | 1.0 |
| verified | extracted by a model, exact quote found by code, meaning confirmed by a second model | 0.9 |
| unverified | the second model said "partly": hidden by default | 0.5 |
| inferred | **AI-free inference**: two entities named in ≥2 of the same documents. Computed on read, never stored, never shown as a fact | 0.2 + 0.05·n, max 0.45 |
| rejected | not supported / quote not found: hidden | 0 |

Every line in `kg_relations` carries its source (publisher, URL, title), the quote, `happened_at`,
`published_at`, `learned_at`, the verifier model and the status.

## 2. API (all read-only, any signed-in role)

| Endpoint | What |
|---|---|
| `GET /kg/types` | entity types with counts and families, relation types with counts, countries |
| `GET /kg/entities?q=&types=&family=&country=&min_lines=&include_documents=&limit=` | search, by name **or other name** (any language) |
| `GET /kg/subgraph?entity=&hops=1..3&types=&relations=&countries=&since=&until=&status=confirmed,verified[,inferred]&min_confidence=&include_documents=&limit=150` | a subgraph around one entity. Documents fold into evidence (`document_evidence`) unless asked for; `truncated` when the limit cut it |
| `GET /kg/relations?entity=&relation_types=&since=&status=&limit=` | facts in ontology direction, with source fields. **Strategic impact reads this** for new verified facts since a date |
| `GET /kg/entity/{id}` | the wiki page as data (below) |
| `GET /kg/quality[?run=]` | latest quality run with previous and baseline per check, and the history |
| `GET /graph/resolver/queue` | now with `advice` (accept / reject / unsure) and `advice_reason`: advice only |

### The wiki page (`/kg/entity/{id}`, shown at `/wiki/{id}`)

Overview and classification (type, canonical id, who classified it and how sure), other names, **key figures by
type** (operators: financial facts, positions, outages; markets: series statistics; countries: grid series;
commodities: price trend; technologies: technology signals; regulations: legal status of consultations), recent
events (90 days), timeline, connected entities grouped by relation type, projects and investments (linked projects,
TED tenders), risks (geopolitics signals) and opportunities (technology signals), source evidence, **relevance to
Elia** (the shortest verified path to Elia, max 4 hops: self / direct / close / indirect / none) and page history.

Anything the data does not hold comes back as `{"available": false, "reason": "..."}` and the page shows
"Unavailable: reason". Nothing is estimated.

Incremental updates: the page is always built from the current verified data. `python -m agent graph wiki` stores a
new version in `entity_wiki_versions` only when the page's set of facts changed (fingerprint), with the new fact
ids, so "what changed since v3" can be answered.

## 3. Web

- **Knowledge Graph → Explore**: starts at Elia, never loads the whole graph. Search in any language,
  1/2/3 hops, filters (entity type by family, relation type, country, time range, verification status, minimum
  confidence, documents as nodes), all in the URL so a view can be shared. Selecting a node shows its type,
  canonical id, relevance to Elia and every fact on screen with quote, source and verdict; "Wiki page" and
  "Explore from here". Dashed lines: inferred, or "named in the same document". The same nodes are listed by
  distance below (phones, screen readers).
- **Knowledge Graph → Quality**: each check with count, change since the previous run and the baseline, examples
  linking to the wiki, and every run in one table.
- **Review queue**: each proposal shows the rules' advice; only an approver decides.
- **Wiki /wiki/{id}**: the sections above, added to the existing article.

Shared code: `web/src/lib/api/kg-models.ts`, `web/src/lib/domain/kg.ts` (URL filters, canvas mapping),
the existing `GraphCanvas`, `FactLine`, `EntitySearch`, `ToneBadge`, `DefinitionList`.

## 4. Commands

```sh
# classify every entity, lift place flags, add multilingual aliases, queue duplicates by canonical id
docker compose --profile jobs run --rm --entrypoint python agent -m agent graph classify [--dry-run]
# deterministic quality checks; saved as a run unless --no-save
docker compose --profile jobs run --rm --entrypoint python agent -m agent graph check --label "after X"
# new wiki page versions where facts changed
docker compose --profile jobs run --rm --entrypoint python agent -m agent graph wiki [--dry-run]
# existing reversible cleanup (flags, kind fixes); places are no longer flagged
docker compose --profile jobs run --rm --entrypoint python agent -m agent graph clean
```

On Git Bash prefix with `MSYS_NO_PATHCONV=1`.

## 5. Quality checks (code only, no model)

duplicate entities (same canonical id) · invalid classifications (stored kind contradicts the type, a non-regulator
stored as regulator) · unclassified entities · unsupported relationships (hidden: not supported / quote not found)
· unverified relationships ("partly") · facts without a source · isolated entities · stale entities (no evidence in
365 days) · conflicting facts (opposite stances within 90 days; company typing vs curated type) · text encoding
errors (mojibake, escaped unicode, replacement character, HTML entities, C1 controls in titles and text) · pending
review items.

| Check | Run 2 (baseline) | Run 4 (now) |
|---|---|---|
| Duplicate entities | 25 | 27 (places now kept; all queued) |
| Invalid classifications | 24 | 15 (all queued as kind fixes) |
| Unclassified entities | 396 | 109 |
| Conflicting facts | 24 | 14 |
| Facts without a source | 0 | 0 |
| Text encoding errors | 0 | 0 |
| Pending review | 77 | 89 |

The Quality tab compares each check with the previous run and with the baseline: the last run whose label starts with "baseline" (run 1 counted documents as actors and is superseded by run 2).

The counts that remain fall when an approver works through the queue: the checks count, the approvers decide.

## 6. What needs an approver (nothing was merged or retyped without one)

The database itself enforces this (`resolver_check_actor`, `classification_check_actor`): the agent may merge
only exact normalised, acronym or bracket matches, and may only write rule classifications. Approvers: ana, admin,
domen.

- **15 publisher kind fixes** (proposals 76-90), all advised *accept*: TED, pv magazine (and Deutschland, France),
  Clean Energy Wire, electrive, Energy Monitor → media; smartEn, WindEurope, Energy Storage Europe, EU DSO Entity
  → association; JRC → research body; Coreso → market operator; GIGA Storage → company; Spanish Government →
  government body. Each was stored as a *regulator* by the extractor; the fix merges it into the same name stored
  as an organisation. **Needs manual approval** because the agent may not merge different kinds.
- **Poland** (155): stored as a regulator, is a country. Advised accept.
- **EU DSO Entity / DSO Entity**: one body (the EU DSO Entity under Regulation 2019/943). Approve 86 (1000 → 690),
  then 27 or 158 (DSO Entity → EU DSO Entity). Merges chain, so any order ends in one entity; each can be undone.
- **Elia variants** (156, 157, and 46 between them): "SA ELIA TRANSMISSION BELGIUM" and "Elia Transmission
  Belgium SA" → Elia.
- **Canonical duplicates** 133-140 (CWaPE twice, Regulation 2019/943 in English and French, article 16 in two
  languages, 2024/1789, Core CCR, CREG decision B3173/B2409 variants), advised accept.
- 2 kind pairs are now advised *unsure* (57 Regional Coordination Centre / RCCs, 7 REMIT Quarterly / Quarterlies):
  read both pages.

Undo: merges via the merge log (a new undo row), flags by a new lifted row, classifications by a newer review row.
Nothing is deleted.

## 7. Encoding (CREG, TED)

All stored titles and text were scanned: **0** encoding errors. The risk is in the collectors (CREG PDFs in
Latin-1, TED titles with HTML entities); this was reported to the other agents. No ingestion agent owns the
collectors right now, so it is not fixed there; the `encoding_errors` check runs on every quality run and shows any
new case with its source.

## 8. Tests

- `python -m agent.selftest_ontology`: 193 checks (multilingual places, types, the 15 kind-fix advices, canonical
  ids, junk, named rules without numbers, reference conflicts, document ids, migration in step with the code).
  Run with `-v "$(pwd -W)/db/init:/db/init:ro"`.
- `python -m agent.selftest_quality`: 45 checks.
- `python scripts/kg_smoke.py`: 51 API contract checks as a viewer (filters, hops, evidence, wiki sections,
  unavailable values, review advice, 403 on decide, quality).
- `npx vitest run src/lib/domain/kg.test.ts`: 8 checks (URL filters, canvas mapping).

## 9. Limits

- The 14 new relation types have few or no lines yet: the extractor asks for them only on new chunks (re-running it
  on old ones is a model cost that was not spent). Today most lines are PUBLISHED_BY, REGULATED_BY, AFFECTS, ABOUT.
- 109 actors are still "organisation (unclassified)": no rule or curated list knows them. Approvers can type them.
- `SAME_AS` treats Elia Group and Elia Transmission Belgium as one actor (enough for "relevance to Elia"; not for
  group-structure questions).
- Outages are matched to companies by name (`outage_events.company_id` is empty).
- Technology-signal "projects" are too noisy to become entities; they are shown as signals.
- "Inferred" relations are co-mentions, not model guesses about meaning; they are off by default.
- Relevance to Elia is graph distance, not importance.

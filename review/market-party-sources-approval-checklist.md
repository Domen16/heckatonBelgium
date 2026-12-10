# Approval checklist: market-party sources (proposed)

Generated 2026-12-10 from the local registry: **20 sources, all `proposed` by `andraz`**. Built from the reviewed manifest `common/market_party_sources.json` with `collector company import` (onboarding agent, validator and a live preview through the domain fence and robots.txt).

**Who may approve:** anyone with the approve permission **other than the proposer** (four-eyes, enforced by the database). This checklist does not name an approver. The proposer cannot approve; the database refuses it.

Approve or reject one source at a time, as yourself:

    docker compose run --rm collector registry show <id>
    docker compose run --rm collector registry approve <id> --as <your username> --reason "checked: robots, terms, content, relation"
    docker compose run --rm collector registry reject  <id> --as <your username> --reason "..."

## For every source, check

1. **Terms / licence:** open the terms links listed and confirm that reading public news or press for internal market intelligence is acceptable. No terms link found does not mean allowed.
2. **robots.txt:** the onboarding report says `allowed`. Re-check if the source was proposed long ago.
3. **Right company and speaker:** the start URL belongs to the company, and the relation (own / subsidiary / parent) is right. Positions from a parent or subsidiary must not be read as the company's own.
4. **Content:** open the start URL and one preview item. It is the company's news/press/positions, not marketing, jobs or unrelated pages.
5. **Config:** the type matches how the page works (feed, page listing, sitemap pattern or fixed document). The fence (allowed domains) is the start URL's own host only. Schedule and max items are reasonable.
6. **Validator:** `docker compose run --rm collector validate <id>` says ok (approve also refuses an invalid config).

Note: the onboarding agent picks terms links by words such as 'terms' or 'legal' in link text, so it also catches news titles ('Heads of Terms'). Those are listed as ignored below; the real terms page may still need to be found by hand.

## Summary

| Id | Company | Kind | Speaker | Type | Host (fence) | Schedule | Decision |
|---|---|---|---|---|---|---|---|
| 4 | ENGIE | press | subsidiary (ENGIE Belgium) | rss | corporate.press.engie.be | daily | ☐ approve ☐ reject |
| 5 | ENGIE | press | subsidiary (ENGIE Electrabel) | sitemap | nuclear.engie-electrabel.be | daily | ☐ approve ☐ reject |
| 6 | ENGIE | positions | subsidiary (ENGIE Belgium) | custom | corporate.engie.be | weekly | ☐ approve ☐ reject |
| 7 | Luminus | press | own (Luminus) | rss | press.luminus.be | daily | ☐ approve ☐ reject |
| 8 | TotalEnergies | news | subsidiary (TotalEnergies Belgium) | page_listing | corporate.totalenergies.be | daily | ☐ approve ☐ reject |
| 9 | Eneco Belgium | press | own (Eneco Belgium) | rss | news.eneco.be | daily | ☐ approve ☐ reject |
| 10 | Fluvius | press | own (Fluvius) | rss | pers.fluvius.be | daily | ☐ approve ☐ reject |
| 11 | Fluvius | positions | own (Fluvius) | custom | over.fluvius.be | weekly | ☐ approve ☐ reject |
| 12 | Sibelga | news | own (Sibelga) | rss | www.sibelga.be | daily | ☐ approve ☐ reject |
| 13 | Sibelga | positions | own (Sibelga) | custom | www.sibelga.be | weekly | ☐ approve ☐ reject |
| 14 | Sibelga | positions | own (Sibelga) | custom | www.sibelga.be | weekly | ☐ approve ☐ reject |
| 15 | Next Kraftwerke | news | own (Next Kraftwerke) | sitemap | www.next-kraftwerke.com | daily | ☐ approve ☐ reject |
| 16 | Next Kraftwerke | news | subsidiary (Next Kraftwerke Belgium) | sitemap | www.next-kraftwerke.be | daily | ☐ approve ☐ reject |
| 17 | Yuso | press | own (Yuso) | sitemap | yuso.com | daily | ☐ approve ☐ reject |
| 18 | Yuso | positions | own (Yuso) | sitemap | yuso.com | weekly | ☐ approve ☐ reject |
| 19 | Scholt Energy | news | own (Scholt Energy) | rss | scholt.com | daily | ☐ approve ☐ reject |
| 20 | Parkwind | news | parent (JERA Nex bp) | sitemap | www.jnbp.com | daily | ☐ approve ☐ reject |
| 21 | Otary | news | own (Otary) | rss | www.otary.be | daily | ☐ approve ☐ reject |
| 22 | ArcelorMittal Belgium | news | own (ArcelorMittal Belgium) | sitemap | belgium.arcelormittal.com | daily | ☐ approve ☐ reject |
| 23 | BASF Antwerpen | news | own (BASF Antwerpen) | sitemap | www.basf.com | daily | ☐ approve ☐ reject |

## Per source

### [4] ENGIE: press releases (ENGIE Belgium press room)

- **Company / kind:** ENGIE, press
- **Speaker:** ENGIE Belgium: a SUBSIDIARY of the tracked company (not group-level statements)
- **Start URL:** https://corporate.press.engie.be/feed  (page given: https://corporate.engie.be/en/press/)
- **How it is read:** RSS feed
- **Fence / pacing:** corporate.press.engie.be; daily, max 20 items, 1.5 s between requests; group `companies`
- **robots.txt at onboarding (2026-12-10):** allowed
- **Terms links to read:** none found on the home page; look for a legal or terms page yourself
  - ignored (articles whose title merely contains a word like 'terms', e.g. 'Heads of Terms'): 2 link(s)
- **Note:** ENGIE Belgium's press room; corporate.engie.be/en/press advertises this feed. Belgian subsidiary of the ENGIE group, not group-level (Paris) statements.
- **Preview (2026-12-10):**
  - 2026-12-09 | ENGIE and Oleon sign a 10-year Biomethane Purchase Agreement for 47 GW | 5692 chars | https://corporate.press.engie.be/engie-and-oleon-sign-a-10-year-biomethane-purchase-agreement-for-47-gwh-per-year
  - 2026-12-09 | ENGIE et Oleon signent un contrat de fourniture de biométhane de 10 an | 6259 chars | https://corporate.press.engie.be/engie-et-oleon-signent-un-contrat-de-fourniture-de-biomethane-de-10-ans-pour-47-gwh-par-an
- [ ] terms read and acceptable  - [ ] right company and speaker  - [ ] content is relevant  - [ ] config and fence ok

### [5] ENGIE: nuclear news (ENGIE Electrabel)

- **Company / kind:** ENGIE, press
- **Speaker:** ENGIE Electrabel: a SUBSIDIARY of the tracked company (not group-level statements)
- **Start URL:** https://nuclear.engie-electrabel.be/en/press
- **How it is read:** the site's sitemap, URLs matching a pattern
  - sitemap: https://nuclear.engie-electrabel.be/sitemap.xml; pattern `/nl/(pers|nieuws)/[a-z0-9-]+$`
- **Fence / pacing:** nuclear.engie-electrabel.be; daily, max 20 items, 1.5 s between requests; group `companies`
- **robots.txt at onboarding (2026-12-10):** allowed
- **Terms links to read:** none found on the home page; look for a legal or terms page yourself
  - ignored (articles whose title merely contains a word like 'terms', e.g. 'Heads of Terms'): 1 link(s)
- **Note:** Electrabel (ENGIE subsidiary) on Doel and Tihange. The press page lists no articles in its HTML (built in the browser), so the site's sitemap is read instead. The sitemap has no English articles, only Dutch and French copies of the same items, so the Dutch press and news pages are read.
- **Preview (2026-12-10):**
  - (no date) | De Belgische Staat en Engie Groep zijn overeengekomen om de beoogde da | 1218 chars | https://nuclear.engie-electrabel.be/nl/pers/de-belgische-staat-en-engie-groep-zijn-overeengekomen-om-de-beoogde-datum-voor-de-afsluiting
  - (no date) | Reddingsoefeningen op grote hoogte | 1047 chars | https://nuclear.engie-electrabel.be/nl/nieuws/reddingsoefeningen-op-grote-hoogte
- [ ] terms read and acceptable  - [ ] right company and speaker  - [ ] content is relevant  - [ ] config and fence ok

### [6] ENGIE: our ambition (ENGIE Belgium)

- **Company / kind:** ENGIE, positions
- **Speaker:** ENGIE Belgium: a SUBSIDIARY of the tracked company (not group-level statements)
- **Start URL:** https://corporate.engie.be/en/our-ambition
- **How it is read:** fixed document(s) (document_list)
- **Fence / pacing:** corporate.engie.be; weekly, max 20 items, 1.5 s between requests; group `companies`
- **robots.txt at onboarding (2026-12-10):** allowed
- **Terms links to read:** https://corporate.engie.be/nl/press-redirect/nl-880471ef-f92c-4056-9c1c-fc89e193b24f
- **Note:** Strategy page of ENGIE Belgium.
- **Preview (2026-12-10):**
  - (no date) | ENGIE Belgium: Our ambition, carbon neutrality by 2045 | 4820 chars | https://corporate.engie.be/en/our-ambition
- [ ] terms read and acceptable  - [ ] right company and speaker  - [ ] content is relevant  - [ ] config and fence ok

### [7] Luminus: press releases

- **Company / kind:** Luminus, press
- **Speaker:** Luminus: the company itself
- **Start URL:** https://press.luminus.be/feed  (page given: https://press.luminus.be/)
- **How it is read:** RSS feed
- **Fence / pacing:** press.luminus.be; daily, max 20 items, 1.5 s between requests; group `companies`
- **robots.txt at onboarding (2026-12-10):** allowed
- **Terms links to read:** none found on the home page; look for a legal or terms page yourself
- **Note:** Luminus press room (EDF group); the page advertises this feed.
- **Preview (2026-12-10):**
  - 2026-12-01 | Een project voor 4 nieuwe windturbines in Tubeke, Rebecq en Pepingen | 5215 chars | https://press.luminus.be/een-project-voor-4-nieuwe-windturbines-in-tubeke-rebecq-en-pepingen
  - 2026-12-01 | Projet de 4 nouvelles éoliennes sur les communes de Tubize, Rebecq et  | 5074 chars | https://press.luminus.be/projet-de-4-nouvelles-eoliennes-sur-les-communes-de-tubize-rebecq-et-pepingen
- [ ] terms read and acceptable  - [ ] right company and speaker  - [ ] content is relevant  - [ ] config and fence ok

### [8] TotalEnergies: news (TotalEnergies Belgium)

- **Company / kind:** TotalEnergies, news
- **Speaker:** TotalEnergies Belgium: a SUBSIDIARY of the tracked company (not group-level statements)
- **Start URL:** https://corporate.totalenergies.be/nl/nieuws
- **How it is read:** HTML list with CSS selectors
  - selectors: item `div.views-row`, link `a[href*='nieuws/']`, title `h2`
- **Fence / pacing:** corporate.totalenergies.be; daily, max 20 items, 1.5 s between requests; group `companies`
- **robots.txt at onboarding (2026-12-10):** allowed
- **Terms links to read:** https://corporate.totalenergies.be/fr/conditions-generales-dutilisation
- **Note:** Belgian subsidiary of TotalEnergies SE; not group-level statements.
- **Preview (2026-12-10):**
  - 2026-12-09 | Inhuldiging tweede Belgisch batterijpark van TotalEnergies in Feluy | 7161 chars | https://corporate.totalenergies.be/nl/ons-nieuws/inhuldiging-tweede-belgisch-batterijpark-van-totalenergies-feluy
  - 2026-03-20 | België: TotalEnergies en Holcim openen de grootste drijvende zonnecent | 4240 chars | https://corporate.totalenergies.be/nl/ons-nieuws/belgie-totalenergies-en-holcim-openen-de-grootste-drijvende-zonnecentrale-van-europa
- [ ] terms read and acceptable  - [ ] right company and speaker  - [ ] content is relevant  - [ ] config and fence ok

### [9] Eneco Belgium: press releases

- **Company / kind:** Eneco Belgium, press
- **Speaker:** Eneco Belgium: the company itself
- **Start URL:** https://news.eneco.be/feed  (page given: https://news.eneco.be/)
- **How it is read:** RSS feed
- **Fence / pacing:** news.eneco.be; daily, max 20 items, 1.5 s between requests; group `companies`
- **robots.txt at onboarding (2026-12-10):** allowed
- **Terms links to read:** https://eneco.be/nl/disclaimer
- **Note:** Eneco Belgium press room; the page advertises this feed.
- **Preview (2026-12-10):**
  - 2026-12-01 | Eneco vernieuwt One Planet plan met ambitieuze en concrete doelen voor | 5380 chars | https://news.eneco.be/eneco-vernieuwt-one-planet-plan-met-ambitieuze-en-concrete-doelen-voor-2030-707tc5
  - 2026-12-01 | 25 jaar windenergie. 25 jaar pionierswerk. En nog lang niet uitgewaaid | 2367 chars | https://news.eneco.be/25-jaar-windenergie-25-jaar-pionierswerk-en-nog-lang-niet-uitgewaaid
- [ ] terms read and acceptable  - [ ] right company and speaker  - [ ] content is relevant  - [ ] config and fence ok

### [10] Fluvius: press releases

- **Company / kind:** Fluvius, press
- **Speaker:** Fluvius: the company itself
- **Start URL:** https://pers.fluvius.be/feed  (page given: https://pers.fluvius.be/)
- **How it is read:** RSS feed
- **Fence / pacing:** pers.fluvius.be; daily, max 20 items, 1.5 s between requests; group `companies`
- **robots.txt at onboarding (2026-12-10):** allowed
- **Terms links to read:** none found on the home page; look for a legal or terms page yourself
- **Note:** Fluvius press room; the page advertises this feed.
- **Preview (2026-12-10):**
  - 2026-12-01 | Fluvius installs first flexible connections | 4458 chars | https://pers.fluvius.be/fluvius-installs-first-flexible-connections
  - 2026-12-01 | Fluvius realiseert eerste flexibele aansluitingen | 6152 chars | https://pers.fluvius.be/fluvius-realiseert-eerste-flexibele-aansluitingen
- [ ] terms read and acceptable  - [ ] right company and speaker  - [ ] content is relevant  - [ ] config and fence ok

### [11] Fluvius: memorandum 2024

- **Company / kind:** Fluvius, positions
- **Speaker:** Fluvius: the company itself
- **Start URL:** https://over.fluvius.be/nl/over-ons/memorandum-2024
- **How it is read:** fixed document(s) (document_list)
- **Fence / pacing:** over.fluvius.be; weekly, max 20 items, 1.5 s between requests; group `companies`
- **robots.txt at onboarding (2026-12-10):** allowed
- **Terms links to read:** none found on the home page; look for a legal or terms page yourself
- **Note:** Policy memorandum for the 2024 elections. published_at is the year only (the page gives no exact date).
- **Preview (2026-12-10):**
  - 2024-01-01 | Fluvius: Memorandum 2024 | 1244 chars | https://over.fluvius.be/nl/over-ons/memorandum-2024
- [ ] terms read and acceptable  - [ ] right company and speaker  - [ ] content is relevant  - [ ] config and fence ok

### [12] Sibelga: news

- **Company / kind:** Sibelga, news
- **Speaker:** Sibelga: the company itself
- **Start URL:** https://www.sibelga.be/nl/rss/news  (page given: https://www.sibelga.be/nl/nieuws)
- **How it is read:** RSS feed
- **Fence / pacing:** www.sibelga.be; daily, max 20 items, 1.5 s between requests; group `companies`
- **robots.txt at onboarding (2026-12-10):** allowed
- **Terms links to read:** none found on the home page; look for a legal or terms page yourself
- **Note:** Sibelga news feed (Dutch), on the page's own host www.sibelga.be. The page advertises https://sibelga.be/nl/rss/news, which is outside the www host fence.
- **Preview (2026-12-10):**
  - 2026-12-01 | Drie onderscheidingen in enkele maanden tijd voor ons mobiliteits- en  | 3793 chars | https://www.sibelga.be/nl/nieuws/2026/12/drie-onderscheidingen-in-enkele-maanden-tijd-voor-ons-mobiliteits-en-veiligheidsbeleid
  - 2026-11-24 | Automatische uitlezing van slimme meters vanaf 2027 | 4492 chars | https://www.sibelga.be/nl/nieuws/2026/11/automatische-uitlezing-van-slimme-meters-vanaf-2027
- [ ] terms read and acceptable  - [ ] right company and speaker  - [ ] content is relevant  - [ ] config and fence ok

### [13] Sibelga: memorandum 2024

- **Company / kind:** Sibelga, positions
- **Speaker:** Sibelga: the company itself
- **Start URL:** https://www.sibelga.be/fr/nouvelles/2024/02/explorez-notre-memorandum-
- **How it is read:** fixed document(s) (document_list)
- **Fence / pacing:** www.sibelga.be; weekly, max 20 items, 1.5 s between requests; group `companies`
- **robots.txt at onboarding (2026-12-10):** allowed
- **Terms links to read:** https://www.sibelga.be/fr/conditions
- **Note:** Article presenting Sibelga's 2024 memorandum (French).
- **Preview (2026-12-10):**
  - 2024-02-23 | Sibelga: Explorez notre mémorandum | 2323 chars | https://www.sibelga.be/fr/nouvelles/2024/02/explorez-notre-memorandum-
- [ ] terms read and acceptable  - [ ] right company and speaker  - [ ] content is relevant  - [ ] config and fence ok

### [14] Sibelga: electrification and investments

- **Company / kind:** Sibelga, positions
- **Speaker:** Sibelga: the company itself
- **Start URL:** https://www.sibelga.be/en/about-sibelga/projects-challenges/electrification-and-investments-sibelga-looks-ahead
- **How it is read:** fixed document(s) (document_list)
- **Fence / pacing:** www.sibelga.be; weekly, max 20 items, 1.5 s between requests; group `companies`
- **robots.txt at onboarding (2026-12-10):** allowed
- **Terms links to read:** https://www.sibelga.be/en/conditions
  - ignored (articles whose title merely contains a word like 'terms', e.g. 'Heads of Terms'): 1 link(s)
- **Note:** Sibelga's outlook on electrification and grid investment (English).
- **Preview (2026-12-10):**
  - (no date) | Sibelga: Electrification and investments, Sibelga looks ahead | 5253 chars | https://www.sibelga.be/en/about-sibelga/projects-challenges/electrification-and-investments-sibelga-looks-ahead
- [ ] terms read and acceptable  - [ ] right company and speaker  - [ ] content is relevant  - [ ] config and fence ok

### [15] Next Kraftwerke: news (group)

- **Company / kind:** Next Kraftwerke, news
- **Speaker:** Next Kraftwerke: the company itself
- **Start URL:** https://www.next-kraftwerke.com/news
- **How it is read:** the site's sitemap, URLs matching a pattern
  - sitemap: https://www.next-kraftwerke.com/sitemap.xml; pattern `^https://www\.next-kraftwerke\.com/news/[a-z][a-z0-9-]+$`
- **Fence / pacing:** www.next-kraftwerke.com; daily, max 20 items, 1.5 s between requests; group `companies`
- **robots.txt at onboarding (2026-12-10):** allowed
- **Terms links to read:** https://www.next-kraftwerke.com/legal-notice
- **Note:** Group news of Next Kraftwerke GmbH (Germany, Shell group), the tracked company itself; covers all countries, not only Belgium. The news list is built in the browser, so the sitemap is read.
- **Preview (2026-12-10):**
  - (no date) | Power-to-Gas plant from the Next Pool is awarded with the Bavarian Ene | 1803 chars | https://www.next-kraftwerke.com/news/power-to-gas-plant-from-the-next-pool-is-awarded-with-the-bavarian-energy-price
  - (no date) | Next Kraftwerke and ju:niz Energy sign seven-year tolling agreement fo | 4584 chars | https://www.next-kraftwerke.com/news/battery-storage-bess-juniz-energy
- [ ] terms read and acceptable  - [ ] right company and speaker  - [ ] content is relevant  - [ ] config and fence ok

### [16] Next Kraftwerke: news (Next Kraftwerke Belgium)

- **Company / kind:** Next Kraftwerke, news
- **Speaker:** Next Kraftwerke Belgium: a SUBSIDIARY of the tracked company (not group-level statements)
- **Start URL:** https://www.next-kraftwerke.be/news
- **How it is read:** the site's sitemap, URLs matching a pattern
  - sitemap: https://www.next-kraftwerke.be/sitemap.xml; pattern `/news/[a-z][a-z0-9-]+$`
- **Fence / pacing:** www.next-kraftwerke.be; daily, max 20 items, 1.5 s between requests; group `companies`
- **robots.txt at onboarding (2026-12-10):** allowed
- **Terms links to read:** https://www.next-kraftwerke.be/en/legal-notice
- **Note:** Belgian subsidiary's own news. Few recent items; the news list is built in the browser, so the sitemap is read.
- **Preview (2026-12-10):**
  - (no date) | First Belgian Virtual Power Plant replacing services of large nuclear  | 4853 chars | https://www.next-kraftwerke.be/en/news/virtual-power-plant-replacing-services-of-nuclear-and-gas-units
- [ ] terms read and acceptable  - [ ] right company and speaker  - [ ] content is relevant  - [ ] config and fence ok

### [17] Yuso: press releases

- **Company / kind:** Yuso, press
- **Speaker:** Yuso: the company itself
- **Start URL:** https://yuso.com/en/press-releases
- **How it is read:** the site's sitemap, URLs matching a pattern
  - sitemap: https://yuso.com/en/sitemap.xml; pattern `/en/press-releases/.`
- **Fence / pacing:** yuso.com; daily, max 20 items, 1.5 s between requests; group `companies`
- **robots.txt at onboarding (2026-12-10):** allowed
- **Terms links to read:** https://yuso.com/en/legal, https://yuso.com/en/legal/privacy-policy
- **Note:** English press releases; the list is built in the browser, so the sitemap is read. Few releases a year, so 2 years back.
- **Preview (2026-12-10):**
  - (no date) | Yuso Begins Operating Baltics' Largest Battery Energy Storage System i | 4661 chars | https://yuso.com/en/press-releases/yuso-begins-operating-baltics-largest-battery-energy-storage-system-in-estonia
  - (no date) | GIGA Giraffe and Yuso: The first 4-hour battery in the Netherlands! | 1745 chars | https://yuso.com/en/press-releases/giga-giraffe-en-yuso-de-eerste-4-uurs-batterij-van-nederland
- [ ] terms read and acceptable  - [ ] right company and speaker  - [ ] content is relevant  - [ ] config and fence ok

### [18] Yuso: insights

- **Company / kind:** Yuso, positions
- **Speaker:** Yuso: the company itself
- **Start URL:** https://yuso.com/en/discover
- **How it is read:** the site's sitemap, URLs matching a pattern
  - sitemap: https://yuso.com/en/sitemap.xml; pattern `/en/discover/.`
- **Fence / pacing:** yuso.com; weekly, max 20 items, 1.5 s between requests; group `companies`
- **robots.txt at onboarding (2026-12-10):** allowed
- **Terms links to read:** https://yuso.com/en/legal, https://yuso.com/en/legal/privacy-policy
- **Note:** Yuso's insight articles (market views); the page is a list built in the browser, so the sitemap is read.
- **Preview (2026-12-10):**
  - (no date) | Withthegrid now YUSO Certified for the Belgian market | 5989 chars | https://yuso.com/en/discover/withthegrid-now-yuso-certified-for-the-belgian-market
  - (no date) | The Human Factor in the age of AI | 3594 chars | https://yuso.com/en/discover/the-human-factor-in-the-age-of-ai
- [ ] terms read and acceptable  - [ ] right company and speaker  - [ ] content is relevant  - [ ] config and fence ok

### [19] Scholt Energy: latest news (Belgium)

- **Company / kind:** Scholt Energy, news
- **Speaker:** Scholt Energy: the company itself
- **Start URL:** https://scholt.com/nl-be/insights/laatste-nieuws/rss.xml  (page given: https://scholt.com/nl-be/insights/laatste-nieuws)
- **How it is read:** RSS feed
- **Fence / pacing:** scholt.com; daily, max 20 items, 1.5 s between requests; group `companies`
- **robots.txt at onboarding (2026-12-10):** allowed
- **Terms links to read:** https://scholt.com/legal, https://scholt.com/legal/meter-readings, https://scholt.com/legal#energy-labels, https://scholt.com/legal/disclaimer, https://scholt.com/legal/privacy-statement
- **Note:** Belgian (nl-be) edition of Scholt Energy's news; the page advertises this feed.
- **Preview (2026-12-10):**
  - 2026-11-23 | Waarom Noors gas de Belgische elektriciteitsprijs beïnvloedt | 8085 chars | https://scholt.com/nl-be/insights/laatste-nieuws/waarom-noors-gas-de-belgische-elektriciteitsprijs-be%C3%AFnvloedt
  - 2026-10-26 | Hoe evenementenbedrijf Kachet grip houdt op energiekosten | 5397 chars | https://scholt.com/nl-be/insights/laatste-nieuws/grip-op-energiekosten-de-aanpak-van-kachet
- [ ] terms read and acceptable  - [ ] right company and speaker  - [ ] content is relevant  - [ ] config and fence ok

### [20] Parkwind: news (JERA Nex bp, parent)

- **Company / kind:** Parkwind, news
- **Speaker:** JERA Nex bp: the PARENT group (not the company's own statements)
- **Start URL:** https://www.jnbp.com/news/
- **How it is read:** the site's sitemap, URLs matching a pattern
  - sitemap: https://www.jnbp.com/post-sitemap.xml; pattern `^https://www\.jnbp\.com/(?!ja/|cy/)[a-z0-9-]+/?$`
- **Fence / pacing:** www.jnbp.com; daily, max 20 items, 1.5 s between requests; group `companies`
- **robots.txt at onboarding (2026-12-10):** allowed
- **Terms links to read:** https://www.jnbp.com/privacy/, https://www.jnbp.com/compliance/
- **Note:** Parkwind is part of JERA Nex bp; this is the PARENT's news (worldwide, incl. UK projects), not Parkwind's own statements. parkwind.eu/news redirects here. Japanese (/ja/) and Welsh (/cy/) copies are left out.
- **Preview (2026-12-10):**
  - 2026-11-26 | From planning to operation: Meet Maaike Ortibus | 3338 chars | https://www.jnbp.com/from-planning-to-operation-meet-maaike-ortibus/
  - 2026-11-19 | Bringing the pieces together: Meet Tom Hudson | 3282 chars | https://www.jnbp.com/bringing-the-pieces-together-meet-tom-hudson/
- [ ] terms read and acceptable  - [ ] right company and speaker  - [ ] content is relevant  - [ ] config and fence ok

### [21] Otary: news

- **Company / kind:** Otary, news
- **Speaker:** Otary: the company itself
- **Start URL:** https://www.otary.be/en/news/rss  (page given: https://www.otary.be/en/news)
- **How it is read:** RSS feed
- **Fence / pacing:** www.otary.be; daily, max 20 items, 1.5 s between requests; group `companies`
- **robots.txt at onboarding (2026-12-10):** allowed
- **Terms links to read:** https://www.otary.be/disclaimer, https://www.otary.be/en/disclaimer
- **Note:** Otary news feed (English); the page advertises it. Newest item on 2026-12-10 was from 2024-07: low activity.
- **Preview (2026-12-10):**
  - 2024-07-12 | Eneco, Ocean Winds & Otary form strategic consortium to jointly pursue | 5599 chars | https://www.otary.be/en/news/detail/eneco-ocean-winds-otary-form-strategic-consortium-to-jointly-pursue-the-offshore-wind-princess-elisabeth-concession-in-belgium?utm_source=feed&utm_medium=rss&utm_campaign=eneco-ocean-winds-otary-form-strategic-consortium-to-jointly-pursue-the-offshore-wind-princess-elisabeth-concession-in-belgium
  - 2024-05-01 | Leg het mij uit | The job Marine Coördinator @ Otary - find out more h | 149 chars | https://www.otary.be/en/news/detail/leg-het-mij-uit-the-job-marine-coordinator-otary-find-out-more-here?utm_source=feed&utm_medium=rss&utm_campaign=leg-het-mij-uit-the-job-marine-coordinator-otary-find-out-more-here
- [ ] terms read and acceptable  - [ ] right company and speaker  - [ ] content is relevant  - [ ] config and fence ok

### [22] ArcelorMittal Belgium: news

- **Company / kind:** ArcelorMittal Belgium, news
- **Speaker:** ArcelorMittal Belgium: the company itself
- **Start URL:** https://belgium.arcelormittal.com/en/news-publications/news
- **How it is read:** the site's sitemap, URLs matching a pattern
  - sitemap: https://belgium.arcelormittal.com/sitemap.xml; pattern `/nieuws-publicaties/nieuws/[a-z0-9-]+$`
- **Fence / pacing:** belgium.arcelormittal.com; daily, max 20 items, 1.5 s between requests; group `companies`
- **robots.txt at onboarding (2026-12-10):** allowed
- **Terms links to read:** none found on the home page; look for a legal or terms page yourself
- **Note:** The English news list is built in the browser; the site's sitemap lists the news under the Dutch path (/nieuws-publicaties/nieuws/), so those are read.
- **Preview (2026-12-10):**
  - (no date) | Dag van de Vrijwilliger - samen maken we het verschil! | 1568 chars | https://belgium.arcelormittal.com/nieuws-publicaties/nieuws/dag-van-de-vrijwilliger-2025
  - (no date) | Volunteer day: samen maken we het verschil | 2198 chars | https://belgium.arcelormittal.com/nieuws-publicaties/nieuws/dag-van-de-vrijwilliger
- [ ] terms read and acceptable  - [ ] right company and speaker  - [ ] content is relevant  - [ ] config and fence ok

### [23] BASF Antwerpen: news

- **Company / kind:** BASF Antwerpen, news
- **Speaker:** BASF Antwerpen: the company itself
- **Start URL:** https://www.basf.com/be/nl/who-we-are/Group-Companies/BASF-Antwerpen/News
- **How it is read:** the site's sitemap, URLs matching a pattern
  - sitemap: https://www.basf.com/dam/sitemaps/basf/www/be/nl.xml; pattern `/BASF-Antwerpen/News/\d{8}$`
- **Fence / pacing:** www.basf.com; daily, max 20 items, 1.5 s between requests; group `companies`
- **robots.txt at onboarding (2026-12-10):** allowed
- **Terms links to read:** https://www.basf.com/be/en/legal/contact1, https://www.basf.com/be/en/legal/e-business, https://www.basf.com/be/en/legal/disclaimer, https://www.basf.com/be/en/legal/credits, https://www.basf.com/be/en/legal/data-protection, https://www.basf.com/be/en/legal/data-protection-at-basf
- **Note:** BASF Antwerpen's own site news, hosted on the website of its parent BASF SE (www.basf.com). The list is built in the browser, so the Belgian sitemap is read.
- **Preview (2026-12-10):**
  - 2026-10-19 | BASF en HSCC onderzoeken mogelijke joint venture in de polyamide 6-waa | 5607 chars | https://www.basf.com/be/nl/who-we-are/Group-Companies/BASF-Antwerpen/News/20261019
  - 2026-06-25 | Infrabel, BASF en Combinant in laatste rechte lijn van strategisch spo | 8014 chars | https://www.basf.com/be/nl/who-we-are/Group-Companies/BASF-Antwerpen/News/20260625
- [ ] terms read and acceptable  - [ ] right company and speaker  - [ ] content is relevant  - [ ] config and fence ok

## Not proposed (blockers, for information)

See `not_registered` in `common/market_party_sources.json`. ORES news is held back until `review/collector-charset` is reviewed. Without that fix the collector would store garbled text. **Do not approve an ORES source before that fix is merged.**

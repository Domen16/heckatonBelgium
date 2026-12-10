-- Market parties a Key Account / Stakeholder Manager at Elia meets: producers and suppliers, DSOs, flexibility
-- aggregators (BSPs), offshore wind and large grid users. Asked for by the user (Domen) on 2026-12-10 ("add the
-- market parties as tracked companies"). Uses add_company() (needs 'propose'), so the resolver's rules apply and an
-- existing organisation with the same name or alias is reused, never duplicated. Aliases let documents, news and the
-- reference list (common/asset_owners.json) resolve to them. Descriptions state each one's public role only.
-- Safe to re-run.
BEGIN;
SET LOCAL app.actor  = 'domen';
SET LOCAL app.reason = 'market parties for the Key Account Manager persona (user asked 2026-12-10)';

CREATE TEMP TABLE mp (name text, country text, description text, aliases text[]) ON COMMIT DROP;
INSERT INTO mp VALUES
 ('ENGIE', 'FR', 'Energy group; in Belgium producer and supplier through Electrabel (nuclear plants Doel and Tihange, gas plants, Coo pumped storage).', ARRAY['Electrabel', 'ENGIE Electrabel', 'Engie Belgium', 'Engie']),
 ('Luminus', 'BE', 'Belgian electricity producer and supplier, part of the EDF group (gas plants such as Ringvaart and Seraing, wind, hydro).', ARRAY['EDF Luminus']),
 ('TotalEnergies', 'FR', 'Energy group; in Belgium supplier (TotalEnergies Power & Gas Belgium) and operator of the Marcinelle gas plant.', ARRAY['TotalEnergies Power & Gas Belgium', 'Total Direct Energie', 'Direct Energie']),
 ('Eneco Belgium', 'BE', 'Electricity and gas supplier and renewable producer in Belgium, part of the Eneco group.', ARRAY['Eneco']),
 ('Fluvius', 'BE', 'Distribution system operator for electricity and gas in Flanders.', ARRAY['Fluvius System Operator']),
 ('ORES', 'BE', 'Distribution system operator for electricity and gas in most of Wallonia.', ARRAY['ORES Assets']),
 ('Sibelga', 'BE', 'Distribution system operator for electricity and gas in the Brussels-Capital Region.', ARRAY[]::text[]),
 ('Flexcity', 'BE', 'Flexibility aggregator and balancing service provider (Veolia group).', ARRAY[]::text[]),
 ('Next Kraftwerke', 'DE', 'Virtual power plant operator and flexibility aggregator active in Belgium (Shell group).', ARRAY['Next Kraftwerke Belgium']),
 ('Yuso', 'BE', 'Belgian energy supplier and flexibility aggregator.', ARRAY[]::text[]),
 ('Scholt Energy', 'NL', 'Energy supplier and flexibility service provider active in Belgium and the Netherlands.', ARRAY[]::text[]),
 ('Parkwind', 'BE', 'Belgian offshore wind developer and operator (part of JERA Nex).', ARRAY['JERA Nex']),
 ('Otary', 'BE', 'Belgian offshore wind company behind the Rentel and SeaMade wind farms.', ARRAY['Otary RS']),
 ('ArcelorMittal Belgium', 'BE', 'Steel producer; large industrial grid user (Ghent site, home of the Knippegroen power plant).', ARRAY['ArcelorMittal Gent']),
 ('BASF Antwerpen', 'BE', 'Chemical site in the port of Antwerp; large industrial grid user.', ARRAY['BASF Antwerp']);

-- add_company() checks that the actor may propose; the actor is the user who asked
SELECT name, add_company('domen', name, country, description) AS id INTO TEMP mp_ids FROM mp;

INSERT INTO entity_aliases (alias_norm, alias, entity_id, origin)
SELECT DISTINCT lower(regexp_replace(a, '\s+', ' ', 'g')), a, i.id, 'manual'
FROM mp JOIN mp_ids i USING (name), unnest(mp.aliases) a
WHERE NOT EXISTS (SELECT 1 FROM entity_aliases x WHERE x.alias_norm = lower(regexp_replace(a, '\s+', ' ', 'g'))
                                                  AND x.entity_id = i.id);

SELECT i.name, i.id, c.org_type, (SELECT count(*) FROM entity_aliases a WHERE a.entity_id = i.id) AS aliases
FROM mp_ids i LEFT JOIN companies c ON c.id = i.id ORDER BY i.name;
COMMIT;

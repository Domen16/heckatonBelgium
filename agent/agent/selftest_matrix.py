"""Selftest: stakeholder matrix topic merge (migration 43) and consultation respondents. No model calls, $0.

  python -m agent.selftest_matrix
"""
from __future__ import annotations

import os
import sys

import psycopg

from .positions import respondents_in

ACER = """Responses
See the responses received:
EDF
Eurelectric
Europex
(Additional information)
ETE
Next steps
ACER will take a decision by
"""
CREG_LIST = """Résultats
Commentaires reçus (6)
Elia
Febeg
Febeliec
BSTOR
Etapes suivantes
La consultation a montré que les répondants voient une valeur ajoutée."""
CREG_INLINE = "Résultats\nRéponses reçues : FEBELIEC et VREG\nRapport de consultation\n"
CREG_LINKS = "Résultats\nRapport de consultation\nRéponses reçues des répondants individuels\nDécision fixant la ..."
NONE = "La CREG vous invite à lui faire part de vos éventuelles remarques. Résultats de la procédure d'achat."

MERGES = [  # (agent key, model wording) -> matrix key
    ("tariffs", "Tariffs", "tariffs"), ("tariffs", "Network tariffs", "tariffs"),
    ("storage", "Storage", "storage"), ("storage", "Energy storage", "storage"),
    ("technology", "Grid technology", "grid_tech"), ("balancing", "Balancing", "balancing"),
    ("balancing", "Imbalance and balancing: Imbalance prices, balancing markets", "balancing"),
    ("network_codes", "Network codes (EB GL, SO GL …)", "network_codes"),
    ("network_codes", "network codes (EB GL, SO GL ...)", "network_codes"),
    ("network_codes", "European network codes and guidelines", "network_codes"),
    ("network_codes", "cybersecurity", "cybersecurity"),
    (None, "cybersecurity performance in electricity networks", "cybersecurity"),
    ("network_codes", "Other", "network_codes"), ("other", "Other", "other"), (None, "something new", "other"),
]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    fails = 0

    def check(name, got, want):
        nonlocal fails
        ok = got == want
        fails += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {name}: {got!r}" + ("" if ok else f" (want {want!r})"))

    check("ACER list", [n for n, _ in respondents_in(ACER)], ["EDF", "Eurelectric", "Europex", "ETE"])
    check("ACER quote is page text", respondents_in(ACER)[0][1].startswith("See the responses received"), True)
    check("CREG list", [n for n, _ in respondents_in(CREG_LIST)], ["Elia", "Febeg", "Febeliec", "BSTOR"])
    check("CREG inline", [n for n, _ in respondents_in(CREG_INLINE)], ["FEBELIEC", "VREG"])
    check("CREG links only: no names", respondents_in(CREG_LINKS), [])
    check("no list", respondents_in(NONE), [])

    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        for key, label, want in MERGES:
            got = conn.execute("SELECT position_topic_key(%s, %s)", (key, label)).fetchone()[0]
            check(f"merge {label!r} ({key})", got, want)
        dup = conn.execute("""SELECT count(*) FROM (SELECT company_id, matrix_topic_key FROM matrix_positions
                              GROUP BY 1, 2) x""").fetchone()[0]
        cells = conn.execute("SELECT count(DISTINCT (company_id, topic)) FROM matrix_positions").fetchone()[0]
        check("merged cells <= raw cells", dup <= cells, True)
        bad = conn.execute("""SELECT count(*) FROM consultation_respondents r JOIN approved_sources s ON s.id = r.source_id
                              WHERE position(split_part(r.quote, ' ', 1) IN s.raw_text) = 0""").fetchone()[0]
        check("every respondents quote starts with page text", bad, 0)
    print("PASS" if not fails else f"{fails} FAILED")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

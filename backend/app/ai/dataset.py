"""Training data for the local classifier, and agreement between labellers.

Target label per item: the human label if a colleague reviewed it, else the teacher (Claude) label,
corrected by thumbs-down feedback ("not relevant" sets importance to none).
Splits (fixed by item id, so they stay stable between exports):
- test:  items with a human label (the gold set the student is judged on);
- valid: about 10% of teacher-labelled items;
- train: the rest.
DPO pairs: the human label (chosen) against the local model's different label (rejected).
"""
from __future__ import annotations

import json
from typing import Iterator

from psycopg.rows import dict_row

from .. import db
from . import taxonomy

FIELDS = taxonomy.LABEL_FIELDS


def _bucket(news_id: int) -> int:
    return (news_id * 2654435761) % 4294967296 % 100


def _items() -> list[dict]:
    with db.pool.connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("""SELECT n.id, n.source, n.title, n.summary, n.language, n.published_at,
                                  jsonb_object_agg(l.labeler, jsonb_build_object(
                                      'importance', l.importance, 'products', l.products, 'item_type', l.item_type,
                                      'markets', l.markets, 'companies', l.companies, 'stance', l.stance, 'model', l.model))
                                      AS labels,
                                  (SELECT sum(rating) FROM feedback f WHERE f.kind = 'news' AND f.target_id = n.id) AS votes
                           FROM news_items n JOIN news_labels l ON l.news_id = n.id
                           GROUP BY n.id ORDER BY n.id""")
            return cur.fetchall()


def target(item: dict) -> tuple[dict, str] | None:
    labels = item["labels"]
    if "human" in labels:
        return taxonomy.normalise(labels["human"]), "human"
    if "claude" in labels:
        lab = taxonomy.normalise(labels["claude"])
        if (item.get("votes") or 0) < 0:
            lab = {**lab, "importance": "none", "products": []}
        return lab, "claude"
    return None


def _example(item: dict, label: dict) -> dict:
    return {"messages": [{"role": "system", "content": taxonomy.SYSTEM_PROMPT},
                         {"role": "user", "content": taxonomy.item_text(item)},
                         {"role": "assistant", "content": taxonomy.target_json(label)}]}


def export(split: str) -> Iterator[str]:
    """JSONL lines for split in train | valid | test | dpo."""
    for it in _items():
        t = target(it)
        if t is None:
            continue
        label, origin = t
        if split == "dpo":
            local = it["labels"].get("local")
            if origin == "human" and local:
                rejected = taxonomy.normalise(local)
                if taxonomy.target_json(rejected) != taxonomy.target_json(label):
                    yield json.dumps({"system": taxonomy.SYSTEM_PROMPT, "prompt": taxonomy.item_text(it),
                                      "chosen": taxonomy.target_json(label), "rejected": taxonomy.target_json(rejected)},
                                     ensure_ascii=False) + "\n"
            continue
        where = "test" if origin == "human" else ("valid" if _bucket(it["id"]) < 10 else "train")
        if where == split:
            yield json.dumps(_example(it, label), ensure_ascii=False) + "\n"


def _f1(pairs: list[tuple[list[str], list[str]]]) -> float | None:
    tp = fp = fn = 0
    for pred, gold in pairs:
        p, g = set(pred or []), set(gold or [])
        tp, fp, fn = tp + len(p & g), fp + len(p - g), fn + len(g - p)
    return round(2 * tp / (2 * tp + fp + fn), 3) if (tp + fp + fn) else None


def compare(a: list[dict], b: list[dict]) -> dict:
    """How often labeller a agrees with labeller b (b is the reference)."""
    n = len(a)
    if not n:
        return {"n": 0}
    rel = sum((x["importance"] != "none") == (y["importance"] != "none") for x, y in zip(a, b))
    tp = sum(x["importance"] != "none" and y["importance"] != "none" for x, y in zip(a, b))
    pred_pos = sum(x["importance"] != "none" for x in a)
    gold_pos = sum(y["importance"] != "none" for y in b)
    return {"n": n, "relevant_accuracy": round(rel / n, 3),
            "relevant_precision": round(tp / pred_pos, 3) if pred_pos else None,
            "relevant_recall": round(tp / gold_pos, 3) if gold_pos else None,
            "importance_exact": round(sum(x["importance"] == y["importance"] for x, y in zip(a, b)) / n, 3),
            "item_type_exact": round(sum(x["item_type"] == y["item_type"] for x, y in zip(a, b)) / n, 3),
            "products_f1": _f1([(x["products"], y["products"]) for x, y in zip(a, b)])}


def stats() -> dict:
    items = _items()
    counts: dict[str, int] = {}
    for it in items:
        for k in it["labels"]:
            counts[k] = counts.get(k, 0) + 1
    out = {"labelled_items": len(items), "by_labeler": counts, "agreement": {}}
    for a, b in (("local", "claude"), ("local", "human"), ("claude", "human")):
        both = [it["labels"] for it in items if a in it["labels"] and b in it["labels"]]
        out["agreement"][f"{a}_vs_{b}"] = compare([taxonomy.normalise(x[a]) for x in both], [taxonomy.normalise(x[b]) for x in both])
    out["splits"] = {s: sum(1 for _ in export(s)) for s in ("train", "valid", "test", "dpo")}
    with db.pool.connection() as conn:
        out["feedback"] = {r[0]: {"up": r[1], "down": r[2]} for r in conn.execute(
            "SELECT kind, count(*) FILTER (WHERE rating > 0), count(*) FILTER (WHERE rating < 0) FROM feedback GROUP BY kind")}
        out["unlabelled"] = conn.execute("""SELECT count(*) FROM news_items n WHERE n.scope <> 'general'
                                            AND NOT EXISTS (SELECT 1 FROM news_labels l WHERE l.news_id = n.id)""").fetchone()[0]
    return out

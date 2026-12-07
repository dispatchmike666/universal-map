#!/usr/bin/env python3
"""Step 2: merge a fetch run (raw/<category>/) into the saved database (store/<category>.json.gz).

The store is the knowledge base. A full run rebuilds it from scratch (first build, monthly refresh).
An update run (fetch.py --only-new) only adds titles that were not in it yet.
Refuses to merge a download that did not finish.

    python ingest.py --category movies
"""
import argparse
import gzip
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))  # needed under python -I
from categories import CATEGORIES, kinds, paths  # noqa: E402

RAW = STORE = None   # set in main()
YEAR_RE = re.compile(r"^[+-]?(\d{4})")


def qid(uri):
    return uri.rsplit("/", 1)[-1]


def read_rows(prefix):
    rows = []
    for p in sorted(RAW.glob(prefix + "_*.json")):
        if p.name != "_meta.json":
            rows.extend(json.loads(p.read_text()))
    return rows


def year_of(s):
    m = YEAR_RE.match(s or "")
    return int(m.group(1)) if m else None


def label_rank(lang):
    """plain en first, then en-gb/en-ca/..., then "mul" (Wikidata's shared label for names and titles that
    read the same in every language, which now replaces the English label for many of them)."""
    if lang == "en":
        return 0
    if lang.startswith("en-"):
        return 1
    return 2 if lang == "mul" else None


def load_store():
    if not STORE.exists():
        return {"items": {}}
    with gzip.open(STORE, "rt", encoding="utf-8") as f:
        return json.load(f)


def main():
    global RAW, STORE
    ap = argparse.ArgumentParser()
    ap.add_argument("--category", default="movies", choices=list(CATEGORIES))
    args = ap.parse_args()
    cfg = CATEGORIES[args.category]
    CLASSES, TRAITS, KIND_NAMES = cfg["classes"], cfg["traits"], kinds(cfg)
    RAW, STORE, _ = paths(args.category)
    meta = json.loads((RAW / "_meta.json").read_text()) if (RAW / "_meta.json").exists() else {}
    if not meta.get("complete"):
        raise SystemExit("raw/ is from a download that did not finish. Run fetch.py again (it resumes).")
    # a full run is authoritative: titles that no longer qualify drop out. An update run only adds.
    store = {"items": {}} if meta.get("mode") == "full" else load_store()

    # items in this run. Rows from items_*.json carry a plain-English label; rows from
    # items_alt_*.json carry none, and their labels come from altlabels_*.json (any English variant).
    fresh = {}
    for r in read_rows("items"):
        i = qid(r["f"]["value"])
        it = fresh.setdefault(i, {"label": None, "desc": "", "kind": None, "sl": 0, "year": None, "traits": {}, "_rank": 9})
        if "label" in r:
            it["label"], it["_rank"] = r["label"]["value"], 0
        it["sl"] = max(it["sl"], int(r["sl"]["value"]))
        if "desc" in r:
            it["desc"] = r["desc"]["value"]
        if it["kind"] is None:
            it["kind"] = KIND_NAMES.index(CLASSES[qid(r["cls"]["value"])])
        for k in ("date", "start"):
            y = year_of(r.get(k, {}).get("value"))
            if y and (it["year"] is None or y < it["year"]):
                it["year"] = y
    # many titles only have a regional English label (en-gb, en-ca...); prefer plain "en"
    for r in read_rows("altlabels"):
        i, lang = qid(r["f"]["value"]), r["ll"]["value"]
        rank = label_rank(lang)
        if i in fresh and rank is not None:
            if rank < fresh[i]["_rank"]:
                lab = r["label"]["value"]
                fresh[i]["label"], fresh[i]["_rank"] = (lab.title() if lab.isupper() and len(lab) > 4 else lab), rank
    for i in [i for i, it in fresh.items() if not it["label"] or re.fullmatch(r"Q\d+", it["label"])]:
        del fresh[i]   # no usable English label

    # traits in this run
    for trait in TRAITS:
        for r in read_rows(trait):
            i = qid(r["f"]["value"])
            if i in fresh:
                fresh[i]["traits"].setdefault(trait, {})[qid(r["v"]["value"])] = r.get("vl", {}).get("value")

    for r in read_rows("altdesc"):
        i = qid(r["f"]["value"])
        if i in fresh and not fresh[i]["desc"]:
            fresh[i]["desc"] = r["desc"]["value"]
    # names (people, studios...) without a plain English label
    best = {}
    for r in read_rows("vlabels"):
        v, lang = qid(r["f"]["value"]), r["ll"]["value"]
        rank = label_rank(lang)
        if rank is not None and rank < best.get(v, (9, None))[0]:
            lab = r["label"]["value"]
            best[v] = (rank, lab.title() if lab.isupper() and len(lab) > 4 else lab)
    for it in fresh.values():
        for values in it["traits"].values():
            for v, lab in values.items():
                if not lab and v in best:
                    values[v] = best[v][1]
    for it in fresh.values():
        it.pop("_rank", None)
    added = sum(1 for i in fresh if i not in store["items"])
    store["items"].update(fresh)   # each refreshed title replaces its old record whole

    STORE.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(STORE, "wt", encoding="utf-8", compresslevel=9) as f:
        json.dump(store, f, separators=(",", ":"), ensure_ascii=False)
    print(f"merged {len(fresh)} titles ({added} new). Store now holds {len(store['items'])}.")


if __name__ == "__main__":
    main()

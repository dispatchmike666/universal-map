#!/usr/bin/env python3
"""Step 2: turn the saved store (store.json.gz) into data/movies.json (items + weighted related links).

Score between two titles = cosine similarity of their trait vectors, where each trait is
weighted by (how much that kind of trait matters) x (how rare the shared value is).
Same director or franchise counts far more than "both are dramas". Explicit sequel /
adaptation links add a direct bonus. Standard library only.
"""
import argparse
import datetime
import gzip
import json
import math
import re
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).parent
OUT = HERE.parent / "data" / "movies.json"

KIND_NAMES = ["film", "animated film", "TV series", "miniseries", "anime series"]

# how much each kind of shared trait matters
WEIGHT = {"series": 5, "based_on": 6, "director": 3, "writer": 1.5, "composer": 2,
          "cast": 1.2, "company": 1.0, "genre": 0.9, "subject": 2, "location": 1.0,
          "country": 0.3, "language": 0.2, "decade": 0.6}
LABEL = {"series": "Franchise", "based_on": "Based on", "director": "Director", "writer": "Writer",
         "composer": "Composer", "cast": "Cast", "company": "Studio", "genre": "Genre",
         "subject": "Theme", "location": "Setting", "country": "Country", "language": "Language",
         "decade": "Era"}
# explicit item-to-item links: bonus added straight to the score
DIRECT = {"follows": 0.35, "followed_by": 0.35, "derivative": 0.30, "influenced_by": 0.20,
          "based_on": 0.25}

TOP_K = 20
MAX_DF_SHARE = 0.12   # ignore values shared by more than 12% of all titles (too generic)
MIN_SCORE = 0.02
MAX_SERIES_SIZE = 40
LISTY = re.compile(r"greatest|\bbest\b|\btop\s*\d|\blist of\b|\b\d{3,}\b|catalog|filmography|productions", re.I)


def main():
    argparse.ArgumentParser().parse_args()

    # ---- items and traits come from the persistent store (see ingest.py)
    with gzip.open(HERE / "store.json.gz", "rt", encoding="utf-8") as f:
        store = json.load(f)
    items = {}
    feats = defaultdict(dict)    # item id -> {(trait, value id): value label}
    for i, rec in store["items"].items():
        items[i] = {"id": i, "label": rec["label"], "desc": rec["desc"], "kind": rec["kind"],
                    "sl": rec["sl"], "year": rec["year"]}
    print(f"{len(items)} items")

    direct = defaultdict(dict)   # item id -> {other item id: bonus}
    for a, rec in store["items"].items():
        for trait, values in rec["traits"].items():
            for v, label in values.items():
                if trait in WEIGHT:
                    feats[a][(trait, v)] = label
                if trait in DIRECT and v in items and v != a:
                    direct[a][v] = max(direct[a].get(v, 0), DIRECT[trait])
                    direct[v][a] = max(direct[v].get(a, 0), DIRECT[trait])
    for i, it in items.items():
        if it["year"]:
            feats[i][("decade", str(it["year"] // 10 * 10))] = f"{it['year'] // 10 * 10}s"

    # ---- feature weights (rare shared values count more)
    N = len(items)
    df = defaultdict(int)
    for i in items:
        for f in feats[i]:
            df[f] += 1
    # Wikidata files rankings and catalogues ("BBC's 100 Greatest Films...") under "part of the series";
    # real franchises are small. Drop big or list-like series so they do not link unrelated titles.
    series_label = {}
    for i in items:
        for f, lab in feats[i].items():
            if f[0] == "series" and lab:
                series_label[f] = lab
    bad = {f for f in df if f[0] == "series"
           and (df[f] > MAX_SERIES_SIZE or LISTY.search(series_label.get(f, "")))}
    print(f"ignoring {len(bad)} list-like or oversized series")
    vec, norm = {}, {}
    names = {}
    for i in items:
        v = {}
        per_trait = defaultdict(int)   # a title with 25 episode directors or 60 cast members:
        for f in feats[i]:             # each one counts for less than a film's single director
            per_trait[f[0]] += 1
        for f, lab in feats[i].items():
            d = df[f]
            if d < 2 or d > N * MAX_DF_SHARE or f in bad:
                continue
            v[f] = WEIGHT[f[0]] * math.log(N / d) / math.sqrt(per_trait[f[0]])
            if lab:
                names[f] = f"{LABEL[f[0]]}: {lab}"
        vec[i] = v
        norm[i] = math.sqrt(sum(x * x for x in v.values())) or 1.0

    inverted = defaultdict(list)
    for i, v in vec.items():
        for f in v:
            inverted[f].append(i)

    # ---- pairwise scores
    ids = list(items)
    edges = {}
    for a in ids:
        acc = defaultdict(float)
        for f, wa in vec[a].items():
            for b in inverted[f]:
                if b != a:
                    acc[b] += wa * vec[b][f]
        scores = {b: s / (norm[a] * norm[b]) for b, s in acc.items()}
        for b, bonus in direct[a].items():
            scores[b] = scores.get(b, 0) + bonus
        ranked = []
        for b, s in scores.items():
            if s < MIN_SCORE:
                continue
            boost = 1 + 0.1 * math.log10(max(items[b]["sl"], 20) / 20)
            ranked.append((s * boost, b))
        ranked.sort(reverse=True)
        edges[a] = ranked[:TOP_K]

    # drop titles with almost no links, then index everything
    keep = [i for i in ids if len(edges[i]) >= 3]
    keep_set = set(keep)
    index = {i: n for n, i in enumerate(keep)}
    feature_table, feature_idx = [], {}

    def fidx(text):
        if text not in feature_idx:
            feature_idx[text] = len(feature_table)
            feature_table.append(text)
        return feature_idx[text]

    out_items, out_edges = [], []
    for a in keep:
        it = items[a]
        out_items.append([it["id"], it["label"], it["year"], it["sl"], it["desc"], it["kind"]])
        row = []
        for s, b in edges[a]:
            if b not in keep_set:
                continue
            shared = [f for f in vec[a] if f in vec[b]]
            shared.sort(key=lambda f: vec[a][f] * vec[b][f], reverse=True)
            why = [fidx(names[f]) for f in shared[:3] if f in names]
            row.append([index[b], round(s * 1000)] + why)
        out_edges.append(row)

    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps({
        "generated": datetime.date.today().isoformat(),
        "source": "Wikidata (CC0)",
        "kinds": KIND_NAMES,
        "features": feature_table,
        "items": out_items,
        "edges": out_edges,
    }, separators=(",", ":"), ensure_ascii=False))
    print(f"wrote {OUT} with {len(out_items)} titles, {OUT.stat().st_size / 1e6:.1f} MB")

    # ---- eyeball check
    for probe in ("Inception", "The Godfather", "Breaking Bad", "Spirited Away", "Toy Story"):
        m = [n for n, it in enumerate(out_items) if it[1] == probe]
        if not m:
            print(f"\n{probe}: not in data")
            continue
        n = m[0]
        print(f"\n{probe}:")
        for e in out_edges[n][:8]:
            why = "; ".join(feature_table[w] for w in e[2:])
            print(f"  {out_items[e[0]][1]} ({out_items[e[0]][2]})  {e[1]}  [{why}]")


if __name__ == "__main__":
    main()

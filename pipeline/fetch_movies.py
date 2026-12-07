#!/usr/bin/env python3
"""Step 1: pull films and TV series (plus their traits) from Wikidata into raw/ as JSON.

Re-running is cheap: every query result is cached in pipeline/raw/. Delete a file there
(or pass --fresh) to refetch it.

Two modes: a full run (all titles, used for the first build and a monthly refresh) and
--only-new (only titles not yet in store.json.gz, used weekly). Standard library only.
"""
import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

# QLever hosts a full copy of Wikidata and is fast. Wikidata's own server (query.wikidata.org/sparql)
# also works, but it was in an outage with a 1 request per minute limit and returned incomplete
# results, so QLever is the default. Use --endpoint and --pause to switch.
ENDPOINT = "https://qlever.dev/api/wikidata"
PREFIXES = """PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX wikibase: <http://wikiba.se/ontology#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX schema: <http://schema.org/>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
"""
PAUSE = 1.0   # seconds between queries
UA = "universal-map/0.1 (open knowledge-base builder; contact via repository)"
RAW = Path(__file__).parent / "raw"

# Wikidata classes we treat as "movie or TV"
CLASSES = {
    "Q11424": "film",
    "Q202866": "animated film",
    "Q5398426": "TV series",
    "Q1259759": "miniseries",
    "Q63952888": "anime series",
    "Q20650540": "animated film",   # anime film
    "Q506240": "film",              # television film
}
VALUES = " ".join("wd:" + c for c in CLASSES)

# trait name -> Wikidata property
TRAITS = {  # most valuable first, so a partial run is still useful
    "series": "P179",
    "director": "P57",
    "genre": "P136",
    "based_on": "P144",
    "follows": "P155",
    "followed_by": "P156",
    "derivative": "P4969",
    "composer": "P86",
    "writer": "P58",
    "company": "P272",
    "subject": "P921",
    "location": "P840",
    "influenced_by": "P737",
    "country": "P495",
    "language": "P364",
    "cast": "P161",
}

# popularity (number of Wikipedia/Wikidata language links) buckets, to keep each query small
TOP = 100000
BUCKETS_BIG = [(20, 25), (25, 30), (30, 40), (40, 60), (60, 100), (100, TOP)]   # cast only
BUCKETS_ITEMS = [(20, 30), (30, 60), (60, TOP)]
BUCKETS_SMALL = [(20, 40), (40, TOP)]


def sparql(query: str, tries: int = 12):
    url = ENDPOINT + "?" + urllib.parse.urlencode({"query": PREFIXES + query, "format": "json"})
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/sparql-results+json"})
    delay = 10
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)["results"]["bindings"]
        except urllib.error.HTTPError as e:
            wait = int(e.headers.get("Retry-After", 0) or 0) if e.code == 429 else 0
            wait = max(wait, 65 if e.code == 429 else delay)
            print(f"    retry {attempt + 1}/{tries} in {wait}s after HTTP {e.code}", file=sys.stderr, flush=True)
            time.sleep(wait)
            delay = min(delay * 2, 120)
        except Exception as e:  # network error, timeout
            print(f"    retry {attempt + 1}/{tries} after error: {e}", file=sys.stderr, flush=True)
            time.sleep(delay)
            delay = min(delay * 2, 120)
    raise RuntimeError("query kept failing")


def cached(name: str, query: str, fresh: bool):
    path = RAW / f"{name}.json"
    if path.exists() and not fresh:
        return json.loads(path.read_text())
    print(f"  fetching {name} ...")
    rows = sparql(query)
    path.write_text(json.dumps(rows))
    time.sleep(PAUSE)
    return rows


def store_ids():
    """Ids already in the saved database (empty if there is none yet)."""
    import gzip
    path = Path(__file__).parent / "store.json.gz"
    if not path.exists():
        return set()
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return {"http://www.wikidata.org/entity/" + i for i in json.load(f)["items"]}


def wd_list(uris):
    return " ".join("wd:" + u.rsplit("/", 1)[-1] for u in uris)


def main():
    global ENDPOINT, PAUSE
    ap = argparse.ArgumentParser()
    ap.add_argument("--fresh", action="store_true", help="ignore cache and refetch everything")
    ap.add_argument("--min-links", type=int, default=20, help="popularity cutoff (sitelinks)")
    ap.add_argument("--endpoint", default=ENDPOINT, help="SPARQL endpoint")
    ap.add_argument("--pause", type=float, default=PAUSE, help="seconds between queries (use 62 on query.wikidata.org during limits)")
    ap.add_argument("--only-new", action="store_true",
                    help="update mode: fetch only titles that are not in the saved database yet")
    args = ap.parse_args()
    ENDPOINT, PAUSE = args.endpoint, args.pause
    mode = "new" if args.only_new else "full"
    RAW.mkdir(exist_ok=True)

    # guard: never mix a full run and an update run in the same raw/ folder
    meta_path = RAW / "_meta.json"
    if meta_path.exists() and json.loads(meta_path.read_text()).get("mode") != mode:
        sys.exit("raw/ holds a different kind of run. Delete pipeline/raw/ and start again.")
    if not meta_path.exists():
        meta_path.write_text(json.dumps({"mode": mode, "started": time.strftime("%Y-%m-%d", time.gmtime())}))

    def clip(bs):
        return [(max(lo, args.min_links), hi) for lo, hi in bs if hi > args.min_links]

    def all_ids():
        everyone = set()
        for lo, hi in clip(BUCKETS_ITEMS):
            q = f"""
            SELECT DISTINCT ?f WHERE {{
              VALUES ?cls {{ {VALUES} }}
              ?f wdt:P31 ?cls; wikibase:sitelinks ?sl .
              FILTER(?sl >= {lo} && ?sl < {hi})
            }}"""
            everyone |= {r["f"]["value"] for r in cached(f"ids_{lo}_{hi}", q, args.fresh)}
        return everyone

    def fetch_titles(uris):
        """Class, popularity, year, every label and the English description for specific titles.
        Used for titles with no plain-English label (full run) and for all new titles (update run).
        QLever times out on language filters over many rows, so labels come unfiltered, in batches."""
        for k in range(0, len(uris), 150):
            ids = wd_list(uris[k:k + 150])
            n = k // 150
            cached(f"items_alt_{n}", f"""
            SELECT ?f ?cls ?sl ?date ?start WHERE {{
              VALUES ?f {{ {ids} }}
              VALUES ?cls {{ {VALUES} }}
              ?f wdt:P31 ?cls; wikibase:sitelinks ?sl .
              OPTIONAL {{ ?f wdt:P577 ?date }}
              OPTIONAL {{ ?f wdt:P580 ?start }}
            }}""", args.fresh)
            cached(f"altlabels_{n}", f"""
            SELECT ?f ?label ?ll WHERE {{
              VALUES ?f {{ {ids} }}
              ?f rdfs:label ?label . BIND(LANG(?label) AS ?ll)
            }}""", args.fresh)
            cached(f"altdesc_{n}", f"""
            SELECT ?f ?desc WHERE {{
              VALUES ?f {{ {ids} }}
              ?f schema:description ?desc . FILTER(LANG(?desc) = "en")
            }}""", args.fresh)

    if mode == "full":
        print("items", flush=True)
        for lo, hi in clip(BUCKETS_ITEMS):
            cached(f"items_{lo}_{hi}", f"""
            SELECT ?f ?label ?desc ?cls ?sl ?date ?start WHERE {{
              VALUES ?cls {{ {VALUES} }}
              ?f wdt:P31 ?cls; wikibase:sitelinks ?sl .
              FILTER(?sl >= {lo} && ?sl < {hi})
              ?f rdfs:label ?label . FILTER(LANG(?label) = "en")
              OPTIONAL {{ ?f schema:description ?desc . FILTER(LANG(?desc) = "en") }}
              OPTIONAL {{ ?f wdt:P577 ?date }}
              OPTIONAL {{ ?f wdt:P580 ?start }}
            }}""", args.fresh)
        # Many titles (The Godfather, for one) have no plain "en" label, only en-gb or the shared "mul".
        have = {r["f"]["value"] for lo, hi in clip(BUCKETS_ITEMS)
                for r in json.loads((RAW / f"items_{lo}_{hi}.json").read_text())}
        missing = sorted(all_ids() - have)
        print(f"{len(missing)} titles have no plain English label; fetching them in batches", flush=True)
        fetch_titles(missing)

        for trait, prop in TRAITS.items():
            print(trait, flush=True)
            for lo, hi in clip(BUCKETS_BIG if trait == "cast" else BUCKETS_SMALL):
                cached(f"{trait}_{lo}_{hi}", f"""
                SELECT ?f ?v ?vl WHERE {{
                  VALUES ?cls {{ {VALUES} }}
                  ?f wdt:P31 ?cls; wikibase:sitelinks ?sl .
                  FILTER(?sl >= {lo} && ?sl < {hi})
                  ?f wdt:{prop} ?v .
                  OPTIONAL {{ ?v rdfs:label ?vl . FILTER(LANG(?vl) = "en") }}
                }}""", args.fresh)
    else:
        new = sorted(all_ids() - store_ids())
        print(f"{len(new)} titles are new since the last build", flush=True)
        fetch_titles(new)
        for trait, prop in TRAITS.items():
            print(trait, flush=True)
            for k in range(0, len(new), 150):
                cached(f"{trait}_new_{k // 150}", f"""
                SELECT ?f ?v ?vl WHERE {{
                  VALUES ?f {{ {wd_list(new[k:k + 150])} }}
                  ?f wdt:{prop} ?v .
                  OPTIONAL {{ ?v rdfs:label ?vl . FILTER(LANG(?vl) = "en") }}
                }}""", args.fresh)

    # Names of people, studios, genres... that have no plain "en" label (Wikidata stores many as "mul")
    direct_only = {"follows", "followed_by", "derivative", "influenced_by"}
    unlabeled = sorted({r["v"]["value"] for t in TRAITS if t not in direct_only
                        for p in RAW.glob(f"{t}_*.json") for r in json.loads(p.read_text()) if "vl" not in r})
    print(f"{len(unlabeled)} names have no plain English label; fetching them in batches", flush=True)
    for k in range(0, len(unlabeled), 150):
        cached(f"vlabels_{k // 150}", f"""
        SELECT ?f ?label ?ll WHERE {{
          VALUES ?f {{ {wd_list(unlabeled[k:k + 150])} }}
          ?f rdfs:label ?label . BIND(LANG(?label) AS ?ll)
        }}""", args.fresh)

    meta = json.loads(meta_path.read_text())
    meta["complete"] = True   # ingest.py refuses to merge a run that did not finish
    meta_path.write_text(json.dumps(meta))
    print("done")


if __name__ == "__main__":
    main()

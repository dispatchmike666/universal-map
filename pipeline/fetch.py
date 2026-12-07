#!/usr/bin/env python3
"""Step 1: pull one category (movies, games...) and its traits from Wikidata into raw/<category>/.

    python fetch.py --category movies             full run: every title above the popularity cutoff
    python fetch.py --category movies --only-new  update run: only titles not yet in the saved database

Re-running is cheap: every query result is cached in raw/<category>/. Delete that folder (or pass
--fresh) to refetch. Standard library only.
"""
import argparse
import gzip
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))  # needed under python -I
from categories import CATEGORIES, paths  # noqa: E402

# QLever hosts a full copy of Wikidata and is fast. Wikidata's own server (query.wikidata.org/sparql)
# also works, but during an outage it returned incomplete results, so QLever is the default.
# QLever allows each client about 600 seconds of query time per hour; the script waits when told to.
ENDPOINT = "https://qlever.dev/api/wikidata"
UA = "universal-map/0.1 (open knowledge-base builder; contact via repository)"
PREFIXES = """PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX wikibase: <http://wikiba.se/ontology#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX schema: <http://schema.org/>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
"""
PAUSE = 1.0   # seconds between queries
RAW = None    # set in main()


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
    print(f"  fetching {name} ...", flush=True)
    rows = sparql(query)
    path.write_text(json.dumps(rows))
    time.sleep(PAUSE)
    return rows


def store_ids(store_path):
    """Ids already in the saved database (empty if there is none yet)."""
    if not store_path.exists():
        return set()
    with gzip.open(store_path, "rt", encoding="utf-8") as f:
        return {"http://www.wikidata.org/entity/" + i for i in json.load(f)["items"]}


def wd_list(uris):
    return " ".join("wd:" + u.rsplit("/", 1)[-1] for u in uris)


def main():
    global ENDPOINT, PAUSE, RAW
    ap = argparse.ArgumentParser()
    ap.add_argument("--category", default="movies", choices=list(CATEGORIES))
    ap.add_argument("--fresh", action="store_true", help="ignore cache and refetch everything")
    ap.add_argument("--endpoint", default=ENDPOINT, help="SPARQL endpoint")
    ap.add_argument("--pause", type=float, default=PAUSE, help="seconds between queries")
    ap.add_argument("--only-new", action="store_true",
                    help="update mode: fetch only titles that are not in the saved database yet")
    args = ap.parse_args()
    ENDPOINT, PAUSE = args.endpoint, args.pause
    cfg = CATEGORIES[args.category]
    RAW, store_path, _ = paths(args.category)
    mode = "new" if args.only_new else "full"
    RAW.mkdir(parents=True, exist_ok=True)

    classes = " ".join("wd:" + c for c in cfg["classes"])

    # guard: never mix a full run and an update run in the same raw folder
    meta_path = RAW / "_meta.json"
    if meta_path.exists() and json.loads(meta_path.read_text()).get("mode") != mode:
        sys.exit(f"{RAW} holds a different kind of run. Delete that folder and start again.")
    if not meta_path.exists():
        meta_path.write_text(json.dumps({"mode": mode, "started": time.strftime("%Y-%m-%d", time.gmtime())}))

    def all_ids():
        everyone = set()
        for lo, hi in cfg["buckets_items"]:
            q = f"""
            SELECT DISTINCT ?f WHERE {{
              VALUES ?cls {{ {classes} }}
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
              VALUES ?cls {{ {classes} }}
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
        for lo, hi in cfg["buckets_items"]:
            cached(f"items_{lo}_{hi}", f"""
            SELECT ?f ?label ?desc ?cls ?sl ?date ?start WHERE {{
              VALUES ?cls {{ {classes} }}
              ?f wdt:P31 ?cls; wikibase:sitelinks ?sl .
              FILTER(?sl >= {lo} && ?sl < {hi})
              ?f rdfs:label ?label . FILTER(LANG(?label) = "en")
              OPTIONAL {{ ?f schema:description ?desc . FILTER(LANG(?desc) = "en") }}
              OPTIONAL {{ ?f wdt:P577 ?date }}
              OPTIONAL {{ ?f wdt:P580 ?start }}
            }}""", args.fresh)
        # Many titles have no plain "en" label, only en-gb or the shared "mul" label.
        have = {r["f"]["value"] for lo, hi in cfg["buckets_items"]
                for r in json.loads((RAW / f"items_{lo}_{hi}.json").read_text())}
        missing = sorted(all_ids() - have)
        print(f"{len(missing)} titles have no plain English label; fetching them in batches", flush=True)
        fetch_titles(missing)

        for trait, prop in cfg["traits"].items():
            print(trait, flush=True)
            buckets = cfg["buckets_big"] if trait in cfg["big_traits"] else cfg["buckets_small"]
            for lo, hi in buckets:
                cached(f"{trait}_{lo}_{hi}", f"""
                SELECT ?f ?v ?vl WHERE {{
                  VALUES ?cls {{ {classes} }}
                  ?f wdt:P31 ?cls; wikibase:sitelinks ?sl .
                  FILTER(?sl >= {lo} && ?sl < {hi})
                  ?f wdt:{prop} ?v .
                  OPTIONAL {{ ?v rdfs:label ?vl . FILTER(LANG(?vl) = "en") }}
                }}""", args.fresh)
    else:
        new = sorted(all_ids() - store_ids(store_path))
        print(f"{len(new)} titles are new since the last build", flush=True)
        fetch_titles(new)
        for trait, prop in cfg["traits"].items():
            print(trait, flush=True)
            for k in range(0, len(new), 150):
                cached(f"{trait}_new_{k // 150}", f"""
                SELECT ?f ?v ?vl WHERE {{
                  VALUES ?f {{ {wd_list(new[k:k + 150])} }}
                  ?f wdt:{prop} ?v .
                  OPTIONAL {{ ?v rdfs:label ?vl . FILTER(LANG(?vl) = "en") }}
                }}""", args.fresh)

    # Names of people, studios, genres... that have no plain "en" label (Wikidata stores many as "mul")
    unlabeled = sorted({r["v"]["value"] for t in cfg["traits"] if t not in cfg["direct_only"]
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

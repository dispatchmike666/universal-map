# Universal Map

Type a movie or show and see what is related, as a map. Closer means more related. Click a bubble to re-center. Hover to see why two titles are linked.

## Run it

The page loads `data/movies.json`, so open it through a local server, not by double-clicking:

    python3 -m http.server 8000

then visit http://localhost:8000

## How the data works

The saved database is `pipeline/store.json.gz`. It is built once in bulk, then kept up to date cheaply.

1. `pipeline/fetch_movies.py` pulls films and series from Wikidata (through QLever) into `pipeline/raw/`.
   - Full run: about 11,000 titles. Used for the first build and a monthly refresh that catches edits.
   - `--only-new`: only titles that are not in the saved database yet. Used weekly. A typical week is a few dozen titles.
2. `pipeline/ingest.py` merges that download into the saved database. It refuses a download that did not finish.
3. `pipeline/build_movies.py` scores every pair of titles and writes `data/movies.json`. Shared rare traits (same director, franchise, composer) count far more than common ones (both are dramas). Sequels and adaptations get a direct bonus.
4. `.github/workflows/refresh-movies.yml` does steps 1 to 3 every Monday and commits the result.

First build: `cd pipeline && python3 fetch_movies.py && python3 ingest.py && python3 build_movies.py` (about 15 to 20 minutes; QLever sometimes asks the script to wait, and `raw/` keeps what it already has).

Data: Wikidata (CC0), read through QLever (qlever.dev), a fast public copy of Wikidata. Wikidata's own server was in an outage and returned incomplete results. The "Anything (Wikipedia)" mode uses live Wikipedia (CC BY-SA, credit required).

## Add a category

Copy the two pipeline scripts, change the Wikidata classes and traits, and add one `kbSource(...)` line to `SOURCES` in `index.html`.

# Universal Map

Type a movie, show or video game and see what is related, as a map. Closer means more related. Click a bubble to re-center. Hover to see why two titles are linked.

## Run it

The page loads its data files from `data/`, so open it through a local server, not by double-clicking:

    python3 -m http.server 8000

then visit http://localhost:8000

## How the data works

Each category (movies and TV, video games) has a saved database in `pipeline/store/`. It is built once in bulk, then kept up to date cheaply.

1. `pipeline/fetch.py --category movies` pulls titles and their traits from Wikidata (through QLever) into `pipeline/raw/`.
   - Full run: everything above the popularity cutoff. Used for the first build and a monthly refresh that catches edits.
   - `--only-new`: only titles that are not in the saved database yet. Used weekly. A typical week is a few dozen titles.
2. `pipeline/ingest.py --category movies` merges that download into the saved database. It refuses a download that did not finish.
3. `pipeline/build.py --category movies` scores every pair of titles and writes `data/movies.json`. Shared rare traits (same director, developer, franchise) count far more than common ones (both are dramas). Sequels and adaptations get a direct bonus.
4. `.github/workflows/refresh-data.yml` does steps 1 to 3 for every category each Monday and commits the result.

First build of a category: `cd pipeline && python3 fetch.py --category games && python3 ingest.py --category games && python3 build.py --category games`. QLever shares a time budget between its users, so the script sometimes waits a minute or more. `raw/` keeps what it already has, so you can stop and resume.

## Add a category

1. Add a block to `pipeline/categories.py` (Wikidata class, traits, weights). Copy `games` as a start.
2. Run the three steps above for it, and check the sample results the build prints.
3. Add one `kbSource(...)` line to `SOURCES` in `index.html`, and the name to the `for cat in ...` list in the workflow.

Data: Wikidata (CC0), read through QLever (qlever.dev), a fast public copy of Wikidata. Wikidata's own server was in an outage and returned incomplete results. The "Anything (Wikipedia)" mode uses live Wikipedia (CC BY-SA, credit required).

## Add a category

Copy the two pipeline scripts, change the Wikidata classes and traits, and add one `kbSource(...)` line to `SOURCES` in `index.html`.

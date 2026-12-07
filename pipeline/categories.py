"""Settings for each category. To add one: copy a block, change the Wikidata classes and traits,
then add one kbSource(...) line to SOURCES in index.html and the category to the weekly job.

Finding the ids: a Wikidata class is the "instance of" value (video game = Q7889), and a trait is a
property (developer = P178). Open any title on wikidata.org to see what it uses.
"""
from pathlib import Path

HERE = Path(__file__).parent
TOP = 100000


def paths(cat):
    """(raw download folder, saved database file, output file for the page)"""
    return HERE / "raw" / cat, HERE / "store" / f"{cat}.json.gz", HERE.parent / "data" / f"{cat}.json"


CATEGORIES = {
    "movies": {
        "label": "Movies & TV",
        "placeholder": "Type a movie or show...",
        # Wikidata class -> what we call it on the page
        "classes": {
            "Q11424": "film",
            "Q202866": "animated film",
            "Q5398426": "TV series",
            "Q1259759": "miniseries",
            "Q63952888": "anime series",
            "Q20650540": "animated film",   # anime film
            "Q506240": "film",              # television film
        },
        # trait name -> Wikidata property (most valuable first, so a partial run is still useful)
        "traits": {
            "series": "P179", "director": "P57", "genre": "P136", "based_on": "P144",
            "follows": "P155", "followed_by": "P156", "derivative": "P4969", "composer": "P86",
            "writer": "P58", "company": "P272", "subject": "P921", "location": "P840",
            "influenced_by": "P737", "country": "P495", "language": "P364", "cast": "P161",
        },
        "direct_only": ["follows", "followed_by", "derivative", "influenced_by"],  # values are other titles
        "min_links": 20,   # popularity cutoff: number of Wikipedia language editions
        "buckets_items": [(20, 30), (30, 60), (60, TOP)],
        "buckets_small": [(20, 40), (40, TOP)],
        "buckets_big": [(20, 25), (25, 30), (30, 40), (40, 60), (60, 100), (100, TOP)],
        "big_traits": ["cast"],   # traits with many values per title are fetched in smaller slices
        # how much each shared trait matters, and how it reads in the "why" text
        "weight": {"series": 5, "based_on": 6, "director": 3, "writer": 1.5, "composer": 2, "cast": 1.2,
                   "company": 1.0, "genre": 0.9, "subject": 2, "location": 1.0, "country": 0.3,
                   "language": 0.2, "decade": 0.6},
        "label_text": {"series": "Franchise", "based_on": "Based on", "director": "Director", "writer": "Writer",
                       "composer": "Composer", "cast": "Cast", "company": "Studio", "genre": "Genre",
                       "subject": "Theme", "location": "Setting", "country": "Country",
                       "language": "Language", "decade": "Era"},
        # explicit title-to-title links: bonus added straight to the score
        "direct": {"follows": 0.35, "followed_by": 0.35, "derivative": 0.30, "influenced_by": 0.20,
                   "based_on": 0.25},
        "max_series_size": 40,
        "listy": r"greatest|\bbest\b|\btop\s*\d|\blist of\b|\b\d{3,}\b|catalog|filmography|productions",
        "probes": ["Inception", "The Godfather", "Breaking Bad", "Spirited Away", "Toy Story"],
    },
    "games": {
        "label": "Video games",
        "placeholder": "Type a video game...",
        "classes": {"Q7889": "video game"},
        "traits": {
            "series": "P179", "developer": "P178", "genre": "P136", "publisher": "P123",
            "based_on": "P144", "follows": "P155", "followed_by": "P156", "designer": "P287",
            "composer": "P86", "engine": "P408", "mode": "P404", "subject": "P921",
            "location": "P840", "platform": "P400", "country": "P495",
            "derivative": "P4969", "influenced_by": "P737",
        },
        "direct_only": ["follows", "followed_by", "derivative", "influenced_by"],
        "min_links": 12,
        "buckets_items": [(12, 20), (20, 40), (40, TOP)],
        "buckets_small": [(12, 30), (30, TOP)],
        "buckets_big": [],
        "big_traits": [],
        "weight": {"series": 5, "based_on": 5, "developer": 2.5, "designer": 2, "composer": 1.5,
                   "engine": 1.0, "publisher": 1.0, "genre": 1.3, "subject": 1.5, "location": 0.8,
                   "mode": 0.6, "platform": 0.4, "country": 0.3, "decade": 0.8},
        "label_text": {"series": "Franchise", "based_on": "Based on", "developer": "Developer",
                       "designer": "Designer", "composer": "Composer", "engine": "Engine",
                       "publisher": "Publisher", "genre": "Genre", "subject": "Theme",
                       "location": "Setting", "mode": "Mode", "platform": "Platform",
                       "country": "Country", "decade": "Era"},
        "direct": {"follows": 0.35, "followed_by": 0.35, "derivative": 0.30, "influenced_by": 0.20,
                   "based_on": 0.25},
        "max_series_size": 40,
        "listy": r"greatest|\bbest\b|\btop\s*\d|\blist of\b|\b\d{3,}\b|catalog|games? by|titles",
        "probes": ["The Legend of Zelda: Breath of the Wild", "Super Mario Bros.", "Minecraft",
                   "Half-Life 2", "Dark Souls", "Portal", "Tetris"],
    },
}


def kinds(cfg):
    """Kind names in first-seen order; a title's kind is stored as an index into this list."""
    return list(dict.fromkeys(cfg["classes"].values()))

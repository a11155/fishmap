"""Compare count vs recency ranking against TPWD's predominant species lists, and check search."""
import sqlite3

from .config import DB_PATH
from .search import SearchIndex

SEARCH_TESTS = [
    ("largemouth bass", "Largemouth Bass"),
    ("bluegill", "Bluegill"),
    ("channel catfish", "Channel Catfish"),
    ("Micropterus salmoides", "Largemouth Bass"),
    ("white crappie", "White Crappie"),
    ("longnose gar", "Longnose Gar"),
    ("common carp", "Common Carp"),
    ("striped bass", "Striped Bass"),
    ("catfsh", "Channel Catfish"),
    ("blugill", "Bluegill"),
    ("largemouth bas", "Largemouth Bass"),
    ("crapie", "White Crappie"),
    ("gizard shad", "American Gizzard Shad"),
    ("Lepomis macrochirus", "Bluegill"),
    ("spoted gar", "Spotted Gar"),
]


def precision_at(ranked, relevant, k):
    return sum(1 for s in ranked[:k] if s in relevant) / k


def average_precision(ranked, relevant):
    hits, total = 0, 0.0
    for i, s in enumerate(ranked, 1):
        if s in relevant:
            hits += 1
            total += hits / i
    return total / len(relevant)


def evaluate_ranking(db):
    lakes = db.execute("SELECT id, name FROM waterbodies WHERE tpwd_slug IS NOT NULL").fetchall()
    results = {"count": [], "recency": []}
    for wb_id, name in lakes:
        relevant = {k for (k,) in db.execute(
            "SELECT species_key FROM postings WHERE waterbody_id = ? AND tpwd_listed", (wb_id,))}
        if not relevant:
            continue
        for method, order in [("count", "n_records"), ("recency", "recency")]:
            ranked = [k for (k,) in db.execute(
                f"SELECT species_key FROM postings WHERE waterbody_id = ? AND n_records > 0 ORDER BY {order} DESC",
                (wb_id,))]
            results[method].append((precision_at(ranked, relevant, 5), precision_at(ranked, relevant, 10),
                                    average_precision(ranked, relevant)))

    print(f"\nRanking vs TPWD lists ({len(results['count'])} lakes)")
    print(f"{'method':10} {'P@5':>6} {'P@10':>6} {'MAP':>6}")
    for method, rows in results.items():
        means = [sum(col) / len(rows) for col in zip(*rows)]
        print(f"{method:10} " + " ".join(f"{m:6.3f}" for m in means))


def evaluate_search(db):
    rows = db.execute("SELECT key, coalesce(common, '') || ' ' || scientific, common, n_records FROM species").fetchall()
    index = SearchIndex({key: text for key, text, _, _ in rows}, {key: n for key, _, _, n in rows})
    names = {key: common for key, _, common, _ in rows}

    print(f"\nSearch ({len(SEARCH_TESTS)} queries)")
    print(f"{'config':10} {'S@1':>6} {'MRR':>6}")
    for label, fuzzy in [("bm25", False), ("bm25+typo", True)]:
        hits, reciprocal = 0, 0.0
        for query, expected in SEARCH_TESTS:
            _, results = index.search(query, fuzzy=fuzzy)
            ranked = [names[key] for key, _ in results]
            if expected in ranked:
                rank = ranked.index(expected) + 1
                hits += rank == 1
                reciprocal += 1 / rank
        print(f"{label:10} {hits / len(SEARCH_TESTS):6.3f} {reciprocal / len(SEARCH_TESTS):6.3f}")


if __name__ == "__main__":
    db = sqlite3.connect(DB_PATH)
    evaluate_ranking(db)
    evaluate_search(db)

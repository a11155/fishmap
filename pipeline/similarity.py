"""Item similarity from recorded species presence, without user preference data."""
import math
from collections import Counter, defaultdict


class SimilarityIndex:
    """Sparse cosine similarity of binary, IDF-weighted feature vectors.

    Presence avoids treating heavily surveyed places as inherently more similar.
    IDF reduces the influence of features shared by almost every item.
    """

    def __init__(self, items):
        features = {item: set(values) for item, values in items.items()}
        frequencies = Counter(feature for values in features.values() for feature in values)
        idf = {feature: 1 + math.log((1 + len(features)) / (1 + count))
               for feature, count in frequencies.items()}
        self.vectors = {}
        self.postings = defaultdict(dict)
        for item, values in features.items():
            norm = math.sqrt(sum(idf[feature] ** 2 for feature in values))
            vector = {feature: idf[feature] / norm for feature in values} if norm else {}
            self.vectors[item] = vector
            for feature, weight in vector.items():
                self.postings[feature][item] = weight

    def similar(self, item, limit=5):
        """Return (other item, score in [0, 1], shared features), excluding self."""
        if limit <= 0:
            return []
        scores, shared = defaultdict(float), Counter()
        for feature, weight in self.vectors.get(item, {}).items():
            for other, other_weight in self.postings[feature].items():
                if other != item:
                    scores[other] += weight * other_weight
                    shared[other] += 1
        # Stable IDs resolve ties, independent of SQLite or set iteration order.
        ranked = sorted(scores, key=lambda other: (-scores[other], -shared[other], other))
        return [(other, min(scores[other], 1.0), shared[other]) for other in ranked[:limit]]


def build_similarity_indexes(db):
    """Fish use all water bodies as features; rivers use species as features.

    TPWD-only listings count as presence even when no GBIF records were matched.
    Joining metadata excludes any dangling postings from the recommendations.
    """
    fish = {key: set() for key, in db.execute("SELECT key FROM species")}
    rivers = {wb_id: set() for wb_id, in db.execute("SELECT id FROM waterbodies WHERE kind = 'river'")}
    rows = db.execute("""
        SELECT p.species_key, p.waterbody_id
        FROM postings p JOIN species s ON s.key = p.species_key
        JOIN waterbodies w ON w.id = p.waterbody_id
        WHERE p.n_records > 0 OR p.tpwd_listed = 1""")
    for key, wb_id in rows:
        fish[key].add(wb_id)
        if wb_id in rivers:
            rivers[wb_id].add(key)
    return SimilarityIndex(fish), SimilarityIndex(rivers)

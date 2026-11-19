"""Fish and river recommendations from the existing species/waterbody postings."""

import math
from collections import Counter, defaultdict


class SimilarityIndex:
    """Sparse cosine similarity of binary, IDF-weighted feature vectors.

    Presence avoids treating heavily surveyed places as inherently more similar.
    IDF reduces the influence of features shared by almost every item.
    """

    def __init__(self, items):
        features = {item: set(values) for item, values in items.items()}
        frequency = Counter(feature for values in features.values() for feature in values)
        idf = {feature: 1 + math.log((1 + len(features)) / (1 + count))
               for feature, count in frequency.items()}
        self.vectors = {}
        self.postings = defaultdict(dict)
        for item, values in features.items():
            # Sort features so floating point sums and rankings are reproducible.
            weights = {feature: idf[feature] for feature in sorted(values)}
            norm = math.sqrt(sum(weight * weight for weight in weights.values()))
            vector = {feature: weight / norm for feature, weight in weights.items()} if norm else {}
            self.vectors[item] = vector
            for feature, weight in vector.items():
                self.postings[feature][item] = weight

    def similar(self, item, limit=5):
        """Return (item ID, cosine score, shared feature count), excluding self."""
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
        ranked = sorted(scores, key=lambda other: (-scores[other], -shared[other], other))
        return [(other, min(1.0, scores[other]), shared[other]) for other in ranked[:limit]]


def build_similarity_indexes(db):
    """Fish features are all water bodies; river features are recorded species.

    TPWD-only listings also establish presence. Metadata joins discard dangling
    postings, and the river index includes only water bodies marked as rivers.
    No schema changes or new data downloads are needed.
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

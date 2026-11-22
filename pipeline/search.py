import math
import re
from collections import Counter, defaultdict


def tokenize(text):
    words = re.findall(r"[a-z0-9]+", text.lower())
    # crude plural stemming: catfishes -> catfishe is fine as long as index and query agree
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in words]


def levenshtein(a, b):
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb)))
        previous = current
    return previous[-1]


class SearchIndex:
    """BM25 over short documents (fish names, lake names) with typo correction."""

    def __init__(self, docs, popularity=None, k1=1.2, b=0.75):
        self.k1, self.b = k1, b
        self.popularity = popularity or {}
        self.term_freqs, self.lengths = {}, {}
        self.postings = defaultdict(set)
        for doc_id, text in docs.items():
            terms = tokenize(text)
            self.term_freqs[doc_id] = Counter(terms)
            self.lengths[doc_id] = len(terms)
            for term in terms:
                self.postings[term].add(doc_id)
        self.avg_length = sum(self.lengths.values()) / max(len(docs), 1)

    def idf(self, term):
        df = len(self.postings[term])
        return math.log(1 + (len(self.lengths) - df + 0.5) / (df + 0.5))

    def correct(self, term):
        if not self.postings or term in self.postings or len(term) < 4:
            return term
        max_edits = 1 if len(term) < 7 else 2
        best = min(self.postings, key=lambda t: (levenshtein(term, t), -len(self.postings[t])))
        return best if levenshtein(term, best) <= max_edits else term

    def search(self, query, limit=10, fuzzy=True):
        terms = [self.correct(t) if fuzzy else t for t in tokenize(query)]
        scores = Counter()
        for term in terms:
            if term not in self.postings:
                continue
            idf = self.idf(term)
            for doc in self.postings[term]:
                tf = self.term_freqs[doc][term]
                norm = 1 - self.b + self.b * self.lengths[doc] / self.avg_length
                scores[doc] += idf * tf * (self.k1 + 1) / (tf + self.k1 * norm)
        for doc in scores:
            # tiny boost so well-recorded fish win ties ("catfish" -> Channel Catfish first)
            scores[doc] *= 1 + 0.05 * math.log10(1 + self.popularity.get(doc, 0))
        return terms, scores.most_common(limit)

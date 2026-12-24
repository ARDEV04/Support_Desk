"""BM25 ranking over one organization's work items (same scoring as the ticket agent)."""

import math
import re
from collections import Counter

STOP = frozenset("a an and are about any be for from has have i in is it me my of on or our show find the "
                 "ticket tickets issue issues that this to was we what which with".split())


def tokenize(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    # light plural folding so "invoices" matches "invoice"
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in words if w not in STOP]


def rank(query: str, docs: list[str], k1: float = 1.5, b: float = 0.75) -> list[int]:
    """Indexes of the matching documents, best first."""
    terms = set(tokenize(query))
    tokens = [tokenize(d) for d in docs]
    if not terms or not tokens:
        return []
    avg = sum(map(len, tokens)) / len(tokens) or 1
    df = Counter(t for doc in tokens for t in set(doc) & terms)
    scored = []
    for i, doc in enumerate(tokens):
        tf = Counter(doc)
        score = sum(
            math.log(1 + (len(tokens) - df[t] + 0.5) / (df[t] + 0.5))
            * tf[t] * (k1 + 1) / (tf[t] + k1 * (1 - b + b * len(doc) / avg))
            for t in terms if tf[t]
        )
        if score > 0:
            scored.append((-score, i))
    return [i for _, i in sorted(scored)]

"""Pure retrieval-quality metric functions.

No I/O, no framework dependency — every function takes plain lists/sets
of ids and returns a float, so they're trivially unit-testable and
reusable regardless of what actually produced the ids (fake retriever,
real Postgres/Qdrant, whatever).
"""


def recall_at_k(retrieved_ids: list[str], relevant_ids: set[str], k: int) -> float:
    """Fraction of the relevant set that appears in the top k retrieved ids.

    Undefined (returns 0.0) if `relevant_ids` is empty — a dataset entry
    should never have zero relevant ids; this is a defensive default, not
    a claim about ground truth.
    """
    if not relevant_ids:
        return 0.0
    top_k = set(retrieved_ids[:k])
    return len(top_k & relevant_ids) / len(relevant_ids)


def precision_at_k(retrieved_ids: list[str], relevant_ids: set[str], k: int) -> float:
    """Fraction of the top k retrieved ids that are actually relevant."""
    top_k = retrieved_ids[:k]
    if not top_k:
        return 0.0
    hits = len(set(top_k) & relevant_ids)
    return hits / len(top_k)


def reciprocal_rank(retrieved_ids: list[str], relevant_ids: set[str]) -> float:
    """1/rank of the first relevant id found (searching the *entire*
    retrieved list, not just the top k) — 0.0 if none are relevant."""
    for rank, retrieved_id in enumerate(retrieved_ids, start=1):
        if retrieved_id in relevant_ids:
            return 1.0 / rank
    return 0.0


def hit_rate_at_k(retrieved_ids: list[str], relevant_ids: set[str], k: int) -> float:
    """1.0 if any relevant id appears in the top k, else 0.0."""
    top_k = set(retrieved_ids[:k])
    return 1.0 if top_k & relevant_ids else 0.0


def mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0

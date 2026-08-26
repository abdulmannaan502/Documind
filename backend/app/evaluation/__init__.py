"""RAG evaluation framework.

An independent layer: it observes retrieval/generation outputs and
scores them against a known-relevance dataset — it never runs inside
/search or /ask, and never influences production request execution. See
retrieval_eval.py and answer_eval.py for the two evaluators, metrics.py
for the underlying pure metric functions, and dataset.py for loading the
JSON evaluation dataset under evaluation/datasets/.
"""

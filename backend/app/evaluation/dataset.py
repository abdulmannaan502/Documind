"""Loads the JSON evaluation dataset and resolves it into EvalQuery objects.

The on-disk dataset (evaluation/datasets/retrieval_eval.json) stores
queries paired with a stable, human-readable expected source
(expected_section, optionally expected_document_name) rather than raw
chunk ids — chunk UUIDs don't exist until a corpus has actually been
ingested and indexed. `resolve_relevant_ids` bridges the two: given a
lookup of what was actually indexed, it fills in `relevant_ids` for each
query.
"""
import json
from pathlib import Path
from typing import NamedTuple

from app.evaluation.models import EvalQuery

DEFAULT_DATASET_PATH = Path(__file__).resolve().parents[3] / "evaluation" / "datasets" / "retrieval_eval.json"


class RawEvalQuery(NamedTuple):
    id: str
    query: str
    expected_section: str
    expected_document_name: str | None
    description: str


def load_raw_dataset(path: Path = DEFAULT_DATASET_PATH) -> list[RawEvalQuery]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return [
        RawEvalQuery(
            id=item["id"],
            query=item["query"],
            expected_section=item["expected_section"],
            expected_document_name=item.get("expected_document_name"),
            description=item.get("description", ""),
        )
        for item in data["queries"]
    ]


class IndexedChunk(NamedTuple):
    chunk_id: str
    section: str | None
    document_name: str


def resolve_relevant_ids(raw_queries: list[RawEvalQuery], indexed_chunks: list[IndexedChunk]) -> list[EvalQuery]:
    """Match each raw query's expected_section (+ optional
    expected_document_name) against the actually-indexed corpus, and
    build the final EvalQuery list with real relevant_ids resolved."""
    resolved = []
    for raw in raw_queries:
        relevant_ids = {
            c.chunk_id
            for c in indexed_chunks
            if c.section == raw.expected_section
            and (raw.expected_document_name is None or c.document_name == raw.expected_document_name)
        }
        resolved.append(EvalQuery(id=raw.id, query=raw.query, relevant_ids=relevant_ids, description=raw.description))
    return resolved

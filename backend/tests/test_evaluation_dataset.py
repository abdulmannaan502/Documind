"""Unit tests for the evaluation dataset loader — file I/O only, no
network, no models, no database."""
from app.evaluation.dataset import DEFAULT_DATASET_PATH, IndexedChunk, load_raw_dataset, resolve_relevant_ids


def test_default_dataset_file_exists_and_parses():
    queries = load_raw_dataset()
    assert len(queries) >= 5
    assert all(q.id and q.query and q.expected_section for q in queries)


def test_default_dataset_path_points_at_repo_root_evaluation_dir():
    assert DEFAULT_DATASET_PATH.name == "retrieval_eval.json"
    assert DEFAULT_DATASET_PATH.parent.name == "datasets"


def test_resolve_relevant_ids_matches_on_expected_section():
    raw = load_raw_dataset()
    leave_query = next(q for q in raw if q.expected_section == "Leave Policy")

    indexed = [
        IndexedChunk(chunk_id="chunk-leave-1", section="Leave Policy", document_name="handbook.md"),
        IndexedChunk(chunk_id="chunk-expense-1", section="Expense Policy", document_name="handbook.md"),
    ]

    resolved = resolve_relevant_ids([leave_query], indexed)

    assert len(resolved) == 1
    assert resolved[0].relevant_ids == {"chunk-leave-1"}
    assert resolved[0].query == leave_query.query


def test_resolve_relevant_ids_respects_expected_document_name_when_present():
    from app.evaluation.dataset import RawEvalQuery

    raw = RawEvalQuery(
        id="x", query="q", expected_section="Leave Policy", expected_document_name="other.md", description=""
    )
    indexed = [IndexedChunk(chunk_id="chunk-1", section="Leave Policy", document_name="handbook.md")]

    resolved = resolve_relevant_ids([raw], indexed)

    assert resolved[0].relevant_ids == set()  # document_name mismatch -> no match


def test_resolve_relevant_ids_with_no_matching_corpus_yields_empty_set():
    from app.evaluation.dataset import RawEvalQuery

    raw = RawEvalQuery(id="x", query="q", expected_section="Nonexistent Section", expected_document_name=None, description="")
    resolved = resolve_relevant_ids([raw], [])
    assert resolved[0].relevant_ids == set()

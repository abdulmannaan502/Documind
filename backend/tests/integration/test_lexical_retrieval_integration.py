"""LexicalRetriever tests against real PostgreSQL full-text search.

This is the actual feature under test, so it deliberately does not run
against SQLite — see app/models/document.py's search_vector docstring.
Skipped unless PostgreSQL is reachable at settings.DATABASE_URL.
"""
import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.core.security import hash_password
from app.models.document import Document, DocumentChunk, DocumentStatus
from app.models.user import User
from app.retrieval.lexical import LexicalRetriever

pytestmark = pytest.mark.integration


def _database_reachable() -> bool:
    try:
        engine = create_engine(get_settings().DATABASE_URL)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        engine.dispose()
        return True
    except SQLAlchemyError:
        return False


pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not _database_reachable(), reason="PostgreSQL is not reachable at DATABASE_URL"),
]


@pytest.fixture
def pg_session():
    engine = create_engine(get_settings().DATABASE_URL)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()
    engine.dispose()


@pytest.fixture
def seeded_owner(pg_session):
    user = User(
        email=f"{uuid.uuid4().hex}@example.com",
        hashed_password=hash_password("irrelevant-password"),
        is_active=True,
    )
    pg_session.add(user)
    pg_session.commit()
    pg_session.refresh(user)
    yield user
    pg_session.execute(text("DELETE FROM users WHERE id = :id"), {"id": user.id})
    pg_session.commit()


@pytest.fixture
def seeded_document(pg_session, seeded_owner):
    """A document with a handful of chunks covering distinct topics, so
    tests can assert specific chunks rank/don't rank for specific queries."""
    document = Document(
        filename=f"{uuid.uuid4().hex}.txt",
        original_filename="policy.txt",
        content_type="text/plain",
        file_size=100,
        checksum=uuid.uuid4().hex,
        status=DocumentStatus.COMPLETED,
        owner_id=seeded_owner.id,
    )
    pg_session.add(document)
    pg_session.flush()

    texts = [
        "Employees receive twenty days of paid leave per calendar year.",
        "Reimbursement requests must be submitted within thirty days of the expense.",
        "The office network firewall blocks unauthorized inbound connections.",
        "Annual leave requests should be submitted two weeks in advance.",
    ]
    for i, chunk_text in enumerate(texts):
        pg_session.add(
            DocumentChunk(
                document_id=document.id,
                chunk_index=i,
                text=chunk_text,
                character_count=len(chunk_text),
                chunk_metadata={"page_number": 1, "section": None, "chunk_index": i},
            )
        )
    pg_session.commit()
    pg_session.refresh(document)

    yield document

    pg_session.execute(text("DELETE FROM document_chunks WHERE document_id = :id"), {"id": document.id})
    pg_session.execute(text("DELETE FROM documents WHERE id = :id"), {"id": document.id})
    pg_session.commit()


def test_exact_phrase_query(pg_session, seeded_document):
    retriever = LexicalRetriever(pg_session, language="english", top_k=10, owner_id=seeded_document.owner_id)
    results = retriever.retrieve('"paid leave"')

    matched_texts = [r.text for r in results if r.document_id == str(seeded_document.id)]
    assert any("twenty days of paid leave" in t for t in matched_texts)


def test_keyword_search(pg_session, seeded_document):
    retriever = LexicalRetriever(pg_session, language="english", top_k=10, owner_id=seeded_document.owner_id)
    results = retriever.retrieve("firewall")

    matched = [r for r in results if r.document_id == str(seeded_document.id)]
    assert len(matched) == 1
    assert "firewall" in matched[0].text.lower()


def test_natural_language_query_matches_stemmed_variants(pg_session, seeded_document):
    # websearch_to_tsquery ANDs space-separated terms together (like a
    # search engine box), so every word must have a match somewhere in
    # the chunk — "leaves" should still match stored "leave" via English
    # stemming, and "annual" is only in the second leave-related chunk.
    retriever = LexicalRetriever(pg_session, language="english", top_k=10, owner_id=seeded_document.owner_id)
    results = retriever.retrieve("annual leaves request")

    matched = [r for r in results if r.document_id == str(seeded_document.id)]
    assert any("Annual leave requests" in r.text for r in matched)


def test_no_results_for_unrelated_query(pg_session, seeded_document):
    retriever = LexicalRetriever(pg_session, language="english", top_k=10, owner_id=seeded_document.owner_id)
    results = retriever.retrieve("quantum thermodynamics spacecraft")

    matched = [r for r in results if r.document_id == str(seeded_document.id)]
    assert matched == []


def test_ranking_orders_more_relevant_chunks_first(pg_session, seeded_document):
    retriever = LexicalRetriever(pg_session, language="english", top_k=10, owner_id=seeded_document.owner_id)
    results = retriever.retrieve("leave")

    matched = [r for r in results if r.document_id == str(seeded_document.id)]
    assert len(matched) >= 2
    scores = [r.score for r in matched]
    assert scores == sorted(scores, reverse=True)
    assert all(r.lexical_rank is not None for r in matched)


def test_top_k_limits_results(pg_session, seeded_document):
    retriever = LexicalRetriever(pg_session, language="english", top_k=10, owner_id=seeded_document.owner_id)
    results = retriever.retrieve("days", top_k=1)
    assert len(results) <= 1


def test_scores_are_deterministic_across_calls(pg_session, seeded_document):
    retriever = LexicalRetriever(pg_session, language="english", top_k=10, owner_id=seeded_document.owner_id)
    first = [(r.chunk_id, r.score) for r in retriever.retrieve("leave policy")]
    second = [(r.chunk_id, r.score) for r in retriever.retrieve("leave policy")]
    assert first == second


def test_sql_metacharacters_in_query_are_treated_as_plain_text_not_injection(pg_session, seeded_document):
    """websearch_to_tsquery receives `query` as a bound parameter (see
    app/retrieval/lexical.py) — never string-interpolated — so this must
    behave as an ordinary (probably zero-hit) search, not error out or
    execute anything."""
    retriever = LexicalRetriever(pg_session, language="english", top_k=10, owner_id=seeded_document.owner_id)

    malicious_queries = [
        "'; DROP TABLE documents; --",
        "leave' OR '1'='1",
        "leave\"; DELETE FROM document_chunks WHERE '1'='1",
    ]
    for query in malicious_queries:
        results = retriever.retrieve(query)  # must not raise
        assert isinstance(results, list)

    # The table must still exist and still have its seeded rows —
    # confirms nothing was actually executed as SQL.
    count = pg_session.execute(text("SELECT count(*) FROM documents WHERE id = :id"), {"id": seeded_document.id}).scalar()
    assert count == 1


def test_gin_index_exists_on_search_vector(pg_session):
    row = pg_session.execute(
        text(
            "SELECT indexdef FROM pg_indexes "
            "WHERE tablename = 'document_chunks' AND indexname = 'ix_document_chunks_search_vector'"
        )
    ).fetchone()
    assert row is not None
    assert "gin" in row[0].lower()

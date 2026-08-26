"""Unit test for LexicalRetriever's failure-handling path only.

Real full-text search behavior (ranking, tsquery parsing, GIN index) is
inherently PostgreSQL-specific and is covered in
tests/integration/test_lexical_retrieval_integration.py instead — that's
the actual feature under test, so it isn't meaningfully testable against
SQLite (see app/models/document.py's search_vector docstring for why).
"""
import uuid
from unittest.mock import MagicMock

import pytest
from sqlalchemy.exc import OperationalError

from app.retrieval.exceptions import LexicalRetrieverUnavailableError
from app.retrieval.lexical import LexicalRetriever


def test_database_failure_raises_a_clear_error():
    db = MagicMock()
    db.query.side_effect = OperationalError("SELECT 1", {}, Exception("connection refused"))

    retriever = LexicalRetriever(db, language="english", top_k=10, owner_id=uuid.uuid4())

    with pytest.raises(LexicalRetrieverUnavailableError):
        retriever.retrieve("leave policy")

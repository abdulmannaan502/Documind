# DocuMind — 15-Day Build Plan (Phase 1–4)

Starting point: Phase 0 is done and pushed (repo scaffolding, `/health` endpoint, empty placeholder modules). This plan carries the project from an empty skeleton to a working end-to-end RAG app: upload a document → it gets chunked and embedded → a question retrieves the right chunks → an LLM answers with sources.

Each day is scoped to be genuinely committable — a working, tested slice, not a stub. Suggested commit messages are ready to use as-is. Dates assume you start tomorrow (Aug 22, 2026); shift the whole table if you start later — the sequence matters more than the calendar dates.

## Phase 1 — Ingestion pipeline (Days 1–9)

| Day | Date | What to build | Key files | Commit message |
|---|---|---|---|---|
| 1 | Aug 22 | SQLAlchemy engine/session setup, Alembic init and first migration, declarative `Base` model | `backend/app/db/session.py`, `backend/app/db/base.py`, `backend/alembic/`, `backend/requirements.txt` (add sqlalchemy, alembic, psycopg2-binary) | `Phase 1.1: database layer — SQLAlchemy session, Alembic migrations` |
| 2 | Aug 23 | `Document` model + Pydantic schemas (id, filename, content_type, status, size, timestamps) | `backend/app/models/document.py`, `backend/app/schemas/document.py`, migration for `documents` table | `Phase 1.2: Document model and schema` |
| 3 | Aug 24 | Storage service abstraction (local disk first, interface ready for S3 later) + `POST /documents/upload` | `backend/app/services/storage.py`, `backend/app/api/documents.py`, tests | `Phase 1.3: document upload endpoint + storage service` |
| 4 | Aug 25 | `GET /documents`, `GET /documents/{id}`, `DELETE /documents/{id}`, pagination, error handling | `backend/app/api/documents.py`, `backend/app/schemas/document.py`, tests | `Phase 1.4: document listing, retrieval, deletion endpoints` |
| 5 | Aug 26 | Text extraction service — PDF (pypdf), plain text, DOCX; unified `extract_text(file) -> str` interface | `backend/app/ingestion/extractors.py`, tests with sample fixtures | `Phase 1.5: text extraction for PDF/TXT/DOCX` |
| 6 | Aug 27 | Chunking module — token-aware recursive splitter, configurable size/overlap, unit tests on edge cases (empty doc, single huge paragraph) | `backend/app/ingestion/chunker.py`, `backend/tests/test_chunker.py` | `Phase 1.6: chunking strategy with configurable size/overlap` |
| 7 | Aug 28 | Embedding service — client wrapper around chosen embedding model, batching, retry/backoff | `backend/app/ingestion/embeddings.py`, `backend/app/core/config.py` (API key settings) | `Phase 1.7: embedding service with batching` |
| 8 | Aug 29 | Qdrant integration — client wrapper, collection creation/migration, upsert chunks with vectors + metadata | `backend/app/retrieval/vector_store.py`, `docker-compose.yml` (confirm qdrant service), tests against local Qdrant | `Phase 1.8: Qdrant vector store integration` |
| 9 | Aug 30 | Wire it together as a Celery task: upload → extract → chunk → embed → upsert; add `worker` service to docker-compose | `workers/tasks.py`, `docker-compose.yml`, `backend/app/api/documents.py` (trigger task on upload) | `Phase 1.9: async ingestion pipeline via Celery` |

## Phase 2 — Retrieval (Days 10–12)

| Day | Date | What to build | Key files | Commit message |
|---|---|---|---|---|
| 10 | Aug 31 | Keyword search — Postgres full-text search index + query service (or BM25 if you're keeping it out-of-DB) | `backend/app/retrieval/keyword_search.py`, migration for FTS index | `Phase 2.1: keyword/full-text search` |
| 11 | Sep 1 | Hybrid retrieval — merge vector + keyword results (reciprocal rank fusion), `POST /retrieve` endpoint | `backend/app/retrieval/hybrid.py`, `backend/app/api/retrieval.py`, tests | `Phase 2.2: hybrid retrieval with RRF` |
| 12 | Sep 2 | Cross-encoder reranker — rerank top-K hybrid results before returning, config for model choice | `backend/app/retrieval/reranker.py`, integrate into `hybrid.py` | `Phase 2.3: cross-encoder reranking` |

## Phase 3 — Generation (Day 13)

| Day | Date | What to build | Key files | Commit message |
|---|---|---|---|---|
| 13 | Sep 3 | LLM client wrapper, prompt template that injects retrieved chunks, `POST /query` endpoint returning answer + cited sources | `backend/app/generation/llm_client.py`, `backend/app/generation/prompts.py`, `backend/app/api/query.py`, tests with a mocked LLM | `Phase 3.1: RAG query endpoint with source citations` |

## Phase 4 — Frontend (Days 14–15)

| Day | Date | What to build | Key files | Commit message |
|---|---|---|---|---|
| 14 | Sep 4 | Upload UI + document list view, wired to the Phase 1 API | `frontend/src/pages/Documents.tsx`, `frontend/src/api/documents.ts`, `frontend/src/components/UploadDropzone.tsx` | `Phase 4.1: document upload and list UI` |
| 15 | Sep 5 | Chat/query UI — ask a question, show streaming or final answer with source chunks, basic end-to-end smoke test of the whole flow | `frontend/src/pages/Chat.tsx`, `frontend/src/api/query.ts`, `frontend/src/components/SourceCard.tsx` | `Phase 4.2: chat interface + end-to-end smoke test` |

## How to use this each night

1. Open the repo, tell me (or do it yourself) "continue with today's slice from the plan."
2. Build just that day's row — resist scope creep, the next day depends on this one being real and tested.
3. Run the backend tests (`pytest`) and, from Day 14 on, `npm run build` before committing — don't commit code that doesn't run.
4. Commit with the suggested message (edit it if the actual work drifted, which is normal) and push.
5. If a day's slice turns out too big or too small once you're in it, that's fine — shift the remaining days rather than forcing the plan to fit. What matters is that each commit reflects something real.

## Notes

- This assumes Docker + your local Python/Node toolchain are available on your machine — none of this can be validated from the cloud sandbox (no Docker daemon, blocked package registries there), so `pytest`, `npm run build`, and `docker compose up` need to run locally.
- The GitHub PAT you shared for automation expires Sep 20 — comfortably past Day 15 if you want to extend the plan afterward, but it does not enable automated pushes from this session (see the earlier explanation); you're pushing manually.
- Retrieval quality (Phase 2) is the part most likely to need iteration once you see real results — don't be surprised if Day 11–12 take a bit of tuning against your own test documents.

# DocuMind

Enterprise document intelligence platform: upload PDF/DOCX/TXT/Markdown
documents, retrieve relevant evidence with hybrid (dense + keyword)
search and reranking, and get grounded, citation-backed answers from an
LLM.

> **Status: Phase 0 — Project Foundation.** Only the project skeleton,
> a health-checked backend, and a placeholder frontend exist today. See
> [Current Implementation Status](#current-implementation-status) below.

## Overview

DocuMind is built as a portfolio-grade reference implementation of a
production RAG (retrieval-augmented generation) system, covering the
full lifecycle:

- Document upload and intelligent chunking
- Embedding generation
- Vector storage in Qdrant
- Dense vector search, keyword/BM25 search, and hybrid retrieval
- Cross-encoder reranking
- Grounded answer generation with verifiable citations (document / page /
  section)
- Multi-user support with document-level permissions
- Asynchronous document processing (Celery + Redis)
- Retrieval and answer quality evaluation
- Fully containerized local development via Docker Compose

## Architecture Overview

```
React (Vite/TS) ── HTTP ──▶ FastAPI backend ──▶ PostgreSQL (metadata, full-text)
                                   │        └──▶ Qdrant (vector search)
                                   └──▶ Redis ◀── Celery worker(s) (async ingestion)
```

See [`architecture/overview.md`](architecture/overview.md) for the full
target architecture, including the query-time retrieval → rerank →
generation pipeline and the backend module layout.

## Technology Stack

| Layer | Technology |
| --- | --- |
| Frontend | React, Vite, TypeScript, TailwindCSS |
| Backend | Python, FastAPI, Pydantic, SQLAlchemy, PostgreSQL |
| AI / RAG | Qdrant, BM25 / PostgreSQL full-text search, cross-encoder reranker, embedding & LLM provider abstractions |
| Infrastructure | Docker, Docker Compose, Redis, Celery |
| Testing | Pytest (backend); frontend testing to be added later |

## Repository Structure

```
documind/
├── backend/            FastAPI application (clean-architecture layout)
│   ├── app/
│   │   ├── api/        HTTP routers
│   │   ├── core/       Config, cross-cutting concerns
│   │   ├── db/         SQLAlchemy engine/session (reserved)
│   │   ├── models/     ORM models (reserved)
│   │   ├── schemas/    Pydantic DTOs (reserved)
│   │   ├── services/   Business logic (reserved)
│   │   ├── ingestion/  Parsing, chunking, embeddings (reserved)
│   │   ├── retrieval/  Dense/keyword/hybrid search, reranking (reserved)
│   │   ├── generation/ LLM abstraction, prompting, citations (reserved)
│   │   └── main.py
│   └── tests/
├── frontend/           React + Vite + TypeScript + Tailwind app
├── workers/            Celery scaffold (not yet wired into Compose)
├── tests/              Cross-service / integration tests (future)
├── architecture/        Design docs, diagrams, ADRs
├── scripts/             Developer utility scripts (future)
├── docs/                 Supplementary documentation
├── docker-compose.yml
├── .env.example
├── Makefile
└── README.md
```

"Reserved" modules currently contain only a docstring explaining their
future purpose — no RAG functionality is implemented yet by design.

## Local Development

### Prerequisites

- Docker and Docker Compose (recommended path)
- Or, for running services natively: Python 3.11+, Node.js 20+

### Option A — Docker Compose (recommended)

```bash
cp .env.example .env
docker compose up --build
```

- Backend: http://localhost:8000 (docs at `/docs`, health at `/health`)
- Frontend: http://localhost:5173
- PostgreSQL: localhost:5432
- Qdrant: http://localhost:6333
- Redis: localhost:6379

Or via the Makefile: `make up` / `make down` / `make logs` / `make ps`.

### Option B — Run services natively

Backend:

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload
```

Frontend:

```bash
cd frontend
npm install
npm run dev
```

### Running Tests

```bash
cd backend
pytest -v
```

or `make backend-test`.

## Current Implementation Status

**Phase 0 — Project Foundation (this phase)**

- [x] Repository structure and clean backend architecture scaffolded
- [x] Minimal FastAPI app with `GET /health` → `{"status": "healthy"}`
- [x] Minimal React + Vite + TypeScript + Tailwind frontend
- [x] Dockerfiles for backend and frontend
- [x] `docker-compose.yml` with backend, frontend, PostgreSQL, Qdrant, Redis
- [x] Environment-variable-based configuration (`.env.example`)
- [x] Backend unit tests (Pytest) for the health endpoint

**Not yet implemented (by design, for this phase):**

- Document ingestion (upload, parsing, chunking)
- Embedding generation
- Vector storage / retrieval (Qdrant integration)
- Keyword / hybrid search
- Reranking
- LLM-backed answer generation and citations
- Authentication and document permissions
- Celery worker wiring into Docker Compose
- Evaluation harness

## Future Phases

Anticipated (not committed to a fixed order):

1. **Data layer** — SQLAlchemy models, PostgreSQL migrations (Alembic), users & documents.
2. **Ingestion pipeline** — PDF/DOCX/TXT/Markdown parsing, chunking strategies, Celery-based async processing.
3. **Embeddings & vector storage** — embedding provider abstraction, Qdrant collection management.
4. **Retrieval** — dense search, keyword/BM25 (PostgreSQL full-text), hybrid fusion.
5. **Reranking** — cross-encoder reranker integration.
6. **Generation & citations** — LLM provider abstraction, grounded answer generation with verifiable document/page/section citations.
7. **Auth & permissions** — multi-user support, document-level access control.
8. **Evaluation** — retrieval and answer-quality evaluation harness.
9. **Hardening** — production-grade frontend build (nginx), observability, CI/CD.

## Contributing / Development Notes

- Configuration is always via environment variables — never hardcode
  secrets or connection strings. Copy `.env.example` to `.env` locally;
  `.env` is git-ignored.
- Keep each phase's scope tight: this repository is built incrementally,
  phase by phase, with tests and validation at each step.

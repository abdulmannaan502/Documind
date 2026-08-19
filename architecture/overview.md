# DocuMind — Architecture Overview

## Status

Phase 0 (project foundation). Only a health-checked FastAPI backend and a
placeholder React frontend exist today; everything below describes the
**target** architecture this repository will grow into.

## Target request flow

```
                         ┌─────────────────────┐
                         │   React / Vite SPA   │
                         └──────────┬───────────┘
                                    │ HTTPS (JSON)
                                    ▼
                         ┌─────────────────────┐
                         │   FastAPI backend    │
                         │  (api / core / db)   │
                         └──────────┬───────────┘
                     ┌──────────────┼──────────────────┐
                     ▼              ▼                  ▼
             ┌───────────────┐ ┌──────────┐   ┌──────────────────┐
             │  PostgreSQL   │ │  Redis   │   │  Celery worker(s) │
             │ (metadata,    │ │ (cache + │   │  (ingestion:      │
             │  permissions, │ │  broker) │   │  parse → chunk →  │
             │  full-text)   │ └────┬─────┘   │  embed)           │
             └───────────────┘      │         └─────────┬─────────┘
                                     └───────────────────┘
                                                │
                                                ▼
                                       ┌─────────────────┐
                                       │     Qdrant       │
                                       │ (vector store)   │
                                       └─────────────────┘
```

## Query-time pipeline (future)

1. **Dense retrieval** — embed the query, search Qdrant for nearest chunks.
2. **Keyword retrieval** — BM25 / PostgreSQL full-text search over the same
   chunks.
3. **Hybrid fusion** — combine dense + keyword results (e.g. reciprocal
   rank fusion).
4. **Reranking** — cross-encoder reranker reorders the fused candidates.
5. **Generation** — an LLM (behind a provider abstraction) generates a
   grounded answer constrained to the retrieved evidence.
6. **Citation** — each claim in the answer is linked back to the exact
   document/page/section it came from.

## Backend module layout

`backend/app/` is organized by concern rather than by feature, so each
layer can grow independently:

| Module | Responsibility |
| --- | --- |
| `api/` | HTTP routers — thin, delegate to `services/` |
| `core/` | Configuration, logging, cross-cutting concerns |
| `db/` | SQLAlchemy engine/session, migrations |
| `models/` | SQLAlchemy ORM models |
| `schemas/` | Pydantic request/response DTOs |
| `services/` | Business logic orchestration |
| `ingestion/` | Document parsing, chunking, embedding generation |
| `retrieval/` | Dense/keyword/hybrid search, reranking |
| `generation/` | LLM provider abstraction, prompting, citations |

## Deployment

Every service (frontend, backend, worker, PostgreSQL, Qdrant, Redis) runs
as its own container under Docker Compose for local development. See the
root `docker-compose.yml`.

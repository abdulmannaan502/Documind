# DocuMind

A secure, multi-user AI document intelligence platform. Users register,
upload their own documents (PDF/DOCX/TXT/Markdown), and get grounded,
citation-backed answers to natural-language questions — answered only
from documents they own, with hybrid (semantic + keyword) retrieval,
cross-encoder reranking, and a full web UI. No Swagger, curl, or
database commands are needed for normal use.

> **Status:** Full-stack (React frontend + FastAPI backend), covering
> authentication, document upload/indexing, hybrid retrieval, reranking,
> grounded RAG generation with citations, and document-level
> authorization enforced end to end — including inside retrieval itself,
> not just at the API boundary. See [Known Limitations](#known-limitations)
> for what's deliberately out of scope.

---

## 1. What is DocuMind?

DocuMind solves a simple problem: "I have documents and I want to ask
questions about them in plain English, and get a trustworthy, cited
answer — without my documents being visible to anyone else using the
same system."

A user opens the app in a browser, registers, logs in, uploads a
document, and can then:

- **Search** it — get back the exact passages that match a query.
- **Ask AI** — get a written, LLM-generated answer with numbered
  citations `[1]`, `[2]`, ... that trace back to the real document, page,
  and section they came from.

Every document belongs to exactly one user. Authorization is enforced
at the database query layer — including inside the retrieval queries
themselves — so another user's content can never reach reranking or
generation, not just get filtered out of an API response.

## 2. Features

- Email/password registration and login (Argon2id hashing, JWT access
  tokens).
- Document upload (PDF, DOCX, TXT, Markdown) with parsing, chunking, and
  per-owner duplicate detection.
- One-click indexing: local embedding generation + Qdrant vector storage.
- Hybrid retrieval: dense (Qdrant) + lexical (PostgreSQL full-text
  search), merged with Reciprocal Rank Fusion.
- Cross-encoder reranking of the fused candidate pool.
- Grounded RAG answers (`POST /ask`) with citations built from real
  retrieved chunks — never invented by the model — and an honest "I
  couldn't find relevant information" response when nothing is found,
  with the LLM never even called in that case.
- A full web UI: dashboard, document library with upload/status/delete,
  a document viewer (inline PDF preview via an authenticated download
  endpoint), search, an AI chat-style Ask page with clickable citations,
  and account settings.
- Document-level authorization everywhere, including a strict "404, not
  403" policy so another user's document existence is never leaked.
- Request correlation IDs, structured logging, resource/rate limiting,
  and a deterministic offline retrieval-evaluation framework.

## 3. Architecture

```
Browser
   │
   ▼
Frontend (React + Vite + TS + Tailwind, served by nginx in Docker)
   │  JWT Bearer token on every request
   ▼
FastAPI backend
  CORS → RequestLogging → SecurityHeaders middleware
  /api/v1/{auth, documents, indexing, search, ask, health}
   │
  get_current_active_user (JWT)
   │
  ┌────────────┬──────────────────┬───────────────────┬──────────────┐
  ▼            ▼                  ▼                    ▼              ▼
AuthService  IngestionService  IndexingService   RetrievalService   RAGService
(register/   (parse/chunk/     (embed + Qdrant    (dense+lexical+   (Retrieval +
 login/JWT)   persist, owner   upsert, owner-      RRF+reranker,     ContextBuilder +
              filtered)        filtered)           owner-filtered)   PromptBuilder +
                                                                      GenerationProvider)
   │            │                  │                    │              │
   ▼            ▼                  ▼                    ▼              ▼
users        documents/        document_chunks     Qdrant search    OpenAI
(Postgres)   pages/chunks      .embedding_status    + Postgres FTS   chat.completions
              (Postgres)        (Postgres)

Local CPU models (lazy-loaded): BAAI/bge-small-en-v1.5 (embeddings),
BAAI/bge-reranker-base (cross-encoder reranking)
```

See [`architecture/overview.md`](architecture/overview.md) for the full
module-level breakdown.

**A note on Redis/Celery:** both are provisioned in `docker-compose.yml`
and `requirements.txt` but are **not used by any code path today**.
Document indexing is synchronous (a `POST /documents/{id}/index` call
blocks until embedding + Qdrant upsert finish). They're present as
groundwork, not active infrastructure — see Known Limitations.

## 4. Technology Stack

| Layer | Technology |
| --- | --- |
| Frontend | React 18, TypeScript, Vite, Tailwind CSS, React Router, Axios |
| Backend | Python 3.11+, FastAPI, Pydantic v2, SQLAlchemy 2.x (sync), Alembic |
| Database | PostgreSQL 16 (metadata, auth, full-text search index) |
| Vector store | Qdrant 1.12 (vectors + minimal payload only, no ownership data) |
| Embeddings | `BAAI/bge-small-en-v1.5` (local, `sentence-transformers`, CPU) |
| Reranking | `BAAI/bge-reranker-base` (local cross-encoder, CPU) |
| Generation | OpenAI (`openai` SDK), `gpt-4o-mini` by default |
| Auth | Argon2id (`passlib`) password hashing, HS256 JWT (`pyjwt`) |
| Testing | Pytest (backend, 4-tier), Vitest + Testing Library (frontend) |
| Infra | Docker, Docker Compose, nginx (frontend production image) |

## 5. Project Structure

```
backend/
├── app/
│   ├── api/            HTTP routers + shared dependencies (deps.py)
│   ├── auth/            Registration/login/token-issuance service
│   ├── core/             Config, security, errors, logging, middleware, rate/concurrency limiting
│   ├── db/                SQLAlchemy engine/session/model registry
│   ├── models/            User, Document, DocumentPage, DocumentChunk
│   ├── schemas/           Pydantic request/response DTOs
│   ├── ingestion/         Upload validation, parsing, chunking, checksum dedup
│   ├── indexing/          Embedding + Qdrant upsert orchestration
│   ├── embedding/         EmbeddingProvider abstraction (real + fake)
│   ├── retrieval/         Dense/lexical retrievers, RRF fusion, RetrievalService
│   ├── reranking/         Reranker abstraction (real cross-encoder + fake)
│   ├── generation/        RAGService, ContextBuilder, PromptBuilder, OpenAI provider
│   ├── evaluation/        Retrieval/citation evaluation framework (independent of the API)
│   └── services/          Storage (local filesystem) and vector-store (Qdrant) abstractions
├── alembic/versions/      4 migrations: initial schema → embedding fields → search_vector → auth+ownership
├── tests/                 ~55 test files, 4-tier marker system (default/model/integration/llm)
├── scripts/seed_dev_user.py   Manual dev-only user creation (never runs automatically)
└── Dockerfile
frontend/
├── src/
│   ├── api/               Typed API client (one axios instance) + per-resource functions
│   ├── components/        Shared UI + feature components (ProtectedRoute, UploadDropzone, ...)
│   │   └── ui/             Design-system primitives (Button, Card, Badge, Dialog, States, ...)
│   ├── context/            AuthContext, ToastContext
│   ├── hooks/               useAuth, useToast, useDocuments
│   ├── layouts/             AppShell (sidebar/topbar), AuthLayout
│   ├── pages/                Login, Register, Dashboard, Documents, DocumentDetail, Search, Ask, Settings
│   ├── types/                 TypeScript types mirrored 1:1 from backend Pydantic schemas
│   └── utils/                  Error/format helpers
├── nginx.conf              SPA routing + security headers for the production image
└── Dockerfile               Multi-stage: Node build → nginx serve
evaluation/datasets/         The one real evaluation dataset (10 queries)
architecture/overview.md
ARCHITECTURE_AUDIT.md        Point-in-time repository audit (what's implemented vs not)
docker-compose.yml, Makefile, .env.example
```

## 6. Prerequisites

- **Docker Compose path (recommended):** Docker + Docker Compose only.
- **Native path:** Python 3.11+, Node.js 20+, a reachable PostgreSQL 16
  and Qdrant (via Docker or real installs).
- An OpenAI API key with available quota, if you want real `/ask`
  generation (everything else — auth, upload, indexing, search — works
  without one; `GENERATION_ENABLED=false` disables `/ask` cleanly).

## 7. Environment Variables

```bash
cp .env.example .env
cp frontend/.env.example frontend/.env   # only needed for `npm run dev`, not Docker
```

The full annotated list lives in `.env.example`. The variables you're
most likely to actually change:

| Variable | Purpose |
| --- | --- |
| `OPENAI_API_KEY` | Required for real `/ask` generation |
| `JWT_SECRET_KEY` | Dev default works locally; **production refuses to start** with it (see Security) |
| `DATABASE_URL` / `QDRANT_URL` | Only needed when running the backend outside Docker |
| `CORS_ORIGINS` | Comma-separated list of allowed frontend origins |
| `VITE_API_URL` | Backend URL the frontend calls — build-time only, baked into the compiled JS |

Never a secret: `VITE_API_URL` is just where the backend lives, not
credentials. Never commit a real `.env`.

## 8. Docker Setup (recommended)

```bash
docker compose up --build
```

- Frontend: http://localhost:5173 (production nginx build)
- Backend: http://localhost:8000 (docs at `/docs` outside production, health at `/health`)
- PostgreSQL: localhost:5432, Qdrant: http://localhost:6333, Redis: localhost:6379 (unused)

Migrations run automatically as part of the backend container's startup
(`alembic upgrade head && uvicorn ...`) — no separate step needed on a
fresh start. Or via the Makefile: `make up` / `make down` / `make logs`.

## 9. Local Setup (without Docker)

**Backend:**

```bash
cd backend
python -m venv .venv && source .venv/bin/activate   # .venv\Scripts\activate on Windows
pip install -r requirements-dev.txt

# Postgres/Qdrant must be reachable somewhere — e.g. docker compose up -d postgres qdrant
export DATABASE_URL="postgresql+psycopg2://documind:documind@localhost:5432/documind"
export QDRANT_URL="http://localhost:6333"

alembic upgrade head
uvicorn app.main:app --reload
```

**Frontend:**

```bash
cd frontend
npm install
npm run dev
```

Vite's dev server proxies API calls to `VITE_API_URL` (default
`http://localhost:8000`) — no proxy config needed if the backend is
already running there.

## 10. Database Migrations

Alembic is the authoritative schema mechanism.

```bash
cd backend
alembic upgrade head        # apply all migrations (also runs automatically in Docker)
alembic current              # show current revision
alembic downgrade -1         # roll back one migration
```

The 4 migrations, in order: initial schema → embedding/indexing fields →
`search_vector` (native Postgres full-text search column) → auth +
document ownership. The auth+ownership migration has an explicit,
documented strategy for pre-existing rows (see its docstring) — it never
guesses an owner for a legacy document.

## 11. Running the Frontend

```bash
cd frontend
npm run dev              # local dev server with hot reload, http://localhost:5173
npm run build             # production build (tsc -b && vite build) -> dist/
npm run lint               # TypeScript type-check only (tsc --noEmit)
npm run test                # Vitest unit/component test suite
```

## 12. Running the Backend

```bash
cd backend
uvicorn app.main:app --reload
```

Or `make backend-run`. Interactive API docs (Swagger UI) are at `/docs`
outside production (`APP_ENV=production` without `DEBUG=true` disables
them — see Security).

## 13. Running Tests

**Frontend:** `npm run test` (28 tests: auth flows, protected routes,
session-expiry/401 handling, document list/upload/delete, search
results, ask citations, logout).

**Backend** — a 4-tier marker system:

```bash
cd backend
pytest -v                                     # default tier: no infra, no models, no LLM
pytest -m model                                # + real embedding/reranker models
pytest -m integration                           # + real PostgreSQL + Qdrant
pytest -m llm                                    # + real OpenAI (needs quota)
pytest -m "integration or model or llm or not (integration or model or llm)"   # everything
```

Default tier is ~370 tests, all infra-free. The complete combined suite
is 418+ tests. See [Known Limitations](#known-limitations) for the
honest status of the `llm` tier in this environment.

## 14. API Overview

| Group | Endpoints |
| --- | --- |
| Auth | `POST /auth/register`, `POST /auth/login`, `GET /auth/me` |
| Documents | `POST /documents`, `GET /documents`, `GET /documents/{id}`, `GET /documents/{id}/download`, `DELETE /documents/{id}` |
| Indexing | `POST /documents/{id}/index`, `GET /documents/{id}/index-status` |
| Search | `POST /search` |
| RAG | `POST /ask` |
| Health | `GET /health` (liveness), `GET /ready` (Postgres+Qdrant dependency check) |

All routes except auth/health require a Bearer JWT and enforce document
ownership where applicable. Full request/response shapes are in
`backend/app/schemas/` and the live OpenAPI docs at `/docs`.

## 15. Authentication

Register → login → attach `Authorization: Bearer <token>` to every
subsequent request:

```bash
curl -X POST http://localhost:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email": "you@example.com", "password": "a-fine-password"}'

curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email": "you@example.com", "password": "a-fine-password"}'
# -> {"access_token": "...", "token_type": "bearer", "expires_in": 1800}
```

Passwords are hashed with Argon2id (never stored or logged in
plaintext). Tokens are HS256-signed JWTs (`JWT_SECRET_KEY` /
`JWT_ALGORITHM` / `JWT_ACCESS_TOKEN_EXPIRE_MINUTES`); `APP_ENV=production`
refuses to start with a weak/default secret. `/auth/register` and
`/auth/login` are rate-limited per client IP. The frontend never logs a
token and clears it automatically on any session-invalidating 401.

**Ownership model:** `documents.owner_id` is set only from the
authenticated caller, never from request input. Every document,
indexing, search, and ask code path enforces ownership as a database
query predicate — including inside `DenseRetriever`/`LexicalRetriever`
themselves, so unauthorized content is filtered out before fusion,
reranking, or the LLM ever see it. A document that exists but belongs to
someone else returns the same `404 DOCUMENT_NOT_FOUND` as one that
doesn't exist, so existence is never leaked.

**Development user:** `make backend-seed-user email=dev@example.com
password="a-fine-password"` — never runs automatically, and refuses to
run when `APP_ENV=production`.

## 16. RAG Pipeline

```
Question → RetrievalService (dense + lexical + RRF + reranking)
         → ContextBuilder (top GENERATION_CONTEXT_K, char-budgeted, assigns [1][2]... citation ids)
         → if zero context: fixed "I couldn't find relevant information" answer — LLM never called
         → PromptBuilder (fixed system prompt + untrusted DOCUMENT CONTEXT block)
         → OpenAIGenerationProvider.generate()
         → citations (built from real ContextEntry objects, not parsed from the model's text)
```

Reranking uses `BAAI/bge-reranker-base` on the RRF-fused candidate pool
(`RERANK_CANDIDATE_K`, default 20). Prompt-injection defense is an
instruction hierarchy, not text sanitization: retrieved document text is
always presented as untrusted evidence, never as instructions the model
follows, regardless of what it contains.

**Measured retrieval evaluation** (10 queries, k=5, real Postgres +
Qdrant + real models — see `evaluation/datasets/retrieval_eval.json`):

| stage | recall@5 | precision@5 | MRR | hit_rate@5 |
| --- | --- | --- | --- | --- |
| dense | 1.000 | 0.200 | 0.933 | 1.000 |
| lexical | 0.100 | 0.100 | 0.100 | 0.100 |
| RRF | 1.000 | 0.200 | 0.933 | 1.000 |
| reranked | 1.000 | 0.200 | 0.850 | 1.000 |

Reranking measurably *reduced* MRR relative to plain RRF on this small,
synthetic 10-query corpus — reported honestly rather than hidden. This
is not evidence reranking is broken; it's a real measurement on a
deliberately small fixture, not a claim about production-scale behavior.
Rerun with `pytest -m "integration and model" tests/integration/test_retrieval_evaluation_integration.py -s`.

## 17. Security

| Mechanism | Where |
| --- | --- |
| Argon2id password hashing | `app/core/security.py` |
| HS256 JWT, production-secret validation | `app/core/security.py`, `app/core/config.py` |
| Per-IP auth rate limiting | `app/core/concurrency.py` |
| Ownership as a query predicate everywhere (never fetch-then-check) | `app/ingestion/service.py`, `app/retrieval/*.py` |
| 404-not-403 (existence never leaked) | every document-scoped endpoint |
| Request correlation IDs | `app/core/request_context.py`, `app/core/middleware.py` |
| Security headers (backend + frontend nginx) | `app/core/security_headers.py`, `frontend/nginx.conf` |
| Docs/OpenAPI gated outside development | `app/main.py` |
| SQL injection defense (parameterized queries throughout) | verified via a live regression test with SQL-metacharacter input |
| Prompt-injection defense (instruction hierarchy) | `app/generation/prompt.py` |
| File upload size/type limits | `app/ingestion/validation.py` |
| Non-root Docker containers | both `backend/Dockerfile` and `frontend/Dockerfile` (nginx) |

**Known gaps (disclosed, not hidden):** no refresh-token/logout
revocation (a token simply expires), no MFA, no email verification,
in-process rate/concurrency limits don't coordinate across multiple
backend replicas. See Known Limitations for the complete list.

## 18. Troubleshooting

| Symptom | Likely cause / fix |
| --- | --- |
| `docker compose up` fails at `alembic upgrade head` | Postgres not yet healthy — compose's `depends_on: condition: service_healthy` should prevent this; check `docker compose logs postgres` |
| `/ask` returns `GENERATION_RATE_LIMITED` | The configured `OPENAI_API_KEY` has no quota — search/upload/indexing are unaffected, only generation |
| `/ready` returns 503 | Check the response body's `database`/`vector_store` fields — it reports exactly which dependency is down |
| Frontend shows "temporarily unavailable" | Backend isn't reachable at `VITE_API_URL` — rebuild the frontend image if you changed it (it's baked in at build time) |
| A rebuilt frontend still serves old content | Stale container from an old image — `docker compose build --no-cache frontend && docker compose up -d frontend` |
| `docker compose build backend` takes ~15-20 minutes | Expected the first time / after a `requirements.txt` change — it reinstalls the CPU `torch` wheel from scratch, no cache mount is configured |
| Login "works" but every page redirects to `/login` | Check the browser's localStorage for `documind_access_token`; a stale/invalid token triggers an automatic session-expired redirect |

## 19. Known Limitations

- **No conversational memory** — `/ask` is single-turn; the frontend's
  chat-style Ask page keeps a purely client-side visual log, but sends
  each question to the backend independently, with no history.
- **Synchronous indexing** — `POST /documents/{id}/index` blocks until
  embedding + Qdrant upsert finish; Redis/Celery are provisioned but
  **unused by any code path** — there's no background job queue yet.
- **Single LLM provider** — only OpenAI is implemented.
- **No semantic answer-quality evaluation** — citation checks are
  structural + heuristic only; no LLM-as-judge, and the live `/ask`
  endpoint doesn't cross-check the model's actual citation markers
  against the supplied context (that check exists only in the offline
  evaluation module).
- **No document sharing** — one owner per document, by design.
- **No refresh tokens** — a token simply expires; the client re-logs in.
- **In-process rate/concurrency limiting** — doesn't coordinate across
  multiple backend replicas.
- **Pre-ownership-model documents are inaccessible** — the auth
  migration leaves any document that existed before it ran with
  `owner_id = NULL` rather than guessing an owner (see its docstring).
- **Citation click navigates to the document, not a specific PDF page**
  — page-level jump-to-citation inside the PDF viewer isn't implemented
  (would need a PDF.js integration).
- **Frontend can't demonstrate a real generated `/ask` answer in this
  environment** — the configured OpenAI key has no quota; the full error
  path is verified live and the success path is covered by tests using
  `FakeGenerationProvider`, but a real successful generation hasn't been
  observed with this key.

## 20. Production Deployment

- Set a strong, unique `JWT_SECRET_KEY` (32+ chars) and `APP_ENV=production`
  — the backend refuses to start otherwise.
- Set real `POSTGRES_PASSWORD`, `CORS_ORIGINS` (your real frontend
  origin, not `*`), and `OPENAI_API_KEY`.
- Build the frontend with `VITE_API_URL` pointing at your real backend
  URL (`docker compose build --build-arg VITE_API_URL=https://api.example.com frontend`
  or set it in `.env` before `docker compose up --build`) — it's baked
  into the compiled JS at build time, not read at runtime.
- `APP_ENV=production` (without `DEBUG=true`) disables `/docs`/`/redoc`/`/openapi.json`.
- TLS termination is not configured in this repo — put a reverse proxy
  or load balancer with TLS in front of both the frontend and backend
  containers in any real deployment.
- The resource/rate limiters and readiness checks are single-instance —
  see Known Limitations before running multiple backend replicas.

---

For a point-in-time audit of exactly what's implemented vs. not, see
[`ARCHITECTURE_AUDIT.md`](ARCHITECTURE_AUDIT.md).

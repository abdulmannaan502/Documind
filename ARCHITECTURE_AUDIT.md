# DocuMind — Architecture Audit (Phase 0)

Read-only audit. Nothing in the repository was modified while producing this document. Every claim below was verified by reading the actual source (models, routers, services, config, Docker files, `package.json`) — not inferred from README/architecture docs, and every disagreement between documentation and code is called out explicitly.

---

## 1. Current Architecture (as it actually exists today)

```
Browser / curl / Postman (no real UI exists yet)
        │
        ▼
FastAPI app (backend/app/main.py)
  CORSMiddleware → RequestLoggingMiddleware → SecurityHeadersMiddleware
        │
  /api/v1/{auth,documents,indexing,search,ask,health}
        │
  get_current_active_user (JWT, backend/app/api/deps.py)
        │
  ┌─────┴──────┬───────────────┬────────────────┬────────────────┐
  ▼             ▼               ▼                ▼                ▼
AuthService  IngestionService IndexingService RetrievalService  RAGService
(register/   (parse/chunk/    (embed + Qdrant  (dense+lexical+   (Retrieval +
 login/JWT)   persist, owner  upsert, owner-    RRF+reranker,     ContextBuilder +
              filtered)       filtered)         owner-filtered)   PromptBuilder +
                                                                   OpenAI provider)
  │             │               │                │                │
  ▼             ▼               ▼                ▼                ▼
users        documents/      document_chunks   Qdrant search   OpenAI
(Postgres)   pages/chunks    .embedding_status  + Postgres FTS  chat.completions
             (Postgres)      (Postgres)

Local CPU models (lazy-loaded): BAAI/bge-small-en-v1.5 (embeddings, 384-dim),
BAAI/bge-reranker-base (cross-encoder reranking)

Storage: local filesystem (LocalDocumentStorage), Docker volume document_storage

Redis + Celery: containers/scaffold exist, but NO application code calls either.
```

The backend is a single FastAPI process. PostgreSQL is the authoritative store for everything except vectors (users, documents, chunks, full-text search index, ownership). Qdrant stores vectors + a small metadata payload only, and has no concept of ownership — authorization is enforced entirely in PostgreSQL-side queries.

**There is no real frontend.** `frontend/src/App.tsx` is a single-file placeholder from Phase 0 of the backend's own history — it renders a health-check badge and static text ("Phase 0 — project foundation. Ingestion, retrieval, and generation are not implemented yet.") that is now stale and incorrect relative to the backend's actual capabilities. `frontend/package.json` has no router, no HTTP client, no state management, no test framework, and no production build story (`frontend/Dockerfile` runs `npm run dev` — a dev server, not a production static build behind nginx, despite the top-level README describing Docker Compose as production-ready).

---

## 2. Implemented / Partially Implemented / Placeholder / Unused / Broken / Missing

### A. Fully implemented (verified by reading the code and, in most cases, by tests that were actually run this session or in prior sessions of this project)

- Email/password registration + login, Argon2id hashing (`passlib[argon2]`), HS256 JWT access tokens with expiry (`app/core/security.py`, `app/auth/service.py`).
- Production startup fails if `JWT_SECRET_KEY` is weak/default when `APP_ENV=production` (`app/core/config.py`).
- Per-IP rate limiting on `/auth/register` and `/auth/login` (`app/core/concurrency.py:FixedWindowRateLimiter`).
- Document upload (PDF/DOCX/TXT/MD), validation, per-owner checksum dedup, recursive structure-aware chunking (`app/ingestion/`).
- Embedding + Qdrant indexing with per-chunk status tracking (`app/indexing/service.py`).
- Hybrid retrieval: dense (Qdrant) + lexical (PostgreSQL `tsvector`/GIN/`websearch_to_tsquery`) + Reciprocal Rank Fusion (`app/retrieval/`).
- Optional cross-encoder reranking, toggleable via `RERANKER_ENABLED` (`app/reranking/`).
- RAG `/ask`: context building with citation-id assignment, a fixed instruction-hierarchy system prompt, OpenAI generation, a hard "no LLM call when zero authorized context" path (`app/generation/`).
- Document-level authorization enforced as SQL query predicates at every layer, including inside the dense/lexical retrieval queries themselves (not just at the document CRUD layer) — verified with a real two-user, real-Postgres, real-Qdrant integration test this session.
- Request correlation IDs, structured logging with an enforced-by-convention no-sensitive-data policy, `/health` (liveness) vs `/ready` (Postgres+Qdrant dependency check only) separation.
- In-process concurrency limiters (embedding/rerank/generation) and the auth rate limiter — both return `429` on exhaustion.
- 4 Alembic migrations, tested against populated legacy-shaped data this session (verified the Phase 8 migration's explicit "don't guess ownership" strategy actually works).
- Docker Compose stack (postgres, redis, qdrant, backend, frontend), non-root backend container, automatic migrations on container start — all verified live this session.
- A 4-tier automated backend test suite (default/model/integration/llm), 415 tests collected, 413 passing, 2 honestly skipped for OpenAI quota exhaustion (not a code failure).
- A deterministic offline retrieval-evaluation framework with one real, actually-measured dataset (10 queries / 8-topic fixture corpus).

### B. Partially implemented

- **Citations**: structurally guaranteed to reference real chunks (built by `ContextBuilder`, never by the LLM), but the live `/ask` endpoint never cross-checks what the LLM's answer text actually cited against the supplied context — that check (`app/evaluation/answer_eval.py`) exists only in the offline evaluation/test suite, not at request time.
- **Readiness (`/ready`)**: checks Postgres/Qdrant connectivity only; embedding/generation are reported as configuration-only, never actually probed.
- **Resource protection**: real and functional, but in-process only — meaningless across multiple backend replicas without a shared limiter.
- **Evaluation framework**: functional and genuinely measures real numbers, but only one small (10-query) dataset exists.
- **API documentation**: FastAPI's automatic OpenAPI/Swagger UI (`/docs`, `/redoc`) works and is gated off outside `development`/`DEBUG` — functional, but it is the *only* documentation surface a human can interact with; there is no separate hand-written API reference.

### C. Placeholder / not functional despite files existing

- **`frontend/`**: a single-page Vite/React/TS/Tailwind scaffold with a health-check badge. No routing, no auth UI, no document UI, no search UI, no ask UI, no API client, no types, no tests. `package.json` confirms this — no `react-router-dom`, no `axios`/`fetch` wrapper, no state library, no `vitest`/`@testing-library/react`.
- **`workers/celery_app.py`**: a bare `Celery()` object pointed at Redis, zero registered tasks, not included in `docker-compose.yml`.
- **`frontend/Dockerfile`**: dev-server-only (`npm run dev`), no multi-stage production build, no nginx — despite the top-level README implying `docker compose up` is a complete/production start.

### D. Unused (present in the repo/config, never exercised by any code path)

- **Redis**: a running container, a `REDIS_URL` setting read into `Settings`, and a `redis_data` volume — but **no application code anywhere calls Redis** (confirmed via a repo-wide grep — the only two hits are the config field itself and its docstring reference). It exists purely as unused infrastructure for the also-unused Celery scaffold.
- **`token_count`** column on `DocumentChunk` — defined, always `NULL`, never populated or read.
- **`Document.error_message`** — set on ingestion failure but never surfaced through any API response field consumers would see distinctly (it *is* included in `DocumentResponse`, so this is actually wired — noting it here only because it's easy to assume otherwise; verified it **is** returned).

### E. Broken / real gaps found during this audit

- **Qdrant vector cleanup is not synchronized with all deletion paths.** `documents.owner_id` has `ON DELETE CASCADE` to `users.id`, and `document_chunks`/`document_pages` cascade from `documents` — so a direct database-level user deletion (there is no `DELETE /users/{id}` API at all) would silently orphan vectors in Qdrant. The only deletion path that correctly cleans up Qdrant first is the explicit `DELETE /documents/{id}` endpoint.
- **No account-management API surface at all**: no password-change endpoint, no email-change endpoint, no user-deletion endpoint, no `PATCH`/`PUT` on `/auth/me` or any `/users` resource. `POST /auth/register`, `POST /auth/login`, `GET /auth/me` are the entire auth surface. Any "Settings" page in Phase 13 of the requested plan can only show read-only info and a logout action unless new backend endpoints are built first.
- **No document-download / page-view / processing-status-polling endpoints.** Only `GET /documents/{id}` (metadata), `GET /documents/{id}/index-status` (chunk embedding counts) exist. There is no endpoint that streams the original file back, and no endpoint that returns a single page's extracted text directly (page text is only reachable indirectly, e.g. through search/ask results' chunk text, or would require a new endpoint reading `DocumentPage.text`).
- **Indexing is fully synchronous** inside the `POST /documents/{id}/index` request — for a large document this could mean a slow HTTP call with no progress feedback, and there is no "processing" webhook/poll-friendly async job model despite the Celery scaffold suggesting one was planned.

### F. Missing for a complete demo-ready product (net-new work required)

1. A real frontend application (everything in Phases 2–17 of the requested plan).
2. Backend: a document-download endpoint (or equivalent) if PDF/page viewing is to work in the browser — **needs a design decision, see Section 4**.
3. Backend: possibly a lightweight "processing status" or page-text endpoint depending on what the document viewer needs.
4. A production frontend Docker build (multi-stage, static assets, likely nginx) — current `frontend/Dockerfile` is dev-only.
5. Frontend test tooling (none exists today — `vitest`/`@testing-library/react` etc. must be added).
6. A rewritten README and updated `architecture/overview.md` describing the full stack, not just the backend.
7. If password change/account management is desired in the UI, the corresponding backend endpoint(s) must be built first (per the explicit rule: don't add UI controls for backend features that don't exist).

---

## 3. Risks

| Risk | Why it matters | Mitigation approach |
|---|---|---|
| Document viewing (Phase 8) has no backend support today | No download endpoint exists; building browser-side PDF rendering against nothing would violate "don't fabricate functionality" | Add a minimal, owner-checked `GET /documents/{id}/download` (or equivalent) before attempting a PDF viewer; if that's out of scope for a given increment, fall back honestly to a text/metadata viewer using data that already exists (`DocumentPage.text` via a new small endpoint, or existing search/ask results) |
| Synchronous indexing with no progress endpoint | The UI cannot show a real "45% indexed" progress bar — only a binary pending/indexed/failed state per `GET /documents/{id}/index-status`, which already reports per-status chunk counts and can be polled | UI must honestly present index-status polling results (counts), not fabricate a progress percentage beyond what `index-status` actually reports |
| Redis/Celery scaffold looks like async infra exists but doesn't | Easy to accidentally build a frontend "upload → background job → webhook" flow that the backend cannot actually deliver | Treat indexing as synchronous-with-polling in the UI; do not promise real-time push updates unless a websocket/SSE layer is explicitly built (out of current scope) |
| In-process rate/concurrency limiters | Won't behave correctly under multiple backend replicas — irrelevant for a single-instance demo, but must be disclosed, not hidden, in the final report | Documented as a known limitation; no change needed for a demo-scale deployment |
| No account-management backend | Phase 13's "Settings" page cannot include working password-change/deletion controls without new backend work | Build minimal, tested backend endpoints first if those controls are wanted; otherwise Settings shows read-only info + logout only |
| Frontend has zero existing structure to build on | The "use existing frontend stack unless there's a compelling reason not to" instruction still applies — Vite+React+TS+Tailwind is already chosen and reasonable | Build on top of the existing `frontend/` scaffold (framework choice), replacing only `App.tsx`'s placeholder content — do not discard the Vite/Tailwind/TS configuration already in place |
| Docker image size / build time | The backend image is ~2.24GB (CPU torch) and a `requirements.txt` change forces a ~19-minute full reinstall (no pip cache mount) | Avoid unnecessary backend dependency changes; keep frontend and backend Docker builds independent so a frontend-only change never triggers a backend rebuild |

---

## 4. Explicit Design Decision Needed: Document Viewing (Phase 8)

The requested plan says: *"If rendering the original PDF is practical, implement PDF viewing. If direct browser PDF rendering is not appropriate for the current storage architecture, implement a safe text/page viewer instead."*

Current architecture facts relevant to this decision:
- Original file bytes are kept on local disk (`LocalDocumentStorage`), keyed by a random UUID filename, never by anything user-guessable.
- No endpoint currently serves those bytes back to a client.
- `DocumentPage.text` (per-page extracted text) exists in Postgres and is queryable, but no endpoint exposes it directly either — it's currently only reachable indirectly through chunk text in search/ask results.

This means implementing real PDF-in-browser viewing requires **one new, owner-checked backend endpoint** (e.g. `GET /documents/{id}/download` streaming the stored file with the correct content-type, gated by the same ownership predicate used everywhere else). This is a small, safe, additive change consistent with "add missing APIs only if the UI genuinely requires them" — it will be proposed explicitly at the start of Phase 1/Phase 8 rather than assumed silently.

---

## 5. Recommended Implementation Order

1. **Phase 1 (Backend API completeness)** — add the download endpoint (and a page-text endpoint if the viewer design needs it) with full ownership enforcement and tests, *before* any frontend work depends on them. No other backend gaps block the core flows (auth → upload → index → search → ask → delete all already work).
2. **Phase 2–4 (Frontend foundation, auth UI, app shell)** — establish the typed API client, auth context, routing, and layout first; every later page depends on these.
3. **Phase 5–11 (Dashboard → Documents → Upload → Viewer → Search → Ask → Citations)** — build in dependency order: documents must exist before a dashboard can show real counts; upload must work before a viewer/search/ask has anything to operate on.
4. **Phase 12–15 (Security UX, Settings, states, design polish)** — layered on top once the core flows are functionally correct.
5. **Phase 16–18 (API integration cleanup, Docker frontend, production config)** — hardening pass once functionality is stable.
6. **Phase 19–23 (Testing, E2E, observability, performance, evaluation)** — verification passes; run and report real results, never fabricated ones.
7. **Phase 24–29 (Documentation, security audit, final validation, demo, final report)** — closing phases, unchanged from the requested plan.

This order matches the plan's own phase numbering and is not being reordered — it's confirmed compatible with what actually exists today.

---

## 6. What This Audit Deliberately Did Not Do

Per instructions, no source file was modified, no dependency was installed, and no new endpoint or frontend code was written while producing this document. Phase 1 begins in the next step.

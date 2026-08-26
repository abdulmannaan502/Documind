/**
 * TypeScript types mirroring the backend's actual Pydantic schemas.
 *
 * Kept 1:1 with backend/app/schemas/*.py — every field name/shape here
 * was copied from reading those files directly, not guessed. If the
 * backend schema changes, this file must be updated to match (there is
 * no code generation step yet).
 */

// --- Shared error envelope (backend/app/core/errors.py) ---
export interface ApiErrorBody {
  error: {
    code: string;
    message: string;
    details?: Record<string, unknown>;
  };
  request_id: string | null;
}

// --- Auth (backend/app/schemas/auth.py) ---
export interface RegisterRequest {
  email: string;
  password: string;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface UserResponse {
  id: string;
  email: string;
  is_active: boolean;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
}

// --- Documents (backend/app/schemas/document.py) ---
export type DocumentStatus = "UPLOADED" | "PROCESSING" | "COMPLETED" | "FAILED";

export interface DocumentResponse {
  id: string;
  filename: string;
  content_type: string;
  file_size: number;
  status: DocumentStatus;
  checksum: string;
  error_message: string | null;
  page_count: number;
  chunk_count: number;
  duplicate: boolean;
  created_at: string;
  updated_at: string;
}

export interface DocumentListResponse {
  items: DocumentResponse[];
  total: number;
  limit: number;
  offset: number;
}

// --- Indexing (backend/app/schemas/indexing.py) ---
export interface IndexResponse {
  document_id: string;
  status: string;
  indexed_chunks: number;
  failed_chunks: number;
  embedding_model: string;
}

export interface IndexStatusResponse {
  total_chunks: number;
  pending: number;
  indexing: number;
  indexed: number;
  failed: number;
  embedding_model: string;
}

// --- Search (backend/app/schemas/search.py) ---
export interface SearchRequest {
  query: string;
  top_k?: number;
}

export interface SearchResultItem {
  chunk_id: string;
  document_id: string;
  document_name: string;
  page_id: string | null;
  page_number: number | null;
  section: string | null;
  chunk_index: number;
  text: string;
  score: number;
  retrieval_method: string;
  metadata: Record<string, unknown>;
  dense_rank: number | null;
  lexical_rank: number | null;
  dense_score: number | null;
  lexical_score: number | null;
  rrf_score: number | null;
  rerank_score: number | null;
}

export interface RetrievalMetadata {
  strategy: string;
  dense_available: boolean;
  lexical_available: boolean;
  reranking_enabled: boolean;
  reranking_available: boolean;
  dense_candidates: number;
  lexical_candidates: number;
  rerank_candidates: number;
}

export interface SearchResponse {
  query: string;
  results: SearchResultItem[];
  retrieval: RetrievalMetadata;
}

// --- Ask / RAG (backend/app/schemas/ask.py) ---
export interface AskRequest {
  query: string;
  top_k?: number;
}

export interface CitationItem {
  citation_id: string;
  document_id: string;
  document_name: string;
  page_number: number | null;
  section: string | null;
}

export interface GenerationMetadata {
  model: string;
  input_tokens: number | null;
  output_tokens: number | null;
  total_tokens: number | null;
  latency_ms: number | null;
}

export interface AskResponse {
  query: string;
  answer: string;
  citations: CitationItem[];
  retrieval: RetrievalMetadata;
  generation: GenerationMetadata | null;
}

// --- Health (backend/app/api/v1/health.py) ---
export interface ReadyResponse {
  status: "ready" | "not_ready";
  database: string;
  vector_store: string;
  embedding: { configured_model: string };
  generation: { enabled: boolean; configured: boolean };
}

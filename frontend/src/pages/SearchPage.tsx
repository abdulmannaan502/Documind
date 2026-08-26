import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import * as searchApi from "../api/search";
import { Card, CardBody } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { Input } from "../components/ui/Input";
import { Badge } from "../components/ui/Badge";
import { EmptyState, ErrorState, PageLoading } from "../components/ui/States";
import { friendlyErrorMessage } from "../utils/errors";
import type { SearchResponse } from "../types/api";

export function SearchPage() {
  const [query, setQuery] = useState("");
  const [result, setResult] = useState<SearchResponse | null>(null);
  const [isSearching, setIsSearching] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [hasSearched, setHasSearched] = useState(false);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (!query.trim()) return;

    setIsSearching(true);
    setError(null);
    try {
      const response = await searchApi.search({ query: query.trim() });
      setResult(response);
      setHasSearched(true);
    } catch (err) {
      setError(friendlyErrorMessage(err));
    } finally {
      setIsSearching(false);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">Search</h1>
        <p className="text-sm text-slate-500">
          Search retrieves the exact passages from your documents that match your query. For a written, AI-generated
          answer instead, use{" "}
          <Link to="/ask" className="font-medium text-indigo-600 hover:text-indigo-500">
            Ask AI
          </Link>
          .
        </p>
      </div>

      <form onSubmit={handleSubmit} className="flex gap-2">
        <Input
          placeholder="What is the leave policy?"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          className="flex-1"
        />
        <Button type="submit" isLoading={isSearching}>
          Search
        </Button>
      </form>

      {error && <ErrorState message={error} onRetry={handleSubmit as unknown as () => void} />}
      {isSearching && <PageLoading label="Searching your documents..." />}

      {!isSearching && !error && hasSearched && result && (
        <>
          <RetrievalSummary result={result} />
          {result.results.length === 0 ? (
            <EmptyState
              title="No relevant documents found"
              description="Try a different phrasing, or make sure the document you're looking for has been uploaded and indexed."
            />
          ) : (
            <div className="flex flex-col gap-3">
              {result.results.map((item) => (
                <Card key={item.chunk_id}>
                  <CardBody>
                    <div className="flex items-start justify-between gap-4">
                      <div className="min-w-0">
                        <Link
                          to={`/documents/${item.document_id}`}
                          className="focus-ring truncate text-sm font-semibold text-slate-900 hover:text-indigo-600"
                        >
                          {item.document_name}
                        </Link>
                        <p className="text-xs text-slate-500">
                          {item.page_number != null && `Page ${item.page_number}`}
                          {item.section && ` · ${item.section}`}
                        </p>
                      </div>
                      <Badge tone="blue">{item.retrieval_method}</Badge>
                    </div>
                    <p className="mt-2 line-clamp-4 text-sm text-slate-700">{item.text}</p>
                  </CardBody>
                </Card>
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}

function RetrievalSummary({ result }: { result: SearchResponse }) {
  const { retrieval } = result;
  return (
    <p className="text-xs text-slate-400">
      Strategy: {retrieval.strategy}
      {!retrieval.dense_available && " · semantic search unavailable"}
      {!retrieval.lexical_available && " · keyword search unavailable"}
      {retrieval.reranking_enabled && !retrieval.reranking_available && " · reranking unavailable"}
    </p>
  );
}

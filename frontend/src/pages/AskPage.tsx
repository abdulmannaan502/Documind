import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import * as askApi from "../api/ask";
import { Button } from "../components/ui/Button";
import { Input } from "../components/ui/Input";
import { Card, CardBody } from "../components/ui/Card";
import { Spinner } from "../components/ui/States";
import { AnswerText } from "../components/AnswerText";
import { useToast } from "../hooks/useToast";
import { friendlyErrorMessage } from "../utils/errors";
import type { AskResponse } from "../types/api";

interface Exchange {
  id: string;
  question: string;
  response: AskResponse | null;
  error: string | null;
  isLoading: boolean;
}

// Backend /ask is single-turn (see backend/app/generation/service.py —
// RAGService.ask() takes no conversation history and the backend
// persists none). This page keeps a purely client-side, in-memory log of
// this browser tab's own exchanges for a chat-like *display*, but each
// question is sent to the backend completely independently — no fake
// memory is implied to or sent to the model.
export function AskPage() {
  const { showToast } = useToast();
  const [question, setQuestion] = useState("");
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [exchanges]);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    const trimmed = question.trim();
    if (!trimmed) return;

    const id = crypto.randomUUID();
    setExchanges((prev) => [...prev, { id, question: trimmed, response: null, error: null, isLoading: true }]);
    setQuestion("");

    try {
      const response = await askApi.ask({ query: trimmed });
      setExchanges((prev) => prev.map((ex) => (ex.id === id ? { ...ex, response, isLoading: false } : ex)));
    } catch (err) {
      setExchanges((prev) =>
        prev.map((ex) => (ex.id === id ? { ...ex, error: friendlyErrorMessage(err), isLoading: false } : ex)),
      );
    }
  }

  function handleCopy(text: string) {
    navigator.clipboard.writeText(text).then(() => showToast("Answer copied to clipboard.", "success"));
  }

  function scrollToSource(exchangeId: string, citationId: string) {
    const el = document.getElementById(`source-${exchangeId}-${citationId}`);
    el?.scrollIntoView({ behavior: "smooth", block: "center" });
    el?.classList.add("ring-2", "ring-indigo-400");
    window.setTimeout(() => el?.classList.remove("ring-2", "ring-indigo-400"), 1500);
  }

  return (
    <div className="flex h-[calc(100vh-7.5rem)] flex-col">
      <div className="mb-4">
        <h1 className="text-xl font-semibold text-slate-900">Ask AI</h1>
        <p className="text-sm text-slate-500">
          Get a grounded, cited answer generated from your documents. Each question is answered independently — this
          page doesn't send prior questions as conversation history to the AI.
        </p>
      </div>

      <div className="flex-1 overflow-y-auto rounded-lg border border-slate-200 bg-white p-4">
        {exchanges.length === 0 && (
          <div className="flex h-full flex-col items-center justify-center gap-2 text-center text-slate-400">
            <p className="text-sm">Ask anything about your documents.</p>
            <p className="text-xs">e.g. "What is the leave policy?"</p>
          </div>
        )}

        <div className="flex flex-col gap-6">
          {exchanges.map((ex) => (
            <ExchangeBlock key={ex.id} exchange={ex} onCopy={handleCopy} onCitationClick={scrollToSource} />
          ))}
        </div>
        <div ref={bottomRef} />
      </div>

      {exchanges.length > 0 && (
        <button
          onClick={() => setExchanges([])}
          className="focus-ring mt-2 self-end text-xs text-slate-400 hover:text-slate-600"
        >
          Clear conversation
        </button>
      )}

      <form onSubmit={handleSubmit} className="mt-3 flex gap-2">
        <Input
          placeholder="Ask anything about your documents..."
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          className="flex-1"
        />
        <Button type="submit" disabled={!question.trim()}>
          Send
        </Button>
      </form>
    </div>
  );
}

function ExchangeBlock({
  exchange,
  onCopy,
  onCitationClick,
}: {
  exchange: Exchange;
  onCopy: (text: string) => void;
  onCitationClick: (exchangeId: string, citationId: string) => void;
}) {
  return (
    <div className="flex flex-col gap-3">
      <div className="flex justify-end">
        <div className="max-w-[80%] rounded-lg bg-indigo-600 px-4 py-2 text-sm text-white">{exchange.question}</div>
      </div>

      <div className="flex flex-col gap-2">
        <span className="text-xs font-semibold text-slate-400">DocuMind</span>

        {exchange.isLoading && (
          <div className="flex items-center gap-2 text-sm text-slate-500">
            <Spinner className="h-4 w-4" />
            Thinking...
          </div>
        )}

        {exchange.error && <p className="text-sm text-red-600">{exchange.error}</p>}

        {exchange.response && (
          <>
            <Card className="max-w-2xl">
              <CardBody>
                <AnswerText
                  text={exchange.response.answer}
                  citations={exchange.response.citations}
                  onCitationClick={(citationId) => onCitationClick(exchange.id, citationId)}
                />
                <button
                  onClick={() => onCopy(exchange.response!.answer)}
                  className="focus-ring mt-2 text-xs text-slate-400 hover:text-slate-600"
                >
                  Copy answer
                </button>
              </CardBody>
            </Card>

            {exchange.response.citations.length > 0 && (
              <div className="max-w-2xl">
                <p className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-slate-400">Sources</p>
                <div className="flex flex-col gap-2">
                  {exchange.response.citations.map((citation) => (
                    <Link
                      key={citation.citation_id}
                      id={`source-${exchange.id}-${citation.citation_id}`}
                      to={`/documents/${citation.document_id}`}
                      className="focus-ring rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-sm transition-shadow hover:border-indigo-300"
                    >
                      <span className="font-medium text-slate-900">
                        [{citation.citation_id}] {citation.document_name}
                      </span>
                      <span className="ml-1 text-slate-500">
                        {citation.page_number != null && `· Page ${citation.page_number}`}
                        {citation.section && ` · ${citation.section}`}
                      </span>
                    </Link>
                  ))}
                </div>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}

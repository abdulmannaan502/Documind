import { describe, expect, it, vi, beforeEach } from "vitest";
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithProviders } from "../test/render";
import { AskPage } from "./AskPage";
import * as askApi from "../api/ask";

vi.mock("../api/ask");

const RETRIEVAL_META = {
  strategy: "hybrid_rrf_reranked",
  dense_available: true,
  lexical_available: true,
  reranking_enabled: true,
  reranking_available: true,
  dense_candidates: 1,
  lexical_candidates: 1,
  rerank_candidates: 1,
};

describe("AskPage", () => {
  beforeEach(() => {
    vi.resetAllMocks();
  });

  it("renders a grounded answer with clickable citations sourced from the backend's citation metadata", async () => {
    vi.mocked(askApi.ask).mockResolvedValue({
      query: "What is the leave policy?",
      answer: "Employees receive twenty days of paid leave per year. [1]",
      citations: [
        { citation_id: "1", document_id: "d1", document_name: "Employee Policy.pdf", page_number: 12, section: "Leave Policy" },
      ],
      retrieval: RETRIEVAL_META,
      generation: { model: "gpt-4o-mini", input_tokens: 100, output_tokens: 20, total_tokens: 120, latency_ms: 500 },
    });

    renderWithProviders(<AskPage />);

    await userEvent.type(screen.getByPlaceholderText("Ask anything about your documents..."), "What is the leave policy?");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));

    expect(await screen.findByText(/twenty days of paid leave/)).toBeInTheDocument();
    // The citation marker is rendered as a clickable button, not invented text.
    expect(screen.getByRole("button", { name: "[1]" })).toBeInTheDocument();
    expect(screen.getByText(/Employee Policy\.pdf/)).toBeInTheDocument();
    expect(screen.getByText(/Page 12/)).toBeInTheDocument();
  });

  it("shows the backend's honest no-context answer without fabricating citations", async () => {
    vi.mocked(askApi.ask).mockResolvedValue({
      query: "something unrelated",
      answer: "I couldn't find relevant information in the available documents.",
      citations: [],
      retrieval: { ...RETRIEVAL_META, dense_candidates: 0, lexical_candidates: 0 },
      generation: null,
    });

    renderWithProviders(<AskPage />);

    await userEvent.type(screen.getByPlaceholderText("Ask anything about your documents..."), "something unrelated");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));

    expect(await screen.findByText(/couldn't find relevant information/)).toBeInTheDocument();
    expect(screen.queryByText("Sources")).not.toBeInTheDocument();
  });

  it("sends each question independently, without a fabricated conversation-history payload", async () => {
    vi.mocked(askApi.ask).mockResolvedValue({
      query: "first question",
      answer: "Answer one.",
      citations: [],
      retrieval: RETRIEVAL_META,
      generation: { model: "gpt-4o-mini", input_tokens: 1, output_tokens: 1, total_tokens: 2, latency_ms: 1 },
    });

    renderWithProviders(<AskPage />);
    const input = screen.getByPlaceholderText("Ask anything about your documents...");

    await userEvent.type(input, "first question");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    await screen.findByText("Answer one.");

    await userEvent.type(input, "second question");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));

    expect(askApi.ask).toHaveBeenNthCalledWith(1, { query: "first question" });
    expect(askApi.ask).toHaveBeenNthCalledWith(2, { query: "second question" });
  });
});

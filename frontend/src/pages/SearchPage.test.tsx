import { describe, expect, it, vi, beforeEach } from "vitest";
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithProviders } from "../test/render";
import { SearchPage } from "./SearchPage";
import * as searchApi from "../api/search";

vi.mock("../api/search");

describe("SearchPage", () => {
  beforeEach(() => {
    vi.resetAllMocks();
  });

  it("shows results from the real search API response", async () => {
    vi.mocked(searchApi.search).mockResolvedValue({
      query: "leave policy",
      results: [
        {
          chunk_id: "c1",
          document_id: "d1",
          document_name: "Employee Policy.pdf",
          page_id: "p1",
          page_number: 12,
          section: "Leave Policy",
          chunk_index: 0,
          text: "Employees receive twenty days of paid leave per year.",
          score: 0.9,
          retrieval_method: "hybrid_reranked",
          metadata: {},
          dense_rank: 1,
          lexical_rank: 1,
          dense_score: 0.8,
          lexical_score: 0.5,
          rrf_score: 0.03,
          rerank_score: 0.9,
        },
      ],
      retrieval: {
        strategy: "hybrid_rrf_reranked",
        dense_available: true,
        lexical_available: true,
        reranking_enabled: true,
        reranking_available: true,
        dense_candidates: 1,
        lexical_candidates: 1,
        rerank_candidates: 1,
      },
    });

    renderWithProviders(<SearchPage />);

    await userEvent.type(screen.getByPlaceholderText("What is the leave policy?"), "leave policy");
    await userEvent.click(screen.getByRole("button", { name: "Search" }));

    expect(await screen.findByText("Employee Policy.pdf")).toBeInTheDocument();
    expect(screen.getByText(/twenty days of paid leave/)).toBeInTheDocument();
    expect(screen.getByText(/Page 12/)).toBeInTheDocument();
  });

  it("shows an honest empty state when no results are found", async () => {
    vi.mocked(searchApi.search).mockResolvedValue({
      query: "nonexistent topic",
      results: [],
      retrieval: {
        strategy: "hybrid_rrf",
        dense_available: true,
        lexical_available: true,
        reranking_enabled: false,
        reranking_available: false,
        dense_candidates: 0,
        lexical_candidates: 0,
        rerank_candidates: 0,
      },
    });

    renderWithProviders(<SearchPage />);

    await userEvent.type(screen.getByPlaceholderText("What is the leave policy?"), "nonexistent topic");
    await userEvent.click(screen.getByRole("button", { name: "Search" }));

    expect(await screen.findByText("No relevant documents found")).toBeInTheDocument();
  });
});

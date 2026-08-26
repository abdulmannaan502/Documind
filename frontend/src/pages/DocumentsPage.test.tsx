import { describe, expect, it, vi, beforeEach } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithProviders } from "../test/render";
import { DocumentsPage } from "./DocumentsPage";
import * as documentsApi from "../api/documents";
import * as indexingApi from "../api/indexing";
import type { DocumentResponse } from "../types/api";

vi.mock("../api/documents");
vi.mock("../api/indexing");

function makeDoc(overrides: Partial<DocumentResponse> = {}): DocumentResponse {
  return {
    id: "doc-1",
    filename: "policy.pdf",
    content_type: "application/pdf",
    file_size: 2048,
    status: "COMPLETED",
    checksum: "abc",
    error_message: null,
    page_count: 2,
    chunk_count: 4,
    duplicate: false,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

describe("DocumentsPage", () => {
  beforeEach(() => {
    vi.resetAllMocks();
  });

  it("shows an empty state when there are no documents", async () => {
    vi.mocked(documentsApi.listDocuments).mockResolvedValue({ items: [], total: 0, limit: 100, offset: 0 });

    renderWithProviders(<DocumentsPage />);

    expect(await screen.findByText("No documents yet")).toBeInTheDocument();
  });

  it("lists real documents returned by the backend, with their status", async () => {
    vi.mocked(documentsApi.listDocuments).mockResolvedValue({
      items: [makeDoc({ filename: "leave-policy.pdf", status: "COMPLETED" }), makeDoc({ id: "doc-2", filename: "notes.txt", status: "FAILED" })],
      total: 2,
      limit: 100,
      offset: 0,
    });

    renderWithProviders(<DocumentsPage />);

    expect(await screen.findByText("leave-policy.pdf")).toBeInTheDocument();
    expect(screen.getByText("notes.txt")).toBeInTheDocument();
    expect(screen.getByText("Ready")).toBeInTheDocument();
    expect(screen.getByText("Failed")).toBeInTheDocument();
  });

  it("uploads a file, then indexes it, and shows a success toast", async () => {
    vi.mocked(documentsApi.listDocuments).mockResolvedValue({ items: [], total: 0, limit: 100, offset: 0 });
    const uploaded = makeDoc({ status: "COMPLETED" });
    vi.mocked(documentsApi.uploadDocument).mockResolvedValue(uploaded);
    vi.mocked(indexingApi.indexDocument).mockResolvedValue({
      document_id: uploaded.id,
      status: "completed",
      indexed_chunks: 4,
      failed_chunks: 0,
      embedding_model: "fake-model",
    });

    renderWithProviders(<DocumentsPage />);
    await screen.findByText("No documents yet");

    const file = new File(["hello world"], "policy.pdf", { type: "application/pdf" });
    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    await userEvent.upload(input, file);

    await waitFor(() => expect(documentsApi.uploadDocument).toHaveBeenCalled());
    await waitFor(() => expect(indexingApi.indexDocument).toHaveBeenCalledWith(uploaded.id));
    expect(await screen.findByText(/uploaded and indexed/i)).toBeInTheDocument();
  });

  it("rejects an oversized file client-side without calling the API", async () => {
    vi.mocked(documentsApi.listDocuments).mockResolvedValue({ items: [], total: 0, limit: 100, offset: 0 });

    renderWithProviders(<DocumentsPage />);
    await screen.findByText("No documents yet");

    // An allowed extension (.txt) so this exercises the size check
    // specifically, not the extension check — the input's own `accept`
    // attribute already constrains extensions at the browser level.
    const oversized = new File([new Uint8Array(26 * 1024 * 1024)], "huge.txt", { type: "text/plain" });
    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    await userEvent.upload(input, oversized);

    expect(await screen.findByText(/too large/i)).toBeInTheDocument();
    expect(documentsApi.uploadDocument).not.toHaveBeenCalled();
  });

  it("deletes a document after confirming in the dialog", async () => {
    const doc = makeDoc();
    vi.mocked(documentsApi.listDocuments).mockResolvedValue({ items: [doc], total: 1, limit: 100, offset: 0 });
    vi.mocked(documentsApi.deleteDocument).mockResolvedValue(undefined);

    renderWithProviders(<DocumentsPage />);
    await screen.findByText(doc.filename);

    await userEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(screen.getByRole("dialog")).toHaveTextContent(`Delete ${doc.filename}?`);

    await userEvent.click(screen.getAllByRole("button", { name: "Delete" })[1]);

    await waitFor(() => expect(documentsApi.deleteDocument).toHaveBeenCalledWith(doc.id));
  });
});

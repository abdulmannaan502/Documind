import { useCallback, useEffect, useState } from "react";
import * as documentsApi from "../api/documents";
import * as indexingApi from "../api/indexing";
import type { DocumentResponse } from "../types/api";

export function useDocuments() {
  const [documents, setDocuments] = useState<DocumentResponse[] | null>(null);
  const [error, setError] = useState<unknown>(null);

  const reload = useCallback(async () => {
    setError(null);
    try {
      const response = await documentsApi.listDocuments(100, 0);
      setDocuments(response.items);
    } catch (err) {
      setError(err);
    }
  }, []);

  useEffect(() => {
    reload();
  }, [reload]);

  /** Upload, then immediately trigger indexing — both are genuinely
   * synchronous backend calls (see backend/app/api/v1/documents.py and
   * indexing.py); this performs the real sequence rather than faking a
   * progress bar. Returns the final document + whether indexing
   * succeeded, so the caller can show an honest result. */
  const uploadAndIndex = useCallback(
    async (
      file: File,
      callbacks: { onUploadProgress?: (percent: number) => void; onStage?: (stage: "uploading" | "indexing") => void },
    ) => {
      callbacks.onStage?.("uploading");
      const document = await documentsApi.uploadDocument(file, callbacks.onUploadProgress);

      if (document.status !== "COMPLETED") {
        // Ingestion itself failed (parsing/chunking) — nothing to index.
        await reload();
        return { document, indexError: null as string | null };
      }

      callbacks.onStage?.("indexing");
      try {
        await indexingApi.indexDocument(document.id);
      } catch (err) {
        await reload();
        return { document, indexError: err instanceof Error ? err.message : "Indexing failed" };
      }

      await reload();
      return { document, indexError: null };
    },
    [reload],
  );

  const remove = useCallback(
    async (id: string) => {
      await documentsApi.deleteDocument(id);
      setDocuments((prev) => prev?.filter((d) => d.id !== id) ?? null);
    },
    [],
  );

  return { documents, error, reload, uploadAndIndex, remove };
}

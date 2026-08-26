import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import * as documentsApi from "../api/documents";
import * as indexingApi from "../api/indexing";
import { ApiError } from "../api/client";
import { Card, CardBody, CardHeader } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { DocumentStatusBadge } from "../components/ui/Badge";
import { Dialog } from "../components/ui/Dialog";
import { ErrorState, PageLoading } from "../components/ui/States";
import { useToast } from "../hooks/useToast";
import { friendlyErrorMessage } from "../utils/errors";
import { formatBytes, formatDate } from "../utils/format";
import type { DocumentResponse, IndexStatusResponse } from "../types/api";

// Types the browser can render directly inline via <iframe src="blob:...">
// — everything else (DOCX) gets an honest "preview not available" state
// with a real download link rather than a fake preview.
const INLINE_PREVIEWABLE = new Set(["application/pdf", "text/plain", "text/markdown", "text/x-markdown"]);

export function DocumentDetailPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { showToast } = useToast();

  const [document, setDocument] = useState<DocumentResponse | null>(null);
  const [indexStatus, setIndexStatus] = useState<IndexStatusResponse | null>(null);
  const [blobUrl, setBlobUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notFound, setNotFound] = useState(false);
  const [confirmDeleteOpen, setConfirmDeleteOpen] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);

  useEffect(() => {
    if (!id) return;
    let cancelled = false;
    let objectUrl: string | null = null;

    async function load() {
      setError(null);
      setNotFound(false);
      try {
        const doc = await documentsApi.getDocument(id!);
        if (cancelled) return;
        setDocument(doc);

        const status = await indexingApi.getIndexStatus(id!).catch(() => null);
        if (!cancelled) setIndexStatus(status);

        if (INLINE_PREVIEWABLE.has(doc.content_type)) {
          const url = await documentsApi.fetchDocumentBlobUrl(id!).catch(() => null);
          objectUrl = url;
          if (!cancelled) setBlobUrl(url);
        }
      } catch (err) {
        if (cancelled) return;
        // A document belonging to another user, or one that doesn't
        // exist, both surface as the same 404 from the backend — the
        // UI shows the same "not found" message either way, matching
        // the backend's own never-leak-existence policy.
        if (err instanceof ApiError && err.code === "DOCUMENT_NOT_FOUND") {
          setNotFound(true);
        } else {
          setError(friendlyErrorMessage(err));
        }
      }
    }

    load();
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [id]);

  async function handleDelete() {
    if (!document) return;
    setIsDeleting(true);
    try {
      await documentsApi.deleteDocument(document.id);
      showToast(`"${document.filename}" deleted.`, "success");
      navigate("/documents", { replace: true });
    } catch (err) {
      showToast(friendlyErrorMessage(err), "error");
      setIsDeleting(false);
    }
  }

  if (notFound) {
    return (
      <ErrorState message="This document doesn't exist or you don't have access to it." />
    );
  }
  if (error) return <ErrorState message={error} />;
  if (!document) return <PageLoading label="Loading document..." />;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <Link to="/documents" className="focus-ring text-sm text-slate-500 hover:text-slate-700">
            ← Back to documents
          </Link>
          <h1 className="mt-1 truncate text-xl font-semibold text-slate-900">{document.filename}</h1>
        </div>
        <Button variant="danger" onClick={() => setConfirmDeleteOpen(true)}>
          Delete
        </Button>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-1">
          <CardHeader>
            <h2 className="text-sm font-semibold text-slate-900">Details</h2>
          </CardHeader>
          <CardBody className="flex flex-col gap-3 text-sm">
            <DetailRow label="Status" value={<DocumentStatusBadge status={document.status} />} />
            <DetailRow label="Type" value={document.content_type} />
            <DetailRow label="Size" value={formatBytes(document.file_size)} />
            <DetailRow label="Pages" value={String(document.page_count)} />
            <DetailRow label="Chunks" value={String(document.chunk_count)} />
            <DetailRow label="Uploaded" value={formatDate(document.created_at)} />
            {document.error_message && (
              <DetailRow label="Error" value={<span className="text-red-600">{document.error_message}</span>} />
            )}
            {indexStatus && (
              <>
                <div className="border-t border-slate-100 pt-3">
                  <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-400">Index status</p>
                </div>
                <DetailRow label="Indexed" value={`${indexStatus.indexed} / ${indexStatus.total_chunks}`} />
                {indexStatus.failed > 0 && (
                  <DetailRow label="Failed chunks" value={<span className="text-red-600">{indexStatus.failed}</span>} />
                )}
                <DetailRow label="Embedding model" value={indexStatus.embedding_model} />
              </>
            )}
          </CardBody>
        </Card>

        <Card className="lg:col-span-2">
          <CardHeader>
            <h2 className="text-sm font-semibold text-slate-900">Preview</h2>
          </CardHeader>
          <CardBody>
            {blobUrl ? (
              <iframe title={document.filename} src={blobUrl} className="h-[70vh] w-full rounded border border-slate-200" />
            ) : (
              <div className="flex flex-col items-center gap-3 py-16 text-center text-sm text-slate-500">
                <p>Preview isn't available for this file type in the browser.</p>
                <DownloadLink documentId={document.id} filename={document.filename} />
              </div>
            )}
          </CardBody>
        </Card>
      </div>

      <Dialog open={confirmDeleteOpen} title="Delete document" onClose={() => setConfirmDeleteOpen(false)}>
        <p className="text-sm text-slate-600">
          Delete <span className="font-medium text-slate-900">{document.filename}</span>? This cannot be undone.
        </p>
        <div className="mt-5 flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setConfirmDeleteOpen(false)} disabled={isDeleting}>
            Cancel
          </Button>
          <Button variant="danger" onClick={handleDelete} isLoading={isDeleting}>
            Delete
          </Button>
        </div>
      </Dialog>
    </div>
  );
}

function DetailRow({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-4">
      <span className="text-slate-500">{label}</span>
      <span className="text-right font-medium text-slate-900">{value}</span>
    </div>
  );
}

function DownloadLink({ documentId, filename }: { documentId: string; filename: string }) {
  const [downloading, setDownloading] = useState(false);

  async function handleDownload() {
    setDownloading(true);
    try {
      const url = await documentsApi.fetchDocumentBlobUrl(documentId);
      const link = window.document.createElement("a");
      link.href = url;
      link.download = filename;
      link.click();
      URL.revokeObjectURL(url);
    } finally {
      setDownloading(false);
    }
  }

  return (
    <Button variant="secondary" size="sm" onClick={handleDownload} isLoading={downloading}>
      Download original file
    </Button>
  );
}

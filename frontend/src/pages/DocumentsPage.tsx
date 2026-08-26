import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useDocuments } from "../hooks/useDocuments";
import { UploadDropzone, type UploadStage } from "../components/UploadDropzone";
import { Card, CardBody } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { Input } from "../components/ui/Input";
import { Dialog } from "../components/ui/Dialog";
import { DocumentStatusBadge } from "../components/ui/Badge";
import { EmptyState, ErrorState, PageLoading } from "../components/ui/States";
import { useToast } from "../hooks/useToast";
import { friendlyErrorMessage } from "../utils/errors";
import { formatBytes, formatDate } from "../utils/format";
import type { DocumentResponse } from "../types/api";

export function DocumentsPage() {
  const { documents, error, uploadAndIndex, remove } = useDocuments();
  const { showToast } = useToast();

  const [uploadStage, setUploadStage] = useState<UploadStage>("idle");
  const [uploadProgress, setUploadProgress] = useState(0);
  const [filter, setFilter] = useState("");
  const [pendingDelete, setPendingDelete] = useState<DocumentResponse | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);

  const filtered = useMemo(() => {
    if (!documents) return [];
    const q = filter.trim().toLowerCase();
    if (!q) return documents;
    return documents.filter((d) => d.filename.toLowerCase().includes(q));
  }, [documents, filter]);

  async function handleFileSelected(file: File) {
    try {
      const { document, indexError } = await uploadAndIndex(file, {
        onUploadProgress: setUploadProgress,
        onStage: setUploadStage,
      });
      if (document.status === "FAILED") {
        showToast(`"${file.name}" could not be processed: ${document.error_message ?? "unknown error"}`, "error");
      } else if (indexError) {
        showToast(`"${file.name}" was uploaded, but indexing failed: ${indexError}`, "error");
      } else {
        showToast(`"${file.name}" uploaded and indexed. Ready for search and AI.`, "success");
      }
    } catch (err) {
      showToast(friendlyErrorMessage(err), "error");
    } finally {
      setUploadStage("idle");
      setUploadProgress(0);
    }
  }

  async function confirmDelete() {
    if (!pendingDelete) return;
    setIsDeleting(true);
    try {
      await remove(pendingDelete.id);
      showToast(`"${pendingDelete.filename}" deleted.`, "success");
      setPendingDelete(null);
    } catch (err) {
      showToast(friendlyErrorMessage(err), "error");
    } finally {
      setIsDeleting(false);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">Documents</h1>
        <p className="text-sm text-slate-500">Upload, index, and manage your private document library.</p>
      </div>

      <UploadDropzone onFileSelected={handleFileSelected} stage={uploadStage} progress={uploadProgress} />

      {error ? (
        <ErrorState message={friendlyErrorMessage(error)} />
      ) : documents === null ? (
        <PageLoading label="Loading your documents..." />
      ) : documents.length === 0 ? (
        <EmptyState
          title="No documents yet"
          description="You haven't uploaded any documents yet. Upload one above to get started."
        />
      ) : (
        <Card>
          <CardBody>
            <Input
              placeholder="Filter by filename..."
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
              className="mb-4 max-w-xs"
            />
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-slate-100 text-sm">
                <thead>
                  <tr className="text-left text-xs font-medium uppercase tracking-wide text-slate-500">
                    <th className="py-2 pr-4">Name</th>
                    <th className="py-2 pr-4">Status</th>
                    <th className="py-2 pr-4">Size</th>
                    <th className="py-2 pr-4">Uploaded</th>
                    <th className="py-2 pr-4">Chunks</th>
                    <th className="py-2 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {filtered.map((doc) => (
                    <tr key={doc.id}>
                      <td className="max-w-xs truncate py-3 pr-4">
                        <Link to={`/documents/${doc.id}`} className="focus-ring font-medium text-slate-900 hover:text-indigo-600">
                          {doc.filename}
                        </Link>
                      </td>
                      <td className="py-3 pr-4">
                        <DocumentStatusBadge status={doc.status} />
                      </td>
                      <td className="py-3 pr-4 text-slate-500">{formatBytes(doc.file_size)}</td>
                      <td className="py-3 pr-4 text-slate-500">{formatDate(doc.created_at)}</td>
                      <td className="py-3 pr-4 text-slate-500">{doc.chunk_count}</td>
                      <td className="py-3 text-right">
                        <div className="flex justify-end gap-2">
                          <Link to={`/documents/${doc.id}`}>
                            <Button variant="secondary" size="sm">
                              Open
                            </Button>
                          </Link>
                          <Button variant="danger" size="sm" onClick={() => setPendingDelete(doc)}>
                            Delete
                          </Button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {filtered.length === 0 && (
                <p className="py-6 text-center text-sm text-slate-500">No documents match "{filter}".</p>
              )}
            </div>
          </CardBody>
        </Card>
      )}

      <Dialog open={pendingDelete !== null} title="Delete document" onClose={() => setPendingDelete(null)}>
        <p className="text-sm text-slate-600">
          Delete <span className="font-medium text-slate-900">{pendingDelete?.filename}</span>? This removes it
          permanently, including its search index. This cannot be undone.
        </p>
        <div className="mt-5 flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setPendingDelete(null)} disabled={isDeleting}>
            Cancel
          </Button>
          <Button variant="danger" onClick={confirmDelete} isLoading={isDeleting}>
            Delete
          </Button>
        </div>
      </Dialog>
    </div>
  );
}

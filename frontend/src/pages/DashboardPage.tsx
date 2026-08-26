import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import * as documentsApi from "../api/documents";
import { checkReady } from "../api/health";
import { Card, CardBody } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { PageLoading, ErrorState } from "../components/ui/States";
import { DocumentStatusBadge } from "../components/ui/Badge";
import { formatRelative } from "../utils/format";
import { friendlyErrorMessage } from "../utils/errors";
import { useAuth } from "../hooks/useAuth";
import type { DocumentResponse, ReadyResponse } from "../types/api";

export function DashboardPage() {
  const { user } = useAuth();
  const [documents, setDocuments] = useState<DocumentResponse[] | null>(null);
  const [ready, setReady] = useState<ReadyResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    setError(null);
    try {
      const [docsResponse, readyResponse] = await Promise.all([
        documentsApi.listDocuments(100, 0),
        checkReady().catch(() => null), // readiness is informational only — never blocks the dashboard
      ]);
      setDocuments(docsResponse.items);
      setReady(readyResponse);
    } catch (err) {
      setError(friendlyErrorMessage(err));
    }
  }

  useEffect(() => {
    load();
  }, []);

  if (error) return <ErrorState message={error} onRetry={load} />;
  if (documents === null) return <PageLoading label="Loading your dashboard..." />;

  const total = documents.length;
  const indexed = documents.filter((d) => d.status === "COMPLETED" && d.chunk_count > 0).length;
  const processing = documents.filter((d) => d.status === "PROCESSING" || d.status === "UPLOADED").length;
  const failed = documents.filter((d) => d.status === "FAILED").length;
  const recent = [...documents]
    .sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime())
    .slice(0, 5);

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">Welcome back{user ? `, ${user.email}` : ""}</h1>
        <p className="text-sm text-slate-500">Here's what's happening with your documents.</p>
      </div>

      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <StatCard label="Documents" value={total} />
        <StatCard label="Ready for AI" value={indexed} tone="green" />
        <StatCard label="Processing" value={processing} tone="amber" />
        <StatCard label="Failed" value={failed} tone="red" />
      </div>

      <div className="flex flex-wrap gap-3">
        <Link to="/documents">
          <Button>Upload Document</Button>
        </Link>
        <Link to="/search">
          <Button variant="secondary">Search Documents</Button>
        </Link>
        <Link to="/ask">
          <Button variant="secondary">Ask AI</Button>
        </Link>
      </div>

      <Card>
        <CardBody>
          <h2 className="mb-3 text-sm font-semibold text-slate-900">Recent documents</h2>
          {recent.length === 0 ? (
            <p className="text-sm text-slate-500">
              You haven't uploaded any documents yet.{" "}
              <Link to="/documents" className="font-medium text-indigo-600 hover:text-indigo-500">
                Upload one
              </Link>
              .
            </p>
          ) : (
            <ul className="divide-y divide-slate-100">
              {recent.map((doc) => (
                <li key={doc.id} className="flex items-center justify-between gap-4 py-2.5">
                  <div className="min-w-0">
                    <Link
                      to={`/documents/${doc.id}`}
                      className="focus-ring truncate text-sm font-medium text-slate-900 hover:text-indigo-600"
                    >
                      {doc.filename}
                    </Link>
                    <p className="text-xs text-slate-400">{formatRelative(doc.created_at)}</p>
                  </div>
                  <DocumentStatusBadge status={doc.status} />
                </li>
              ))}
            </ul>
          )}
        </CardBody>
      </Card>

      <Card>
        <CardBody className="flex items-center justify-between">
          <span className="text-sm font-medium text-slate-700">System status</span>
          <SystemStatusPill ready={ready} />
        </CardBody>
      </Card>
    </div>
  );
}

function StatCard({ label, value, tone }: { label: string; value: number; tone?: "green" | "amber" | "red" }) {
  const toneClass =
    tone === "green" ? "text-emerald-600" : tone === "amber" ? "text-amber-600" : tone === "red" ? "text-red-600" : "text-slate-900";
  return (
    <Card>
      <CardBody>
        <p className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</p>
        <p className={`mt-1 text-2xl font-semibold ${toneClass}`}>{value}</p>
      </CardBody>
    </Card>
  );
}

function SystemStatusPill({ ready }: { ready: ReadyResponse | null }) {
  if (ready === null) {
    return <span className="text-sm text-amber-600">Unable to reach status endpoint</span>;
  }
  const isReady = ready.status === "ready";
  return (
    <span className={`flex items-center gap-1.5 text-sm ${isReady ? "text-emerald-600" : "text-red-600"}`}>
      <span className={`h-2 w-2 rounded-full ${isReady ? "bg-emerald-500" : "bg-red-500"}`} />
      {isReady ? "All systems operational" : "Degraded"}
    </span>
  );
}

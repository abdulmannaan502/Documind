import { useEffect, useState } from "react";

type HealthState = "checking" | "online" | "offline";

const API_URL = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

function App() {
  const [health, setHealth] = useState<HealthState>("checking");

  useEffect(() => {
    let cancelled = false;

    fetch(`${API_URL}/health`)
      .then((res) => (res.ok ? setStatus("online") : setStatus("offline")))
      .catch(() => setStatus("offline"));

    function setStatus(status: HealthState) {
      if (!cancelled) setHealth(status);
    }

    return () => {
      cancelled = true;
    };
  }, []);

  const badgeColor =
    health === "online"
      ? "bg-emerald-500"
      : health === "offline"
        ? "bg-red-500"
        : "bg-amber-400";

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex items-center justify-center px-6">
      <div className="max-w-xl w-full text-center space-y-6">
        <h1 className="text-4xl font-semibold tracking-tight">DocuMind</h1>
        <p className="text-slate-400">
          Enterprise document intelligence &amp; retrieval-augmented generation platform.
        </p>

        <div className="inline-flex items-center gap-2 rounded-full border border-slate-800 bg-slate-900 px-4 py-2 text-sm">
          <span className={`h-2 w-2 rounded-full ${badgeColor}`} />
          <span>
            Backend API:{" "}
            {health === "checking" ? "checking..." : health}
          </span>
        </div>

        <p className="text-xs text-slate-600">
          Phase 0 — project foundation. Ingestion, retrieval, and generation
          are not implemented yet.
        </p>
      </div>
    </div>
  );
}

export default App;

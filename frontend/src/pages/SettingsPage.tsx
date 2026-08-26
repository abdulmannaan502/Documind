import { Card, CardBody, CardHeader } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { useAuth } from "../hooks/useAuth";
import { formatDate } from "../utils/format";

export function SettingsPage() {
  const { user, logout } = useAuth();

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">Settings</h1>
        <p className="text-sm text-slate-500">Your account information.</p>
      </div>

      <Card className="max-w-lg">
        <CardHeader>
          <h2 className="text-sm font-semibold text-slate-900">Account</h2>
        </CardHeader>
        <CardBody className="flex flex-col gap-3 text-sm">
          <Row label="Email" value={user?.email ?? "—"} />
          <Row label="Account created" value={user ? formatDate(user.created_at) : "—"} />
          <Row label="Status" value={user?.is_active ? "Active" : "Inactive"} />
        </CardBody>
      </Card>

      <Card className="max-w-lg">
        <CardHeader>
          <h2 className="text-sm font-semibold text-slate-900">Session</h2>
        </CardHeader>
        <CardBody>
          <p className="mb-3 text-sm text-slate-500">Sign out of DocuMind on this device.</p>
          <Button variant="secondary" onClick={logout}>
            Log out
          </Button>
        </CardBody>
      </Card>

      <Card className="max-w-lg">
        <CardHeader>
          <h2 className="text-sm font-semibold text-slate-900">About</h2>
        </CardHeader>
        <CardBody className="text-sm text-slate-500">
          <p>DocuMind — a secure, multi-user document intelligence platform.</p>
          <p className="mt-1">
            Documents are private to your account: hybrid retrieval, reranking, and AI answers only ever draw from
            documents you uploaded.
          </p>
        </CardBody>
      </Card>
    </div>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between gap-4">
      <span className="text-slate-500">{label}</span>
      <span className="font-medium text-slate-900">{value}</span>
    </div>
  );
}

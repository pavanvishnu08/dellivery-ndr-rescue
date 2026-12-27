import React, { useState } from "react";
import { Lock } from "lucide-react";
import { ApiError, clearOpsCredentials, setOpsCredentials } from "../services/api";
import { fetchOpsOverview } from "../services/opsService";

interface OpsSignInGateProps {
  onAuthenticated: () => void;
}

export const OpsSignInGate: React.FC<OpsSignInGateProps> = ({ onAuthenticated }) => {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setOpsCredentials(username.trim(), password);
    try {
      await fetchOpsOverview();
      onAuthenticated();
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        clearOpsCredentials();
        setError("Invalid username or password.");
      } else if (err instanceof ApiError && err.status === 503) {
        // Auth succeeded or DB unconfigured — let user enter console to see honest status
        onAuthenticated();
      } else {
        setError(err instanceof Error ? err.message : "Unable to verify credentials.");
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto mt-12 max-w-sm rounded border border-slate-200 bg-white p-6">
      <div className="flex items-center gap-2.5">
        <div className="flex h-8 w-8 items-center justify-center rounded bg-brand-50 text-brand-600">
          <Lock className="h-4 w-4" />
        </div>
        <div>
          <h2 className="text-sm font-semibold text-navy-900">Operations Sign In</h2>
          <p className="text-xs text-slate-500">Protected by backend Basic Authentication</p>
        </div>
      </div>

      <form onSubmit={handleSubmit} className="mt-5 space-y-3">
        <div>
          <label className="mb-1 block text-xs font-medium text-slate-700" htmlFor="ops-user">
            Username
          </label>
          <input
            id="ops-user"
            type="text"
            autoComplete="username"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            required
            className="w-full rounded border border-slate-200 px-3 py-1.5 text-sm focus:border-brand-600 focus:outline-none"
          />
        </div>
        <div>
          <label className="mb-1 block text-xs font-medium text-slate-700" htmlFor="ops-pass">
            Password
          </label>
          <input
            id="ops-pass"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
            className="w-full rounded border border-slate-200 px-3 py-1.5 text-sm focus:border-brand-600 focus:outline-none"
          />
        </div>

        {error && (
          <p className="rounded border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
            {error}
          </p>
        )}

        <button
          type="submit"
          disabled={busy}
          className="w-full rounded bg-brand-600 px-3 py-2 text-xs font-semibold text-white hover:bg-brand-700 disabled:opacity-50"
        >
          {busy ? "Verifying…" : "Sign In"}
        </button>
      </form>

      <p className="mt-4 text-[11px] text-slate-400">
        Credentials are kept in browser <span className="font-mono">sessionStorage</span> only and never hardcoded in frontend source.
      </p>
      <div className="mt-4 border-t border-slate-100 pt-3 text-center">
        <a
          href="/chat"
          className="text-xs font-medium text-brand-700 hover:underline"
        >
          Open Customer Web Chat (/chat) →
        </a>
      </div>
    </div>
  );
};

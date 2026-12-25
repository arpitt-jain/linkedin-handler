import React, { useEffect, useState } from "react";
import { ExternalLink, KeyRound, RefreshCw, ShieldCheck, Unplug } from "lucide-react";
import { StatusPill } from "../components/StatusPill";
import { desktopClient } from "../lib/api";
import type { LinkedInAccountStatus } from "../types/desktop";

interface AccountPageProps {
  account: LinkedInAccountStatus | null;
  onRefresh: () => Promise<void>;
}

export const AccountPage: React.FC<AccountPageProps> = ({ account, onRefresh }) => {
  const [clientId, setClientId] = useState("");
  const [clientSecret, setClientSecret] = useState("");
  const [redirectUri, setRedirectUri] = useState(
    account?.redirect_uri || "http://127.0.0.1:8765/api/linkedin/oauth/callback"
  );
  const [busy, setBusy] = useState(false);
  const [oauthPolling, setOauthPolling] = useState(false);
  const [feedback, setFeedback] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  useEffect(() => {
    if (account?.redirect_uri) {
      setRedirectUri(account.redirect_uri);
    }
  }, [account?.redirect_uri]);

  useEffect(() => {
    if (!oauthPolling) return;
    let active = true;
    const timer = window.setInterval(async () => {
      try {
        const latest = await desktopClient.getAccountStatus();
        if (!active) return;
        if (latest.connected) {
          setOauthPolling(false);
          await onRefresh();
          await desktopClient.focusWindow();
          setFeedback({
            kind: "ok",
            text: `LinkedIn connected as ${latest.display_name || "Member"}.`,
          });
        } else if (latest.last_error) {
          setOauthPolling(false);
          await onRefresh();
          setFeedback({ kind: "err", text: latest.last_error });
        }
      } catch {
        // Keep polling briefly while user completes browser OAuth
      }
    }, 2500);
    const timeout = window.setTimeout(() => setOauthPolling(false), 120000);
    return () => {
      active = false;
      window.clearInterval(timer);
      window.clearTimeout(timeout);
    };
  }, [oauthPolling, onRefresh]);

  const handleSaveConfig = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setFeedback(null);
    try {
      await desktopClient.saveLinkedInAppConfig({
        client_id: clientId.trim() || undefined,
        client_secret: clientSecret.trim() || undefined,
        redirect_uri: redirectUri.trim() || undefined,
      });
      setClientSecret("");
      await onRefresh();
      setFeedback({
        kind: "ok",
        text: "LinkedIn Developer App credentials saved encrypted locally.",
      });
    } catch (err) {
      setFeedback({ kind: "err", text: err instanceof Error ? err.message : String(err) });
    } finally {
      setBusy(false);
    }
  };

  const handleConnect = async () => {
    setBusy(true);
    setFeedback(null);
    try {
      const res = await desktopClient.startLinkedInOAuth();
      await desktopClient.openExternalUrl(res.authorization_url);
      setOauthPolling(true);
      setFeedback({
        kind: "ok",
        text: "Opened LinkedIn OAuth in your browser. Waiting for authorization callback...",
      });
    } catch (err) {
      setFeedback({ kind: "err", text: err instanceof Error ? err.message : String(err) });
    } finally {
      setBusy(false);
    }
  };

  const handleRefreshToken = async () => {
    setBusy(true);
    setFeedback(null);
    try {
      await desktopClient.refreshLinkedInToken();
      await onRefresh();
      setFeedback({ kind: "ok", text: "LinkedIn access token refreshed." });
    } catch (err) {
      setFeedback({ kind: "err", text: err instanceof Error ? err.message : String(err) });
    } finally {
      setBusy(false);
    }
  };

  const handleDisconnect = async () => {
    setBusy(true);
    setFeedback(null);
    try {
      await desktopClient.disconnectLinkedIn();
      await onRefresh();
      setFeedback({ kind: "ok", text: "Disconnected LinkedIn account and purged stored tokens." });
    } catch (err) {
      setFeedback({ kind: "err", text: err instanceof Error ? err.message : String(err) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-zinc-800/80 pb-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-zinc-100">LinkedIn Account</h1>
          <p className="mt-0.5 text-xs text-zinc-400">
            Official OAuth 2.0 Authorization Code Flow via system browser. Passwords and session cookies are never collected.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void onRefresh()}
          disabled={busy}
          className="inline-flex items-center gap-1.5 rounded-md border border-zinc-800 bg-[#141418] px-3 py-1.5 text-xs font-medium text-zinc-200 hover:bg-zinc-800"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh Status
        </button>
      </div>

      {feedback && (
        <div
          className={`rounded-md border px-3.5 py-2.5 text-xs ${
            feedback.kind === "ok"
              ? "border-emerald-500/25 bg-emerald-500/10 text-emerald-200"
              : "border-rose-500/30 bg-rose-500/10 text-rose-200"
          }`}
        >
          {feedback.text}
        </div>
      )}

      {/* Identity & Actions */}
      <div className="rounded-lg border border-zinc-800 bg-[#121215] p-5">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex min-w-0 items-center gap-3.5">
            {account?.profile_picture_url ? (
              <img
                src={account.profile_picture_url}
                alt={account.display_name || "LinkedIn avatar"}
                className="h-12 w-12 shrink-0 rounded-full border border-zinc-700 object-cover"
              />
            ) : (
              <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-md border border-zinc-800 bg-zinc-900 text-sm font-semibold text-zinc-300">
                IN
              </div>
            )}
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="truncate text-base font-semibold text-zinc-100">
                  {account?.connected
                    ? account.display_name || "Connected Member"
                    : account?.token_expired || account?.status === "expired"
                    ? "Token Expired — Reconnect Required"
                    : "Not Connected"}
                </h2>
                <StatusPill
                  value={account?.connected ? "connected" : account?.status || "not_connected"}
                  label={
                    account?.connected
                      ? "CONNECTED"
                      : account?.token_expired || account?.status === "expired"
                      ? "EXPIRED"
                      : undefined
                  }
                />
              </div>
              {account?.email && <div className="truncate text-xs text-zinc-400">{account.email}</div>}
              {account?.person_urn && (
                <div className="mt-0.5 truncate font-mono text-[11px] text-zinc-500">
                  {account.person_urn}
                </div>
              )}
              <p className="mt-1 text-xs text-zinc-400">{account?.reason}</p>
              {account?.connected && account.granted_scopes.length > 0 && (
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {account.granted_scopes.map((scope) => (
                    <span
                      key={scope}
                      className="rounded border border-emerald-500/25 bg-emerald-500/10 px-2 py-0.5 font-mono text-[10px] text-emerald-300"
                    >
                      {scope}
                    </span>
                  ))}
                </div>
              )}
            </div>
          </div>

          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={busy || !account?.oauth_configured}
              onClick={() => void handleConnect()}
              className="inline-flex items-center gap-1.5 rounded-md bg-zinc-100 px-3.5 py-1.5 text-xs font-semibold text-zinc-950 hover:bg-white disabled:opacity-50"
            >
              <ExternalLink className="h-3.5 w-3.5" />
              {account?.connected ? "Reconnect LinkedIn" : "Connect LinkedIn"}
            </button>

            {account?.supports_refresh && (
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleRefreshToken()}
                className="inline-flex items-center gap-1.5 rounded-md border border-zinc-700 bg-zinc-900 px-3 py-1.5 text-xs font-medium text-zinc-200 hover:bg-zinc-800 disabled:opacity-50"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                Refresh Token
              </button>
            )}

            {account?.connected && (
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleDisconnect()}
                className="inline-flex items-center gap-1.5 rounded-md border border-rose-500/35 bg-rose-500/10 px-3 py-1.5 text-xs font-medium text-rose-300 hover:bg-rose-500/20 disabled:opacity-50"
              >
                <Unplug className="h-3.5 w-3.5" />
                Disconnect
              </button>
            )}
          </div>
        </div>

        <div className="mt-4 grid gap-3 border-t border-zinc-800 pt-3.5 text-xs sm:grid-cols-3">
          <div>
            <span className="text-zinc-500">Token Expiry: </span>
            <span className="font-mono text-zinc-200">
              {account?.token_expires_at
                ? new Date(account.token_expires_at).toLocaleString()
                : "N/A"}
            </span>
          </div>
          <div>
            <span className="text-zinc-500">Refresh Support: </span>
            <span className="text-zinc-200">
              {account?.supports_refresh ? "Refresh token active" : "Standard 60-day grant"}
            </span>
          </div>
          <div className="min-w-0 truncate">
            <span className="text-zinc-500">Current Connection Error: </span>
            <span className={account?.last_error ? "text-rose-300" : "text-zinc-400"}>
              {account?.last_error || "None"}
            </span>
          </div>
        </div>
      </div>

      {/* Permissions Table */}
      <div className="overflow-hidden rounded-lg border border-zinc-800 bg-[#121215]">
        <div className="flex items-center gap-2 border-b border-zinc-800 px-4 py-3">
          <ShieldCheck className="h-4 w-4 text-zinc-400" />
          <h2 className="text-xs font-semibold uppercase tracking-wider text-zinc-300">
            Granted vs. Unavailable Permissions
          </h2>
        </div>
        <div className="divide-y divide-zinc-800/80">
          {(account?.permissions || []).map((perm) => (
            <div
              key={perm.scope}
              className="flex flex-wrap items-center justify-between gap-3 px-4 py-3"
            >
              <div className="min-w-0 flex-1">
                <div className="font-mono text-xs font-medium text-zinc-200">{perm.scope}</div>
                <div className="mt-0.5 text-[11px] text-zinc-400">{perm.description}</div>
              </div>
              <StatusPill value={perm.status} />
            </div>
          ))}
        </div>
      </div>

      {/* LinkedIn Developer App Configuration */}
      <form
        onSubmit={(e) => void handleSaveConfig(e)}
        className="rounded-lg border border-zinc-800 bg-[#121215] p-5"
      >
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <KeyRound className="h-4 w-4 text-zinc-400" />
            <h2 className="text-xs font-semibold uppercase tracking-wider text-zinc-300">
              LinkedIn Developer App Credentials
            </h2>
          </div>
          <StatusPill
            value={account?.oauth_configured ? "granted" : "missing"}
            label={
              account?.oauth_configured
                ? `Configured (${account.client_id_preview || "env"})`
                : "Not Configured"
            }
          />
        </div>
        <p className="mb-4 text-xs text-zinc-400">
          Secrets are encrypted at rest via OS credential protection (DPAPI / Keychain) + Fernet and never exposed back to the UI. Register this Redirect URL in LinkedIn Developer Portal:{" "}
          <code className="rounded bg-zinc-950 px-1.5 py-0.5 font-mono text-zinc-200">
            {account?.redirect_uri || "http://127.0.0.1:8765/api/linkedin/oauth/callback"}
          </code>
        </p>

        <div className="grid gap-3 md:grid-cols-3">
          <div>
            <label className="mb-1 block text-[11px] font-medium text-zinc-400">Client ID</label>
            <input
              type="text"
              value={clientId}
              onChange={(e) => setClientId(e.target.value)}
              placeholder={account?.client_id_preview || "Enter LinkedIn Client ID"}
              className="w-full rounded-md border border-zinc-800 bg-[#0c0c0e] px-3 py-2 text-xs text-zinc-100 outline-none focus:border-zinc-500"
            />
          </div>
          <div>
            <label className="mb-1 block text-[11px] font-medium text-zinc-400">
              Client Secret (write-only)
            </label>
            <input
              type="password"
              value={clientSecret}
              onChange={(e) => setClientSecret(e.target.value)}
              placeholder="Enter Client Secret"
              className="w-full rounded-md border border-zinc-800 bg-[#0c0c0e] px-3 py-2 text-xs text-zinc-100 outline-none focus:border-zinc-500"
            />
          </div>
          <div>
            <label className="mb-1 block text-[11px] font-medium text-zinc-400">Redirect URI</label>
            <input
              type="text"
              value={redirectUri}
              onChange={(e) => setRedirectUri(e.target.value)}
              className="w-full rounded-md border border-zinc-800 bg-[#0c0c0e] px-3 py-2 text-xs text-zinc-100 outline-none focus:border-zinc-500"
            />
          </div>
        </div>

        <div className="mt-4 flex justify-end">
          <button
            type="submit"
            disabled={busy}
            className="rounded-md border border-zinc-700 bg-zinc-900 px-3.5 py-1.5 text-xs font-medium text-zinc-200 hover:bg-zinc-800 disabled:opacity-50"
          >
            Save Developer App Config
          </button>
        </div>
      </form>
    </div>
  );
};

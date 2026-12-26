import React, { useEffect, useState } from "react";
import { AlertCircle, CheckCircle2, Cpu, Lock, PauseCircle, Rocket, Save, Shield, Trash2, User } from "lucide-react";
import { AuditEventList } from "../components/AuditEventList";
import { BrandLogo } from "../components/BrandLogo";
import { StandaloneModelPanel } from "../components/StandaloneModelPanel";
import { StatusPill } from "../components/StatusPill";
import { desktopClient } from "../lib/api";
import type {
  AuditEvent,
  AutomationSettings,
  LinkedInAccountStatus,
  PersonalBrandProfile,
} from "../types/desktop";

interface SettingsPageProps {
  account?: LinkedInAccountStatus | null;
  onUpdated: () => Promise<void>;
  onOpenSetupWizard?: () => void;
}

const inputCls =
  "w-full rounded-md border border-zinc-800 bg-[#0c0c0e] px-3 py-2 text-xs text-zinc-100 placeholder:text-zinc-600 outline-none focus:border-zinc-500";

export const SettingsPage: React.FC<SettingsPageProps> = ({
  account = null,
  onUpdated,
  onOpenSetupWizard,
}) => {
  const [settings, setSettings] = useState<AutomationSettings | null>(null);
  const [profile, setProfile] = useState<PersonalBrandProfile | null>(null);
  const [skillsInput, setSkillsInput] = useState("");
  const [audit, setAudit] = useState<AuditEvent[]>([]);
  const [githubToken, setGithubToken] = useState("");
  const [preferredTags, setPreferredTags] = useState("");
  const [blockedTags, setBlockedTags] = useState("");
  const [busy, setBusy] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadAll = async () => {
    const [cfg, prof, logs] = await Promise.all([
      desktopClient.getSettings(),
      desktopClient.getProfile(),
      desktopClient.listAuditEvents(60),
    ]);
    setSettings(cfg);
    setProfile(prof);
    setSkillsInput(prof.skills.join(", "));
    setPreferredTags(cfg.preferred_hashtags.join(", "));
    setBlockedTags(cfg.blocked_hashtags.join(", "));
    setAudit(logs);
  };

  useEffect(() => {
    void loadAll();
  }, []);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!settings) return;
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const updated = await desktopClient.updateSettings({
        pause_all_automation: settings.pause_all_automation,
        auto_publish_certificates: false,
        auto_publish_github: false,
        auto_comment: false,
        default_tone: settings.default_tone,
        preferred_language: settings.preferred_language,
        max_hashtags: settings.max_hashtags,
        preferred_hashtags: preferredTags
          .split(",")
          .map((t) => t.trim())
          .filter(Boolean),
        blocked_hashtags: blockedTags
          .split(",")
          .map((t) => t.trim())
          .filter(Boolean),
        ollama_base_url: settings.ollama_base_url,
        ollama_model: settings.ollama_model,
        github_token: githubToken.trim() || undefined,
      });
      setSettings(updated);
      setGithubToken("");
      await loadAll();
      await onUpdated();
      setStatusMsg("Automation settings saved.");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleClearGitHubToken = async () => {
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const updated = await desktopClient.updateSettings({ clear_github_token: true });
      setSettings(updated);
      setGithubToken("");
      await loadAll();
      await onUpdated();
      setStatusMsg("Stored GitHub token removed from encrypted local storage.");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!profile) return;
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const updated = await desktopClient.updateProfile({
        full_name: profile.full_name,
        headline: profile.headline,
        professional_background: profile.professional_background,
        skills: skillsInput
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        preferred_tone: profile.preferred_tone,
        writing_style: profile.writing_style,
        preferred_language: profile.preferred_language,
        project_history_summary: profile.project_history_summary,
      });
      setProfile(updated);
      await loadAll();
      setStatusMsg("Personal brand profile saved and applied to AI post generation.");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleTogglePause = async () => {
    if (!settings) return;
    setBusy(true);
    try {
      const updated = await desktopClient.updateSettings({
        pause_all_automation: !settings.pause_all_automation,
      });
      setSettings(updated);
      await loadAll();
      await onUpdated();
    } finally {
      setBusy(false);
    }
  };

  if (!settings) {
    return (
      <div className="rounded-lg border border-zinc-800 bg-[#121215] p-6 text-xs text-zinc-400">
        Loading automation settings...
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-zinc-800/80 pb-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-zinc-100">
            Settings, Brand Profile &amp; Audit Trail
          </h1>
          <p className="mt-0.5 text-xs text-zinc-400">
            Control automatic publishing, personal brand profile, local Ollama model, security architecture, and audit logs.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {onOpenSetupWizard && (
            <button
              type="button"
              onClick={onOpenSetupWizard}
              className="inline-flex items-center gap-1.5 rounded-md border border-zinc-700 bg-[#141418] px-3 py-1.5 text-xs font-medium text-zinc-200 hover:bg-zinc-800"
            >
              <Rocket className="h-3.5 w-3.5 text-zinc-400" />
              Setup Wizard
            </button>
          )}
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleTogglePause()}
            className={`inline-flex items-center gap-1.5 rounded-md px-3.5 py-1.5 text-xs font-semibold transition ${
              settings.pause_all_automation
                ? "bg-amber-500 text-zinc-950 hover:bg-amber-400"
                : "border border-amber-500/40 bg-amber-500/10 text-amber-300 hover:bg-amber-500/20"
            }`}
          >
            <PauseCircle className="h-3.5 w-3.5" />
            {settings.pause_all_automation ? "Resume All Automation" : "Pause All Automation"}
          </button>
        </div>
      </div>

      {statusMsg && (
        <div className="flex items-center gap-2 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3.5 py-2.5 text-xs text-emerald-200">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{statusMsg}</span>
        </div>
      )}
      {errorMsg && (
        <div className="flex items-center gap-2 rounded-md border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-200">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      {/* Standalone Local AI & Model Storage */}
      <div className="rounded-lg border border-zinc-800 bg-[#121215] p-5 space-y-4">
        <div className="flex items-center gap-2 border-b border-zinc-800/80 pb-2.5">
          <Cpu className="h-4 w-4 text-zinc-400" />
          <h2 className="text-sm font-semibold text-zinc-100">
            Standalone Local AI &amp; Model Storage
          </h2>
        </div>
        <StandaloneModelPanel mode="settings" onReady={onUpdated} />
      </div>

      {/* Personal Brand Profile */}
      {profile && (
        <form
          onSubmit={(e) => void handleSaveProfile(e)}
          className="rounded-lg border border-zinc-800 bg-[#121215] p-5 space-y-4"
        >
          <div className="flex items-center gap-2 border-b border-zinc-800/80 pb-2.5">
            <User className="h-4 w-4 text-zinc-400" />
            <h2 className="text-sm font-semibold text-zinc-100">Personal Brand Profile</h2>
          </div>
          <p className="text-xs text-zinc-400">
            Used across certificate posts, GitHub announcements, and comments to keep your voice consistent without fabricating credentials.
          </p>

          <div className="grid gap-3 md:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs text-zinc-400">Full Name</label>
              <input
                value={profile.full_name}
                onChange={(e) => setProfile({ ...profile, full_name: e.target.value })}
                className={inputCls}
              />
            </div>
            <div>
              <label className="mb-1 block text-xs text-zinc-400">Headline / Role</label>
              <input
                value={profile.headline}
                onChange={(e) => setProfile({ ...profile, headline: e.target.value })}
                className={inputCls}
              />
            </div>
          </div>

          <div className="grid gap-3 md:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs text-zinc-400">Professional Background</label>
              <textarea
                rows={3}
                value={profile.professional_background}
                onChange={(e) =>
                  setProfile({ ...profile, professional_background: e.target.value })
                }
                className="w-full rounded-md border border-zinc-800 bg-[#0c0c0e] p-2.5 text-xs text-zinc-100 outline-none focus:border-zinc-500"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs text-zinc-400">Project History Summary</label>
              <textarea
                rows={3}
                value={profile.project_history_summary}
                onChange={(e) =>
                  setProfile({ ...profile, project_history_summary: e.target.value })
                }
                className="w-full rounded-md border border-zinc-800 bg-[#0c0c0e] p-2.5 text-xs text-zinc-100 outline-none focus:border-zinc-500"
              />
            </div>
          </div>

          <div className="grid gap-3 md:grid-cols-3">
            <div>
              <label className="mb-1 block text-xs text-zinc-400">Skills (comma-separated)</label>
              <input
                value={skillsInput}
                onChange={(e) => setSkillsInput(e.target.value)}
                className={inputCls}
              />
            </div>
            <div>
              <label className="mb-1 block text-xs text-zinc-400">Writing Style</label>
              <input
                value={profile.writing_style}
                onChange={(e) => setProfile({ ...profile, writing_style: e.target.value })}
                className={inputCls}
              />
            </div>
            <div>
              <label className="mb-1 block text-xs text-zinc-400">Preferred Language</label>
              <input
                value={profile.preferred_language}
                onChange={(e) => setProfile({ ...profile, preferred_language: e.target.value })}
                className={inputCls}
              />
            </div>
          </div>

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={busy}
              className="inline-flex items-center gap-1.5 rounded-md border border-zinc-700 bg-[#141418] px-3.5 py-2 text-xs font-semibold text-zinc-100 hover:bg-zinc-800 disabled:opacity-50"
            >
              <Save className="h-3.5 w-3.5" />
              Save Brand Profile
            </button>
          </div>
        </form>
      )}

      {/* Automation Settings */}
      <form
        onSubmit={(e) => void handleSave(e)}
        className="rounded-lg border border-zinc-800 bg-[#121215] p-5 space-y-5"
      >
        <div className="border-b border-zinc-800/80 pb-2.5">
          <h2 className="text-sm font-semibold text-zinc-100">Automation &amp; AI Configuration</h2>
        </div>

        <div className="grid gap-3 md:grid-cols-3">
          <div className="rounded-md border border-zinc-800 bg-[#0e0e11] p-3.5 space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-semibold text-zinc-100">Certificates Workflow</span>
              <StatusPill value="draft_ready" label="Draft First" />
            </div>
            <p className="text-[11px] text-zinc-400">
              Auto-publish disabled. Extracted metadata and posts always wait for your confirmation.
            </p>
          </div>

          <div className="rounded-md border border-zinc-800 bg-[#0e0e11] p-3.5 space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-semibold text-zinc-100">GitHub Announcements</span>
              <StatusPill value="draft_ready" label="Draft First" />
            </div>
            <p className="text-[11px] text-zinc-400">
              Auto-publish disabled. Repository announcements require editing review and second confirmation.
            </p>
          </div>

          <div className="rounded-md border border-zinc-800 bg-[#0e0e11] p-3.5 space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-semibold text-zinc-100">Comment Submissions</span>
              <StatusPill value="draft_ready" label="Confirmation Required" />
            </div>
            <p className="text-[11px] text-zinc-400">
              Auto-comment disabled. All comments stay local drafts until explicitly confirmed.
            </p>
          </div>
        </div>

        <div className="grid gap-3 md:grid-cols-3">
          <div>
            <label className="mb-1 block text-xs font-medium text-zinc-300">
              Default Writing Tone
            </label>
            <select
              value={settings.default_tone}
              onChange={(e) => setSettings({ ...settings, default_tone: e.target.value })}
              className={inputCls}
            >
              <option value="authentic">Authentic &amp; Technical</option>
              <option value="professional">Professional</option>
              <option value="concise">Concise</option>
              <option value="storytelling">Storytelling</option>
              <option value="educational">Educational</option>
            </select>
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-zinc-300">
              Preferred Language
            </label>
            <input
              value={settings.preferred_language}
              onChange={(e) => setSettings({ ...settings, preferred_language: e.target.value })}
              className={inputCls}
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-zinc-300">
              Max Hashtags per Post (0–8)
            </label>
            <input
              type="number"
              min={0}
              max={8}
              value={settings.max_hashtags}
              onChange={(e) =>
                setSettings({ ...settings, max_hashtags: Number(e.target.value) || 0 })
              }
              className={inputCls}
            />
          </div>
        </div>

        <div className="grid gap-3 md:grid-cols-2">
          <div>
            <label className="mb-1 block text-xs font-medium text-zinc-300">
              Preferred Hashtags (comma-separated)
            </label>
            <input
              value={preferredTags}
              onChange={(e) => setPreferredTags(e.target.value)}
              placeholder="Python, SoftwareEngineering, AI"
              className={inputCls}
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-zinc-300">
              Blocked Hashtags (comma-separated)
            </label>
            <input
              value={blockedTags}
              onChange={(e) => setBlockedTags(e.target.value)}
              placeholder="hustle, viral"
              className={inputCls}
            />
          </div>
        </div>

        <div className="grid gap-3 border-t border-zinc-800 pt-4 md:grid-cols-3">
          <div>
            <label className="mb-1 block text-xs font-medium text-zinc-300">Ollama Base URL</label>
            <input
              value={settings.ollama_base_url}
              onChange={(e) => setSettings({ ...settings, ollama_base_url: e.target.value })}
              className={inputCls}
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-zinc-300">Ollama Model</label>
            <input
              value={settings.ollama_model}
              onChange={(e) => setSettings({ ...settings, ollama_model: e.target.value })}
              className={inputCls}
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-zinc-300">
              GitHub Token (Private Repos Only)
            </label>
            <div className="flex gap-2">
              <input
                type="password"
                value={githubToken}
                onChange={(e) => setGithubToken(e.target.value)}
                placeholder={
                  settings.github_token_configured
                    ? "Configured (enter new token to replace)"
                    : "Optional PAT for private repos"
                }
                className={inputCls}
              />
              {settings.github_token_configured && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void handleClearGitHubToken()}
                  title="Clear stored GitHub token"
                  className="inline-flex shrink-0 items-center gap-1 rounded-md border border-rose-500/40 bg-rose-500/10 px-2.5 py-2 text-xs text-rose-200 hover:bg-rose-500/20 disabled:opacity-50"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  Clear
                </button>
              )}
            </div>
          </div>
        </div>

        <div className="flex justify-end">
          <button
            type="submit"
            disabled={busy}
            className="inline-flex items-center gap-1.5 rounded-md bg-zinc-100 px-3.5 py-2 text-xs font-semibold text-zinc-950 hover:bg-white disabled:opacity-50"
          >
            <Save className="h-3.5 w-3.5" />
            Save Settings
          </button>
        </div>
      </form>

      {/* Security Architecture & About LinkedIn Handler */}
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="rounded-lg border border-zinc-800 bg-[#121215] p-5 space-y-2.5">
          <div className="flex items-center gap-2 border-b border-zinc-800/80 pb-2.5">
            <Lock className="h-4 w-4 text-zinc-400" />
            <h2 className="text-sm font-semibold text-zinc-100">Security &amp; Data Storage</h2>
          </div>
          <ul className="space-y-1.5 text-xs text-zinc-400">
            <li>
              <span className="font-medium text-zinc-200">Credential Encryption:</span> OAuth tokens, LinkedIn client secret, and optional GitHub PAT are encrypted at rest using Fernet keyed via Windows DPAPI or macOS Keychain.
            </li>
            <li>
              <span className="font-medium text-zinc-200">Electron Isolation:</span> Context isolation and sandbox enabled, nodeIntegration disabled, strict IPC sender origin validation, and ephemeral bearer-token local API auth.
            </li>
            <li>
              <span className="font-medium text-zinc-200">Local AI Privacy:</span> All certificate OCR text and repository digests run 100% locally via the embedded <span className="font-mono text-zinc-200">llama.cpp</span> server ({settings.ollama_model}).
            </li>
          </ul>
        </div>

        <div className="rounded-lg border border-zinc-800 bg-[#121215] p-5 flex flex-col justify-between gap-4">
          <div className="flex items-start justify-between gap-3">
            <BrandLogo />
            <span className="rounded border border-zinc-800 bg-[#0c0c0e] px-2 py-0.5 font-mono text-[11px] text-zinc-400">
              v1.1.0-beta.1 &middot; {/Mac|Darwin/i.test(navigator.platform) ? "macOS" : "Windows x64"}
            </span>
          </div>
          <p className="text-xs leading-relaxed text-zinc-400">
            Desktop workspace connecting official LinkedIn OAuth 2.0, local document OCR, GitHub Project Intelligence, and standalone <span className="font-mono text-zinc-200">llama.cpp</span> inference without external Ollama or paid AI APIs.
          </p>
        </div>
      </div>

      {/* Local Audit Trail */}
      <div className="rounded-lg border border-zinc-800 bg-[#121215] p-5">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-zinc-800/80 pb-2.5">
          <div className="flex items-center gap-2">
            <Shield className="h-4 w-4 text-zinc-400" />
            <h2 className="text-sm font-semibold text-zinc-100">
              Local Security &amp; Action Audit Trail
            </h2>
          </div>
          {account && (
            <StatusPill
              value={account.connected ? "connected" : account.status}
              label={
                account.connected
                  ? `CONNECTED · ${account.display_name || "Member"}`
                  : undefined
              }
            />
          )}
        </div>
        <AuditEventList events={audit} account={account} />
      </div>
    </div>
  );
};

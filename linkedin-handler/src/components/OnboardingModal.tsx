import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Cpu, ExternalLink, KeyRound, User, X } from "lucide-react";
import { desktopClient } from "../lib/api";
import type {
  AutomationSettings,
  LinkedInAccountStatus,
  PersonalBrandProfile,
} from "../types/desktop";
import { BrandLogo } from "./BrandLogo";
import { StandaloneModelPanel } from "./StandaloneModelPanel";
import { StatusPill } from "./StatusPill";

interface OnboardingModalProps {
  open: boolean;
  onClose: () => void;
  onCompleted: () => Promise<void>;
}

export const OnboardingModal: React.FC<OnboardingModalProps> = ({
  open,
  onClose,
  onCompleted,
}) => {
  const [step, setStep] = useState(1);
  const [account, setAccount] = useState<LinkedInAccountStatus | null>(null);
  const [settings, setSettings] = useState<AutomationSettings | null>(null);
  const [profile, setProfile] = useState<PersonalBrandProfile | null>(null);

  const [clientId, setClientId] = useState("");
  const [clientSecret, setClientSecret] = useState("");
  const [redirectUri, setRedirectUri] = useState("http://127.0.0.1:8765/api/linkedin/oauth/callback");
  const [skillsInput, setSkillsInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  const refreshChecks = useCallback(async () => {
    const [, acc, cfg, prof] = await Promise.all([
      desktopClient.getOllamaStatus(),
      desktopClient.getAccountStatus(),
      desktopClient.getSettings(),
      desktopClient.getProfile(),
    ]);
    setAccount(acc);
    setSettings(cfg);
    setProfile(prof);
    setRedirectUri(acc.redirect_uri);
    setSkillsInput(prof.skills.join(", "));
  }, []);

  const handleModelReady = useCallback(async () => {
    await refreshChecks();
    await onCompleted();
  }, [onCompleted, refreshChecks]);

  useEffect(() => {
    if (open) {
      void refreshChecks();
    }
  }, [open, refreshChecks]);

  if (!open) return null;

  const handleSaveCreds = async () => {
    setBusy(true);
    setMsg(null);
    try {
      const updated = await desktopClient.saveLinkedInAppConfig({
        client_id: clientId.trim() || undefined,
        client_secret: clientSecret.trim() || undefined,
        redirect_uri: redirectUri.trim() || undefined,
      });
      setAccount(updated);
      setClientSecret("");
      setMsg("LinkedIn Developer App credentials saved encrypted locally.");
    } catch (err) {
      setMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleConnect = async () => {
    setBusy(true);
    setMsg(null);
    try {
      const res = await desktopClient.startLinkedInOAuth();
      await desktopClient.openExternalUrl(res.authorization_url);
      setMsg("Browser opened for LinkedIn OAuth. Authorize and click Check Connection.");
    } catch (err) {
      setMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleFinish = async () => {
    setBusy(true);
    try {
      if (profile) {
        await desktopClient.updateProfile({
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
        });
      }
      if (settings) {
        await desktopClient.updateSettings({
          auto_publish_certificates: false,
          auto_publish_github: false,
          onboarding_completed: true,
        });
      }
      await onCompleted();
      onClose();
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4"
      role="dialog"
      aria-modal="true"
      aria-label="First-Launch Setup"
    >
      <div className="max-h-[90vh] w-full max-w-3xl overflow-y-auto rounded-lg border border-zinc-800 bg-[#121215] p-5 shadow-2xl">
        <div className="flex items-center justify-between border-b border-zinc-800 pb-4">
          <BrandLogo size={20} subtitle={`Initial Setup · Step ${step} of 4`} />
          <button
            type="button"
            aria-label="Close setup"
            onClick={onClose}
            className="rounded-md p-1.5 text-zinc-400 hover:bg-zinc-800 hover:text-zinc-200"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="mt-4 space-y-4">
          {msg && (
            <div className="rounded-md border border-zinc-700 bg-zinc-900 px-3 py-2 text-xs text-zinc-200">
              {msg}
            </div>
          )}

          {step === 1 && (
            <div className="space-y-3">
              <div className="flex items-center gap-2 text-sm font-semibold text-zinc-100">
                <Cpu className="h-4 w-4 text-zinc-400" />
                First-Launch Standalone AI Setup (No External Ollama Required)
              </div>
              <p className="text-xs text-zinc-400">
                LinkedIn Handler bundles the local <code className="font-mono text-zinc-200">llama.cpp</code>{" "}
                runtime. Download a verified GGUF model once to run offline AI inference locally.
              </p>
              <StandaloneModelPanel mode="onboarding" onReady={handleModelReady} />
            </div>
          )}

          {step === 2 && (
            <div className="space-y-3">
              <div className="flex items-center gap-2 text-sm font-semibold text-zinc-100">
                <KeyRound className="h-4 w-4 text-zinc-400" />
                LinkedIn Developer App &amp; OAuth Connection
              </div>
              <p className="text-xs text-zinc-400">
                Register callback URL{" "}
                <code className="rounded bg-zinc-950 px-1.5 py-0.5 font-mono text-zinc-200">
                  {redirectUri}
                </code>{" "}
                in LinkedIn Developer Portal.
              </p>
              <div className="grid gap-3 sm:grid-cols-2">
                <input
                  value={clientId}
                  onChange={(e) => setClientId(e.target.value)}
                  placeholder={account?.client_id_preview || "LinkedIn Client ID"}
                  className="rounded-md border border-zinc-800 bg-[#0c0c0e] px-3 py-2 text-xs text-zinc-100 outline-none focus:border-zinc-500"
                />
                <input
                  type="password"
                  value={clientSecret}
                  onChange={(e) => setClientSecret(e.target.value)}
                  placeholder="LinkedIn Client Secret"
                  className="rounded-md border border-zinc-800 bg-[#0c0c0e] px-3 py-2 text-xs text-zinc-100 outline-none focus:border-zinc-500"
                />
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void handleSaveCreds()}
                  className="rounded-md border border-zinc-700 bg-zinc-900 px-3 py-1.5 text-xs font-medium text-zinc-200 hover:bg-zinc-800"
                >
                  Save Credentials
                </button>
                <button
                  type="button"
                  disabled={busy || !account?.oauth_configured}
                  onClick={() => void handleConnect()}
                  className="inline-flex items-center gap-1.5 rounded-md bg-zinc-100 px-3 py-1.5 text-xs font-semibold text-zinc-950 hover:bg-white disabled:opacity-50"
                >
                  <ExternalLink className="h-3.5 w-3.5" />
                  Connect LinkedIn
                </button>
                <button
                  type="button"
                  onClick={() => void refreshChecks()}
                  className="rounded-md border border-zinc-700 px-3 py-1.5 text-xs text-zinc-300 hover:bg-zinc-800"
                >
                  Check Connection
                </button>
                <StatusPill value={account?.status || "not_connected"} />
              </div>
            </div>
          )}

          {step === 3 && profile && (
            <div className="space-y-3">
              <div className="flex items-center gap-2 text-sm font-semibold text-zinc-100">
                <User className="h-4 w-4 text-zinc-400" />
                Personal Brand Profile
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <input
                  value={profile.full_name}
                  onChange={(e) => setProfile({ ...profile, full_name: e.target.value })}
                  placeholder="Your Name"
                  className="rounded-md border border-zinc-800 bg-[#0c0c0e] px-3 py-2 text-xs text-zinc-100 outline-none focus:border-zinc-500"
                />
                <input
                  value={profile.headline}
                  onChange={(e) => setProfile({ ...profile, headline: e.target.value })}
                  placeholder="Role or Headline"
                  className="rounded-md border border-zinc-800 bg-[#0c0c0e] px-3 py-2 text-xs text-zinc-100 outline-none focus:border-zinc-500"
                />
              </div>
              <textarea
                rows={2}
                value={profile.professional_background}
                onChange={(e) =>
                  setProfile({ ...profile, professional_background: e.target.value })
                }
                placeholder="Factual background summary for post framing..."
                className="w-full rounded-md border border-zinc-800 bg-[#0c0c0e] p-2.5 text-xs text-zinc-100 outline-none focus:border-zinc-500"
              />
              <input
                value={skillsInput}
                onChange={(e) => setSkillsInput(e.target.value)}
                placeholder="Verified skills (comma-separated)"
                className="w-full rounded-md border border-zinc-800 bg-[#0c0c0e] px-3 py-2 text-xs text-zinc-100 outline-none focus:border-zinc-500"
              />
            </div>
          )}

          {step === 4 && settings && (
            <div className="space-y-3">
              <div className="flex items-center gap-2 text-sm font-semibold text-zinc-100">
                <CheckCircle2 className="h-4 w-4 text-zinc-400" />
                Draft-First Publishing Safeguards (Enforced)
              </div>
              <div className="rounded-md border border-zinc-800 bg-[#0d0d10] p-4 space-y-2 text-xs text-zinc-300">
                <div className="font-semibold text-zinc-100">
                  Explicit Confirmation Required Before Any Public Action
                </div>
                <p className="leading-relaxed text-zinc-400">
                  GitHub announcements, certificate achievement posts, and comments are always created as{" "}
                  <strong className="text-zinc-200">editable drafts first</strong>. Automatic publishing is
                  permanently disabled — LinkedIn Handler will only publish after you review the draft and
                  confirm in a second confirmation dialog.
                </p>
              </div>
            </div>
          )}
        </div>

        <div className="mt-5 flex items-center justify-between border-t border-zinc-800 pt-4">
          <button
            type="button"
            onClick={() => void handleFinish()}
            className="text-xs text-zinc-400 hover:text-zinc-200"
          >
            Skip &amp; Finish
          </button>
          <div className="flex gap-2">
            {step > 1 && (
              <button
                type="button"
                onClick={() => setStep((s) => s - 1)}
                className="rounded-md border border-zinc-700 px-3 py-1.5 text-xs text-zinc-200 hover:bg-zinc-800"
              >
                Back
              </button>
            )}
            {step < 4 ? (
              <button
                type="button"
                onClick={() => setStep((s) => s + 1)}
                className="rounded-md bg-zinc-100 px-3.5 py-1.5 text-xs font-semibold text-zinc-950 hover:bg-white"
              >
                Next
              </button>
            ) : (
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleFinish()}
                className="rounded-md bg-zinc-100 px-3.5 py-1.5 text-xs font-semibold text-zinc-950 hover:bg-white disabled:opacity-50"
              >
                Finish Setup
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};

import React, { useCallback, useEffect, useState } from "react";
import { OnboardingModal } from "./components/OnboardingModal";
import { Sidebar } from "./components/Sidebar";
import { desktopClient } from "./lib/api";
import { AccountPage } from "./pages/AccountPage";
import { CalendarPage } from "./pages/CalendarPage";
import { CertificatesPage } from "./pages/CertificatesPage";
import { CommentsPage } from "./pages/CommentsPage";
import { DashboardPage } from "./pages/DashboardPage";
import { GitHubPage } from "./pages/GitHubPage";
import { PostsPage } from "./pages/PostsPage";
import { SettingsPage } from "./pages/SettingsPage";
import type { DashboardSummary, NavPage } from "./types/desktop";

const PAGE_TITLES: Record<NavPage, string> = {
  dashboard: "Dashboard",
  account: "LinkedIn Account",
  certificates: "Certificates",
  github: "GitHub Projects",
  posts: "Posts",
  calendar: "Calendar",
  comments: "Comments",
  settings: "Settings",
};

export const App: React.FC = () => {
  const [page, setPage] = useState<NavPage>("dashboard");
  const [dashboard, setDashboard] = useState<DashboardSummary | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [bootError, setBootError] = useState<string | null>(null);
  const [onboardingOpen, setOnboardingOpen] = useState<boolean>(false);
  const [checkedFirstLaunch, setCheckedFirstLaunch] = useState<boolean>(false);

  const refreshGlobal = useCallback(async () => {
    setLoading(true);
    try {
      const summary = await desktopClient.getDashboard();
      setDashboard(summary);
      setBootError(null);
      if (!checkedFirstLaunch) {
        setCheckedFirstLaunch(true);
        const missingModel =
          summary.ollama.state === "model_missing" || summary.ollama.state === "model_corrupted";
        if (!summary.onboarding_completed || missingModel) {
          setOnboardingOpen(true);
        }
      }
    } catch (err) {
      setBootError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, [checkedFirstLaunch]);

  useEffect(() => {
    void refreshGlobal();
  }, [refreshGlobal]);

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-[#0c0c0e] text-zinc-100">
      <Sidebar
        active={page}
        onSelect={setPage}
        account={dashboard?.account ?? null}
        ollama={dashboard?.ollama ?? null}
        automationPaused={dashboard?.automation_paused ?? false}
      />

      <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
        {/* Clean Workspace Top Bar */}
        <header className="flex h-11 shrink-0 items-center justify-between border-b border-zinc-800/80 bg-[#101013] px-6 text-xs">
          <div className="flex min-w-0 items-center gap-2 text-zinc-400">
            <span className="font-medium text-zinc-500">LinkedIn Handler</span>
            <span>/</span>
            <span className="truncate font-medium text-zinc-200">{PAGE_TITLES[page]}</span>
          </div>
          <div className="flex shrink-0 items-center gap-3">
            <button
              type="button"
              onClick={() => setOnboardingOpen(true)}
              className="rounded border border-zinc-800 bg-zinc-900 px-2.5 py-1 text-[11px] font-medium text-zinc-300 hover:bg-zinc-800"
            >
              Setup Guide
            </button>
          </div>
        </header>

        <main className="flex-1 overflow-y-auto px-6 py-6">
          <div className="mx-auto max-w-6xl space-y-5">
            {bootError && (
              <div className="rounded-md border border-rose-500/30 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-200">
                Backend connection error: {bootError}
              </div>
            )}

            {dashboard?.ollama &&
              (dashboard.ollama.state === "model_missing" ||
                dashboard.ollama.state === "model_corrupted") && (
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-amber-500/30 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-200">
                  <span>{dashboard.ollama.reason}</span>
                  <button
                    type="button"
                    onClick={() => setOnboardingOpen(true)}
                    className="rounded bg-zinc-100 px-3 py-1 text-[11px] font-semibold text-zinc-950 hover:bg-white"
                  >
                    Set Up / Recover AI Model
                  </button>
                </div>
              )}

            {page === "dashboard" && (
              <DashboardPage
                data={dashboard}
                loading={loading}
                onRefresh={() => void refreshGlobal()}
                onNavigate={setPage}
              />
            )}
            {page === "account" && (
              <AccountPage account={dashboard?.account ?? null} onRefresh={refreshGlobal} />
            )}
            {page === "certificates" && <CertificatesPage onUpdated={refreshGlobal} />}
            {page === "github" && <GitHubPage onUpdated={refreshGlobal} />}
            {page === "posts" && <PostsPage onUpdated={refreshGlobal} />}
            {page === "calendar" && <CalendarPage onUpdated={refreshGlobal} />}
            {page === "comments" && (
              <CommentsPage account={dashboard?.account ?? null} onUpdated={refreshGlobal} />
            )}
            {page === "settings" && (
              <SettingsPage
                account={dashboard?.account ?? null}
                onUpdated={refreshGlobal}
                onOpenSetupWizard={() => setOnboardingOpen(true)}
              />
            )}
          </div>
        </main>
      </div>

      <OnboardingModal
        open={onboardingOpen}
        onClose={() => setOnboardingOpen(false)}
        onCompleted={refreshGlobal}
      />
    </div>
  );
};

export default App;

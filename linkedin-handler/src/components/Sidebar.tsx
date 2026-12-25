import React from "react";
import {
  Award,
  Calendar,
  FileText,
  FolderGit2,
  LayoutDashboard,
  MessageSquare,
  PauseCircle,
  Settings,
  UserCheck,
} from "lucide-react";
import type { LinkedInAccountStatus, NavPage, OllamaStatus } from "../types/desktop";
import { BrandLogo } from "./BrandLogo";

interface SidebarProps {
  active: NavPage;
  onSelect: (page: NavPage) => void;
  account: LinkedInAccountStatus | null;
  ollama: OllamaStatus | null;
  automationPaused: boolean;
}

const NAV_ITEMS: Array<{
  id: NavPage;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
}> = [
  { id: "dashboard", label: "Dashboard", icon: LayoutDashboard },
  { id: "account", label: "LinkedIn Account", icon: UserCheck },
  { id: "certificates", label: "Certificates", icon: Award },
  { id: "github", label: "GitHub Projects", icon: FolderGit2 },
  { id: "posts", label: "Posts", icon: FileText },
  { id: "calendar", label: "Calendar", icon: Calendar },
  { id: "comments", label: "Comments", icon: MessageSquare },
  { id: "settings", label: "Settings", icon: Settings },
];

export const Sidebar: React.FC<SidebarProps> = ({
  active,
  onSelect,
  account,
  ollama,
  automationPaused,
}) => {
  return (
    <aside className="flex w-56 shrink-0 flex-col border-r border-zinc-800/80 bg-[#101013] px-3 py-3.5">
      <div className="mb-5 px-1.5">
        <BrandLogo size={20} subtitle="Desktop Workspace" />
      </div>

      <nav className="flex-1 space-y-0.5" aria-label="Main navigation">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const isActive = active === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => onSelect(item.id)}
              className={`flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left text-[13px] font-medium transition-colors ${
                isActive
                  ? "bg-zinc-800/90 text-zinc-100"
                  : "text-zinc-400 hover:bg-zinc-900 hover:text-zinc-200"
              }`}
            >
              <Icon className={`h-4 w-4 shrink-0 ${isActive ? "text-zinc-100" : "text-zinc-500"}`} />
              <span className="truncate">{item.label}</span>
            </button>
          );
        })}
      </nav>

      <div className="mt-4 space-y-2 border-t border-zinc-800/80 pt-3 text-[11px]">
        {automationPaused && (
          <div className="flex items-center gap-2 rounded-md border border-amber-500/25 bg-amber-500/10 px-2.5 py-1.5 text-amber-300">
            <PauseCircle className="h-3.5 w-3.5 shrink-0" />
            <span className="truncate">Automation paused</span>
          </div>
        )}

        <div className="rounded-md border border-zinc-800/80 bg-[#0d0d10] px-2.5 py-2">
          <div className="flex items-center justify-between text-zinc-500">
            <span>{account?.connected ? "LinkedIn · CONNECTED" : "Account"}</span>
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                account?.connected
                  ? "bg-emerald-400"
                  : account?.token_expired || account?.status === "expired"
                  ? "bg-amber-400"
                  : "bg-zinc-600"
              }`}
            />
          </div>
          <div className="mt-0.5 truncate font-medium text-zinc-200">
            {account?.connected
              ? account.display_name || "Connected"
              : account?.token_expired || account?.status === "expired"
              ? "Expired — Reconnect"
              : "Disconnected"}
          </div>
        </div>

        <div className="rounded-md border border-zinc-800/80 bg-[#0d0d10] px-2.5 py-2">
          <div className="flex items-center justify-between text-zinc-500">
            <span>Local AI</span>
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                ollama?.available ? "bg-emerald-400" : "bg-amber-400"
              }`}
            />
          </div>
          <div className="mt-0.5 truncate font-mono text-[11px] text-zinc-200">
            {ollama?.model_id || "Model Setup Needed"}
          </div>
        </div>
      </div>
    </aside>
  );
};

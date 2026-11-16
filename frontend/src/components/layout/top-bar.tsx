"use client";

import React, { useState } from "react";
import {
  Search,
  Bell,
  Sun,
  Moon,
  ChevronDown,
  Clock,
  Layers,
  Menu,
} from "lucide-react";
import { useTheme } from "@/components/theme-provider";
import { SampleDataBadge } from "@/components/sample-data-badge";
import { UserMeResponse } from "@/types/api";

interface TopBarProps {
  onOpenCommandPalette: () => void;
  onToggleSidebar?: () => void;
  activeTabTitle?: string;
  environment?: string;
  onEnvironmentChange?: (env: string) => void;
  timeRange?: string;
  onTimeRangeChange?: (range: string) => void;
  currentUser?: UserMeResponse | null;
  onLogout?: () => void;
}

export function TopBar({
  onOpenCommandPalette,
  onToggleSidebar,
  activeTabTitle = "Overview",
  environment = "production",
  onEnvironmentChange,
  timeRange = "Last 1h",
  onTimeRangeChange,
  currentUser,
  onLogout,
}: TopBarProps) {
  const { theme, toggleTheme } = useTheme();
  const [envOpen, setEnvOpen] = useState(false);
  const [timeOpen, setTimeOpen] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);

  const environments = ["production", "staging", "development"];
  const timeRanges = ["Last 15m", "Last 1h", "Last 6h", "Last 24h", "Last 7d"];

  const userInitial = currentUser?.email
    ? currentUser.email.charAt(0).toUpperCase()
    : "U";

  return (
    <header className="sticky top-0 z-30 flex items-center justify-between h-14 px-4 border-b border-[var(--border)] bg-[var(--surface-overlay)] backdrop-blur-md transition-colors">
      {/* Left: Mobile Toggle & Breadcrumbs */}
      <div className="flex items-center gap-3">
        {onToggleSidebar && (
          <button
            onClick={onToggleSidebar}
            aria-label="Toggle sidebar navigation"
            className="p-1.5 rounded-lg text-[var(--color-text-secondary)] hover:bg-[var(--surface)] hover:text-[var(--color-text-primary)] transition-colors md:hidden"
          >
            <Menu className="w-4 h-4" />
          </button>
        )}

        <div className="flex items-center gap-2 text-xs font-medium">
          <span className="text-[var(--color-text-secondary)]">{currentUser?.org_name || "Workspace"}</span>
          <span className="text-[var(--color-text-tertiary)]">/</span>
          <span className="font-semibold text-[var(--color-text-primary)]">{activeTabTitle}</span>
        </div>
      </div>

      {/* Middle: Global Cmd+K Search Bar */}
      <div className="hidden md:flex items-center flex-1 max-w-sm mx-4">
        <button
          onClick={onOpenCommandPalette}
          className="flex items-center justify-between w-full px-3 py-1.5 text-xs rounded-xl border border-[var(--border)] bg-[var(--surface)] text-[var(--color-text-tertiary)] hover:border-[var(--color-text-tertiary)] hover:text-[var(--color-text-secondary)] transition-all shadow-xs"
        >
          <div className="flex items-center gap-2">
            <Search className="w-3.5 h-3.5 text-[var(--color-text-tertiary)]" />
            <span>Search telemetry, services, incidents...</span>
          </div>
          <kbd className="inline-flex items-center gap-0.5 px-1.5 py-0.5 text-[10px] font-mono rounded border border-[var(--border)] bg-[var(--surface-raised)] text-[var(--color-text-secondary)]">
            ⌘K
          </kbd>
        </button>
      </div>

      {/* Right: Controls & Context */}
      <div className="flex items-center gap-2 sm:gap-2.5">
        {/* Visible Sample Data Badge */}
        <SampleDataBadge className="hidden sm:inline-flex" />

        {/* Environment Selector Dropdown */}
        <div className="relative">
          <button
            onClick={() => setEnvOpen(!envOpen)}
            className="flex items-center gap-1.5 px-2.5 py-1 text-xs font-medium rounded-lg border border-[var(--border)] bg-[var(--surface)] hover:bg-[var(--surface-raised)] transition-colors text-[var(--color-text-primary)]"
          >
            <span
              className={`w-1.5 h-1.5 rounded-full ${
                environment === "production"
                  ? "bg-emerald-500"
                  : environment === "staging"
                  ? "bg-amber-500"
                  : "bg-blue-500"
              }`}
            />
            <span className="capitalize">{environment}</span>
            <ChevronDown className="w-3 h-3 text-[var(--color-text-tertiary)]" />
          </button>

          {envOpen && (
            <div className="absolute right-0 mt-1.5 w-36 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] shadow-lg py-1 z-50 text-xs">
              {environments.map((env) => (
                <button
                  key={env}
                  onClick={() => {
                    onEnvironmentChange?.(env);
                    setEnvOpen(false);
                  }}
                  className={`w-full text-left px-3 py-1.5 flex items-center justify-between capitalize hover:bg-[var(--surface)] transition-colors ${
                    environment === env ? "font-semibold text-[var(--accent)]" : "text-[var(--color-text-primary)]"
                  }`}
                >
                  <span>{env}</span>
                  {environment === env && <span className="w-1.5 h-1.5 rounded-full bg-[var(--accent)]" />}
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Time Range Selector Dropdown */}
        <div className="relative hidden lg:block">
          <button
            onClick={() => setTimeOpen(!timeOpen)}
            className="flex items-center gap-1.5 px-2.5 py-1 text-xs font-medium rounded-lg border border-[var(--border)] bg-[var(--surface)] hover:bg-[var(--surface-raised)] transition-colors text-[var(--color-text-primary)]"
          >
            <Clock className="w-3 h-3 text-[var(--color-text-tertiary)]" />
            <span>{timeRange}</span>
            <ChevronDown className="w-3 h-3 text-[var(--color-text-tertiary)]" />
          </button>

          {timeOpen && (
            <div className="absolute right-0 mt-1.5 w-36 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] shadow-lg py-1 z-50 text-xs">
              {timeRanges.map((range) => (
                <button
                  key={range}
                  onClick={() => {
                    onTimeRangeChange?.(range);
                    setTimeOpen(false);
                  }}
                  className={`w-full text-left px-3 py-1.5 flex items-center justify-between hover:bg-[var(--surface)] transition-colors ${
                    timeRange === range ? "font-semibold text-[var(--accent)]" : "text-[var(--color-text-primary)]"
                  }`}
                >
                  <span>{range}</span>
                  {timeRange === range && <span className="w-1.5 h-1.5 rounded-full bg-[var(--accent)]" />}
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Notification Bell */}
        <button
          aria-label="View recent alerts and notifications"
          className="relative p-1.5 rounded-lg border border-[var(--border)] bg-[var(--surface)] text-[var(--color-text-secondary)] hover:text-[var(--color-text-primary)] hover:bg-[var(--surface-raised)] transition-colors"
        >
          <Bell className="w-4 h-4" />
          <span className="absolute top-1 right-1 w-2 h-2 rounded-full bg-rose-500 animate-pulse" />
        </button>

        {/* Theme Toggle (Light / Dark) */}
        <button
          onClick={toggleTheme}
          aria-label="Toggle light/dark color theme"
          className="p-1.5 rounded-lg border border-[var(--border)] bg-[var(--surface)] text-[var(--color-text-secondary)] hover:text-[var(--color-text-primary)] hover:bg-[var(--surface-raised)] transition-colors"
          title={`Switch to ${theme === "dark" ? "Light" : "Dark"} mode`}
        >
          {theme === "dark" ? (
            <Sun className="w-4 h-4 text-amber-400 transition-transform duration-200 rotate-0 hover:rotate-45" />
          ) : (
            <Moon className="w-4 h-4 text-indigo-600 transition-transform duration-200 -rotate-12 hover:rotate-0" />
          )}
        </button>

        {/* User Avatar with Dropdown */}
        <div className="relative flex items-center pl-1">
          <button
            onClick={() => setUserMenuOpen((prev) => !prev)}
            aria-label="User account menu"
            className="w-7 h-7 rounded-full bg-[var(--accent-muted)] border border-[var(--accent)] flex items-center justify-center text-[11px] font-semibold text-[var(--accent)] hover:opacity-90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            {userInitial}
          </button>

          {userMenuOpen && (
            <div
              className="absolute right-0 top-10 w-56 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] shadow-lg p-2 z-50 text-xs"
              role="menu"
            >
              <div className="px-3 py-2 border-b border-[var(--border)] mb-1">
                <div className="font-semibold text-text truncate">
                  {currentUser?.email || "User"}
                </div>
                <div className="text-[11px] text-text-secondary capitalize">
                  {currentUser?.role || "Member"} • {currentUser?.org_name || "Workspace"}
                </div>
              </div>

              {onLogout && (
                <button
                  type="button"
                  onClick={() => {
                    setUserMenuOpen(false);
                    onLogout();
                  }}
                  className="w-full text-left px-3 py-2 rounded-lg text-rose-500 hover:bg-rose-500/10 transition-colors font-medium"
                  role="menuitem"
                >
                  Sign out
                </button>
              )}
            </div>
          )}
        </div>
      </div>
    </header>
  );
}

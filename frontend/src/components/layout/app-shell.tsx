"use client";

import React, { useState, useEffect } from "react";
import { useRouter } from "next/navigation";
import { Sidebar, NavTab } from "./sidebar";
import { TopBar } from "./top-bar";
import { CommandPalette } from "./command-palette";
import { IncidentView } from "@/components/incident/incident-view";
import { SettingsView } from "@/components/settings/settings-view";
import { TeamView } from "@/components/team/team-view";
import { OverviewView } from "@/components/overview/overview-view";
import { TopologyView } from "@/components/topology/topology-view";
import { LogsExplorer } from "@/components/telemetry/logs-explorer";
import { TraceWaterfall } from "@/components/telemetry/trace-waterfall";
import { MetricsExplorer } from "@/components/telemetry/metrics-explorer";
import { api, ApiError } from "@/lib/api-client";
import { getSafeRedirectUrl } from "@/lib/auth-utils";
import { UserMeResponse } from "@/types/api";
import { AlertTriangle } from "lucide-react";

interface AppShellProps {
  children?: React.ReactNode;
}

export function AppShell({ children }: AppShellProps) {
  const router = useRouter();
  const [currentUser, setCurrentUser] = useState<UserMeResponse | null>(null);
  const [isAuthLoading, setIsAuthLoading] = useState(true);
  const [authError, setAuthError] = useState<string | null>(null);

  const [activeTab, setActiveTab] = useState<NavTab>("overview");
  const [selectedTraceId, setSelectedTraceId] = useState<string>("");
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [commandPaletteOpen, setCommandPaletteOpen] = useState(false);
  const [environment, setEnvironment] = useState("production");
  const [timeRange, setTimeRange] = useState("Last 1h");

  // Authentication & Session Guard
  useEffect(() => {
    let isMounted = true;

    api.auth
      .getMe()
      .then((user) => {
        if (isMounted) {
          setCurrentUser(user);
          setIsAuthLoading(false);
        }
      })
      .catch((err: any) => {
        if (!isMounted) return;
        if (err instanceof ApiError && err.status === 401) {
          const currentPath =
            typeof window !== "undefined"
              ? window.location.pathname + window.location.search
              : "/";
          const safeNext = getSafeRedirectUrl(currentPath, "/");
          router.replace(`/login?next=${encodeURIComponent(safeNext)}`);
        } else {
          setIsAuthLoading(false);
          setAuthError(err.detail || "Unable to verify authentication session.");
        }
      });

    return () => {
      isMounted = false;
    };
  }, [router]);

  // Global Cmd+K keyboard listener
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCommandPaletteOpen((prev) => !prev);
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, []);

  const handleLogout = async () => {
    try {
      await api.auth.logout();
    } catch {
      // Proceed with redirect regardless of API error
    }
    router.replace("/login");
  };

  const tabTitles: Record<NavTab, string> = {
    overview: "Overview",
    services: "Services Explorer",
    topology: "Service Topology",
    metrics: "Metrics Explorer",
    logs: "Logs Explorer",
    traces: "Traces Waterfall",
    anomalies: "Statistical Anomalies",
    rca: "Root Cause Analysis",
    incidents: "Incidents & Operations",
    alerts: "Alert Policies",
    team: "Team Members",
    settings: "Workspace Settings",
  };

  // Full-screen loading skeleton while verifying auth session
  if (isAuthLoading) {
    return (
      <div
        role="status"
        aria-live="polite"
        className="flex h-screen w-screen flex-col items-center justify-center bg-[var(--background)] text-[var(--color-text-primary)]"
      >
        <div className="flex flex-col items-center gap-3">
          <div className="h-8 w-8 animate-spin rounded-full border-2 border-[var(--border)] border-t-[var(--accent)]" />
          <p className="text-xs font-medium text-[var(--color-text-secondary)]">
            Authenticating session...
          </p>
        </div>
      </div>
    );
  }

  // Error boundary state if session check encounters server/network error
  if (authError && !currentUser) {
    return (
      <div
        role="alert"
        aria-live="assertive"
        className="flex h-screen w-screen flex-col items-center justify-center bg-[var(--background)] p-6 text-[var(--color-text-primary)]"
      >
        <div className="max-w-md w-full p-6 rounded-2xl border border-rose-500/20 bg-rose-500/10 text-center space-y-4">
          <AlertTriangle className="w-8 h-8 text-rose-500 mx-auto" />
          <h2 className="text-base font-semibold text-[var(--color-text-primary)]">
            Session Verification Failed
          </h2>
          <p className="text-xs text-[var(--color-text-secondary)]">{authError}</p>
          <div className="flex justify-center gap-3">
            <button
              onClick={() => window.location.reload()}
              className="px-4 py-2 text-xs font-semibold rounded-xl bg-[var(--color-text-primary)] text-[var(--background)] hover:opacity-90 transition-opacity"
            >
              Retry
            </button>
            <button
              onClick={() => router.replace("/login")}
              className="px-4 py-2 text-xs font-semibold rounded-xl border border-[var(--border)] hover:bg-[var(--surface-raised)] text-[var(--color-text-secondary)] transition-colors"
            >
              Go to Login
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-[var(--background)] text-[var(--color-text-primary)]">
      {/* 1. Collapsible Sidebar */}
      <Sidebar
        activeTab={activeTab}
        onSelectTab={(tab) => setActiveTab(tab)}
        collapsed={sidebarCollapsed}
        onToggleCollapse={() => setSidebarCollapsed(!sidebarCollapsed)}
        currentUser={currentUser}
        onLogout={handleLogout}
      />

      {/* 2. Main Content Layout */}
      <div className="flex flex-col flex-1 h-screen overflow-hidden">
        {/* Top Bar with Search, Actions, Environment, Theme Toggle & User Menu */}
        <TopBar
          activeTabTitle={tabTitles[activeTab]}
          environment={environment}
          onEnvironmentChange={setEnvironment}
          timeRange={timeRange}
          onTimeRangeChange={setTimeRange}
          onOpenCommandPalette={() => setCommandPaletteOpen(true)}
          onToggleSidebar={() => setSidebarCollapsed(!sidebarCollapsed)}
          currentUser={currentUser}
          onLogout={handleLogout}
        />

        {/* Demo environment notification banner */}
        {(currentUser?.org_name?.toLowerCase().includes("demo") || false) && (
          <div
            role="status"
            aria-label="Demo environment notification banner"
            className="flex items-center justify-between px-4 py-1.5 bg-amber-500/10 border-b border-amber-500/20 text-amber-900 dark:text-amber-200 text-xs font-medium"
          >
            <div className="flex items-center gap-2">
              <span className="flex h-2 w-2 rounded-full bg-amber-500" />
              <span>Demo environment · Sample telemetry and synthetic microservices active</span>
            </div>
            <span className="text-[11px] font-semibold text-amber-950 dark:text-amber-100">Read-only sample data</span>
          </div>
        )}

        {/* Scrollable View Content */}
        <main className="flex-1 overflow-y-auto p-4 sm:p-6 space-y-6">
          {children || (
            activeTab === "incidents" || activeTab === "rca" ? (
              <IncidentView onBackToOverview={() => setActiveTab("overview")} />
            ) : activeTab === "topology" ? (
              <TopologyView
                onNavigateToIncidents={() => setActiveTab("incidents")}
                onNavigateToSettings={() => setActiveTab("settings")}
              />
            ) : activeTab === "logs" ? (
              <LogsExplorer
                initialTraceId={selectedTraceId}
                onNavigateToTrace={(tid) => {
                  setSelectedTraceId(tid);
                  setActiveTab("traces");
                }}
              />
            ) : activeTab === "traces" ? (
              <TraceWaterfall
                initialTraceId={selectedTraceId}
                onNavigateToLogs={(tid, svc) => {
                  setSelectedTraceId(tid);
                  setActiveTab("logs");
                }}
              />
            ) : activeTab === "metrics" ? (
              <MetricsExplorer />
            ) : activeTab === "team" ? (
              <TeamView currentUser={currentUser} />
            ) : activeTab === "settings" ? (
              <SettingsView currentUser={currentUser} />
            ) : (
              <OverviewView
                onNavigateToIncidents={() => setActiveTab("incidents")}
                onNavigateToTopology={() => setActiveTab("topology")}
                onNavigateToSettings={() => setActiveTab("settings")}
              />
            )
          )}
        </main>
      </div>

      {/* 3. Global Cmd+K Command Palette Modal */}
      <CommandPalette
        isOpen={commandPaletteOpen}
        onClose={() => setCommandPaletteOpen(false)}
        onNavigate={(tab) => setActiveTab(tab as NavTab)}
      />
    </div>
  );
}

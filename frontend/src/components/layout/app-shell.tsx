"use client";

import React, { useState, useEffect } from "react";
import { useRouter } from "next/navigation";
import { Sidebar, NavTab } from "./sidebar";
import { TopBar } from "./top-bar";
import { CommandPalette } from "./command-palette";
import { SampleDataBadge } from "@/components/sample-data-badge";
import { IncidentView } from "@/components/incident/incident-view";
import { SettingsView } from "@/components/settings/settings-view";
import { api, ApiError } from "@/lib/api-client";
import { getSafeRedirectUrl } from "@/lib/auth-utils";
import { UserMeResponse, IncidentItem } from "@/types/api";
import {
  Activity,
  Server,
  Network,
  Flame,
  AlertTriangle,
  Clock,
  ArrowUpRight,
  TrendingUp,
} from "lucide-react";
import {
  MOCK_TOPOLOGY_NODES,
} from "@/lib/mock-data";

interface AppShellProps {
  children?: React.ReactNode;
}

export function AppShell({ children }: AppShellProps) {
  const router = useRouter();
  const [currentUser, setCurrentUser] = useState<UserMeResponse | null>(null);
  const [isAuthLoading, setIsAuthLoading] = useState(true);
  const [authError, setAuthError] = useState<string | null>(null);

  const [activeTab, setActiveTab] = useState<NavTab>("overview");
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [commandPaletteOpen, setCommandPaletteOpen] = useState(false);
  const [environment, setEnvironment] = useState("production");
  const [timeRange, setTimeRange] = useState("Last 1h");
  const [recentIncidents, setRecentIncidents] = useState<IncidentItem[]>([]);

  // Fetch real open incidents for overview preview
  useEffect(() => {
    if (currentUser) {
      api.incidents
        .list({ status: "open" })
        .then((res) => setRecentIncidents(res.incidents || []))
        .catch(() => {});
    }
  }, [currentUser]);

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

        {/* Scrollable View Content */}
        <main className="flex-1 overflow-y-auto p-4 sm:p-6 space-y-6">
          {/* Sample Data Disclaimer Banner - Only shown when viewing mock overview/topology (Step 4), hidden on real incidents and settings pages */}
          {activeTab !== "incidents" && activeTab !== "rca" && activeTab !== "settings" && !children && (
            <SampleDataBadge variant="banner" />
          )}

          {children || (
            activeTab === "incidents" || activeTab === "rca" ? (
              <IncidentView onBackToOverview={() => setActiveTab("overview")} />
            ) : activeTab === "settings" || activeTab === "team" ? (
              <SettingsView currentUser={currentUser} />
            ) : (
            <div className="space-y-6">
              {/* Shell Welcome Hero & Live Metrics Bar */}
              <div className="flex flex-col md:flex-row items-start md:items-center justify-between gap-4 p-5 rounded-2xl border border-[var(--border)] bg-[var(--surface)]">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="w-2.5 h-2.5 rounded-full bg-amber-500 animate-pulse" />
                    <h1 className="text-lg font-semibold tracking-tight text-[var(--color-text-primary)]">
                      System Degraded &middot; 2 Cascading Anomalies Active
                    </h1>
                  </div>
                  <p className="mt-1 text-xs text-[var(--color-text-secondary)]">
                    Earliest anomaly detected in <strong className="text-[var(--color-text-primary)]">payment-service</strong> at 12:21:00Z.
                    Downstream connection timeout on <code className="px-1 py-0.5 rounded bg-[var(--background)] font-mono text-[11px]">checkout-db</code>.
                  </p>
                </div>

                <div className="flex items-center gap-2">
                  <button
                    onClick={() => setActiveTab("incidents")}
                    className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold rounded-xl bg-[var(--color-text-primary)] text-[var(--background)] hover:opacity-90 transition-opacity"
                  >
                    <span>View RCA Incident</span>
                    <ArrowUpRight className="w-3.5 h-3.5" />
                  </button>
                  <button
                    onClick={() => setCommandPaletteOpen(true)}
                    className="flex items-center gap-1 px-3 py-1.5 text-xs font-medium rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] hover:bg-[var(--surface)] text-[var(--color-text-secondary)] transition-colors"
                  >
                    <span>Quick Nav (⌘K)</span>
                  </button>
                </div>
              </div>

              {/* 4 Stat Cards */}
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                <div className="p-4 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-2">
                  <div className="flex items-center justify-between text-xs text-[var(--color-text-tertiary)]">
                    <span className="uppercase tracking-wider font-semibold">Throughput</span>
                    <Activity className="w-4 h-4 text-[var(--accent)]" />
                  </div>
                  <div className="text-2xl font-bold tracking-tight text-[var(--color-text-primary)]">
                    1,450.0 <span className="text-xs font-normal text-[var(--color-text-secondary)]">req/s</span>
                  </div>
                  <div className="text-[11px] text-emerald-600 dark:text-emerald-400 font-medium flex items-center gap-1">
                    <TrendingUp className="w-3 h-3" />
                    <span>+3.2% vs baseline</span>
                  </div>
                </div>

                <div className="p-4 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-2">
                  <div className="flex items-center justify-between text-xs text-[var(--color-text-tertiary)]">
                    <span className="uppercase tracking-wider font-semibold">Error Rate</span>
                    <AlertTriangle className="w-4 h-4 text-rose-500" />
                  </div>
                  <div className="text-2xl font-bold tracking-tight text-rose-600 dark:text-rose-400">
                    4.80% <span className="text-xs font-normal text-[var(--color-text-secondary)]">(elevated)</span>
                  </div>
                  <div className="text-[11px] text-rose-500 font-medium">
                    Baseline 0.15% &middot; +3.1x MAD
                  </div>
                </div>

                <div className="p-4 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-2">
                  <div className="flex items-center justify-between text-xs text-[var(--color-text-tertiary)]">
                    <span className="uppercase tracking-wider font-semibold">p95 Latency</span>
                    <Clock className="w-4 h-4 text-amber-500" />
                  </div>
                  <div className="text-2xl font-bold tracking-tight text-amber-600 dark:text-amber-400">
                    320 <span className="text-xs font-normal text-[var(--color-text-secondary)]">ms</span>
                  </div>
                  <div className="text-[11px] text-amber-500 font-medium">
                    Baseline 65ms &middot; +5.8x MAD on callee
                  </div>
                </div>

                <div className="p-4 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-2">
                  <div className="flex items-center justify-between text-xs text-[var(--color-text-tertiary)]">
                    <span className="uppercase tracking-wider font-semibold">Active Services</span>
                    <Server className="w-4 h-4 text-[var(--color-text-secondary)]" />
                  </div>
                  <div className="text-2xl font-bold tracking-tight text-[var(--color-text-primary)]">
                    5 <span className="text-xs font-normal text-[var(--color-text-secondary)]">monitored</span>
                  </div>
                  <div className="text-[11px] text-[var(--color-text-secondary)] font-medium">
                    2 degraded &middot; 1 critical &middot; 2 healthy
                  </div>
                </div>
              </div>

              {/* 2-Column Split: Active Incidents & 5-Service Dependency Topology preview */}
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                {/* Incidents preview */}
                <div className="p-5 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-4">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <Flame className="w-4 h-4 text-rose-500" />
                      <h2 className="text-sm font-semibold text-[var(--color-text-primary)]">Active Incidents & RCA</h2>
                    </div>
                    <span className="text-[11px] text-[var(--color-text-tertiary)] font-mono">
                      {recentIncidents.length} active
                    </span>
                  </div>

                  <div className="space-y-2.5">
                    {recentIncidents.length === 0 ? (
                      <div className="p-6 text-center text-xs text-[var(--color-text-secondary)] border border-dashed border-[var(--border)] rounded-xl">
                        No active open incidents. System operating within normal baselines.
                      </div>
                    ) : (
                      recentIncidents.map((inc) => (
                        <div
                          key={inc.id}
                          onClick={() => setActiveTab("incidents")}
                          className="p-3.5 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] hover:border-[var(--accent)] cursor-pointer transition-all space-y-2"
                        >
                          <div className="flex items-start justify-between gap-2">
                            <div className="font-medium text-xs text-[var(--color-text-primary)] leading-snug">
                              {inc.title}
                            </div>
                            <span
                              className={`px-2 py-0.5 text-[10px] font-semibold rounded-full shrink-0 ${
                                inc.confidence >= 0.65
                                  ? "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/20"
                                  : inc.confidence >= 0.40
                                  ? "bg-amber-500/10 text-amber-600 dark:text-amber-400 border border-amber-500/20"
                                  : "bg-zinc-500/10 text-zinc-600 dark:text-zinc-400 border border-zinc-500/20"
                              }`}
                            >
                              {(inc.confidence * 100).toFixed(0)}% &middot; {inc.confidence_label}
                            </span>
                          </div>

                          <div className="flex items-center gap-4 text-[11px] text-[var(--color-text-secondary)]">
                            <span>Root cause: <strong className="font-semibold text-[var(--color-text-primary)]">{inc.root_cause_service}</strong></span>
                            <span>&bull;</span>
                            <span>Affected: {inc.affected_services.join(", ")}</span>
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                </div>

                {/* 5-Service Topology Preview */}
                <div className="p-5 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-4">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <Network className="w-4 h-4 text-cyan-500" />
                      <h2 className="text-sm font-semibold text-[var(--color-text-primary)]">5-Service Topology Nodes</h2>
                    </div>
                    <SampleDataBadge />
                  </div>

                  <div className="space-y-2">
                    {MOCK_TOPOLOGY_NODES.map((node) => (
                      <div
                        key={node.id}
                        className="flex items-center justify-between p-3 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] text-xs"
                      >
                        <div className="flex items-center gap-2.5">
                          <span
                            className={`w-2 h-2 rounded-full ${
                              node.status === "healthy"
                                ? "bg-emerald-500"
                                : node.status === "degraded"
                                ? "bg-amber-500"
                                : "bg-rose-500"
                            }`}
                          />
                          <div>
                            <span className="font-semibold text-[var(--color-text-primary)]">{node.name}</span>
                            {node.is_inferred && (
                              <span className="ml-1.5 px-1.5 py-0.2 rounded text-[10px] bg-[var(--surface)] text-[var(--color-text-tertiary)] border border-[var(--border)]">
                                Inferred Node
                              </span>
                            )}
                          </div>
                        </div>

                        <div className="flex items-center gap-4 text-[11px] text-[var(--color-text-secondary)] font-mono">
                          <span>{node.throughput_rps} rps</span>
                          <span>p95 {node.p95_latency_ms}ms</span>
                          <span
                            className={
                              (node.error_rate ?? 0) > 5
                                ? "text-rose-500 font-semibold"
                                : (node.error_rate ?? 0) > 0.5
                                ? "text-amber-500 font-semibold"
                                : "text-emerald-500"
                            }
                          >
                            {node.error_rate ?? 0}% err
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </div>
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

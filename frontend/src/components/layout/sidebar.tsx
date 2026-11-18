"use client";

import React, { useState } from "react";
import {
  LayoutDashboard,
  Server,
  Network,
  Activity,
  FileText,
  Workflow,
  AlertTriangle,
  Flame,
  Bell,
  Users,
  Settings,
  ChevronLeft,
  ChevronRight,
  ShieldCheck,
  Building2,
  ChevronDown,
} from "lucide-react";

import { UserMeResponse } from "@/types/api";

export type NavTab =
  | "overview"
  | "services"
  | "topology"
  | "metrics"
  | "logs"
  | "traces"
  | "anomalies"
  | "rca"
  | "incidents"
  | "alerts"
  | "team"
  | "settings";

interface NavItem {
  id: NavTab;
  label: string;
  icon: React.ReactNode;
  badge?: string | number;
  badgeColor?: string;
}

interface NavGroup {
  title: string;
  items: NavItem[];
}

interface SidebarProps {
  activeTab: NavTab;
  onSelectTab: (tab: NavTab) => void;
  collapsed: boolean;
  onToggleCollapse: () => void;
  currentUser?: UserMeResponse | null;
  onLogout?: () => void;
}

export function Sidebar({
  activeTab,
  onSelectTab,
  collapsed,
  onToggleCollapse,
  currentUser,
  onLogout,
}: SidebarProps) {
  const [workspaceMenuOpen, setWorkspaceMenuOpen] = useState(false);

  const navGroups: NavGroup[] = [
    {
      title: "WORKSPACE",
      items: [
        {
          id: "overview",
          label: "Overview",
          icon: <LayoutDashboard className="w-4 h-4" />,
        },
        {
          id: "services",
          label: "Services",
          icon: <Server className="w-4 h-4" />,
          badge: 5,
        },
      ],
    },
    {
      title: "OBSERVABILITY",
      items: [
        {
          id: "topology",
          label: "Service Topology",
          icon: <Network className="w-4 h-4" />,
        },
        {
          id: "metrics",
          label: "Metrics",
          icon: <Activity className="w-4 h-4" />,
        },
        {
          id: "logs",
          label: "Logs",
          icon: <FileText className="w-4 h-4" />,
        },
        {
          id: "traces",
          label: "Traces",
          icon: <Workflow className="w-4 h-4" />,
        },
      ],
    },
    {
      title: "INTELLIGENCE",
      items: [
        {
          id: "anomalies",
          label: "Anomalies",
          icon: <AlertTriangle className="w-4 h-4" />,
          badge: 4,
          badgeColor: "bg-amber-500/10 text-amber-800 dark:text-amber-400 border border-amber-500/20",
        },
        {
          id: "rca",
          label: "Root Cause Analysis",
          icon: <Flame className="w-4 h-4" />,
          badge: "RCA",
          badgeColor: "bg-rose-500/10 text-rose-700 dark:text-rose-400 border border-rose-500/20",
        },
      ],
    },
    {
      title: "OPERATIONS",
      items: [
        {
          id: "incidents",
          label: "Incidents",
          icon: <Flame className="w-4 h-4" />,
          badge: 2,
          badgeColor: "bg-rose-500/10 text-rose-700 dark:text-rose-400 border border-rose-500/20",
        },
        {
          id: "alerts",
          label: "Alerts",
          icon: <Bell className="w-4 h-4" />,
        },
      ],
    },
    {
      title: "MANAGEMENT",
      items: [
        {
          id: "team",
          label: "Team",
          icon: <Users className="w-4 h-4" />,
        },
        {
          id: "settings",
          label: "Settings",
          icon: <Settings className="w-4 h-4" />,
        },
      ],
    },
  ];

  return (
    <aside
      className={`relative flex flex-col h-screen border-r border-[var(--border)] bg-[var(--background-subtle)] transition-all duration-200 select-none ${collapsed ? "w-16" : "w-64"
        }`}
    >
      {/* 1. Header: Brand & Workspace Switcher */}
      <div className="flex items-center justify-between h-14 px-3.5 border-b border-[var(--border)]">
        {!collapsed ? (
          <div className="relative flex-1 mr-2">
            <button
              onClick={() => setWorkspaceMenuOpen(!workspaceMenuOpen)}
              className="flex items-center justify-between w-full p-1.5 rounded-xl hover:bg-[var(--surface)] transition-colors text-left"
            >
              <div className="flex items-center gap-2.5 truncate">
                <div className="w-7 h-7 rounded-lg bg-[var(--color-text-primary)] text-[var(--background)] flex items-center justify-center font-bold text-xs tracking-wider shrink-0">
                  MI
                </div>
                <div className="truncate">
                  <div className="text-xs font-semibold text-[var(--color-text-primary)] leading-tight truncate">
                    MicroInsight
                  </div>
                  <div className="text-[10px] text-[var(--color-text-tertiary)] leading-tight flex items-center gap-1">
                    <span>{currentUser?.org_name || "Workspace"}</span>
                    <ShieldCheck className="w-2.5 h-2.5 text-emerald-500" />
                  </div>
                </div>
              </div>
              <ChevronDown className="w-3.5 h-3.5 text-[var(--color-text-tertiary)] shrink-0 ml-1" />
            </button>

            {workspaceMenuOpen && (
              <div className="absolute left-0 top-12 w-56 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] shadow-xl py-1 z-50 text-xs">
                <div className="px-3 py-1.5 text-[10px] font-semibold tracking-wider text-[var(--color-text-tertiary)] uppercase">
                  Workspaces
                </div>
                <button
                  onClick={() => setWorkspaceMenuOpen(false)}
                  className="w-full text-left px-3 py-2 flex items-center justify-between hover:bg-[var(--surface)] font-medium text-[var(--accent)]"
                >
                  <div className="flex items-center gap-2">
                    <Building2 className="w-3.5 h-3.5" />
                    <span>Acme Production</span>
                  </div>
                  <span className="w-1.5 h-1.5 rounded-full bg-[var(--accent)]" />
                </button>
                <button
                  onClick={() => setWorkspaceMenuOpen(false)}
                  className="w-full text-left px-3 py-2 flex items-center justify-between hover:bg-[var(--surface)] text-[var(--color-text-secondary)]"
                >
                  <div className="flex items-center gap-2">
                    <Building2 className="w-3.5 h-3.5" />
                    <span>Acme Staging</span>
                  </div>
                </button>
              </div>
            )}
          </div>
        ) : (
          <div className="w-full flex items-center justify-center">
            <div className="w-8 h-8 rounded-lg bg-[var(--color-text-primary)] text-[var(--background)] flex items-center justify-center font-bold text-xs">
              MI
            </div>
          </div>
        )}

        {/* Collapse button */}
        <button
          onClick={onToggleCollapse}
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          className="p-1 rounded-lg text-[var(--color-text-tertiary)] hover:text-[var(--color-text-primary)] hover:bg-[var(--surface)] transition-colors shrink-0"
        >
          {collapsed ? <ChevronRight className="w-4 h-4" /> : <ChevronLeft className="w-4 h-4" />}
        </button>
      </div>

      {/* 2. Navigation Items */}
      <div className="flex-1 overflow-y-auto px-2 py-3 space-y-4">
        {navGroups.map((group) => (
          <div key={group.title} className="space-y-0.5">
            {!collapsed && (
              <div className="px-2.5 py-1 text-[10px] font-semibold tracking-wider text-[var(--color-text-tertiary)] uppercase">
                {group.title}
              </div>
            )}

            {group.items.map((item) => {
              const isActive = activeTab === item.id;
              return (
                <button
                  key={item.id}
                  data-nav={item.id}
                  onClick={() => onSelectTab(item.id)}
                  title={collapsed ? item.label : undefined}
                  className={`flex items-center w-full px-2.5 py-1.5 rounded-xl text-xs font-medium transition-all ${isActive
                    ? "bg-[var(--surface)] text-[var(--color-text-primary)] shadow-xs"
                    : "text-[var(--color-text-secondary)] hover:bg-[var(--surface)] hover:text-[var(--color-text-primary)]"
                    } ${collapsed ? "justify-center" : "justify-between"}`}
                >
                  <div className="flex items-center gap-2.5">
                    <span className={isActive ? "text-[var(--accent)]" : "text-[var(--color-text-tertiary)]"}>
                      {item.icon}
                    </span>
                    {!collapsed && <span className="truncate">{item.label}</span>}
                  </div>

                  {!collapsed && item.badge !== undefined && (
                    <span
                      className={`px-1.5 py-0.2 text-[10px] font-semibold rounded-md ${item.badgeColor || "bg-[var(--surface-raised)] text-[var(--color-text-secondary)] border border-[var(--border)]"
                        }`}
                    >
                      {item.badge}
                    </span>
                  )}
                </button>
              );
            })}
          </div>
        ))}
      </div>

      {/* 3. Footer: User Menu & Version */}
      <div className="p-2 border-t border-[var(--border)] bg-[var(--background-subtle)]">
        {!collapsed ? (
          <div className="flex items-center gap-2.5 p-2 rounded-xl bg-[var(--surface)] border border-[var(--border)]">
            <div className="w-7 h-7 rounded-full bg-[var(--accent-muted)] border border-[var(--accent)] text-[var(--accent)] flex items-center justify-center font-bold text-xs shrink-0">
              {currentUser?.email ? currentUser.email.charAt(0).toUpperCase() : "U"}
            </div>
            <div className="truncate flex-1">
              <div className="text-xs font-medium text-[var(--color-text-primary)] truncate">
                {currentUser?.email || "User"}
              </div>
              <div className="text-[10px] text-[var(--color-text-tertiary)] truncate capitalize">
                {currentUser?.role || "Member"} • {currentUser?.org_name || "Org"}
              </div>
            </div>
            {onLogout && (
              <button
                type="button"
                onClick={onLogout}
                title="Exit workspace"
                aria-label="Exit workspace"
                className="text-[10px] text-text-tertiary hover:text-rose-500 font-medium px-1.5 py-1 rounded border border-border hover:border-rose-500/30 transition-colors"
              >
                Exit
              </button>
            )}
          </div>
        ) : (
          <div className="flex justify-center p-1">
            <div className="w-7 h-7 rounded-full bg-[var(--accent-muted)] border border-[var(--accent)] text-[var(--accent)] flex items-center justify-center font-bold text-xs">
              {currentUser?.email ? currentUser.email.charAt(0).toUpperCase() : "U"}
            </div>
          </div>
        )}
      </div>
    </aside>
  );
}

"use client";

import React, { useState, useEffect, useCallback } from "react";
import {
  Flame,
  AlertTriangle,
  Clock,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Filter,
  RefreshCw,
  Server,
  Layers,
  Sparkles,
  HelpCircle,
} from "lucide-react";
import { api, ApiError } from "@/lib/api-client";
import { IncidentItem, IncidentStatus, IncidentSeverity } from "@/types/api";

interface IncidentListProps {
  onSelectIncident: (id: string) => void;
  selectedIncidentId?: string | null;
}

export function IncidentList({ onSelectIncident, selectedIncidentId }: IncidentListProps) {
  const [incidents, setIncidents] = useState<IncidentItem[]>([]);
  const [total, setTotal] = useState(0);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Filters and pagination
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [severityFilter, setSeverityFilter] = useState<string>("all");
  const [currentPage, setCurrentPage] = useState(1);
  const itemsPerPage = 10;

  const fetchIncidents = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const res = await api.incidents.list({
        status: statusFilter !== "all" ? statusFilter : undefined,
        severity: severityFilter !== "all" ? severityFilter : undefined,
      });
      setIncidents(res.incidents || []);
      setTotal(res.total ?? (res.incidents?.length || 0));
    } catch (err: any) {
      setError(err instanceof ApiError ? err.detail : "Failed to load incidents. Please check your connection.");
    } finally {
      setIsLoading(false);
    }
  }, [statusFilter, severityFilter]);

  useEffect(() => {
    fetchIncidents();
  }, [fetchIncidents]);

  // Client-side pagination over fetched results (backend limits to 50)
  const totalPages = Math.max(1, Math.ceil(incidents.length / itemsPerPage));
  const validPage = Math.min(currentPage, totalPages);
  const startIndex = (validPage - 1) * itemsPerPage;
  const paginatedIncidents = incidents.slice(startIndex, startIndex + itemsPerPage);

  const getStatusBadge = (status?: IncidentStatus) => {
    switch (status) {
      case "open":
        return {
          bg: "bg-rose-500/10 text-rose-700 dark:text-rose-400 border-rose-500/20",
          dot: "bg-rose-500 animate-pulse",
          label: "Open",
        };
      case "acknowledged":
        return {
          bg: "bg-amber-500/10 text-amber-800 dark:text-amber-400 border-amber-500/20",
          dot: "bg-amber-500",
          label: "Acknowledged",
        };
      case "resolved":
        return {
          bg: "bg-emerald-500/10 text-emerald-800 dark:text-emerald-400 border-emerald-500/20",
          dot: "bg-emerald-500",
          label: "Resolved",
        };
      default:
        return {
          bg: "bg-zinc-500/10 text-zinc-700 dark:text-zinc-400 border-zinc-500/20",
          dot: "bg-zinc-500",
          label: status || "Unknown",
        };
    }
  };

  const getSeverityBadge = (severity: IncidentSeverity | string) => {
    switch (severity?.toLowerCase()) {
      case "critical":
      case "p1":
        return "bg-rose-500/10 text-rose-700 dark:text-rose-400 border-rose-500/25";
      case "high":
      case "major":
      case "p2":
        return "bg-amber-500/10 text-amber-800 dark:text-amber-400 border-amber-500/25";
      case "medium":
      case "p3":
        return "bg-sky-500/10 text-sky-700 dark:text-sky-400 border-sky-500/25";
      case "low":
      case "minor":
      case "p4":
      default:
        return "bg-blue-500/10 text-blue-700 dark:text-blue-400 border-blue-500/25";
    }
  };

  const getConfidenceBadge = (confidence: number) => {
    if (confidence >= 0.65) {
      return {
        bg: "bg-emerald-500/10 text-emerald-800 dark:text-emerald-400 border-emerald-500/25",
        label: "High Confidence",
      };
    } else if (confidence >= 0.40) {
      return {
        bg: "bg-amber-500/10 text-amber-800 dark:text-amber-400 border-amber-500/25",
        label: "Moderate Confidence",
      };
    } else {
      return {
        bg: "bg-zinc-500/10 text-zinc-700 dark:text-zinc-400 border-zinc-500/25",
        label: "Further investigation required",
      };
    }
  };

  const formatTimestamp = (ts: string) => {
    if (!ts) return "Unknown";
    try {
      const date = new Date(ts);
      return date.toLocaleDateString(undefined, {
        month: "short",
        day: "numeric",
        hour: "2-digit",
        minute: "2-digit",
        timeZoneName: "short",
      });
    } catch {
      return ts;
    }
  };

  return (
    <div className="space-y-6">
      {/* Header & Controls Bar */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 p-5 rounded-2xl border border-[var(--border)] bg-[var(--surface)]">
        <div>
          <div className="flex items-center gap-2">
            <Flame className="w-5 h-5 text-rose-500" />
            <h1 className="text-lg font-bold tracking-tight text-[var(--color-text-primary)]">
              Incidents & Root Cause Analysis
            </h1>
          </div>
          <p className="mt-1 text-xs text-[var(--color-text-secondary)]">
            Autonomous multi-service telemetry correlation and causal ranking.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={() => fetchIncidents()}
            disabled={isLoading}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] hover:bg-[var(--surface)] text-xs font-medium text-[var(--color-text-secondary)] hover:text-[var(--color-text-primary)] transition-colors disabled:opacity-50"
            title="Refresh incidents"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
            <span>Refresh</span>
          </button>
        </div>
      </div>

      {/* Filter Tabs & Dropdowns */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-3 p-3.5 rounded-2xl border border-[var(--border)] bg-[var(--surface)] text-xs">
        {/* Status Filters */}
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-[var(--color-text-tertiary)] font-semibold uppercase tracking-wider text-[11px] px-2 flex items-center gap-1">
            <Filter className="w-3 h-3" /> Status:
          </span>
          {[
            { id: "all", label: "All" },
            { id: "open", label: "Open" },
            { id: "acknowledged", label: "Acknowledged" },
            { id: "resolved", label: "Resolved" },
          ].map((tab) => (
            <button
              key={tab.id}
              data-filter={tab.id}
              onClick={() => {
                setStatusFilter(tab.id);
                setCurrentPage(1);
              }}
              className={`px-3 py-1.5 rounded-xl font-medium transition-all ${
                statusFilter === tab.id
                  ? "bg-[var(--accent)] text-white shadow-sm font-semibold"
                  : "bg-[var(--surface-raised)] border border-[var(--border)] text-[var(--color-text-secondary)] hover:text-[var(--color-text-primary)]"
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        {/* Severity Filters */}
        <div className="flex items-center gap-2">
          <label htmlFor="severity-filter" className="text-[var(--color-text-tertiary)] font-semibold uppercase tracking-wider text-[11px]">
            Severity:
          </label>
          <select
            id="severity-filter"
            value={severityFilter}
            onChange={(e) => {
              setSeverityFilter(e.target.value);
              setCurrentPage(1);
            }}
            className="px-2.5 py-1.5 rounded-xl bg-[var(--surface-raised)] border border-[var(--border)] text-xs text-[var(--color-text-primary)] focus:outline-none focus:ring-2 focus:ring-[var(--accent)]"
          >
            <option value="all">All Severities</option>
            <option value="critical">Critical</option>
            <option value="high">High</option>
            <option value="major">Major</option>
            <option value="medium">Medium</option>
            <option value="minor">Minor</option>
            <option value="low">Low</option>
          </select>
        </div>
      </div>

      {/* Error Alert State */}
      {error && (
        <div
          role="alert"
          className="p-4 rounded-2xl border border-rose-500/30 bg-rose-500/10 text-rose-600 dark:text-rose-400 text-xs flex items-center justify-between gap-4"
        >
          <div className="flex items-center gap-2.5">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span className="font-medium">{error}</span>
          </div>
          <button
            onClick={() => fetchIncidents()}
            className="px-3 py-1 rounded-lg bg-rose-600 text-white font-medium hover:bg-rose-700 transition-colors shrink-0"
          >
            Retry
          </button>
        </div>
      )}

      {/* Loading Skeletons */}
      {isLoading && (
        <div className="space-y-3" aria-busy="true" aria-label="Loading incidents">
          {[1, 2, 3].map((i) => (
            <div
              key={i}
              className="p-5 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-3 animate-pulse"
            >
              <div className="flex items-center justify-between gap-4">
                <div className="h-4 bg-[var(--surface-raised)] rounded w-2/5" />
                <div className="h-5 bg-[var(--surface-raised)] rounded-full w-24" />
              </div>
              <div className="h-3 bg-[var(--surface-raised)] rounded w-4/5" />
              <div className="flex items-center gap-3">
                <div className="h-4 bg-[var(--surface-raised)] rounded w-20" />
                <div className="h-4 bg-[var(--surface-raised)] rounded w-32" />
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Empty State */}
      {!isLoading && !error && incidents.length === 0 && (
        <div className="p-12 text-center rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-3">
          <div className="w-12 h-12 rounded-2xl bg-[var(--surface-raised)] border border-[var(--border)] flex items-center justify-center mx-auto text-[var(--color-text-tertiary)]">
            <CheckCircle2 className="w-6 h-6 text-emerald-500" />
          </div>
          <h2 className="text-base font-semibold text-[var(--color-text-primary)]">
            No incidents match the selected filters.
          </h2>
          <p className="text-xs text-[var(--color-text-secondary)] max-w-sm mx-auto">
            All microservices are operating within expected baselines or no events match your current filter criteria.
          </p>
          {(statusFilter !== "all" || severityFilter !== "all") && (
            <button
              onClick={() => {
                setStatusFilter("all");
                setSeverityFilter("all");
                setCurrentPage(1);
              }}
              className="mt-2 inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold rounded-xl bg-[var(--surface-raised)] hover:bg-[var(--surface)] border border-[var(--border)] text-[var(--color-text-primary)] transition-colors"
            >
              Reset Filters
            </button>
          )}
        </div>
      )}

      {/* Incident Cards List */}
      {!isLoading && !error && paginatedIncidents.length > 0 && (
        <div className="space-y-3">
          {paginatedIncidents.map((inc) => {
            const statusB = getStatusBadge(inc.status);
            const severityClass = getSeverityBadge(inc.severity);
            const confB = getConfidenceBadge(inc.confidence);
            const isSelected = selectedIncidentId === inc.id;

            return (
              <div
                key={inc.id}
                role="button"
                tabIndex={0}
                onClick={() => onSelectIncident(inc.id)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    onSelectIncident(inc.id);
                  }
                }}
                className={`p-5 rounded-2xl border transition-all cursor-pointer space-y-3 ${
                  isSelected
                    ? "border-[var(--accent)] bg-[var(--surface-raised)] shadow-md"
                    : "border-[var(--border)] bg-[var(--surface)] hover:border-[var(--accent)]/60 hover:bg-[var(--surface-raised)]"
                }`}
              >
                {/* Top Row: Title + Confidence Pill */}
                <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      {/* Status Badge */}
                      <span
                        className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-semibold uppercase tracking-wider border ${statusB.bg}`}
                      >
                        <span className={`w-1.5 h-1.5 rounded-full ${statusB.dot}`} />
                        {statusB.label}
                      </span>

                      {/* Severity Badge */}
                      <span
                        className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-[11px] font-medium uppercase tracking-wider border ${severityClass}`}
                      >
                        {inc.severity}
                      </span>

                      {/* Started At */}
                      <span className="inline-flex items-center gap-1 text-[11px] text-[var(--color-text-tertiary)]">
                        <Clock className="w-3 h-3" />
                        {formatTimestamp(inc.started_at)}
                      </span>
                    </div>

                    <h2 className="text-sm sm:text-base font-bold text-[var(--color-text-primary)] leading-snug pt-1">
                      {inc.title}
                    </h2>
                  </div>

                  {/* Confidence Pill */}
                  <div
                    className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-xl text-xs font-medium border shrink-0 ${confB.bg}`}
                    title="Deterministic RCA Confidence Score"
                  >
                    <Sparkles className="w-3.5 h-3.5 shrink-0" />
                    <span className="font-bold font-mono">{(inc.confidence * 100).toFixed(0)}%</span>
                    <span>&middot;</span>
                    <span className="text-[11px]">{confB.label}</span>
                  </div>
                </div>

                {/* Bottom Row: Root Cause & Affected Services */}
                <div className="flex flex-wrap items-center justify-between gap-3 pt-1 border-t border-[var(--border)]/60 text-xs">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-[var(--color-text-tertiary)] flex items-center gap-1">
                      <Server className="w-3.5 h-3.5" /> Root cause:
                    </span>
                    <span className="font-mono font-semibold px-2 py-0.5 rounded bg-[var(--background)] border border-[var(--border)] text-[var(--color-text-primary)]">
                      {inc.root_cause_service}
                    </span>
                  </div>

                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-[var(--color-text-tertiary)] flex items-center gap-1 text-[11px]">
                      <Layers className="w-3 h-3" /> Affected:
                    </span>
                    {inc.affected_services.map((svc) => (
                      <span
                        key={svc}
                        className="font-mono text-[11px] px-1.5 py-0.5 rounded bg-[var(--surface-raised)] border border-[var(--border)] text-[var(--color-text-secondary)]"
                      >
                        {svc}
                      </span>
                    ))}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Pagination Controls */}
      {!isLoading && !error && incidents.length > 0 && (
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-3 rounded-2xl border border-[var(--border)] bg-[var(--surface)] text-xs text-[var(--color-text-secondary)]">
          <div>
            Showing <strong className="text-[var(--color-text-primary)]">{startIndex + 1}</strong> to{" "}
            <strong className="text-[var(--color-text-primary)]">
              {Math.min(startIndex + itemsPerPage, incidents.length)}
            </strong>{" "}
            of <strong className="text-[var(--color-text-primary)]">{incidents.length}</strong> incidents
          </div>

          <div className="flex items-center gap-2">
            <span className="text-[11px] text-[var(--color-text-tertiary)]">
              Page {validPage} of {totalPages}
            </span>
            <button
              onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
              disabled={validPage <= 1}
              className="p-1.5 rounded-lg border border-[var(--border)] bg-[var(--surface-raised)] hover:bg-[var(--surface)] disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
              aria-label="Previous page"
            >
              <ChevronLeft className="w-4 h-4" />
            </button>
            <button
              onClick={() => setCurrentPage((p) => Math.min(totalPages, p + 1))}
              disabled={validPage >= totalPages}
              className="p-1.5 rounded-lg border border-[var(--border)] bg-[var(--surface-raised)] hover:bg-[var(--surface)] disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
              aria-label="Next page"
            >
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

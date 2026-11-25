"use client";

import React, { useState, useEffect, useMemo } from "react";
import {
  Search,
  Filter,
  RefreshCw,
  ChevronRight,
  ChevronDown,
  ArrowRight,
  Clock,
  Layers,
  AlertCircle,
  FileText,
} from "lucide-react";
import { api } from "@/lib/api-client";
import { LogItem } from "@/types/api";

interface LogsExplorerProps {
  initialTraceId?: string;
  onNavigateToTrace?: (traceId: string, timeRange?: string) => void;
}

export function LogsExplorer({ initialTraceId, onNavigateToTrace }: LogsExplorerProps) {
  const [logs, setLogs] = useState<LogItem[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Filters
  const [service, setService] = useState<string>("");
  const [severity, setSeverity] = useState<string>("");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [traceId, setTraceId] = useState<string>(initialTraceId || "");
  const [timeRange, setTimeRange] = useState<string>("1h");
  const [cursor, setCursor] = useState<string | undefined>(undefined);
  const [nextCursor, setNextCursor] = useState<string | null>(null);

  // Expanded rows
  const [expandedLogIds, setExpandedLogIds] = useState<Set<number>>(new Set());

  const fetchLogs = async (useCursor?: string) => {
    setIsLoading(true);
    setError(null);
    try {
      const res = await api.telemetry.getLogs({
        service: service || undefined,
        severity: severity || undefined,
        query: searchQuery || undefined,
        trace_id: traceId || undefined,
        time_range: timeRange,
        cursor: useCursor,
        limit: 50,
      });
      setLogs(res.logs || []);
      setNextCursor(res.next_cursor || null);
    } catch (err: any) {
      setError(err.detail || err.message || "Failed to load telemetry logs");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchLogs();
  }, [service, severity, timeRange]);

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    fetchLogs();
  };

  const toggleExpand = (idx: number) => {
    setExpandedLogIds((prev) => {
      const next = new Set(prev);
      if (next.has(idx)) {
        next.delete(idx);
      } else {
        next.add(idx);
      }
      return next;
    });
  };

  const getSeverityBadgeClass = (sev: string) => {
    const s = sev.toUpperCase();
    if (s.includes("ERR") || s.includes("FATAL") || s.includes("CRIT")) {
      return "bg-rose-500/10 text-rose-800 dark:text-rose-300 border-rose-500/20";
    }
    if (s.includes("WARN")) {
      return "bg-amber-500/10 text-amber-800 dark:text-amber-300 border-amber-500/20";
    }
    if (s.includes("INFO")) {
      return "bg-emerald-500/10 text-emerald-800 dark:text-emerald-300 border-emerald-500/20";
    }
    return "bg-slate-500/10 text-slate-800 dark:text-slate-300 border-slate-500/20";
  };

  return (
    <div className="space-y-4" role="region" aria-label="Logs Explorer">
      {/* Header and Filter Toolbar */}
      <div className="p-4 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-3">
        <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3">
          <div>
            <h1 className="text-base font-semibold text-[var(--color-text-primary)]">
              Structured Logs Explorer
            </h1>
            <p className="text-xs text-[var(--color-text-secondary)]">
              Query real-time ClickHouse application logs with full-text search and trace correlation
            </p>
          </div>
          <button
            onClick={() => fetchLogs()}
            aria-label="Refresh logs"
            className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] hover:bg-[var(--surface)] text-[var(--color-text-secondary)] transition-colors"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
            <span>Refresh</span>
          </button>
        </div>

        {/* Search & Filter Controls */}
        <form onSubmit={handleSearchSubmit} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 pt-1">
          {/* Search Query */}
          <div className="relative lg:col-span-2">
            <Search className="absolute left-3 top-2.5 w-4 h-4 text-[var(--color-text-tertiary)]" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search log messages or attributes..."
              aria-label="Search logs"
              className="w-full pl-9 pr-3 py-1.5 text-xs rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] text-[var(--color-text-primary)] placeholder-[var(--color-text-tertiary)] focus:outline-hidden focus:border-[var(--accent)]"
            />
          </div>

          {/* Service Filter */}
          <div>
            <input
              type="text"
              value={service}
              onChange={(e) => setService(e.target.value)}
              placeholder="Filter service..."
              aria-label="Filter by service name"
              className="w-full px-3 py-1.5 text-xs rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] text-[var(--color-text-primary)] placeholder-[var(--color-text-tertiary)] focus:outline-hidden focus:border-[var(--accent)]"
            />
          </div>

          {/* Severity Dropdown */}
          <div>
            <select
              value={severity}
              onChange={(e) => setSeverity(e.target.value)}
              aria-label="Filter by severity"
              className="w-full px-3 py-1.5 text-xs rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] text-[var(--color-text-primary)] focus:outline-hidden focus:border-[var(--accent)]"
            >
              <option value="">All Severities</option>
              <option value="ERROR">ERROR</option>
              <option value="WARN">WARN</option>
              <option value="INFO">INFO</option>
              <option value="DEBUG">DEBUG</option>
            </select>
          </div>

          {/* Time Range */}
          <div>
            <select
              value={timeRange}
              onChange={(e) => setTimeRange(e.target.value)}
              aria-label="Select log time window"
              className="w-full px-3 py-1.5 text-xs rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] text-[var(--color-text-primary)] focus:outline-hidden focus:border-[var(--accent)]"
            >
              <option value="1h">Last 1 hour</option>
              <option value="6h">Last 6 hours</option>
              <option value="24h">Last 24 hours</option>
              <option value="7d">Last 7 days</option>
            </select>
          </div>
        </form>

        {traceId && (
          <div className="flex items-center gap-2 pt-1 text-xs">
            <span className="text-[var(--color-text-tertiary)]">Filtered by Trace ID:</span>
            <code className="px-2 py-0.5 rounded font-mono bg-[var(--surface-raised)] text-[var(--accent)]">
              {traceId}
            </code>
            <button
              onClick={() => {
                setTraceId("");
                fetchLogs();
              }}
              className="text-[11px] text-[var(--color-text-secondary)] hover:text-rose-500 underline"
            >
              Clear trace filter
            </button>
          </div>
        )}
      </div>

      {/* Error state */}
      {error && (
        <div
          role="alert"
          className="p-4 rounded-2xl border border-rose-500/20 bg-rose-500/10 text-xs text-rose-800 dark:text-rose-300 flex items-start gap-2.5"
        >
          <AlertCircle className="w-4 h-4 text-rose-500 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <span className="font-medium">{error}</span>
            <p className="text-[11px] font-semibold text-rose-900 dark:text-rose-200">
              Query limit hit: please narrow the time range or add specific filters to reduce data volume.
            </p>
          </div>
        </div>
      )}

      {/* Logs Table / List */}
      <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] overflow-hidden">
        {isLoading && logs.length === 0 ? (
          <div className="p-12 text-center space-y-2">
            <div className="w-6 h-6 border-2 border-[var(--border)] border-t-[var(--accent)] rounded-full animate-spin mx-auto" />
            <p className="text-xs text-[var(--color-text-secondary)]">Querying ClickHouse logs...</p>
          </div>
        ) : logs.length === 0 ? (
          <div className="p-12 text-center space-y-2">
            <FileText className="w-8 h-8 text-[var(--color-text-tertiary)] mx-auto" />
            <h3 className="text-sm font-semibold text-[var(--color-text-primary)]">No logs match query</h3>
            <p className="text-xs text-[var(--color-text-secondary)]">
              Try adjusting the time range, severity filter, or search term.
            </p>
          </div>
        ) : (
          <div className="divide-y divide-[var(--border)] font-mono text-xs">
            {logs.map((log, idx) => {
              const isExpanded = expandedLogIds.has(idx);
              const dateStr = log.timestamp ? new Date(log.timestamp).toLocaleTimeString() : "";

              return (
                <div key={idx} className="hover:bg-[var(--surface-raised)]/40 transition-colors">
                  <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between p-3 gap-2">
                    <div className="flex items-start sm:items-center gap-2.5 flex-1 min-w-0">
                      <button
                        onClick={() => toggleExpand(idx)}
                        aria-expanded={isExpanded}
                        aria-label={isExpanded ? "Collapse log details" : "Expand log details"}
                        className="p-1 text-[var(--color-text-tertiary)] hover:text-[var(--color-text-primary)] rounded transition-colors shrink-0"
                      >
                        {isExpanded ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
                      </button>

                      {/* Timestamp */}
                      <span className="text-[11px] text-[var(--color-text-secondary)] whitespace-nowrap">
                        {dateStr || log.timestamp}
                      </span>

                      {/* Severity Badge */}
                      <span
                        className={`px-1.5 py-0.5 text-[10px] font-semibold uppercase rounded border ${getSeverityBadgeClass(
                          log.severity_text || "INFO"
                        )}`}
                      >
                        {log.severity_text || "INFO"}
                      </span>

                      {/* Service Name */}
                      <span className="px-2 py-0.5 text-[11px] rounded bg-[var(--surface-raised)] text-[var(--color-text-primary)] font-semibold shrink-0">
                        {log.service_name}
                      </span>

                      {/* Plain Text Body Message (Zero HTML injection) */}
                      <span
                        onClick={() => toggleExpand(idx)}
                        className="text-xs text-[var(--color-text-primary)] truncate font-sans cursor-pointer hover:underline"
                      >
                        {log.body}
                      </span>
                    </div>

                    {/* Trace jump button */}
                    {log.trace_id && onNavigateToTrace && (
                      <button
                        onClick={() => onNavigateToTrace(log.trace_id!, timeRange)}
                        aria-label={`Jump to trace ${log.trace_id}`}
                        className="flex items-center gap-1 px-2 py-1 text-[11px] font-sans font-medium rounded-lg border border-[var(--border)] hover:bg-[var(--surface-raised)] text-[var(--accent)] shrink-0 transition-colors"
                      >
                        <span>Trace</span>
                        <ArrowRight className="w-3 h-3" />
                      </button>
                    )}
                  </div>

                  {/* Expanded Structured JSON Viewer */}
                  {isExpanded && (
                    <div className="p-4 bg-[var(--surface-raised)]/60 border-t border-[var(--border)] space-y-3 font-mono text-[11px]">
                      <div>
                        <div className="text-[10px] uppercase font-semibold text-[var(--color-text-tertiary)] mb-1">
                          Full Message
                        </div>
                        <div className="p-2.5 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-[var(--color-text-primary)] font-sans whitespace-pre-wrap">
                          {log.body}
                        </div>
                      </div>

                      {log.trace_id && (
                        <div className="flex items-center gap-4 text-xs font-sans">
                          <div>
                            <span className="text-[var(--color-text-tertiary)] mr-1">Trace ID:</span>
                            <code className="text-[var(--accent)] font-mono">{log.trace_id}</code>
                          </div>
                          {log.span_id && (
                            <div>
                              <span className="text-[var(--color-text-tertiary)] mr-1">Span ID:</span>
                              <code className="text-[var(--color-text-secondary)] font-mono">{log.span_id}</code>
                            </div>
                          )}
                        </div>
                      )}

                      {/* Attributes JSON */}
                      {Object.keys(log.attributes || {}).length > 0 && (
                        <div>
                          <div className="text-[10px] uppercase font-semibold text-[var(--color-text-tertiary)] mb-1">
                            Attributes
                          </div>
                          <pre className="p-3 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-[var(--color-text-primary)] overflow-x-auto text-[11px]">
                            {JSON.stringify(log.attributes, null, 2)}
                          </pre>
                        </div>
                      )}

                      {/* Resources JSON */}
                      {Object.keys(log.resources || {}).length > 0 && (
                        <div>
                          <div className="text-[10px] uppercase font-semibold text-[var(--color-text-tertiary)] mb-1">
                            Resources
                          </div>
                          <pre className="p-3 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-[var(--color-text-secondary)] overflow-x-auto text-[11px]">
                            {JSON.stringify(log.resources, null, 2)}
                          </pre>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}

        {/* Pagination Toolbar */}
        {nextCursor && (
          <div className="p-3 border-t border-[var(--border)] bg-[var(--surface)] flex justify-end">
            <button
              onClick={() => fetchLogs(nextCursor)}
              className="px-3 py-1.5 text-xs font-semibold rounded-xl bg-[var(--color-text-primary)] text-[var(--background)] hover:opacity-90 transition-opacity"
            >
              Load Next Page
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

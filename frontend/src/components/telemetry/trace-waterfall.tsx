"use client";

import React, { useState, useEffect } from "react";
import {
  Search,
  RefreshCw,
  GitCommit,
  Clock,
  Layers,
  AlertCircle,
  ChevronRight,
  ChevronDown,
  ArrowRight,
  FileText,
} from "lucide-react";
import { api } from "@/lib/api-client";
import { TraceDetailResponse, SpanItem } from "@/types/api";

interface TraceWaterfallProps {
  initialTraceId?: string;
  initialTimeRange?: string;
  onNavigateToLogs?: (traceId: string, service?: string) => void;
}

export function TraceWaterfall({ initialTraceId, initialTimeRange, onNavigateToLogs }: TraceWaterfallProps) {
  const [traceIdInput, setTraceIdInput] = useState<string>(initialTraceId || "");
  const [timeRange, setTimeRange] = useState<string>(initialTimeRange || "7d");
  const [traceData, setTraceData] = useState<TraceDetailResponse | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [expandedSpanIds, setExpandedSpanIds] = useState<Set<string>>(new Set());

  const fetchTrace = async (tid: string, tr: string = timeRange) => {
    if (!tid.trim()) return;
    setIsLoading(true);
    setError(null);
    try {
      const res = await api.telemetry.getTrace(tid.trim(), { time_range: tr });
      setTraceData(res);
      // Auto-expand top level
      const topIds = new Set<string>();
      (res.spans || []).forEach((s) => topIds.add(s.span_id));
      setExpandedSpanIds(topIds);
    } catch (err: any) {
      setError(err.detail || err.message || "Failed to fetch trace waterfall");
      setTraceData(null);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (initialTraceId) {
      setTraceIdInput(initialTraceId);
      const effectiveTr = initialTimeRange || timeRange;
      if (initialTimeRange) setTimeRange(initialTimeRange);
      fetchTrace(initialTraceId, effectiveTr);
    }
  }, [initialTraceId, initialTimeRange]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    fetchTrace(traceIdInput, timeRange);
  };

  const toggleSpan = (spanId: string) => {
    setExpandedSpanIds((prev) => {
      const next = new Set(prev);
      if (next.has(spanId)) {
        next.delete(spanId);
      } else {
        next.add(spanId);
      }
      return next;
    });
  };

  // Render a span and its recursive children in the waterfall
  const renderSpanRow = (span: SpanItem, depth: number = 0, totalDurationMs: number) => {
    const isExpanded = expandedSpanIds.has(span.span_id);
    const hasChildren = span.children && span.children.length > 0;
    const isError = span.status_code === "ERROR" || span.status_code === "2";
    const widthPct = Math.max(3, Math.min(100, (span.duration_ms / (totalDurationMs || 1)) * 100));

    return (
      <div key={span.span_id} className="border-b border-[var(--border)] last:border-b-0">
        <div
          className={`flex items-center justify-between p-3 gap-3 hover:bg-[var(--surface-raised)]/50 transition-colors ${
            isError ? "bg-rose-500/5" : ""
          }`}
          style={{ paddingLeft: `${Math.max(12, depth * 24 + 12)}px` }}
        >
          {/* Left: Span name, service badge, status */}
          <div className="flex items-center gap-2 flex-1 min-w-0">
            {hasChildren ? (
              <button
                onClick={() => toggleSpan(span.span_id)}
                aria-expanded={isExpanded}
                aria-label={isExpanded ? `Collapse span ${span.span_name}` : `Expand span ${span.span_name}`}
                className="p-1 text-[var(--color-text-tertiary)] hover:text-[var(--color-text-primary)] rounded shrink-0 transition-colors"
              >
                {isExpanded ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
              </button>
            ) : (
              <div className="w-5 h-5 flex items-center justify-center shrink-0">
                <div className="w-1.5 h-1.5 rounded-full bg-[var(--color-text-tertiary)]" />
              </div>
            )}

            {/* Service Boundary Badge */}
            <span className="px-2 py-0.5 text-[11px] font-semibold rounded bg-[var(--surface-raised)] text-[var(--color-text-primary)] border border-[var(--border)] shrink-0">
              {span.service_name}
            </span>

            {/* Span Kind */}
            <span className="text-[10px] uppercase font-mono px-1 rounded bg-[var(--surface)] text-[var(--color-text-tertiary)] border border-[var(--border)]">
              {span.span_kind}
            </span>

            {/* Span Name (plain text) */}
            <span
              onClick={() => hasChildren && toggleSpan(span.span_id)}
              className={`text-xs font-medium text-[var(--color-text-primary)] truncate ${hasChildren ? "cursor-pointer hover:underline" : ""}`}
            >
              {span.span_name}
            </span>

            {/* Error badge */}
            {isError && (
              <span className="px-1.5 py-0.5 text-[10px] font-semibold uppercase rounded bg-rose-500/10 text-rose-800 dark:text-rose-300 border border-rose-500/20 shrink-0">
                FAILED
              </span>
            )}
          </div>

          {/* Right: Duration bar & Actions */}
          <div className="flex items-center gap-3 shrink-0 w-64 justify-end">
            {/* Visual execution duration bar */}
            <div className="flex items-center gap-2 flex-1">
              <div className="h-2 rounded-full bg-[var(--surface-raised)] flex-1 overflow-hidden">
                <div
                  className={`h-full rounded-full ${
                    isError ? "bg-rose-500" : "bg-[var(--accent)]"
                  }`}
                  style={{ width: `${widthPct}%` }}
                />
              </div>
              <span className="text-xs font-mono text-[var(--color-text-secondary)] whitespace-nowrap w-16 text-right">
                {span.duration_ms.toFixed(1)} ms
              </span>
            </div>

            {/* Jump to logs */}
            {onNavigateToLogs && (
              <button
                onClick={(e) => {
                  e.stopPropagation();
                  onNavigateToLogs(traceData?.trace_id || "", span.service_name);
                }}
                aria-label={`Jump to logs for ${span.service_name}`}
                className="flex items-center gap-1 px-2 py-1 text-[11px] rounded-lg border border-[var(--border)] hover:bg-[var(--surface-raised)] text-[var(--color-text-secondary)] hover:text-[var(--color-text-primary)] transition-colors"
              >
                <FileText className="w-3 h-3" />
                <span>Logs</span>
              </button>
            )}
          </div>
        </div>

        {/* Expanded details */}
        {isExpanded && (
          <div
            className="p-3 bg-[var(--surface-raised)]/30 border-t border-[var(--border)] text-xs font-mono space-y-2"
            style={{ paddingLeft: `${Math.max(24, depth * 24 + 24)}px` }}
          >
            <div className="flex flex-wrap gap-4 text-[11px]">
              <div>
                <span className="text-[var(--color-text-tertiary)] mr-1">Span ID:</span>
                <code className="text-[var(--color-text-primary)]">{span.span_id}</code>
              </div>
              {span.parent_span_id && (
                <div>
                  <span className="text-[var(--color-text-tertiary)] mr-1">Parent:</span>
                  <code className="text-[var(--color-text-secondary)]">{span.parent_span_id}</code>
                </div>
              )}
              <div>
                <span className="text-[var(--color-text-tertiary)] mr-1">Status Code:</span>
                <span className={isError ? "text-rose-500 font-bold" : "text-emerald-500 font-bold"}>
                  {span.status_code}
                </span>
              </div>
            </div>

            {span.status_message && (
              <div className="p-2 rounded bg-rose-500/10 border border-rose-500/20 text-rose-800 dark:text-rose-300 font-sans text-xs">
                {span.status_message}
              </div>
            )}

            {Object.keys(span.attributes || {}).length > 0 && (
              <div>
                <span className="text-[10px] uppercase font-semibold text-[var(--color-text-tertiary)]">
                  Span Attributes
                </span>
                <pre className="mt-1 p-2 rounded bg-[var(--surface)] border border-[var(--border)] overflow-x-auto text-[11px] text-[var(--color-text-primary)]">
                  {JSON.stringify(span.attributes, null, 2)}
                </pre>
              </div>
            )}
          </div>
        )}

        {/* Child Spans */}
        {isExpanded &&
          hasChildren &&
          span.children?.map((child) => renderSpanRow(child, depth + 1, totalDurationMs))}
      </div>
    );
  };

  return (
    <div className="space-y-4" role="region" aria-label="Trace Waterfall Explorer">
      {/* Search Header */}
      <div className="p-4 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-3">
        <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3">
          <div>
            <h1 className="text-base font-semibold text-[var(--color-text-primary)]">
              Distributed Trace Waterfall
            </h1>
            <p className="text-xs text-[var(--color-text-secondary)]">
              Inspect end-to-end execution trees, service boundaries, RPC latencies, and failed spans
            </p>
          </div>
        </div>

        {/* Search Input and Time Hint */}
        <form onSubmit={handleSubmit} className="flex flex-wrap gap-2">
          <div className="relative flex-1 min-w-[240px]">
            <Search className="absolute left-3 top-2.5 w-4 h-4 text-[var(--color-text-tertiary)]" />
            <input
              type="text"
              value={traceIdInput}
              onChange={(e) => setTraceIdInput(e.target.value)}
              placeholder="Enter Trace ID (32 hex characters)..."
              aria-label="Trace ID search input"
              className="w-full pl-9 pr-3 py-1.5 text-xs rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] text-[var(--color-text-primary)] placeholder-[var(--color-text-tertiary)] focus:outline-hidden focus:border-[var(--accent)] font-mono"
            />
          </div>
          <select
            value={timeRange}
            onChange={(e) => {
              setTimeRange(e.target.value);
              if (traceIdInput) fetchTrace(traceIdInput, e.target.value);
            }}
            aria-label="Filter by time range"
            className="text-xs px-2.5 py-1.5 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] text-[var(--color-text-primary)] focus:outline-hidden"
          >
            <option value="1h">Last 1 hour</option>
            <option value="6h">Last 6 hours</option>
            <option value="24h">Last 24 hours</option>
            <option value="7d">Last 7 days</option>
          </select>
          <button
            type="submit"
            className="px-4 py-1.5 text-xs font-semibold rounded-xl bg-[var(--color-text-primary)] text-[var(--background)] hover:opacity-90 transition-opacity"
          >
            Load Trace
          </button>
        </form>
      </div>

      {/* Error display */}
      {error && (
        <div
          role="alert"
          className="p-4 rounded-2xl border border-rose-500/20 bg-rose-500/10 text-xs text-rose-800 dark:text-rose-300 flex items-start gap-2.5"
        >
          <AlertCircle className="w-4 h-4 text-rose-500 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <span className="font-medium">{error}</span>
            <p className="text-[11px] font-semibold text-rose-900 dark:text-rose-200">
              Query limit hit: please narrow the time range to reduce the query scan volume.
            </p>
          </div>
        </div>
      )}

      {/* Trace Overview Header & Waterfall */}
      {isLoading ? (
        <div className="p-12 text-center rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-2">
          <div className="w-6 h-6 border-2 border-[var(--border)] border-t-[var(--accent)] rounded-full animate-spin mx-auto" />
          <p className="text-xs text-[var(--color-text-secondary)]">Assembling trace span hierarchy...</p>
        </div>
      ) : traceData && traceData.span_count > 0 ? (
        <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] overflow-hidden space-y-0">
          {/* Summary bar */}
          <div className="flex flex-wrap items-center justify-between p-4 bg-[var(--surface-raised)] border-b border-[var(--border)] text-xs gap-3">
            <div className="flex items-center gap-4">
              <div>
                <span className="text-[var(--color-text-tertiary)] block text-[10px] uppercase font-semibold">
                  Root Service
                </span>
                <span className="font-semibold text-[var(--color-text-primary)]">
                  {traceData.root_service}
                </span>
              </div>
              <div>
                <span className="text-[var(--color-text-tertiary)] block text-[10px] uppercase font-semibold">
                  Total Duration
                </span>
                <span className="font-mono text-[var(--color-text-primary)]">
                  {traceData.duration_ms.toFixed(2)} ms
                </span>
              </div>
              <div>
                <span className="text-[var(--color-text-tertiary)] block text-[10px] uppercase font-semibold">
                  Span Count
                </span>
                <span className="font-mono text-[var(--color-text-primary)]">
                  {traceData.span_count} spans
                </span>
              </div>
            </div>

            <div className="flex items-center gap-2">
              <button
                onClick={() => {
                  const allIds = new Set<string>();
                  const collect = (spans: SpanItem[]) => {
                    spans.forEach((s) => {
                      allIds.add(s.span_id);
                      if (s.children) collect(s.children);
                    });
                  };
                  collect(traceData.spans || []);
                  setExpandedSpanIds(allIds);
                }}
                className="px-2 py-1 text-[11px] font-medium rounded-lg border border-[var(--border)] bg-[var(--surface)] hover:bg-[var(--surface-raised)] text-[var(--color-text-secondary)] transition-colors"
              >
                Expand All
              </button>
              <button
                onClick={() => setExpandedSpanIds(new Set())}
                className="px-2 py-1 text-[11px] font-medium rounded-lg border border-[var(--border)] bg-[var(--surface)] hover:bg-[var(--surface-raised)] text-[var(--color-text-secondary)] transition-colors"
              >
                Collapse All
              </button>
            </div>
          </div>

          {/* Span Tree */}
          <div className="divide-y divide-[var(--border)]">
            {(traceData.spans || []).map((rootSpan) =>
              renderSpanRow(rootSpan, 0, traceData.duration_ms)
            )}
          </div>
        </div>
      ) : traceData && traceData.span_count === 0 ? (
        <div className="p-12 text-center rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-2">
          <Layers className="w-8 h-8 text-[var(--color-text-tertiary)] mx-auto" />
          <h3 className="text-sm font-semibold text-[var(--color-text-primary)]">No spans found for trace</h3>
          <p className="text-xs text-[var(--color-text-secondary)]">
            Verify the trace ID or confirm that spans have been ingested in ClickHouse within the last 7 days.
          </p>
        </div>
      ) : (
        <div className="p-12 text-center rounded-2xl border border-dashed border-[var(--border)] bg-[var(--surface)] space-y-2">
          <GitCommit className="w-8 h-8 text-[var(--color-text-tertiary)] mx-auto" />
          <h3 className="text-sm font-semibold text-[var(--color-text-primary)]">No Trace Loaded</h3>
          <p className="text-xs text-[var(--color-text-secondary)]">
            Enter a trace identifier above or click &quot;Trace&quot; on any log row to inspect its execution tree.
          </p>
        </div>
      )}
    </div>
  );
}

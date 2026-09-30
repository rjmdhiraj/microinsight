"use client";

import React, { useState } from "react";
import { FileText, Copy, Check, ExternalLink, Hash, ArrowUpRight } from "lucide-react";

export interface SupportingLogItem {
  timestamp: string;
  severity: string;
  service: string;
  trace_id: string;
  message: string;
}

interface SupportingLogsProps {
  logs: (SupportingLogItem | Record<string, string>)[];
  traceIds: string[];
}

export function SupportingLogs({ logs, traceIds }: SupportingLogsProps) {
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const copyToClipboard = (text: string) => {
    navigator.clipboard?.writeText(text);
    setCopiedId(text);
    setTimeout(() => setCopiedId(null), 2000);
  };

  return (
    <div className="space-y-4">
      {/* Relevant Traces Section */}
      <div className="p-5 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-3">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Hash className="w-4 h-4 text-[var(--accent)]" />
            <h2 className="text-sm font-semibold tracking-tight text-[var(--color-text-primary)]">
              Correlated Trace Spans
            </h2>
          </div>
          <span className="text-xs text-[var(--color-text-secondary)]">
            {traceIds.length} exemplar traces identified
          </span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
          {traceIds.map((tid) => (
            <div
              key={tid}
              className="flex items-center justify-between p-2.5 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] group hover:border-[var(--accent)]/50 transition-colors"
            >
              <div className="flex items-center gap-2 overflow-hidden">
                <span className="w-2 h-2 rounded-full bg-rose-500 shrink-0" />
                <span className="font-mono text-xs text-[var(--color-text-primary)] truncate">
                  {tid}
                </span>
              </div>
              <button
                onClick={() => copyToClipboard(tid)}
                title="Copy trace ID"
                className="p-1 rounded text-[var(--color-text-tertiary)] hover:text-[var(--color-text-primary)] hover:bg-[var(--surface)] transition-colors shrink-0"
              >
                {copiedId === tid ? (
                  <Check className="w-3.5 h-3.5 text-emerald-500" />
                ) : (
                  <Copy className="w-3.5 h-3.5" />
                )}
              </button>
            </div>
          ))}
        </div>
      </div>

      {/* Supporting Logs Viewer */}
      <div className="p-5 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-3">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <FileText className="w-4 h-4 text-[var(--accent)]" />
            <h2 className="text-sm font-semibold tracking-tight text-[var(--color-text-primary)]">
              Supporting Telemetry Logs
            </h2>
          </div>
          <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-[var(--surface-raised)] border border-[var(--border)] text-[var(--color-text-secondary)]">
            Correlated clickhouse_logs: {logs.length} exemplars
          </span>
        </div>

        <div className="space-y-2 font-mono text-xs">
          {logs.map((log, idx) => (
            <div
              key={idx}
              className="p-3.5 rounded-xl border border-[var(--border)] bg-[var(--background)] space-y-2 hover:border-[var(--accent)]/40 transition-colors"
            >
              {/* Log Metadata Row */}
              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                <div className="flex items-center gap-2">
                  <span className="px-1.5 py-0.5 rounded font-bold bg-rose-500/15 text-rose-500 border border-rose-500/30">
                    {log.severity}
                  </span>
                  <span className="text-[var(--color-text-primary)] font-semibold">
                    {log.service}
                  </span>
                  <span className="text-[var(--color-text-tertiary)]">
                    {new Date(log.timestamp).toISOString().slice(11, 23)} UTC
                  </span>
                </div>

                <div className="flex items-center gap-1 text-[var(--color-text-tertiary)]">
                  <span>trace:</span>
                  <span className="text-[var(--accent)] hover:underline cursor-pointer" onClick={() => copyToClipboard(log.trace_id)}>
                    {log.trace_id.slice(0, 14)}…
                  </span>
                  <button
                    onClick={() => copyToClipboard(log.trace_id)}
                    className="p-0.5 hover:text-[var(--color-text-primary)]"
                  >
                    {copiedId === log.trace_id ? (
                      <Check className="w-3 h-3 text-emerald-500" />
                    ) : (
                      <Copy className="w-3 h-3" />
                    )}
                  </button>
                </div>
              </div>

              {/* Log Message Content */}
              <div className="text-[var(--color-text-primary)] leading-relaxed break-words bg-[var(--surface)] p-2 rounded-lg border border-[var(--border)]">
                {log.message}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

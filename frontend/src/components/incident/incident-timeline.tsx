"use client";

import React, { useState, useEffect, useCallback } from "react";
import {
  Clock,
  AlertTriangle,
  ShieldAlert,
  ArrowDown,
  Activity,
  Sparkles,
  CheckCircle2,
  User,
  RotateCcw,
  RefreshCw,
  GitCommit,
} from "lucide-react";
import { api, ApiError } from "@/lib/api-client";
import { IncidentEventItem } from "@/types/api";

interface IncidentTimelineProps {
  incidentId: string;
  refreshTrigger?: number;
}

export function IncidentTimeline({ incidentId, refreshTrigger }: IncidentTimelineProps) {
  const [events, setEvents] = useState<IncidentEventItem[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetchTimeline = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const res = await api.incidents.timeline(incidentId);
      setEvents(res.events || []);
    } catch (err: any) {
      setError(err instanceof ApiError ? err.detail : "Failed to load timeline events.");
    } finally {
      setIsLoading(false);
    }
  }, [incidentId]);

  useEffect(() => {
    fetchTimeline();
  }, [fetchTimeline, refreshTrigger]);

  const getEventBadge = (eventType: string) => {
    switch (eventType) {
      case "created":
        return {
          bg: "bg-rose-500/10 text-rose-600 dark:text-rose-400 border-rose-500/25",
          dot: "bg-rose-500",
          icon: <ShieldAlert className="w-3.5 h-3.5 text-rose-500" />,
        };
      case "acknowledged":
        return {
          bg: "bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/25",
          dot: "bg-amber-500",
          icon: <Activity className="w-3.5 h-3.5 text-amber-500" />,
        };
      case "resolved":
      case "auto_resolved":
        return {
          bg: "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/25",
          dot: "bg-emerald-500",
          icon: <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500" />,
        };
      case "reopened":
        return {
          bg: "bg-purple-500/10 text-purple-600 dark:text-purple-400 border-purple-500/25",
          dot: "bg-purple-500",
          icon: <RotateCcw className="w-3.5 h-3.5 text-purple-500" />,
        };
      case "assigned":
      case "unassigned":
        return {
          bg: "bg-blue-500/10 text-blue-600 dark:text-blue-400 border-blue-500/25",
          dot: "bg-blue-500",
          icon: <User className="w-3.5 h-3.5 text-blue-500" />,
        };
      case "comment":
      default:
        return {
          bg: "bg-zinc-500/10 text-zinc-600 dark:text-zinc-400 border-zinc-500/25",
          dot: "bg-zinc-500",
          icon: <GitCommit className="w-3.5 h-3.5 text-[var(--accent)]" />,
        };
    }
  };

  return (
    <div className="p-5 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-4">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Clock className="w-4 h-4 text-[var(--accent)]" />
          <h2 className="text-sm font-semibold tracking-tight text-[var(--color-text-primary)]">
            Incident Progression & Audit Timeline
          </h2>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-xs text-[var(--color-text-secondary)]">
            {events.length} chronological events
          </span>
          <button
            onClick={() => fetchTimeline()}
            disabled={isLoading}
            className="p-1 rounded-lg border border-[var(--border)] bg-[var(--surface-raised)] hover:bg-[var(--surface)] text-[var(--color-text-secondary)] transition-colors disabled:opacity-50"
            aria-label="Refresh timeline"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
          </button>
        </div>
      </div>

      {error && (
        <div role="alert" className="p-3 rounded-xl bg-rose-500/10 text-rose-600 text-xs">
          {error}
        </div>
      )}

      {isLoading && (
        <div className="space-y-3 animate-pulse">
          {[1, 2, 3].map((i) => (
            <div key={i} className="h-14 rounded-xl bg-[var(--surface-raised)]" />
          ))}
        </div>
      )}

      {!isLoading && events.length === 0 && (
        <div className="p-8 text-center text-xs text-[var(--color-text-secondary)] border border-dashed border-[var(--border)] rounded-xl">
          No audit timeline events recorded for this incident yet.
        </div>
      )}

      {/* Vertical Stepper Timeline */}
      {!isLoading && events.length > 0 && (
        <div className="relative pl-6 sm:pl-8 space-y-4 before:absolute before:left-3 sm:before:left-4 before:top-2 before:bottom-2 before:w-0.5 before:bg-[var(--border)]">
          {events.map((evt) => {
            const visuals = getEventBadge(evt.event_type);

            return (
              <div key={evt.id} className="relative group">
                {/* Timeline Node Dot */}
                <div
                  className={`absolute -left-6 sm:-left-8 top-1.5 w-3 h-3 rounded-full ${visuals.dot} ring-4 ring-[var(--surface)] transition-transform group-hover:scale-125`}
                />

                <div className="p-3.5 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] space-y-1.5 transition-all hover:border-[var(--accent)]/50">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-xs font-bold text-[var(--accent)]">
                        {evt.created_at ? new Date(evt.created_at).toUTCString() : "Just now"}
                      </span>
                      <span
                        className={`text-[11px] font-mono px-2 py-0.5 rounded border font-semibold flex items-center gap-1 ${visuals.bg}`}
                      >
                        {visuals.icon}
                        {evt.event_type}
                      </span>
                    </div>

                    <span className="text-[11px] text-[var(--color-text-tertiary)] flex items-center gap-1">
                      <User className="w-3 h-3" />
                      {typeof evt.actor_email === "string" && evt.actor_email ? (
                        <span className="font-semibold text-[var(--color-text-secondary)]">
                          {evt.actor_email}
                        </span>
                      ) : (
                        <span>System Engine</span>
                      )}
                    </span>
                  </div>

                  {/* Description: rendered strictly as plain text */}
                  <p className="text-xs text-[var(--color-text-primary)] font-medium leading-relaxed">
                    {(evt.data?.description as string) || (evt.data?.message as string) || evt.event_type}
                  </p>

                  {/* Contextual payload attributes if present */}
                  {evt.data && Object.keys(evt.data).length > 0 && (
                    <div
                      tabIndex={0}
                      role="region"
                      aria-label="Event payload details"
                      className="font-mono text-[10px] text-[var(--color-text-secondary)] bg-[var(--background)] p-1.5 rounded border border-[var(--border)] overflow-x-auto focus:outline-none focus:ring-1 focus:ring-[var(--accent)]"
                    >
                      {JSON.stringify(evt.data)}
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

"use client";

import React from "react";
import { Clock, AlertTriangle, ShieldAlert, ArrowDown, Activity, Sparkles, CheckCircle2 } from "lucide-react";

interface TimelineEvent {
  time: string;
  service: string;
  type: "anomaly" | "log" | "cascade" | "diagnosis";
  title: string;
  detail: string;
  severity: "critical" | "warning" | "info";
}

export function IncidentTimeline() {
  const events: TimelineEvent[] = [
    {
      time: "12:21:00 UTC",
      service: "payment-service",
      type: "anomaly",
      title: "Earliest Latency Onset Spike",
      detail: "p95 latency jumped from baseline 145ms to 850ms (+5.8x MAD). Earliest affected service in cluster.",
      severity: "critical",
    },
    {
      time: "12:22:00 UTC",
      service: "payment-service",
      type: "anomaly",
      title: "Error Rate Surge",
      detail: "Error rate escalated to 18.5% (+8.2x MAD). Connection acquisition timeouts on checkout-db.",
      severity: "critical",
    },
    {
      time: "12:22:30 UTC",
      service: "payment-service",
      type: "log",
      title: "asyncpg Connection Pool Exhaustion",
      detail: "412 ERROR logs: PoolTimeoutError (unable to acquire connection in 5.0s, pool_size=20, active=20, waiters=14).",
      severity: "critical",
    },
    {
      time: "12:23:00 UTC",
      service: "order-service",
      type: "cascade",
      title: "Upstream Caller Cascading Delay",
      detail: "order-service latency reached 280ms (+3.4x MAD). HTTP 502 errors received from /v1/charge.",
      severity: "warning",
    },
    {
      time: "12:24:00 UTC",
      service: "api-gateway",
      type: "cascade",
      title: "Gateway Degradation & Circuit Breaking",
      detail: "api-gateway error rate reached 4.8% (+3.1x MAD) as checkout requests began timing out at the boundary.",
      severity: "warning",
    },
    {
      time: "12:24:15 UTC",
      service: "MicroInsight Engine",
      type: "diagnosis",
      title: "Root Cause Synthesized (94% Confidence)",
      detail: "Callee-first topological walk identified payment-service as deepest anomalous callee with earliest onset ΔB < 0.",
      severity: "info",
    },
  ];

  return (
    <div className="p-5 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-4">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Clock className="w-4 h-4 text-[var(--accent)]" />
          <h2 className="text-sm font-semibold tracking-tight text-[var(--color-text-primary)]">
            Incident Progression & Cascading Timeline
          </h2>
        </div>
        <span className="text-xs text-[var(--color-text-secondary)]">
          Total Duration: <strong className="text-[var(--color-text-primary)] font-mono">24m 15s</strong>
        </span>
      </div>

      {/* Vertical Stepper Timeline */}
      <div className="relative pl-6 sm:pl-8 space-y-4 before:absolute before:left-3 sm:before:left-4 before:top-2 before:bottom-2 before:w-0.5 before:bg-[var(--border)]">
        {events.map((evt, idx) => {
          let dotColor = "bg-rose-500 ring-rose-500/20";
          if (evt.severity === "warning") dotColor = "bg-amber-500 ring-amber-500/20";
          if (evt.severity === "info") dotColor = "bg-[var(--accent)] ring-[var(--accent)]/20";

          return (
            <div key={idx} className="relative group">
              {/* Timeline Node Dot */}
              <div
                className={`absolute -left-6 sm:-left-8 top-1.5 w-3 h-3 rounded-full ${dotColor} ring-4 transition-transform group-hover:scale-125`}
              />

              <div className="p-3.5 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] space-y-1.5 transition-all hover:border-[var(--accent)]/50">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-xs font-bold text-[var(--accent)]">{evt.time}</span>
                    <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-[var(--surface)] text-[var(--color-text-primary)] border border-[var(--border)] font-semibold">
                      {evt.service}
                    </span>
                  </div>
                  <span className="text-[11px] uppercase tracking-wider text-[var(--color-text-tertiary)] font-semibold">
                    {evt.type}
                  </span>
                </div>

                <div className="text-sm font-bold text-[var(--color-text-primary)]">
                  {evt.title}
                </div>
                <p className="text-xs text-[var(--color-text-secondary)] leading-relaxed">
                  {evt.detail}
                </p>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

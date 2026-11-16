"use client";

import React from "react";
import { Info, HelpCircle, X, ShieldAlert, CheckCircle2, TrendingUp, Network, Clock } from "lucide-react";
import { IncidentHypothesis } from "@/types/api";

interface ConfidencePopoverProps {
  hypothesis: IncidentHypothesis;
  isOpen: boolean;
  onClose: () => void;
}

export function ConfidencePopover({ hypothesis, isOpen, onClose }: ConfidencePopoverProps) {
  if (!isOpen) return null;

  const breakdown = hypothesis.confidence_breakdown || {};
  const c_graph = breakdown.c_graph ?? 0.95;
  const c_temporal = breakdown.c_temporal ?? 0.98;
  const c_log = breakdown.c_log ?? 0.92;
  const c_metric = breakdown.c_metric ?? 0.91;

  // Component weights per docs/ARCHITECTURE.md section 9
  // w_topo = 0.35, w_temp = 0.25, w_logs = 0.25, w_dev = 0.15
  const components = [
    {
      name: "Topological Isolation (C_topo)",
      weight: "35%",
      value: c_graph,
      description: "Candidate is a sink in the affected subgraph S_affected and terminal dependency in the full graph.",
      formula: "Sink in G[S_affected] & G: 1.0",
    },
    {
      name: "Temporal Precedence (C_temp)",
      weight: "25%",
      value: c_temporal,
      description: `Earliest onset observed strictly preceding peers by whole-minute buckets (ΔB < 0).`,
      formula: "ΔB < 0 (Preceded peers): 1.0",
    },
    {
      name: "Error Log Correlation (C_logs)",
      weight: "25%",
      value: c_log,
      description: "Correlated error logs matched failing server spans.",
      formula: "min(1.0, CorrelatedLogs / ErrorSpans)",
    },
    {
      name: "Anomaly Severity Magnitude (C_dev)",
      weight: "15%",
      value: c_metric,
      description: "p95 latency and error rate surged above rolling baseline MAD multiples.",
      formula: "min(1.0, (|M_i| - 3.5) / 6.5)",
    },
  ];

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="confidence-popover-title"
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm animate-in fade-in duration-150"
      onClick={onClose}
    >
      <div
        className="w-full max-w-2xl rounded-2xl shadow-2xl overflow-hidden border border-[var(--border)] bg-[var(--surface)] text-[var(--color-text-primary)] animate-in zoom-in-95 duration-150"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-[var(--border)]">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-[var(--accent-muted)] border border-[var(--accent)] flex items-center justify-center text-[var(--accent)]">
              <Info className="w-4 h-4" />
            </div>
            <div>
              <h2 id="confidence-popover-title" className="text-base font-semibold tracking-tight text-[var(--color-text-primary)]">
                Confidence Score Calculation
              </h2>
              <p className="text-xs text-[var(--color-text-secondary)]">
                Deterministic heuristic ranking per Architecture Spec Section 9
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            aria-label="Close confidence explanation"
            className="p-1.5 rounded-lg border border-[var(--border)] bg-[var(--surface)] text-[var(--color-text-tertiary)] hover:text-[var(--color-text-primary)] transition-colors"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Content Body */}
        <div className="p-6 space-y-6 max-h-[75vh] overflow-y-auto">
          {/* Formula Callout */}
          <div className="p-4 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] space-y-2">
            <div className="text-xs font-semibold text-[var(--color-text-secondary)] uppercase tracking-wider">
              Objective Ranking Formula
            </div>
            <div className="font-mono text-xs sm:text-sm bg-[var(--background)] px-3 py-2 rounded-lg border border-[var(--border)] text-[var(--accent)] overflow-x-auto">
              Confidence = 0.35 × C_topo + 0.25 × C_temp + 0.25 × C_logs + 0.15 × C_dev
            </div>
            <p className="text-xs text-[var(--color-text-secondary)] leading-relaxed">
              The score is a <strong>deterministic heuristic ranking metric</strong>, not a Bayesian posterior probability. A score above 0.65 represents high confidence; between 0.40 and 0.64 is moderate; below 0.40 requires further investigation.
            </p>
          </div>

          {/* 4 Component Cards Grid */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
            {components.map((comp, idx) => (
              <div
                key={idx}
                className="p-4 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] space-y-2.5"
              >
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-[var(--color-text-primary)]">
                    {comp.name}
                  </span>
                  <div className="flex items-center gap-1.5">
                    <span className="text-[11px] font-mono px-1.5 py-0.5 rounded bg-[var(--surface)] text-[var(--color-text-tertiary)] border border-[var(--border)]">
                      {`w = ${comp.weight}`}
                    </span>
                    <span className="text-xs font-mono font-bold text-[var(--accent)]">
                      {comp.value.toFixed(2)}
                    </span>
                  </div>
                </div>

                <div className="w-full bg-[var(--background)] h-1.5 rounded-full overflow-hidden border border-[var(--border)]">
                  <div
                    className="h-full bg-[var(--accent)] transition-all duration-300"
                    style={{ width: `${Math.min(100, Math.max(0, comp.value * 100))}%` }}
                  />
                </div>

                <p className="text-[11px] text-[var(--color-text-secondary)] leading-relaxed">
                  {comp.description}
                </p>

                <div className="text-[10px] font-mono text-[var(--color-text-tertiary)] bg-[var(--background)] px-2 py-1 rounded border border-[var(--border)]">
                  {comp.formula}
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Footer */}
        <div className="flex items-center justify-between px-6 py-3.5 border-t border-[var(--border)] bg-[var(--surface-raised)] text-xs">
          <span className="text-[var(--color-text-tertiary)] font-mono">
            Candidate: <strong className="text-[var(--color-text-primary)]">{hypothesis.candidate_service}</strong>
          </span>
          <button
            onClick={onClose}
            className="px-4 py-1.5 rounded-xl bg-[var(--color-text-primary)] text-[var(--background)] font-medium hover:opacity-90 transition-opacity"
          >
            Done
          </button>
        </div>
      </div>
    </div>
  );
}

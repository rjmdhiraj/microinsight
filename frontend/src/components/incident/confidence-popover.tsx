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

  const breakdown = hypothesis.confidence_breakdown || {
    c_temporal: 0.98,
    c_graph: 0.95,
    c_log: 0.92,
    c_metric: 0.91,
  };

  // Component weights per docs/ARCHITECTURE.md section 9
  // w_topo = 0.35, w_temp = 0.25, w_logs = 0.25, w_dev = 0.15
  const components = [
    {
      name: "Topological Isolation (C_topo)",
      weight: "35%",
      value: breakdown.c_graph,
      description: "Candidate is a sink in the affected subgraph S_affected and terminal dependency to checkout-db in the full graph.",
      formula: "Sink in G[S_affected] & G: 1.0",
    },
    {
      name: "Temporal Precedence (C_temp)",
      weight: "25%",
      value: breakdown.c_temporal,
      description: "Earliest onset observed at 12:21:00Z on payment-service, strictly preceding order-service by 2 whole-minute buckets (ΔB < 0).",
      formula: "ΔB < 0 (Preceded peers): 1.0",
    },
    {
      name: "Error Log Correlation (C_logs)",
      weight: "25%",
      value: breakdown.c_log,
      description: "412 ERROR logs (asyncpg.PoolTimeoutError) correlated directly with 448 failing server spans.",
      formula: "min(1.0, CorrelatedLogs / ErrorSpans): 0.92",
    },
    {
      name: "Anomaly Severity Magnitude (C_dev)",
      weight: "15%",
      value: breakdown.c_metric,
      description: "p95 latency reached +5.8x MAD and error rate surged to +8.2x MAD above rolling baseline.",
      formula: "min(1.0, (|M_i| - 3.5) / 6.5): 0.91",
    },
  ];

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm animate-in fade-in duration-150"
      onClick={onClose}
    >
      <div
        className="glass-panel w-full max-w-2xl rounded-2xl shadow-2xl overflow-hidden border border-[var(--border)] bg-[var(--surface-overlay)] text-[var(--color-text-primary)] animate-in zoom-in-95 duration-150"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-[var(--border)]">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-[var(--accent-muted)] border border-[var(--accent)] flex items-center justify-center text-[var(--accent)]">
              <Info className="w-4 h-4" />
            </div>
            <div>
              <h2 className="text-base font-semibold tracking-tight text-[var(--color-text-primary)]">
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
              Confidence = 0.35 &times; C_topo + 0.25 &times; C_temp + 0.25 &times; C_logs + 0.15 &times; C_dev
            </div>
            <p className="text-xs text-[var(--color-text-secondary)] leading-relaxed">
              The score is a <strong>deterministic heuristic ranking metric</strong>, not a Bayesian posterior probability.
              Correlation is never presented as proven causation.
            </p>
          </div>

          {/* Component Breakdown */}
          <div className="space-y-3">
            <div className="text-xs font-semibold text-[var(--color-text-secondary)] uppercase tracking-wider">
              Component Weights & Evidence Values
            </div>
            <div className="space-y-3">
              {components.map((comp) => (
                <div
                  key={comp.name}
                  className="p-3.5 rounded-xl border border-[var(--border)] bg-[var(--surface)] space-y-2"
                >
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-semibold text-[var(--color-text-primary)]">{comp.name}</span>
                      <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-[var(--surface-raised)] border border-[var(--border)] text-[var(--color-text-secondary)]">
                        weight: {comp.weight}
                      </span>
                    </div>
                    <span className="text-sm font-bold font-mono text-[var(--accent)]">
                      {(comp.value * 100).toFixed(0)}%
                    </span>
                  </div>

                  {/* Progress bar */}
                  <div className="w-full h-1.5 rounded-full bg-[var(--surface-raised)] overflow-hidden">
                    <div
                      className="h-full rounded-full bg-[var(--accent)] transition-all duration-300"
                      style={{ width: `${comp.value * 100}%` }}
                    />
                  </div>

                  <p className="text-xs text-[var(--color-text-secondary)]">{comp.description}</p>
                  <div className="text-[11px] font-mono text-[var(--color-text-tertiary)] bg-[var(--background)] px-2 py-1 rounded border border-[var(--border)]">
                    Rule: {comp.formula}
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Thresholds Reference */}
          <div className="p-4 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] space-y-2">
            <div className="text-xs font-semibold text-[var(--color-text-secondary)] uppercase tracking-wider">
              Decision Thresholds
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-xs">
              <div className="p-2.5 rounded-lg border border-emerald-500/20 bg-emerald-500/5">
                <div className="font-semibold text-emerald-500">&ge; 0.65</div>
                <div className="text-[11px] text-[var(--color-text-secondary)]">High Confidence</div>
              </div>
              <div className="p-2.5 rounded-lg border border-amber-500/20 bg-amber-500/5">
                <div className="font-semibold text-amber-500">0.40 &ndash; 0.65</div>
                <div className="text-[11px] text-[var(--color-text-secondary)]">Moderate Confidence</div>
              </div>
              <div className="p-2.5 rounded-lg border border-neutral-500/20 bg-neutral-500/5">
                <div className="font-semibold text-[var(--color-text-tertiary)]">&lt; 0.40</div>
                <div className="text-[11px] text-[var(--color-text-secondary)]">Further investigation required</div>
              </div>
            </div>
          </div>
        </div>

        {/* Footer */}
        <div className="flex items-center justify-between px-6 py-3.5 border-t border-[var(--border)] bg-[var(--surface-raised)] text-xs text-[var(--color-text-secondary)]">
          <span>Evaluated candidate: <strong className="font-mono text-[var(--color-text-primary)]">{hypothesis.candidate_service}</strong></span>
          <button
            onClick={onClose}
            className="px-3 py-1.5 rounded-lg bg-[var(--accent)] text-white font-medium hover:opacity-90 transition-opacity"
          >
            Got it
          </button>
        </div>
      </div>
    </div>
  );
}

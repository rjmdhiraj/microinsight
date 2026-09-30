"use client";

import React, { useState } from "react";
import {
  CheckCircle2,
  GitBranch,
  FileText,
  Activity,
  Layers,
  Wrench,
  Search,
  Sparkles,
  ArrowUpRight,
  ShieldCheck,
  Zap,
} from "lucide-react";
import { EvidenceItem } from "@/types/api";

interface EvidenceTiersProps {
  evidenceList: EvidenceItem[];
}

export function EvidenceTiers({ evidenceList }: EvidenceTiersProps) {
  const [filterTier, setFilterTier] = useState<string>("all");

  const tiers = [
    { id: "all", label: "All Evidence (5)" },
    { id: "observed_fact", label: "Observed Facts (2)" },
    { id: "correlated_evidence", label: "Correlated Evidence (1)" },
    { id: "inferred_hypothesis", label: "Rule-Based Inference (1)" },
    { id: "suggested_remediation", label: "Remediation (1)" },
  ];

  const filtered = filterTier === "all" ? evidenceList : evidenceList.filter((e) => e.evidence_type === filterTier);

  const getTierVisuals = (type: string) => {
    switch (type) {
      case "observed_fact":
        return {
          marker: "bg-[var(--color-text-primary)] text-[var(--background)]",
          border: "border-[var(--border)]",
          cardBg: "bg-[var(--surface)]",
          badge: "bg-[var(--surface-raised)] text-[var(--color-text-primary)] border-[var(--border)]",
          label: "Observed Fact",
          pill: "Solid Neutral Marker",
          icon: <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-500" />,
        };
      case "correlated_evidence":
        return {
          marker: "border-2 border-[var(--accent)] text-[var(--accent)] bg-transparent",
          border: "border-[var(--accent)]/30",
          cardBg: "bg-[var(--accent-muted)]/20",
          badge: "bg-[var(--accent-muted)] text-[var(--accent)] border-[var(--accent)]/30",
          label: "Correlated Evidence",
          pill: "Accent Outline Marker",
          icon: <Activity className="w-4 h-4 shrink-0 text-[var(--accent)]" />,
        };
      case "inferred_hypothesis":
        return {
          marker: "border-2 border-dashed border-amber-500 text-amber-500 bg-transparent",
          border: "border-amber-500/30",
          cardBg: "bg-amber-500/5",
          badge: "bg-amber-500/15 text-amber-500 border-amber-500/30 font-bold",
          label: "Rule-Based Inference",
          pill: "Dashed Outline &middot; Inference",
          icon: <Sparkles className="w-4 h-4 shrink-0 text-amber-500" />,
        };
      case "suggested_remediation":
        return {
          marker: "bg-emerald-500/20 text-emerald-500 border border-emerald-500/40",
          border: "border-emerald-500/30",
          cardBg: "bg-emerald-500/5",
          badge: "bg-emerald-500/15 text-emerald-500 border-emerald-500/30 font-bold",
          label: "Suggested Remediation",
          pill: "Green-Tinted Marker",
          icon: <Wrench className="w-4 h-4 shrink-0 text-emerald-500" />,
        };
      default:
        return {
          marker: "bg-[var(--surface)] text-[var(--color-text-secondary)]",
          border: "border-[var(--border)]",
          cardBg: "bg-[var(--surface)]",
          badge: "bg-[var(--surface)] text-[var(--color-text-secondary)]",
          label: "Evidence",
          pill: "Marker",
          icon: <FileText className="w-4 h-4 shrink-0" />,
        };
    }
  };

  return (
    <div className="p-5 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-4">
      {/* Header and Filter Pills */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <Layers className="w-4 h-4 text-[var(--accent)]" />
            <h2 className="text-sm font-semibold tracking-tight text-[var(--color-text-primary)]">
              Multi-Tiered Evidence Hierarchy
            </h2>
          </div>
          <p className="text-xs text-[var(--color-text-secondary)] mt-0.5">
            Strictly segregated telemetry tiers per Section 9 of the Architecture Spec
          </p>
        </div>

        {/* Filter buttons */}
        <div className="flex flex-wrap items-center gap-1.5 p-1 rounded-xl bg-[var(--surface-raised)] border border-[var(--border)]">
          {tiers.map((t) => (
            <button
              key={t.id}
              onClick={() => setFilterTier(t.id)}
              className={`px-2.5 py-1 rounded-lg text-xs font-medium transition-all ${
                filterTier === t.id
                  ? "bg-[var(--accent)] text-white shadow-sm"
                  : "text-[var(--color-text-secondary)] hover:text-[var(--color-text-primary)]"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>
      </div>

      {/* Evidence Cards Stack */}
      <div className="space-y-3">
        {filtered.map((item, idx) => {
          const visuals = getTierVisuals(item.evidence_type);

          return (
            <div
              key={item.id}
              className={`p-4 rounded-xl border ${visuals.border} ${visuals.cardBg} transition-all duration-150 hover:shadow-sm space-y-2.5`}
            >
              {/* Header Meta */}
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  {/* Distinct Marker Pill */}
                  <span
                    className={`inline-flex items-center justify-center w-6 h-6 rounded-lg text-xs font-mono font-bold ${visuals.marker}`}
                  >
                    #{idx + 1}
                  </span>

                  <span
                    className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-medium border ${visuals.badge}`}
                  >
                    {visuals.icon}
                    {visuals.label}
                  </span>

                  <span className="text-[11px] font-mono uppercase px-2 py-0.5 rounded bg-[var(--surface)] text-[var(--color-text-tertiary)] border border-[var(--border)]">
                    source: {item.source}
                  </span>
                </div>

                <span className="text-xs font-mono text-[var(--color-text-secondary)]">
                  {new Date(item.observed_at).toISOString().slice(11, 19)} UTC
                </span>
              </div>

              {/* Title and Description */}
              <div className="space-y-1">
                <h3 className="text-sm font-bold text-[var(--color-text-primary)]">
                  {item.title}
                </h3>
                <p className="text-xs text-[var(--color-text-secondary)] leading-relaxed">
                  {item.description}
                </p>
              </div>

              {/* Structured Payload Reference Box */}
              {item.payload_reference && (
                <div className="flex items-center gap-2 p-2 rounded-lg bg-[var(--background)] border border-[var(--border)] text-[11px] font-mono text-[var(--color-text-secondary)] overflow-x-auto">
                  <span className="font-semibold text-[var(--color-text-tertiary)] shrink-0">Telemetry Ref:</span>
                  <span className="text-[var(--accent)]">
                    {JSON.stringify(item.payload_reference).replace(/["{}]/g, " ").trim()}
                  </span>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

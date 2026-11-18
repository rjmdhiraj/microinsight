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
  evidenceCounts?: Record<string, number> | null;
}

export function EvidenceTiers({ evidenceList, evidenceCounts }: EvidenceTiersProps) {
  const [filterTier, setFilterTier] = useState<string>("all");

  // Calculate counts per tier
  const tierCounts: Record<string, number> = {
    all: evidenceList.length,
    observed_fact: 0,
    correlated_evidence: 0,
    inferred_hypothesis: 0,
    suggested_remediation: 0,
  };

  evidenceList.forEach((e) => {
    if (tierCounts[e.evidence_type] !== undefined) {
      tierCounts[e.evidence_type]++;
    }
  });

  const tiers = [
    { id: "all", label: `All Evidence (${tierCounts.all})` },
    { id: "observed_fact", label: `Observed Facts (${tierCounts.observed_fact})` },
    { id: "correlated_evidence", label: `Correlated Evidence (${tierCounts.correlated_evidence})` },
    { id: "inferred_hypothesis", label: `Rule-Based Inference (${tierCounts.inferred_hypothesis})` },
    { id: "suggested_remediation", label: `Remediation (${tierCounts.suggested_remediation})` },
  ];

  const filtered =
    filterTier === "all"
      ? evidenceList
      : evidenceList.filter((e) => e.evidence_type === filterTier);

  // Stored counts calculation from backend evidence_counts
  // backend provides: total_observed, total_stored, {etype}_total, {etype}_stored
  const totalObserved = evidenceCounts?.total_observed ?? evidenceList.length;
  const totalStored = evidenceCounts?.total_stored ?? evidenceList.length;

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
          badge: "bg-amber-500/15 text-amber-600 dark:text-amber-400 border-amber-500/30 font-bold",
          label: "Rule-Based Inference",
          pill: "Dashed Outline &middot; Inference",
          icon: <Sparkles className="w-4 h-4 shrink-0 text-amber-500" />,
        };
      case "suggested_remediation":
        return {
          marker: "bg-emerald-500/20 text-emerald-600 dark:text-emerald-400 border border-emerald-500/40",
          border: "border-emerald-500/30",
          cardBg: "bg-emerald-500/5",
          badge: "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 border-emerald-500/30 font-bold",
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

  const isDeploymentCorrelation = (item: EvidenceItem): boolean => {
    const src = (item.source || "").toLowerCase();
    const title = (item.title || "").toLowerCase();
    const desc = (item.description || "").toLowerCase();
    const pref = JSON.stringify(item.payload_reference || {}).toLowerCase();
    return (
      src.includes("deployment") ||
      title.includes("deployment") ||
      title.includes("deploy") ||
      desc.includes("deployment") ||
      desc.includes("deploy") ||
      pref.includes("correlated_not_proven")
    );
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

        {/* Stored Counts Header Badge */}
        <div className="text-xs font-mono px-3 py-1.5 rounded-xl bg-[var(--surface-raised)] border border-[var(--border)] text-[var(--color-text-secondary)]">
          Showing <strong className="text-[var(--color-text-primary)]">{filtered.length}</strong> of{" "}
          <strong className="text-[var(--color-text-primary)]">{totalObserved}</strong> stored items
        </div>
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

      {/* Evidence Cards Stack */}
      <div className="space-y-3">
        {filtered.length === 0 ? (
          <div className="p-8 text-center text-xs text-[var(--color-text-secondary)] border border-dashed border-[var(--border)] rounded-xl">
            No evidence items in this tier.
          </div>
        ) : (
          filtered.map((item, idx) => {
            const visuals = getTierVisuals(item.evidence_type);
            const isDeploy = isDeploymentCorrelation(item);

            return (
              <div
                key={item.id}
                className={`p-4 rounded-xl border ${visuals.border} ${visuals.cardBg} transition-all duration-150 hover:shadow-sm space-y-2.5`}
              >
                {/* Header Meta */}
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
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

                    {/* Prominent Deployment Correlation Badge */}
                    {isDeploy && (
                      <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-cyan-500/10 text-cyan-600 dark:text-cyan-400 border border-cyan-500/25">
                        correlated, not proven
                      </span>
                    )}
                  </div>

                  <span className="text-xs font-mono text-[var(--color-text-secondary)]">
                    {item.observed_at ? new Date(item.observed_at).toUTCString() : ""}
                  </span>
                </div>

                {/* Title and Description: Rendered strictly as plain text */}
                <div className="space-y-1">
                  <h3 className="text-sm font-bold text-[var(--color-text-primary)]">
                    {item.title}
                  </h3>
                  <p className="text-xs text-[var(--color-text-secondary)] leading-relaxed">
                    {item.description}
                  </p>
                </div>

                {/* Structured Payload Reference Box: Rendered as plain text */}
                {item.payload_reference && Object.keys(item.payload_reference).length > 0 && (
                  <div
                    tabIndex={0}
                    role="region"
                    aria-label="Telemetry reference payload"
                    className="flex items-center gap-2 p-2 rounded-lg bg-[var(--background)] border border-[var(--border)] text-[11px] font-mono text-[var(--color-text-secondary)] overflow-x-auto focus:outline-none focus:ring-1 focus:ring-[var(--accent)]"
                  >
                    <span className="font-semibold text-[var(--color-text-secondary)] shrink-0">
                      Telemetry Ref:
                    </span>
                    <span className="text-[var(--accent)]">
                      {JSON.stringify(item.payload_reference).replace(/["{}]/g, " ").trim()}
                    </span>
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}

"use client";

import React, { useState } from "react";
import {
  AlertTriangle,
  Clock,
  CheckCircle2,
  HelpCircle,
  ShieldAlert,
  ArrowRight,
  Share2,
  Sparkles,
  Server,
  Layers,
} from "lucide-react";
import { IncidentDetailResponse } from "@/types/api";
import { ConfidencePopover } from "./confidence-popover";

interface IncidentHeaderProps {
  incident: IncidentDetailResponse;
}

export function IncidentHeader({ incident }: IncidentHeaderProps) {
  const [showConfidenceModal, setShowConfidenceModal] = useState(false);

  const getSeverityBadge = (severity: string) => {
    switch (severity.toLowerCase()) {
      case "critical":
        return {
          bg: "bg-rose-500/10 border-rose-500/20 text-rose-500",
          dot: "bg-rose-500",
          label: "Critical Severity",
        };
      case "major":
      case "warning":
        return {
          bg: "bg-amber-500/10 border-amber-500/20 text-amber-500",
          dot: "bg-amber-500",
          label: "Major Severity",
        };
      default:
        return {
          bg: "bg-blue-500/10 border-blue-500/20 text-blue-500",
          dot: "bg-blue-500",
          label: "Minor Severity",
        };
    }
  };

  const getConfidenceBadge = (confidence: number) => {
    if (confidence >= 0.65) {
      return {
        bg: "bg-emerald-500/10 border-emerald-500/30 text-emerald-500",
        label: "High Confidence",
      };
    } else if (confidence >= 0.4) {
      return {
        bg: "bg-amber-500/10 border-amber-500/30 text-amber-500",
        label: "Moderate Confidence",
      };
    } else {
      return {
        bg: "bg-neutral-500/10 border-neutral-500/30 text-[var(--color-text-secondary)]",
        label: "Further investigation required",
      };
    }
  };

  const severityBadge = getSeverityBadge(incident.severity);
  const confidenceBadge = getConfidenceBadge(incident.confidence);

  return (
    <div className="space-y-4">
      {/* Top Banner Card */}
      <div className="p-6 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-4 shadow-sm">
        {/* Status / Severity / Time Metadata Row */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2.5">
            {/* Status Pill */}
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold uppercase tracking-wider bg-rose-500/15 text-rose-500 border border-rose-500/25">
              <span className="w-2 h-2 rounded-full bg-rose-500 animate-pulse" />
              {incident.status}
            </span>

            {/* Severity Pill */}
            <span
              className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-medium border ${severityBadge.bg}`}
            >
              <span className={`w-1.5 h-1.5 rounded-full ${severityBadge.dot}`} />
              {severityBadge.label}
            </span>

            {/* Started At Timestamp */}
            <span className="inline-flex items-center gap-1.5 text-xs text-[var(--color-text-secondary)]">
              <Clock className="w-3.5 h-3.5 text-[var(--color-text-tertiary)]" />
              Started: <span className="font-mono">{new Date(incident.started_at).toLocaleTimeString()} UTC</span> (24 mins ago)
            </span>
          </div>

          {/* Interactive Confidence Badge */}
          <button
            onClick={() => setShowConfidenceModal(true)}
            className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-xl border text-xs font-medium transition-all hover:scale-105 active:scale-95 ${confidenceBadge.bg}`}
            title="Click to view full mathematical derivation and evidence components"
          >
            <Sparkles className="w-3.5 h-3.5 shrink-0" />
            <span className="font-bold font-mono">{(incident.confidence * 100).toFixed(0)}%</span>
            <span>&middot;</span>
            <span>{confidenceBadge.label}</span>
            <HelpCircle className="w-3.5 h-3.5 opacity-70 ml-0.5" />
          </button>
        </div>

        {/* Title & Root Cause Statement */}
        <div className="space-y-2">
          <h1 className="text-xl sm:text-2xl font-bold tracking-tight text-[var(--color-text-primary)]">
            {incident.title}
          </h1>
          <p className="text-sm text-[var(--color-text-secondary)] leading-relaxed max-w-4xl">
            {incident.hypothesis.explanation}
          </p>
        </div>

        {/* RCA Conclusion Callout Banner */}
        <div className="p-4 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] flex flex-col md:flex-row items-start md:items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-rose-500/10 border border-rose-500/20 flex items-center justify-center text-rose-500 shrink-0">
              <ShieldAlert className="w-5 h-5" />
            </div>
            <div>
              <div className="text-xs uppercase font-semibold tracking-wider text-[var(--color-text-tertiary)]">
                Probable Root Cause Candidate
              </div>
              <div className="flex items-center gap-2 text-base font-bold text-[var(--color-text-primary)]">
                <span className="font-mono">{incident.root_cause_service}</span>
                <span className="text-xs font-normal px-2 py-0.5 rounded bg-[var(--surface)] text-[var(--color-text-secondary)] border border-[var(--border)]">
                  Deepest Anomalous Callee
                </span>
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="text-[var(--color-text-tertiary)] font-medium">Affected Chain:</span>
            {incident.affected_services.map((svc, i) => (
              <React.Fragment key={svc}>
                <span
                  className={`px-2.5 py-1 rounded-lg border font-mono ${
                    svc === incident.root_cause_service
                      ? "bg-rose-500/15 border-rose-500/30 text-rose-500 font-bold"
                      : "bg-[var(--surface)] border-[var(--border)] text-[var(--color-text-secondary)]"
                  }`}
                >
                  {svc}
                </span>
                {i < incident.affected_services.length - 1 && (
                  <ArrowRight className="w-3.5 h-3.5 text-[var(--color-text-tertiary)] shrink-0" />
                )}
              </React.Fragment>
            ))}
          </div>
        </div>
      </div>

      {/* Confidence Breakdown Modal Popover */}
      <ConfidencePopover
        hypothesis={incident.hypothesis}
        isOpen={showConfidenceModal}
        onClose={() => setShowConfidenceModal(false)}
      />
    </div>
  );
}

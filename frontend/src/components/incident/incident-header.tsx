"use client";

import React, { useState } from "react";
import {
  AlertTriangle,
  Clock,
  CheckCircle2,
  HelpCircle,
  ShieldAlert,
  ArrowRight,
  Sparkles,
  Server,
  Layers,
  UserCheck,
  RotateCcw,
  Check,
  User,
} from "lucide-react";
import {
  IncidentDetailResponse,
  IncidentStatus,
  IncidentSeverity,
  OrgMemberItem,
} from "@/types/api";
import { ConfidencePopover } from "./confidence-popover";

interface IncidentHeaderProps {
  incident: IncidentDetailResponse;
  members?: OrgMemberItem[];
  onStatusChange?: (newStatus: IncidentStatus) => Promise<void>;
  onAssigneeChange?: (newAssigneeId: string | null) => Promise<void>;
  actionError?: string | null;
}

export function IncidentHeader({
  incident,
  members = [],
  onStatusChange,
  onAssigneeChange,
  actionError,
}: IncidentHeaderProps) {
  const [showConfidenceModal, setShowConfidenceModal] = useState(false);
  const [isUpdatingStatus, setIsUpdatingStatus] = useState(false);
  const [isUpdatingAssignee, setIsUpdatingAssignee] = useState(false);

  const getSeverityBadge = (severity: IncidentSeverity | string) => {
    switch (severity.toLowerCase()) {
      case "critical":
      case "p1":
        return {
          bg: "bg-rose-500/10 border-rose-500/20 text-rose-800 dark:text-rose-400",
          dot: "bg-rose-500",
          label: "Critical Severity",
        };
      case "high":
      case "major":
      case "p2":
        return {
          bg: "bg-amber-500/10 border-amber-500/20 text-amber-800 dark:text-amber-400",
          dot: "bg-amber-500",
          label: "Major Severity",
        };
      case "medium":
      case "p3":
        return {
          bg: "bg-sky-500/10 border-sky-500/20 text-sky-700 dark:text-sky-400",
          dot: "bg-sky-500",
          label: "Medium Severity",
        };
      case "low":
      case "minor":
      case "p4":
      default:
        return {
          bg: "bg-blue-500/10 border-blue-500/20 text-blue-700 dark:text-blue-400",
          dot: "bg-blue-500",
          label: `${severity.charAt(0).toUpperCase() + severity.slice(1)} Severity`,
        };
    }
  };

  const getConfidenceBadge = (confidence: number) => {
    if (confidence >= 0.65) {
      return {
        bg: "bg-emerald-500/10 border-emerald-500/30 text-emerald-800 dark:text-emerald-400",
        label: "High Confidence",
      };
    } else if (confidence >= 0.4) {
      return {
        bg: "bg-amber-500/10 border-amber-500/30 text-amber-800 dark:text-amber-400",
        label: "Moderate Confidence",
      };
    } else {
      return {
        bg: "bg-neutral-500/10 border-neutral-500/30 text-[var(--color-text-secondary)]",
        label: "Further investigation required",
      };
    }
  };

  const getStatusBadge = (status?: IncidentStatus | string) => {
    switch (status) {
      case "open":
        return {
          bg: "bg-rose-500/10 text-rose-800 dark:text-rose-400 border-rose-500/25",
          dot: "bg-rose-500 animate-pulse",
          label: "Open",
        };
      case "acknowledged":
        return {
          bg: "bg-amber-500/10 text-amber-800 dark:text-amber-400 border-amber-500/25",
          dot: "bg-amber-500",
          label: "Acknowledged",
        };
      case "resolved":
        return {
          bg: "bg-emerald-500/10 text-emerald-800 dark:text-emerald-400 border-emerald-500/25",
          dot: "bg-emerald-500",
          label: "Resolved",
        };
      default:
        return {
          bg: "bg-zinc-500/15 text-zinc-600 dark:text-zinc-400 border-zinc-500/25",
          dot: "bg-zinc-500",
          label: status || "Open",
        };
    }
  };

  const handleStatusClick = async (newStatus: IncidentStatus) => {
    if (!onStatusChange) return;
    setIsUpdatingStatus(true);
    try {
      await onStatusChange(newStatus);
    } finally {
      setIsUpdatingStatus(false);
    }
  };

  const handleAssigneeSelect = async (e: React.ChangeEvent<HTMLSelectElement>) => {
    if (!onAssigneeChange) return;
    const val = e.target.value;
    setIsUpdatingAssignee(true);
    try {
      await onAssigneeChange(val === "" ? null : val);
    } finally {
      setIsUpdatingAssignee(false);
    }
  };

  const severityStr = String(incident.severity || "minor");
  const severityBadge = getSeverityBadge(severityStr);
  const confidenceBadge = getConfidenceBadge(incident.confidence);
  const statusBadge = getStatusBadge(String(incident.status || "open"));
  const isLowConfidence = incident.confidence < 0.40;

  return (
    <div className="space-y-4">
      {/* 409 Conflict or Mutation Error Banner */}
      {actionError && (
        <div
          role="alert"
          className="p-4 rounded-xl border border-rose-500/30 bg-rose-500/10 text-rose-600 dark:text-rose-400 text-xs flex items-center gap-2.5 animate-in fade-in"
        >
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span className="font-semibold">{actionError}</span>
        </div>
      )}

      {/* Prominent Low Confidence / Further Investigation Required Banner */}
      {isLowConfidence && (
        <div
          role="alert"
          className="p-4 rounded-xl border border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-400 text-xs flex items-start sm:items-center gap-3 animate-in fade-in shadow-sm"
        >
          <AlertTriangle className="w-5 h-5 shrink-0 text-amber-600 dark:text-amber-400 mt-0.5 sm:mt-0" />
          <div className="space-y-0.5">
            <span className="font-bold text-sm block">
              Further investigation required: Confidence score is below threshold (40%).
            </span>
            <span className="text-[11px] opacity-90 block">
              Root cause hypothesis is inconclusive based on current telemetry. Additional exemplar traces and logs are recommended before taking destructive remediation steps.
            </span>
          </div>
        </div>
      )}

      {/* Top Banner Card */}
      <div className="p-6 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-5 shadow-sm">
        {/* Status / Severity / Time Metadata Row */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2.5">
            {/* Status Pill */}
            <span
              className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold uppercase tracking-wider border ${statusBadge.bg}`}
            >
              <span className={`w-2 h-2 rounded-full ${statusBadge.dot}`} />
              {statusBadge.label}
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
              Started: <span className="font-mono">{incident.started_at ? new Date(incident.started_at).toUTCString() : "Unknown"}</span>
            </span>

            {/* Resolved At Timestamp if present */}
            {typeof incident.resolved_at === "string" && incident.resolved_at && (
              <span className="inline-flex items-center gap-1.5 text-xs text-emerald-600 dark:text-emerald-400">
                <CheckCircle2 className="w-3.5 h-3.5" />
                Resolved: <span className="font-mono">{new Date(incident.resolved_at).toUTCString()}</span>
              </span>
            )}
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
                      ? "bg-rose-500/10 border-rose-500/30 text-rose-800 dark:text-rose-400 font-bold"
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

        {/* Incident Lifecycle Action Bar */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pt-3 border-t border-[var(--border)]">
          {/* Assignee Selector */}
          <div className="flex items-center gap-2">
            <label htmlFor="assignee-select" className="text-xs text-[var(--color-text-tertiary)] flex items-center gap-1 font-semibold">
              <User className="w-3.5 h-3.5" /> Assignee:
            </label>
            <select
              id="assignee-select"
              value={typeof incident.assigned_user_id === "string" ? incident.assigned_user_id : ""}
              onChange={handleAssigneeSelect}
              disabled={isUpdatingAssignee || !onAssigneeChange}
              className="px-2.5 py-1.5 rounded-xl bg-[var(--surface-raised)] border border-[var(--border)] text-xs text-[var(--color-text-primary)] focus:outline-none focus:ring-2 focus:ring-[var(--accent)] disabled:opacity-50"
            >
              <option value="">Unassigned</option>
              {members.map((m) => (
                <option key={m.user_id} value={m.user_id}>
                  {m.full_name ? `${m.full_name} (${m.email})` : m.email} ({m.role})
                </option>
              ))}
            </select>
          </div>

          {/* Workflow Action Buttons */}
          <div className="flex items-center gap-2">
            {incident.status === "open" && (
              <>
                <button
                  onClick={() => handleStatusClick("acknowledged")}
                  disabled={isUpdatingStatus || !onStatusChange}
                  className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-amber-500/30 bg-amber-500/10 hover:bg-amber-500/20 text-amber-900 dark:text-amber-400 text-xs font-semibold transition-colors disabled:opacity-50"
                >
                  <UserCheck className="w-3.5 h-3.5" />
                  <span>Acknowledge</span>
                </button>
                <button
                  onClick={() => handleStatusClick("resolved")}
                  disabled={isUpdatingStatus || !onStatusChange}
                  className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white text-xs font-semibold transition-colors shadow-sm disabled:opacity-50"
                >
                  <Check className="w-3.5 h-3.5" />
                  <span>Resolve</span>
                </button>
              </>
            )}

            {incident.status === "acknowledged" && (
              <button
                onClick={() => handleStatusClick("resolved")}
                disabled={isUpdatingStatus || !onStatusChange}
                className="flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white text-xs font-semibold transition-colors shadow-sm disabled:opacity-50"
              >
                <Check className="w-3.5 h-3.5" />
                <span>Resolve Incident</span>
              </button>
            )}

            {incident.status === "resolved" && (
              <button
                onClick={() => handleStatusClick("open")}
                disabled={isUpdatingStatus || !onStatusChange}
                className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] hover:bg-[var(--surface)] text-xs font-semibold text-[var(--color-text-primary)] transition-colors disabled:opacity-50"
              >
                <RotateCcw className="w-3.5 h-3.5 text-amber-500" />
                <span>Reopen Incident</span>
              </button>
            )}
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

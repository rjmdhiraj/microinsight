"use client";

import React, { useState, useEffect, useCallback } from "react";
import { ArrowLeft, RefreshCw, AlertTriangle, CheckCircle2, ShieldCheck } from "lucide-react";
import { api, ApiError } from "@/lib/api-client";
import { IncidentDetailResponse, IncidentStatus, OrgMemberItem } from "@/types/api";
import { IncidentHeader } from "./incident-header";
import { EvidenceTiers } from "./evidence-tiers";
import { IncidentTimeline } from "./incident-timeline";
import { SupportingLogs } from "./supporting-logs";

interface IncidentDetailProps {
  incidentId: string;
  onBack: () => void;
}

export function IncidentDetail({ incidentId, onBack }: IncidentDetailProps) {
  const [incident, setIncident] = useState<IncidentDetailResponse | null>(null);
  const [members, setMembers] = useState<OrgMemberItem[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [timelineRefreshTrigger, setTimelineRefreshTrigger] = useState(0);

  const fetchIncidentData = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const [incRes, memRes] = await Promise.all([
        api.incidents.get(incidentId),
        api.orgs.listMembers().catch(() => ({ members: [] })),
      ]);
      setIncident(incRes);
      setMembers(memRes.members || []);
    } catch (err: any) {
      setError(err instanceof ApiError ? err.detail : "Failed to load incident diagnosis.");
    } finally {
      setIsLoading(false);
    }
  }, [incidentId]);

  useEffect(() => {
    fetchIncidentData();
  }, [fetchIncidentData]);

  const handleStatusChange = async (newStatus: IncidentStatus) => {
    setActionError(null);
    try {
      const updated = await api.incidents.updateStatus(incidentId, {
        status: newStatus,
        notes: `Workflow transition to ${newStatus}`,
      });
      setIncident((prev) =>
        prev
          ? {
              ...prev,
              status: updated.status || newStatus,
              resolved_at: updated.resolved_at ?? prev.resolved_at,
            }
          : null
      );
      setTimelineRefreshTrigger((t) => t + 1);
    } catch (err: any) {
      if (err instanceof ApiError && err.status === 409) {
        setActionError(`Conflict: ${err.detail || "Invalid status transition"}`);
      } else {
        setActionError(err instanceof ApiError ? err.detail : "Failed to update incident status.");
      }
    }
  };

  const handleAssigneeChange = async (newAssigneeId: string | null) => {
    setActionError(null);
    try {
      await api.incidents.assign(incidentId, {
        assigned_user_id: newAssigneeId,
      });
      setIncident((prev) => (prev ? { ...prev, assigned_user_id: newAssigneeId } : null));
      setTimelineRefreshTrigger((t) => t + 1);
    } catch (err: any) {
      if (err instanceof ApiError && err.status === 409) {
        setActionError(`Conflict: ${err.detail}`);
      } else {
        setActionError(err instanceof ApiError ? err.detail : "Failed to update incident assignee.");
      }
    }
  };

  if (isLoading) {
    return (
      <div className="space-y-6 animate-pulse" aria-busy="true">
        <div className="h-6 w-36 bg-[var(--surface-raised)] rounded" />
        <div className="h-44 bg-[var(--surface)] border border-[var(--border)] rounded-2xl" />
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <div className="h-96 bg-[var(--surface)] border border-[var(--border)] rounded-2xl" />
          <div className="h-96 bg-[var(--surface)] border border-[var(--border)] rounded-2xl" />
        </div>
      </div>
    );
  }

  if (error || !incident) {
    return (
      <div className="p-8 rounded-2xl border border-rose-500/30 bg-rose-500/10 text-center space-y-4">
        <div className="w-12 h-12 rounded-2xl bg-rose-500/20 text-rose-600 dark:text-rose-400 flex items-center justify-center mx-auto">
          <AlertTriangle className="w-6 h-6" />
        </div>
        <h2 className="text-base font-semibold text-rose-600 dark:text-rose-400">
          {error || "Incident not found"}
        </h2>
        <div className="flex items-center justify-center gap-3">
          <button
            onClick={onBack}
            className="px-4 py-1.5 rounded-xl border border-[var(--border)] bg-[var(--surface)] hover:bg-[var(--surface-raised)] text-xs font-semibold text-[var(--color-text-primary)] transition-colors"
          >
            Back to Incidents
          </button>
          <button
            onClick={() => fetchIncidentData()}
            className="px-4 py-1.5 rounded-xl bg-rose-600 text-white text-xs font-semibold hover:bg-rose-700 transition-colors"
          >
            Retry
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Top Navigation Bar */}
      <div className="flex items-center justify-between pb-2 border-b border-[var(--border)]">
        <button
          onClick={onBack}
          className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--color-text-secondary)] hover:text-[var(--color-text-primary)] transition-colors"
        >
          <ArrowLeft className="w-3.5 h-3.5" />
          <span>Back to Incidents</span>
        </button>

        <div className="flex items-center gap-2">
          <span className="font-mono text-xs text-[var(--color-text-tertiary)]">
            ID: <span className="text-[var(--color-text-primary)] font-semibold">{incident.id}</span>
          </span>
          <button
            onClick={() => fetchIncidentData()}
            className="p-1 rounded-lg border border-[var(--border)] bg-[var(--surface-raised)] hover:bg-[var(--surface)] text-[var(--color-text-secondary)] transition-colors"
            title="Refresh incident"
          >
            <RefreshCw className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* 1. Incident Header with Lifecycle Actions and Confidence Popover */}
      <IncidentHeader
        incident={incident}
        members={members}
        onStatusChange={handleStatusChange}
        onAssigneeChange={handleAssigneeChange}
        actionError={actionError}
      />

      {/* 2. Multi-Tiered Evidence Hierarchy */}
      <EvidenceTiers
        evidenceList={incident.evidence || []}
        evidenceCounts={incident.evidence_counts as Record<string, number> | undefined}
      />

      {/* 3. Two-Column Layout: Incident Timeline & Supporting Telemetry */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Progression & Audit Timeline */}
        <IncidentTimeline
          incidentId={incident.id}
          refreshTrigger={timelineRefreshTrigger}
        />

        {/* Supporting Error Logs & Correlated Trace IDs */}
        <SupportingLogs
          logs={incident.supporting_logs || []}
          traceIds={incident.relevant_traces || []}
        />
      </div>
    </div>
  );
}

"use client";

import React, { useState } from "react";
import {
  MOCK_INCIDENT_HIGH_CONFIDENCE,
  MOCK_INCIDENT_MODERATE_CONFIDENCE,
  MOCK_INCIDENT_LOW_CONFIDENCE,
} from "@/lib/mock-data";
import { IncidentHeader } from "./incident-header";
import { IncidentGraph } from "./incident-graph";
import { EvidenceTiers } from "./evidence-tiers";
import { IncidentTimeline } from "./incident-timeline";
import { SupportingLogs } from "./supporting-logs";
import { SampleDataBadge } from "@/components/sample-data-badge";
import { IncidentDetailResponse } from "@/types/api";
import { ShieldAlert, AlertTriangle, Layers, ChevronRight, Activity, ArrowLeft } from "lucide-react";

interface IncidentViewProps {
  onBackToOverview?: () => void;
}

export function IncidentView({ onBackToOverview }: IncidentViewProps) {
  const [selectedIncidentId, setSelectedIncidentId] = useState<string>("inc-2026-001");

  const incidentsMap: Record<string, IncidentDetailResponse> = {
    "inc-2026-001": MOCK_INCIDENT_HIGH_CONFIDENCE,
    "inc-2026-002": MOCK_INCIDENT_MODERATE_CONFIDENCE,
    "inc-2026-003": MOCK_INCIDENT_LOW_CONFIDENCE,
  };

  const incident = incidentsMap[selectedIncidentId] || MOCK_INCIDENT_HIGH_CONFIDENCE;

  return (
    <div className="space-y-6">
      {/* Breadcrumb Navigation & Incident Fixture Selector */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-2 border-b border-[var(--border)]">
        <div className="flex items-center gap-2 text-xs">
          {onBackToOverview && (
            <button
              onClick={onBackToOverview}
              className="inline-flex items-center gap-1 text-[var(--color-text-secondary)] hover:text-[var(--color-text-primary)] transition-colors"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              <span>Back to Overview</span>
            </button>
          )}
          <span className="text-[var(--color-text-tertiary)]">&middot;</span>
          <span className="text-[var(--color-text-tertiary)]">Incidents</span>
          <ChevronRight className="w-3 h-3 text-[var(--color-text-tertiary)]" />
          <span className="font-mono font-semibold text-[var(--color-text-primary)]">{incident.id}</span>
          <span className="ml-1"><SampleDataBadge /></span>
        </div>

        {/* Fixture Selector Tabs */}
        <div className="flex items-center gap-1.5 p-1 rounded-xl bg-[var(--surface)] border border-[var(--border)] text-xs">
          <span className="text-[11px] font-semibold text-[var(--color-text-tertiary)] px-2">Fixtures:</span>
          <button
            onClick={() => setSelectedIncidentId("inc-2026-001")}
            className={`px-2.5 py-1 rounded-lg transition-all ${
              selectedIncidentId === "inc-2026-001"
                ? "bg-[var(--surface-raised)] text-emerald-500 font-bold border border-emerald-500/30 shadow-sm"
                : "text-[var(--color-text-secondary)] hover:text-[var(--color-text-primary)]"
            }`}
          >
            High (94%)
          </button>
          <button
            onClick={() => setSelectedIncidentId("inc-2026-002")}
            className={`px-2.5 py-1 rounded-lg transition-all ${
              selectedIncidentId === "inc-2026-002"
                ? "bg-[var(--surface-raised)] text-amber-500 font-bold border border-amber-500/30 shadow-sm"
                : "text-[var(--color-text-secondary)] hover:text-[var(--color-text-primary)]"
            }`}
          >
            Moderate (68%)
          </button>
          <button
            onClick={() => setSelectedIncidentId("inc-2026-003")}
            className={`px-2.5 py-1 rounded-lg transition-all ${
              selectedIncidentId === "inc-2026-003"
                ? "bg-[var(--surface-raised)] text-[var(--color-text-primary)] font-bold border border-[var(--border)] shadow-sm"
                : "text-[var(--color-text-secondary)] hover:text-[var(--color-text-primary)]"
            }`}
          >
            Investigate (&lt;40%)
          </button>
        </div>
      </div>

      {/* 1. Incident Header with interactive Confidence Breakdown Popover */}
      <IncidentHeader incident={incident} />

      {/* 2. 5-Service Dependency Graph with Incident Propagation */}
      <IncidentGraph />

      {/* 3. Multi-Tiered Evidence Hierarchy */}
      <EvidenceTiers evidenceList={incident.evidence ?? []} />

      {/* 4. Two-Column Layout: Incident Timeline & Supporting Telemetry */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Progression Timeline */}
        <IncidentTimeline />

        {/* Supporting Logs & Correlated Trace IDs */}
        <SupportingLogs
          logs={incident.supporting_logs ?? []}
          traceIds={incident.relevant_traces ?? []}
        />
      </div>
    </div>
  );
}

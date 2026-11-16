"use client";

import React, { useState } from "react";
import { IncidentList } from "./incident-list";
import { IncidentDetail } from "./incident-detail";
import { ArrowLeft, ChevronRight } from "lucide-react";

interface IncidentViewProps {
  initialIncidentId?: string | null;
  onBackToOverview?: () => void;
}

export function IncidentView({ initialIncidentId = null, onBackToOverview }: IncidentViewProps) {
  const [selectedIncidentId, setSelectedIncidentId] = useState<string | null>(initialIncidentId);

  return (
    <div className="space-y-6">
      {/* Top Breadcrumb Navigation */}
      <div className="flex items-center gap-2 text-xs pb-2 border-b border-[var(--border)]">
        {onBackToOverview && (
          <>
            <button
              onClick={onBackToOverview}
              className="inline-flex items-center gap-1 text-[var(--color-text-secondary)] hover:text-[var(--color-text-primary)] transition-colors"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              <span>Overview</span>
            </button>
            <ChevronRight className="w-3 h-3 text-[var(--color-text-tertiary)]" />
          </>
        )}
        <button
          onClick={() => setSelectedIncidentId(null)}
          className={`hover:text-[var(--color-text-primary)] transition-colors ${
            !selectedIncidentId
              ? "font-semibold text-[var(--color-text-primary)]"
              : "text-[var(--color-text-secondary)]"
          }`}
        >
          Incidents
        </button>
        {selectedIncidentId && (
          <>
            <ChevronRight className="w-3 h-3 text-[var(--color-text-tertiary)]" />
            <span className="font-mono font-semibold text-[var(--color-text-primary)]">
              {selectedIncidentId}
            </span>
          </>
        )}
      </div>

      {/* Main View: List or Detail */}
      {selectedIncidentId ? (
        <IncidentDetail
          incidentId={selectedIncidentId}
          onBack={() => setSelectedIncidentId(null)}
        />
      ) : (
        <IncidentList
          onSelectIncident={(id) => setSelectedIncidentId(id)}
          selectedIncidentId={selectedIncidentId}
        />
      )}
    </div>
  );
}

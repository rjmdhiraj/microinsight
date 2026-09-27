"use client";

import React from "react";
import { FlaskConical } from "lucide-react";

interface SampleDataBadgeProps {
  className?: string;
  variant?: "pill" | "banner";
}

export function SampleDataBadge({ className = "", variant = "pill" }: SampleDataBadgeProps) {
  if (variant === "banner") {
    return (
      <div
        className={`flex items-center justify-between px-3.5 py-1.5 text-xs font-medium rounded-lg border bg-[var(--surface)] text-[var(--color-text-secondary)] border-[var(--border)] ${className}`}
      >
        <div className="flex items-center gap-2">
          <FlaskConical className="w-3.5 h-3.5 text-[var(--color-status-degraded)]" />
          <span>
            <strong className="font-semibold text-[var(--color-text-primary)]">Sample data:</strong> This view is
            hydrated with typed mock telemetry fixtures per data honesty guidelines.
          </span>
        </div>
        <span className="text-[11px] opacity-75">Contract verified</span>
      </div>
    );
  }

  return (
    <div
      title="This screen is rendered with typed mock telemetry fixtures per docs/DESIGN.md"
      className={`inline-flex items-center gap-1.5 px-2.5 py-1 text-[11px] font-medium tracking-tight rounded-full border border-amber-500/20 bg-amber-500/10 text-amber-700 dark:text-amber-400 dark:border-amber-400/20 ${className}`}
    >
      <FlaskConical className="w-3 h-3 text-amber-600 dark:text-amber-400 shrink-0" />
      <span>Sample data</span>
    </div>
  );
}

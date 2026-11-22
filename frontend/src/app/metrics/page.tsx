"use client";

import { AppShell } from "@/components/layout/app-shell";
import { MetricsExplorer } from "@/components/telemetry/metrics-explorer";

export default function MetricsPage() {
  return (
    <AppShell>
      <MetricsExplorer />
    </AppShell>
  );
}

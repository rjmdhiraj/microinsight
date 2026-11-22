"use client";

import { AppShell } from "@/components/layout/app-shell";
import { LogsExplorer } from "@/components/telemetry/logs-explorer";
import { useRouter } from "next/navigation";

export default function LogsPage() {
  const router = useRouter();
  return (
    <AppShell>
      <LogsExplorer
        onNavigateToTrace={(tid) => router.push(`/traces?trace_id=${encodeURIComponent(tid)}`)}
      />
    </AppShell>
  );
}

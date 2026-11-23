"use client";

import { AppShell } from "@/components/layout/app-shell";
import { LogsExplorer } from "@/components/telemetry/logs-explorer";
import { useRouter } from "next/navigation";

export default function LogsPage() {
  const router = useRouter();
  return (
    <AppShell>
      <LogsExplorer
        onNavigateToTrace={(tid, tr) =>
          router.push(`/traces?trace_id=${encodeURIComponent(tid)}${tr ? `&time_range=${encodeURIComponent(tr)}` : ""}`)
        }
      />
    </AppShell>
  );
}

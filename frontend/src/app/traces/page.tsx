"use client";

import { AppShell } from "@/components/layout/app-shell";
import { TraceWaterfall } from "@/components/telemetry/trace-waterfall";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";

function TraceWaterfallContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const traceId = searchParams.get("trace_id") || undefined;
  const timeRange = searchParams.get("time_range") || undefined;

  return (
    <TraceWaterfall
      initialTraceId={traceId}
      initialTimeRange={timeRange}
      onNavigateToLogs={(tid, svc) => router.push(`/logs?trace_id=${encodeURIComponent(tid)}`)}
    />
  );
}

export default function TracesPage() {
  return (
    <AppShell>
      <Suspense fallback={<div className="p-12 text-center text-xs">Loading trace...</div>}>
        <TraceWaterfallContent />
      </Suspense>
    </AppShell>
  );
}

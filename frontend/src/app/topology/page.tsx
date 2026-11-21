"use client";

import { AppShell } from "@/components/layout/app-shell";
import { TopologyView } from "@/components/topology/topology-view";
import { useRouter } from "next/navigation";

export default function TopologyPage() {
  const router = useRouter();
  return (
    <AppShell>
      <TopologyView
        onNavigateToIncidents={() => router.push("/incidents")}
        onNavigateToSettings={() => router.push("/settings")}
      />
    </AppShell>
  );
}

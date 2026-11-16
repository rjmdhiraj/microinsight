"use client";

import React from "react";
import { AppShell } from "@/components/layout/app-shell";
import { IncidentView } from "@/components/incident/incident-view";
import { useRouter } from "next/navigation";

export default function IncidentsPage() {
  const router = useRouter();

  return (
    <AppShell>
      <IncidentView onBackToOverview={() => router.push("/")} />
    </AppShell>
  );
}

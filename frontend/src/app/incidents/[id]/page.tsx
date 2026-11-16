"use client";

import React, { use } from "react";
import { AppShell } from "@/components/layout/app-shell";
import { IncidentView } from "@/components/incident/incident-view";
import { useRouter, useParams } from "next/navigation";

export default function IncidentDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const router = useRouter();
  const resolvedParams = React.use(params);
  const incidentId = resolvedParams.id;

  return (
    <AppShell>
      <IncidentView
        initialIncidentId={incidentId}
        onBackToOverview={() => router.push("/")}
      />
    </AppShell>
  );
}

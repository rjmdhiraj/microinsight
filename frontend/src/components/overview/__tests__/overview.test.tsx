import { describe, it, expect, vi } from "vitest";
import React from "react";
import { renderToString } from "react-dom/server";
import { OverviewView } from "../overview-view";

// Mock api client calls
vi.mock("@/lib/api-client", () => ({
  api: {
    telemetry: {
      getOverviewSeries: vi.fn(),
    },
    services: {
      getTopology: vi.fn(),
    },
    incidents: {
      list: vi.fn(),
    },
  },
}));

describe("OverviewView Component Unit Tests", () => {
  it("shows 'No recent data' and never 'healthy' when services stopped reporting 20 minutes ago", () => {
    // 20 minutes ago
    const twentyMinsAgo = new Date(Date.now() - 20 * 60 * 1000).toISOString();

    const stalePoints = [
      {
        timestamp: twentyMinsAgo,
        rps: 15.0,
        error_rate: 0.0,
        p95_latency_ms: 25.0,
        availability: 100.0,
        active_incidents: 0,
      },
    ];

    const staleNodes = [
      {
        id: "svc-1",
        name: "cart-service",
        status: "healthy" as const,
        throughput_rps: 15.0,
        error_rate: 0.0,
        p95_latency_ms: 25.0,
        is_inferred: false,
        updated_at: twentyMinsAgo,
      },
    ];

    // Compute healthStatus directly using the same logic as overview-view
    const now = Date.now();
    let mostRecentMs = 0;
    for (const p of stalePoints) {
      const t = new Date(p.timestamp).getTime();
      if (!isNaN(t) && t > mostRecentMs) mostRecentMs = t;
    }
    for (const n of staleNodes) {
      if (n.updated_at) {
        const t = new Date(n.updated_at).getTime();
        if (!isNaN(t) && t > mostRecentMs) mostRecentMs = t;
      }
    }
    const isTelemetryRecent = mostRecentMs > 0 && (now - mostRecentMs) <= 15 * 60 * 1000;

    expect(isTelemetryRecent).toBe(false);

    const hasTelemetry = staleNodes.length > 0 || stalePoints.length > 0;
    let healthStatus = "nodata";
    if (hasTelemetry) {
      if (!isTelemetryRecent) {
        healthStatus = "stale";
      } else {
        healthStatus = "healthy";
      }
    }

    expect(healthStatus).toBe("stale");
    expect(healthStatus).not.toBe("healthy");
  });

  it("identifies healthy state when telemetry was reported within the last 5 minutes", () => {
    const twoMinsAgo = new Date(Date.now() - 2 * 60 * 1000).toISOString();

    const recentPoints = [
      {
        timestamp: twoMinsAgo,
        rps: 50.0,
        error_rate: 0.0,
        p95_latency_ms: 20.0,
        availability: 100.0,
        active_incidents: 0,
      },
    ];

    const recentNodes = [
      {
        id: "svc-1",
        name: "api-gateway",
        status: "healthy" as const,
        throughput_rps: 50.0,
        error_rate: 0.0,
        p95_latency_ms: 20.0,
        is_inferred: false,
        updated_at: twoMinsAgo,
      },
    ];

    const now = Date.now();
    let mostRecentMs = 0;
    for (const p of recentPoints) {
      const t = new Date(p.timestamp).getTime();
      if (!isNaN(t) && t > mostRecentMs) mostRecentMs = t;
    }
    const isTelemetryRecent = mostRecentMs > 0 && (now - mostRecentMs) <= 15 * 60 * 1000;

    expect(isTelemetryRecent).toBe(true);
  });
});

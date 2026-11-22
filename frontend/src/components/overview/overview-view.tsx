"use client";

import React, { useState, useEffect, useMemo } from "react";
import {
  Activity,
  AlertTriangle,
  Clock,
  Server,
  Flame,
  ArrowUpRight,
  CheckCircle2,
  TrendingUp,
  RefreshCw,
  PlusCircle,
  ExternalLink,
  HelpCircle,
} from "lucide-react";
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
} from "recharts";
import { api } from "@/lib/api-client";
import {
  OverviewSeriesResponse,
  OverviewTimeSeriesPoint,
  IncidentItem,
  ServiceTopologyResponse,
} from "@/types/api";

interface OverviewViewProps {
  onNavigateToIncidents: () => void;
  onNavigateToTopology: () => void;
  onNavigateToSettings: () => void;
}

export function OverviewView({
  onNavigateToIncidents,
  onNavigateToTopology,
  onNavigateToSettings,
}: OverviewViewProps) {
  const [timeRange, setTimeRange] = useState<string>("1h");
  const [seriesData, setSeriesData] = useState<OverviewSeriesResponse | null>(null);
  const [topologyData, setTopologyData] = useState<ServiceTopologyResponse | null>(null);
  const [incidents, setIncidents] = useState<IncidentItem[]>([]);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const fetchOverview = async (range: string) => {
    setIsLoading(true);
    setError(null);
    try {
      const [seriesRes, topoRes, incRes] = await Promise.all([
        api.overview.getSeries(range),
        api.services.topology(range === "7d" ? 604800 : range === "24h" ? 86400 : range === "6h" ? 21600 : 3600),
        api.incidents.list({ status: "open", limit: 5 }),
      ]);
      setSeriesData(seriesRes);
      setTopologyData(topoRes);
      setIncidents(incRes.incidents || []);
    } catch (err: any) {
      setError(err?.detail || "Failed to load telemetry overview.");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchOverview(timeRange);
  }, [timeRange]);

  // Derived Golden Signals & Health Calculation
  const nodes = topologyData?.nodes || [];
  const points = seriesData?.points || [];

  const hasTelemetry = nodes.length > 0 || points.length > 0;

  // Stale Telemetry Detection (> 15 minutes without reporting)
  const isTelemetryRecent = useMemo(() => {
    if (points.length === 0 && nodes.length === 0) return false;
    const now = Date.now();
    let mostRecentMs = 0;
    for (const p of points) {
      const t = new Date(p.timestamp).getTime();
      if (!isNaN(t) && t > mostRecentMs) mostRecentMs = t;
    }
    if (topologyData?.window_end) {
      const t = new Date(topologyData.window_end).getTime();
      if (!isNaN(t) && t > mostRecentMs) mostRecentMs = t;
    }
    if (mostRecentMs === 0) return false;
    // An org whose telemetry stopped > 15 minutes ago must show 'No recent data', never 'healthy'
    return (now - mostRecentMs) <= 15 * 60 * 1000;
  }, [points, nodes, topologyData]);

  // Real Health Calculation
  const healthStatus = useMemo(() => {
    if (!hasTelemetry) return "nodata";
    if (!isTelemetryRecent) return "stale";
    const criticalNodes = nodes.filter((n) => n.status === "critical");
    const degradedNodes = nodes.filter((n) => n.status === "degraded");
    const openIncidents = incidents.length;

    if (criticalNodes.length > 0 || openIncidents > 0) {
      return "critical";
    }
    if (degradedNodes.length > 0) {
      return "degraded";
    }
    return "healthy";
  }, [nodes, incidents, hasTelemetry, isTelemetryRecent]);

  // Aggregate Golden Signals
  const latestPoint = points.length > 0 ? points[points.length - 1] : null;

  const totalRps = useMemo(() => {
    if (latestPoint) return latestPoint.rps;
    return nodes.reduce((acc, n) => acc + (n.throughput_rps || 0), 0);
  }, [latestPoint, nodes]);

  const avgErrorRate = useMemo(() => {
    if (latestPoint) return latestPoint.error_rate;
    if (nodes.length === 0) return 0;
    const sum = nodes.reduce((acc, n) => acc + (n.error_rate || 0), 0);
    return sum / nodes.length;
  }, [latestPoint, nodes]);

  const avgP95 = useMemo(() => {
    if (latestPoint) return latestPoint.p95_latency_ms;
    if (nodes.length === 0) return 0;
    const valid = nodes.filter((n) => (n.p95_latency_ms || 0) > 0);
    if (valid.length === 0) return 0;
    return valid.reduce((acc, n) => acc + (n.p95_latency_ms || 0), 0) / valid.length;
  }, [latestPoint, nodes]);

  const systemAvailability = useMemo(() => {
    if (latestPoint) return latestPoint.availability;
    return Math.max(0, 100 - avgErrorRate);
  }, [latestPoint, avgErrorRate]);

  const activeServicesCount = nodes.filter((n) => !n.is_inferred).length;

  // Formatted chart points
  const chartPoints = useMemo(() => {
    return points.map((p) => {
      const date = new Date(p.timestamp);
      return {
        ...p,
        timeFormatted: date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
      };
    });
  }, [points]);

  if (isLoading && !seriesData) {
    return (
      <div
        role="status"
        aria-live="polite"
        className="flex h-96 flex-col items-center justify-center space-y-3"
      >
        <div className="h-8 w-8 animate-spin rounded-full border-2 border-[var(--border)] border-t-[var(--accent)]" />
        <p className="text-xs text-[var(--color-text-secondary)]">Aggregating telemetry signals...</p>
      </div>
    );
  }

  if (error && !seriesData) {
    return (
      <div
        role="alert"
        className="p-6 rounded-2xl border border-rose-500/20 bg-rose-500/10 text-center space-y-3"
      >
        <AlertTriangle className="w-8 h-8 text-rose-500 mx-auto" />
        <h3 className="text-sm font-semibold text-[var(--color-text-primary)]">Telemetry Load Error</h3>
        <p className="text-xs text-[var(--color-text-secondary)]">{error}</p>
        <button
          onClick={() => fetchOverview(timeRange)}
          className="px-3 py-1.5 text-xs font-semibold rounded-xl bg-[var(--color-text-primary)] text-[var(--background)]"
        >
          Retry
        </button>
      </div>
    );
  }

  // Empty State for Org with No Telemetry
  if (!hasTelemetry) {
    return (
      <div
        role="region"
        aria-label="Empty Telemetry State"
        className="p-12 text-center rounded-2xl border border-dashed border-[var(--border)] bg-[var(--surface)] space-y-4 max-w-xl mx-auto my-12"
      >
        <div className="w-12 h-12 rounded-2xl bg-[var(--surface-raised)] border border-[var(--border)] flex items-center justify-center mx-auto text-[var(--color-text-tertiary)]">
          <Server className="w-6 h-6" />
        </div>
        <div className="space-y-1">
          <h2 className="text-base font-semibold text-[var(--color-text-primary)]">
            No Telemetry Data Ingested Yet
          </h2>
          <p className="text-xs text-[var(--color-text-secondary)] leading-relaxed">
            This organization has not received OpenTelemetry traces, metrics, or service spans yet.
            Generate an ingestion API key to start streaming data into MicroInsight.
          </p>
        </div>
        <div className="pt-2">
          <button
            onClick={onNavigateToSettings}
            className="inline-flex items-center gap-2 px-4 py-2 text-xs font-semibold rounded-xl bg-[var(--color-text-primary)] text-[var(--background)] hover:opacity-90 transition-opacity"
          >
            <PlusCircle className="w-4 h-4" />
            <span>Generate Ingestion API Key & Onboard</span>
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6" role="region" aria-label="System Overview Dashboard">
      {/* 1. Dynamic Health Hero Banner - Computed from real service health */}
      <div
        className={`flex flex-col md:flex-row items-start md:items-center justify-between gap-4 p-5 rounded-2xl border transition-colors ${
          healthStatus === "critical"
            ? "border-rose-500/30 bg-rose-500/5"
            : healthStatus === "degraded"
            ? "border-amber-500/30 bg-amber-500/5"
            : healthStatus === "stale"
            ? "border-slate-500/30 bg-slate-500/5"
            : "border-emerald-500/30 bg-emerald-500/5"
        }`}
      >
        <div>
          <div className="flex items-center gap-2.5">
            <span
              className={`w-3 h-3 rounded-full ${
                healthStatus === "critical"
                  ? "bg-rose-500 animate-pulse"
                  : healthStatus === "degraded"
                  ? "bg-amber-500 animate-pulse"
                  : healthStatus === "stale"
                  ? "bg-slate-400"
                  : "bg-emerald-500"
              }`}
            />
            <h1 className="text-lg font-semibold tracking-tight text-[var(--color-text-primary)]">
              {healthStatus === "critical"
                ? `System Degraded · ${incidents.length} Active Incident${incidents.length === 1 ? "" : "s"}`
                : healthStatus === "degraded"
                ? "System Degraded · Elevated Error Rate Detected"
                : healthStatus === "stale"
                ? "No recent data · Telemetry Inactive"
                : "System Operational · All Monitored Services Healthy"}
            </h1>
          </div>
          <p className="mt-1 text-xs text-[var(--color-text-secondary)]">
            {healthStatus === "healthy"
              ? "All rolling error rates and latency distributions remain within expected MAD thresholds."
              : healthStatus === "stale"
              ? "Monitored services have not reported spans or metrics in over 15 minutes. Ingestion may be paused or offline."
              : `Observed across ${activeServicesCount} monitored services and ${nodes.length} total topology nodes.`}
          </p>
        </div>

        <div className="flex items-center gap-2">
          {incidents.length > 0 && (
            <button
              onClick={onNavigateToIncidents}
              className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold rounded-xl bg-[var(--color-text-primary)] text-[var(--background)] hover:opacity-90 transition-opacity"
            >
              <span>View RCA Incident</span>
              <ArrowUpRight className="w-3.5 h-3.5" />
            </button>
          )}
          <button
            onClick={onNavigateToTopology}
            className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] hover:bg-[var(--surface)] text-[var(--color-text-primary)] transition-colors"
          >
            <span>Service Topology</span>
            <ExternalLink className="w-3 h-3 text-[var(--color-text-tertiary)]" />
          </button>
        </div>
      </div>

      {/* 2. Golden Signals Stat Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
        {/* Availability */}
        <div className="p-4 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-2 relative group">
          <div className="flex items-center justify-between text-xs text-[var(--color-text-tertiary)]">
            <div className="flex items-center gap-1.5">
              <span className="uppercase tracking-wider font-semibold">Availability</span>
              <div
                tabIndex={0}
                role="button"
                aria-label="Availability SLA definition"
                className="cursor-help text-[var(--color-text-tertiary)] hover:text-[var(--color-text-primary)] focus:outline-hidden"
              >
                <HelpCircle className="w-3.5 h-3.5" />
              </div>
            </div>
            <CheckCircle2 className="w-4 h-4 text-emerald-500" />
          </div>
          <div className="text-2xl font-bold tracking-tight text-[var(--color-text-primary)]">
            {systemAvailability.toFixed(2)}%
          </div>
          <div className="text-[11px] text-[var(--color-text-secondary)] font-medium">
            Rolling aggregate SLA
          </div>
          {/* Tooltip on Hover/Focus */}
          <div
            role="tooltip"
            className="absolute left-4 -bottom-16 z-20 hidden group-hover:block group-focus-within:block max-w-xs p-2 text-[11px] rounded-lg border border-[var(--border)] bg-[var(--surface-raised)] text-[var(--color-text-secondary)] shadow-md"
          >
            Availability is defined as max(0, 100 - Error Rate %), representing the percentage of HTTP/gRPC requests successfully processed without 5xx server errors across the active evaluation window.
          </div>
        </div>

        {/* Requests Per Second */}
        <div className="p-4 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-2">
          <div className="flex items-center justify-between text-xs text-[var(--color-text-tertiary)]">
            <span className="uppercase tracking-wider font-semibold">Throughput</span>
            <Activity className="w-4 h-4 text-[var(--accent)]" />
          </div>
          <div className="text-2xl font-bold tracking-tight text-[var(--color-text-primary)]">
            {totalRps.toFixed(1)}{" "}
            <span className="text-xs font-normal text-[var(--color-text-secondary)]">req/s</span>
          </div>
          <div className="text-[11px] text-emerald-800 dark:text-emerald-300 font-medium flex items-center gap-1">
            <TrendingUp className="w-3 h-3" />
            <span>Telemetry gateway rate</span>
          </div>
        </div>

        {/* Error Rate */}
        <div className="p-4 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-2">
          <div className="flex items-center justify-between text-xs text-[var(--color-text-tertiary)]">
            <span className="uppercase tracking-wider font-semibold">Error Rate</span>
            <AlertTriangle
              className={`w-4 h-4 ${avgErrorRate > 1 ? "text-rose-500" : "text-emerald-500"}`}
            />
          </div>
          <div
            className={`text-2xl font-bold tracking-tight ${
              avgErrorRate > 1 ? "text-rose-600 dark:text-rose-400" : "text-[var(--color-text-primary)]"
            }`}
          >
            {avgErrorRate.toFixed(2)}%
          </div>
          <div className="text-[11px] text-[var(--color-text-secondary)] font-medium">
            {avgErrorRate > 1 ? "Elevated error threshold" : "Operating within baseline"}
          </div>
        </div>

        {/* p95 Latency */}
        <div className="p-4 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-2">
          <div className="flex items-center justify-between text-xs text-[var(--color-text-tertiary)]">
            <span className="uppercase tracking-wider font-semibold">p95 Latency</span>
            <Clock
              className={`w-4 h-4 ${avgP95 > 200 ? "text-amber-500" : "text-[var(--color-text-tertiary)]"}`}
            />
          </div>
          <div
            className={`text-2xl font-bold tracking-tight ${
              avgP95 > 200 ? "text-amber-800 dark:text-amber-300" : "text-[var(--color-text-primary)]"
            }`}
          >
            {avgP95.toFixed(0)}{" "}
            <span className="text-xs font-normal text-[var(--color-text-secondary)]">ms</span>
          </div>
          <div className="text-[11px] text-[var(--color-text-secondary)] font-medium">
            TDigest quantile estimation
          </div>
        </div>

        {/* Active Services */}
        <div className="p-4 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-2">
          <div className="flex items-center justify-between text-xs text-[var(--color-text-tertiary)]">
            <span className="uppercase tracking-wider font-semibold">Active Services</span>
            <Server className="w-4 h-4 text-[var(--color-text-secondary)]" />
          </div>
          <div className="text-2xl font-bold tracking-tight text-[var(--color-text-primary)]">
            {activeServicesCount}{" "}
            <span className="text-xs font-normal text-[var(--color-text-secondary)]">
              ({nodes.length} total nodes)
            </span>
          </div>
          <div className="text-[11px] text-[var(--color-text-secondary)] font-medium">
            {nodes.filter((n) => n.is_inferred).length} inferred dependencies
          </div>
        </div>
      </div>

      {/* 3. Time Series Charts with Range Selector */}
      <div className="p-5 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-6">
        <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
          <div>
            <h2 className="text-sm font-semibold text-[var(--color-text-primary)]">
              Historical Telemetry Series
            </h2>
            <p className="text-xs text-[var(--color-text-secondary)]">
              Windowed rollups from ClickHouse ReplacingMergeTree (discrete buckets, zero raw span scans)
            </p>
          </div>

          <div className="flex items-center gap-1.5 p-1 rounded-xl bg-[var(--surface-raised)] border border-[var(--border)]">
            {["1h", "6h", "24h", "7d"].map((r) => (
              <button
                key={r}
                onClick={() => setTimeRange(r)}
                className={`px-2.5 py-1 text-xs font-medium rounded-lg transition-colors ${
                  timeRange === r
                    ? "bg-[var(--color-text-primary)] text-[var(--background)] font-semibold"
                    : "text-[var(--color-text-secondary)] hover:text-[var(--color-text-primary)]"
                }`}
              >
                {r}
              </button>
            ))}
          </div>
        </div>

        {/* Chart Rows */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          {/* Throughput & Latency Chart */}
          <div className="space-y-2">
            <div className="flex items-center justify-between text-xs text-[var(--color-text-secondary)]">
              <span className="font-semibold text-[var(--color-text-primary)]">Throughput (RPS)</span>
              <span>Requests per second</span>
            </div>
            <div className="h-56 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={chartPoints} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                  <defs>
                    <linearGradient id="rpsGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#3b82f6" stopOpacity={0.4} />
                      <stop offset="95%" stopColor="#3b82f6" stopOpacity={0.0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" opacity={0.5} />
                  <XAxis dataKey="timeFormatted" stroke="var(--color-text-tertiary)" fontSize={10} />
                  <YAxis stroke="var(--color-text-tertiary)" fontSize={10} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "var(--surface-raised)",
                      borderColor: "var(--border)",
                      borderRadius: "0.75rem",
                      fontSize: "11px",
                    }}
                    itemStyle={{
                      color: "var(--color-text-primary)",
                    }}
                  />
                  <Area type="monotone" dataKey="rps" stroke="#1d4ed8" strokeWidth={2} fill="url(#rpsGrad)" />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </div>

          {/* Error Rate Chart */}
          <div className="space-y-2">
            <div className="flex items-center justify-between text-xs text-[var(--color-text-secondary)]">
              <span className="font-semibold text-[var(--color-text-primary)]">Error Rate (%)</span>
              <span>Percentage of failed requests</span>
            </div>
            <div className="h-56 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={chartPoints} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" opacity={0.5} />
                  <XAxis dataKey="timeFormatted" stroke="var(--color-text-tertiary)" fontSize={10} />
                  <YAxis stroke="var(--color-text-tertiary)" fontSize={10} domain={[0, "auto"]} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "var(--surface-raised)",
                      borderColor: "var(--border)",
                      borderRadius: "0.75rem",
                      fontSize: "11px",
                    }}
                    itemStyle={{
                      color: "var(--color-text-primary)",
                    }}
                  />
                  <Line type="monotone" dataKey="error_rate" stroke="#b91c1c" strokeWidth={2} dot={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>
      </div>

      {/* 4. Active Incidents & Real Recent Incidents List */}
      <div className="p-5 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Flame className="w-4 h-4 text-rose-500" />
            <h2 className="text-sm font-semibold text-[var(--color-text-primary)]">Active Incidents & RCA</h2>
          </div>
          <span className="text-xs text-[var(--color-text-secondary)] font-mono">
            {incidents.length} open
          </span>
        </div>

        <div className="space-y-2.5">
          {incidents.length === 0 ? (
            <div className="p-6 text-center text-xs text-[var(--color-text-secondary)] border border-dashed border-[var(--border)] rounded-xl">
              No active open incidents. System operating within normal baselines.
            </div>
          ) : (
            incidents.map((inc) => (
              <div
                key={inc.id}
                onClick={onNavigateToIncidents}
                className="p-3.5 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] hover:border-[var(--accent)] cursor-pointer transition-all space-y-2"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="font-medium text-xs text-[var(--color-text-primary)] leading-snug">
                    {inc.title}
                  </div>
                  <span
                    className={`px-2 py-0.5 text-[10px] font-semibold rounded-full shrink-0 ${
                      inc.confidence >= 0.65
                        ? "bg-emerald-500/10 text-emerald-800 dark:text-emerald-300 border border-emerald-500/20"
                        : inc.confidence >= 0.40
                        ? "bg-amber-500/10 text-amber-800 dark:text-amber-300 border border-amber-500/20"
                        : "bg-zinc-500/10 text-zinc-800 dark:text-zinc-300 border border-zinc-500/20"
                    }`}
                  >
                    {(inc.confidence * 100).toFixed(0)}% · {inc.confidence_label}
                  </span>
                </div>

                <div className="flex items-center gap-4 text-[11px] text-[var(--color-text-secondary)]">
                  <span>
                    Root cause:{" "}
                    <strong className="font-semibold text-[var(--color-text-primary)]">
                      {inc.root_cause_service}
                    </strong>
                  </span>
                  <span>•</span>
                  <span>Affected: {inc.affected_services.join(", ")}</span>
                </div>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}

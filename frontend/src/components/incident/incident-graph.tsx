"use client";

import React, { useState } from "react";
import { Network, Database, Server, Zap, ArrowDown, Activity, AlertCircle, CheckCircle, Info } from "lucide-react";

interface NodeData {
  id: string;
  name: string;
  type: "service" | "database" | "cache";
  status: "healthy" | "degraded" | "critical";
  rps: number;
  p95: number;
  err: number;
  isRootCause?: boolean;
  isInferred?: boolean;
  isAffected?: boolean;
  x: number;
  y: number;
}

export function IncidentGraph() {
  const [selectedNode, setSelectedNode] = useState<string>("payment-service");

  // Coordinate layout for 1440x900 viewport container
  const nodes: NodeData[] = [
    {
      id: "api-gateway",
      name: "api-gateway",
      type: "service",
      status: "degraded",
      rps: 1450,
      p95: 320,
      err: 4.8,
      isAffected: true,
      x: 140,
      y: 190,
    },
    {
      id: "auth-service",
      name: "auth-service",
      type: "service",
      status: "healthy",
      rps: 820,
      p95: 28,
      err: 0.1,
      isAffected: false,
      x: 440,
      y: 70,
    },
    {
      id: "order-service",
      name: "order-service",
      type: "service",
      status: "degraded",
      rps: 420,
      p95: 280,
      err: 6.2,
      isAffected: true,
      x: 440,
      y: 190,
    },
    {
      id: "notification-service",
      name: "notification-service",
      type: "service",
      status: "healthy",
      rps: 110,
      p95: 45,
      err: 0.05,
      isAffected: false,
      x: 440,
      y: 310,
    },
    {
      id: "payment-service",
      name: "payment-service",
      type: "service",
      status: "critical",
      rps: 190,
      p95: 850,
      err: 18.5,
      isRootCause: true,
      isAffected: true,
      x: 740,
      y: 190,
    },
    {
      id: "redis-session",
      name: "redis-session",
      type: "cache",
      status: "healthy",
      rps: 820,
      p95: 2.1,
      err: 0.0,
      isInferred: true,
      isAffected: false,
      x: 740,
      y: 70,
    },
    {
      id: "checkout-db",
      name: "checkout-db (PostgreSQL)",
      type: "database",
      status: "critical",
      rps: 380,
      p95: 1250,
      err: 22.0,
      isInferred: true,
      isAffected: true,
      x: 1040,
      y: 190,
    },
  ];

  const edges = [
    { from: "api-gateway", to: "auth-service", anomalous: false, label: "820 rps" },
    { from: "api-gateway", to: "order-service", anomalous: true, label: "420 rps · 6.2% err", cascade: true },
    { from: "api-gateway", to: "notification-service", anomalous: false, label: "110 rps" },
    { from: "auth-service", to: "redis-session", anomalous: false, label: "820 rps · 2.1ms" },
    { from: "order-service", to: "payment-service", anomalous: true, label: "190 rps · 18.5% err", cascade: true },
    { from: "payment-service", to: "checkout-db", anomalous: true, label: "380 rps · 1250ms p95", cascade: true },
  ];

  const activeNode = nodes.find((n) => n.id === selectedNode) || nodes[4];

  return (
    <div className="p-5 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-4">
      {/* Graph Section Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Network className="w-4 h-4 text-[var(--accent)]" />
          <h2 className="text-sm font-semibold tracking-tight text-[var(--color-text-primary)]">
            5-Service Dependency Topology & Failure Propagation
          </h2>
          <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-[var(--surface-raised)] border border-[var(--border)] text-[var(--color-text-secondary)]">
            Window: 45m
          </span>
        </div>

        {/* Legend */}
        <div className="flex items-center gap-3 text-xs text-[var(--color-text-secondary)]">
          <span className="flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-rose-500" /> Critical
          </span>
          <span className="flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-amber-500" /> Degraded
          </span>
          <span className="flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-emerald-500" /> Healthy
          </span>
          <span className="flex items-center gap-1.5">
            <span className="w-3 h-0.5 bg-rose-500 border-dashed" /> Incident Propagation
          </span>
        </div>
      </div>

      {/* SVG Canvas Container */}
      <div className="relative w-full overflow-x-auto rounded-xl border border-[var(--border)] bg-[var(--background-subtle)] p-2">
        <svg
          viewBox="0 0 1220 380"
          className="w-full min-w-[960px] h-auto select-none font-sans"
          style={{ maxHeight: "380px" }}
        >
          <defs>
            {/* Arrow markers */}
            <marker id="arrow-normal" viewBox="0 0 10 10" refX="28" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
              <path d="M 0 0 L 10 5 L 0 10 z" fill="var(--color-text-tertiary)" />
            </marker>
            <marker id="arrow-cascade" viewBox="0 0 10 10" refX="28" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
              <path d="M 0 0 L 10 5 L 0 10 z" fill="#FF453A" />
            </marker>
          </defs>

          {/* Directed Edges */}
          {edges.map((edge) => {
            const source = nodes.find((n) => n.id === edge.from)!;
            const target = nodes.find((n) => n.id === edge.to)!;
            const isCascade = edge.cascade;

            // Draw clean cubic bezier path
            const dx = target.x - source.x;
            const pathData = `M ${source.x + 85} ${source.y + 25} C ${source.x + dx / 2} ${source.y + 25}, ${target.x - dx / 2} ${target.y + 25}, ${target.x - 85} ${target.y + 25}`;

            return (
              <g key={`${edge.from}-${edge.to}`}>
                <path
                  d={pathData}
                  fill="none"
                  stroke={isCascade ? "#FF453A" : "var(--border)"}
                  strokeWidth={isCascade ? "2.5" : "1.5"}
                  strokeDasharray={isCascade ? "6,4" : undefined}
                  markerEnd={isCascade ? "url(#arrow-cascade)" : "url(#arrow-normal)"}
                  className={isCascade ? "animate-pulse" : ""}
                />
                {/* Edge Label Pill */}
                <rect
                  x={(source.x + target.x) / 2 - 45}
                  y={(source.y + target.y) / 2 + 10}
                  width="90"
                  height="18"
                  rx="4"
                  fill="var(--surface-raised)"
                  stroke={isCascade ? "#FF453A" : "var(--border)"}
                  strokeWidth="1"
                />
                <text
                  x={(source.x + target.x) / 2}
                  y={(source.y + target.y) / 2 + 23}
                  textAnchor="middle"
                  fontSize="9.5"
                  fontWeight="600"
                  fill={isCascade ? "#FF453A" : "var(--color-text-secondary)"}
                  fontFamily="monospace"
                >
                  {edge.label}
                </text>
              </g>
            );
          })}

          {/* Service & Inferred Nodes */}
          {nodes.map((node) => {
            const isSelected = selectedNode === node.id;
            const isRoot = node.isRootCause;

            let statusColor = "#30D158";
            let statusBadge = "Healthy";
            if (node.status === "critical") {
              statusColor = "#FF453A";
              statusBadge = "Critical";
            } else if (node.status === "degraded") {
              statusColor = "#FF9F0A";
              statusBadge = "Degraded";
            }

            return (
              <g
                key={node.id}
                transform={`translate(${node.x - 85}, ${node.y - 15})`}
                className="cursor-pointer transition-transform duration-150 hover:scale-[1.02]"
                onClick={() => setSelectedNode(node.id)}
              >
                {/* Root Cause Halo */}
                {isRoot && (
                  <rect
                    x="-6"
                    y="-6"
                    width="182"
                    height="92"
                    rx="16"
                    fill="none"
                    stroke="#FF453A"
                    strokeWidth="2"
                    strokeDasharray="4,4"
                    className="animate-spin-slow opacity-80"
                  />
                )}

                {/* Node Box */}
                <rect
                  x="0"
                  y="0"
                  width="170"
                  height="80"
                  rx="12"
                  fill="var(--surface)"
                  stroke={isSelected ? "var(--accent)" : isRoot ? "#FF453A" : "var(--border)"}
                  strokeWidth={isSelected || isRoot ? "2" : "1"}
                  className="shadow-sm"
                />

                {/* Status Dot */}
                <circle cx="16" cy="18" r="4.5" fill={statusColor} />
                {node.status !== "healthy" && (
                  <circle cx="16" cy="18" r="7.5" fill="none" stroke={statusColor} strokeWidth="1" opacity="0.6" />
                )}

                {/* Title */}
                <text
                  x="28"
                  y="22"
                  fontSize="12"
                  fontWeight="700"
                  fill="var(--color-text-primary)"
                >
                  {node.name.length > 17 ? node.name.slice(0, 16) + "…" : node.name}
                </text>

                {/* Badges / Inferred Tag */}
                {node.isInferred ? (
                  <text
                    x="16"
                    y="40"
                    fontSize="9.5"
                    fontWeight="600"
                    fill="var(--color-text-tertiary)"
                    fontFamily="monospace"
                  >
                    [Inferred {node.type}]
                  </text>
                ) : isRoot ? (
                  <text
                    x="16"
                    y="40"
                    fontSize="9.5"
                    fontWeight="700"
                    fill="#FF453A"
                    fontFamily="monospace"
                  >
                    ★ ROOT CAUSE (Sink)
                  </text>
                ) : (
                  <text
                    x="16"
                    y="40"
                    fontSize="9.5"
                    fill="var(--color-text-secondary)"
                  >
                    {node.type} &middot; {statusBadge}
                  </text>
                )}

                {/* Metrics Line */}
                <text
                  x="16"
                  y="58"
                  fontSize="10"
                  fontWeight="600"
                  fill="var(--color-text-secondary)"
                  fontFamily="monospace"
                >
                  {node.rps} rps &middot; p95: {node.p95}ms
                </text>

                {/* Error Rate Line */}
                <text
                  x="16"
                  y="72"
                  fontSize="10"
                  fontWeight="700"
                  fill={node.err > 1 ? "#FF453A" : "var(--color-text-tertiary)"}
                  fontFamily="monospace"
                >
                  Err: {node.err}% {node.err > 5 ? "(SURGE)" : ""}
                </text>
              </g>
            );
          })}
        </svg>
      </div>

      {/* Selected Node Quick Inspector Card */}
      <div className="p-3.5 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 text-xs">
        <div className="flex items-center gap-2.5">
          <div className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: activeNode.status === "critical" ? "#FF453A" : activeNode.status === "degraded" ? "#FF9F0A" : "#30D158" }} />
          <div>
            <span className="font-semibold text-[var(--color-text-primary)]">Selected: </span>
            <span className="font-mono font-bold text-[var(--accent)]">{activeNode.name}</span>
            {activeNode.isRootCause && (
              <span className="ml-2 px-2 py-0.5 rounded text-[10px] font-bold bg-rose-500/15 text-rose-500 border border-rose-500/30">
                Primary Root Cause Candidate
              </span>
            )}
            {activeNode.isInferred && (
              <span className="ml-2 px-2 py-0.5 rounded text-[10px] font-mono bg-[var(--surface)] text-[var(--color-text-secondary)] border border-[var(--border)]">
                Inferred Telemetry Dependency
              </span>
            )}
          </div>
        </div>

        <div className="flex items-center gap-4 font-mono text-[var(--color-text-secondary)]">
          <span>Throughput: <strong className="text-[var(--color-text-primary)]">{activeNode.rps} req/s</strong></span>
          <span>p95: <strong className="text-[var(--color-text-primary)]">{activeNode.p95} ms</strong></span>
          <span>Error Rate: <strong className={activeNode.err > 1 ? "text-rose-500" : "text-emerald-500"}>{activeNode.err}%</strong></span>
        </div>
      </div>
    </div>
  );
}

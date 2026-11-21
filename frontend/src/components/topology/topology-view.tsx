"use client";

import React, { useState, useEffect, useMemo, useRef } from "react";
import {
  Network,
  ZoomIn,
  ZoomOut,
  Maximize2,
  Filter,
  Flame,
  AlertTriangle,
  Server,
  Database,
  Globe,
  HardDrive,
  Info,
  X,
  ArrowRight,
  PlusCircle,
  HelpCircle,
} from "lucide-react";
import { api } from "@/lib/api-client";
import {
  ServiceTopologyResponse,
  TopologyNode,
  TopologyEdge,
  IncidentItem,
} from "@/types/api";

interface TopologyViewProps {
  onNavigateToIncidents: () => void;
  onNavigateToSettings: () => void;
}

export function TopologyView({
  onNavigateToIncidents,
  onNavigateToSettings,
}: TopologyViewProps) {
  const [topologyData, setTopologyData] = useState<ServiceTopologyResponse | null>(null);
  const [incidents, setIncidents] = useState<IncidentItem[]>([]);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  // Interactive controls state
  const [zoom, setZoom] = useState<number>(1);
  const [pan, setPan] = useState<{ x: number; y: number }>({ x: 0, y: 0 });
  const [isDragging, setIsDragging] = useState<boolean>(false);
  const [dragStart, setDragStart] = useState<{ x: number; y: number }>({ x: 0, y: 0 });

  const [filterUnhealthy, setFilterUnhealthy] = useState<boolean>(false);
  const [selectedIncidentId, setSelectedIncidentId] = useState<string>("none");
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [hoveredItem, setHoveredItem] = useState<{
    type: "node" | "edge";
    data: any;
    x: number;
    y: number;
  } | null>(null);

  const containerRef = useRef<HTMLDivElement>(null);

  const fetchTopology = async () => {
    setIsLoading(true);
    setError(null);
    try {
      const [topoRes, incRes] = await Promise.all([
        api.services.topology(3600),
        api.incidents.list({ status: "open", limit: 10 }),
      ]);
      setTopologyData(topoRes);
      setIncidents(incRes.incidents || []);
    } catch (err: any) {
      setError(err?.detail || "Failed to load service topology graph.");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchTopology();
  }, []);

  // Process nodes & edges with "unattributed" grouping for empty and unknown_service names
  const { processedNodes, processedEdges } = useMemo(() => {
    if (!topologyData) return { processedNodes: [], processedEdges: [] };

    const rawNodes = topologyData.nodes || [];
    const rawEdges = topologyData.edges || [];

    let hasUnattributed = false;
    let unattributedCalls = 0;
    let unattributedErrors = 0;

    const nodeMap = new Map<string, TopologyNode>();

    for (const node of rawNodes) {
      const isUnattributed =
        !node.name ||
        node.name.trim() === "" ||
        node.name.toLowerCase() === "unknown_service" ||
        node.id.toLowerCase() === "unknown_service";

      if (isUnattributed) {
        hasUnattributed = true;
        unattributedCalls += node.throughput_rps || 0;
        unattributedErrors += (node.error_rate || 0) * (node.throughput_rps || 0);
      } else {
        nodeMap.set(node.id, node);
      }
    }

    if (hasUnattributed) {
      nodeMap.set("unattributed", {
        id: "unattributed",
        name: "Unattributed Service",
        type: "external" as any,
        status: "healthy" as any,
        environment: "production",
        throughput_rps: unattributedCalls,
        error_rate: unattributedCalls > 0 ? unattributedErrors / unattributedCalls : 0,
        p95_latency_ms: 0,
        is_inferred: true,
      });
    }

    const cleanEdges: TopologyEdge[] = [];
    for (const edge of rawEdges) {
      let src = edge.source;
      let tgt = edge.target;

      if (!src || src.toLowerCase() === "unknown_service" || src.trim() === "") {
        src = "unattributed";
      }
      if (!tgt || tgt.toLowerCase() === "unknown_service" || tgt.trim() === "") {
        tgt = "unattributed";
      }

      cleanEdges.push({
        ...edge,
        source: src,
        target: tgt,
      });
    }

    return {
      processedNodes: Array.from(nodeMap.values()),
      processedEdges: cleanEdges,
    };
  }, [topologyData]);

  // Selected incident details for path highlighting
  const activeIncident = useMemo(() => {
    if (selectedIncidentId === "none") return null;
    return incidents.find((i) => i.id === selectedIncidentId) || null;
  }, [selectedIncidentId, incidents]);

  // Filtered nodes based on health filter
  const visibleNodes = useMemo(() => {
    if (!filterUnhealthy) return processedNodes;
    return processedNodes.filter(
      (n) => n.status !== "healthy" || (n.error_rate && n.error_rate > 1)
    );
  }, [processedNodes, filterUnhealthy]);

  const visibleNodeIds = useMemo(() => new Set(visibleNodes.map((n) => n.id)), [visibleNodes]);

  const visibleEdges = useMemo(() => {
    return processedEdges.filter(
      (e) => visibleNodeIds.has(e.source) && visibleNodeIds.has(e.target)
    );
  }, [processedEdges, visibleNodeIds]);

  // Layout Algorithm: 4-tier DAG positioning to support up to 30+ nodes cleanly
  const layout = useMemo(() => {
    const positions = new Map<string, { x: number; y: number }>();
    if (visibleNodes.length === 0) return { positions, width: 1000, height: 600 };

    // Categorize nodes by tier
    const tiers: { [tier: number]: TopologyNode[] } = { 0: [], 1: [], 2: [], 3: [] };

    // Find in-degrees
    const inDegree = new Map<string, number>();
    visibleNodes.forEach((n) => inDegree.set(n.id, 0));
    visibleEdges.forEach((e) => {
      inDegree.set(e.target, (inDegree.get(e.target) || 0) + 1);
    });

    for (const node of visibleNodes) {
      if (node.is_inferred || node.type !== "service" || node.id === "unattributed") {
        tiers[3].push(node); // Inferred databases, caches, external
      } else if ((inDegree.get(node.id) || 0) === 0) {
        tiers[0].push(node); // Entrypoint / Frontend / Gateway
      } else if ((node.throughput_rps || 0) > 100) {
        tiers[1].push(node); // Core intermediate services
      } else {
        tiers[2].push(node); // Downstream services
      }
    }

    const tierX = [120, 420, 720, 1020];
    let maxHeight = 600;

    for (let t = 0; t <= 3; t++) {
      const nodesInTier = tiers[t];
      const count = nodesInTier.length;
      const verticalSpacing = 110;
      const totalTierHeight = count * verticalSpacing;
      if (totalTierHeight > maxHeight) maxHeight = totalTierHeight;

      const startY = 80;
      nodesInTier.forEach((node, idx) => {
        positions.set(node.id, {
          x: tierX[t],
          y: startY + idx * verticalSpacing,
        });
      });
    }

    return {
      positions,
      width: 1200,
      height: Math.max(600, maxHeight + 100),
    };
  }, [visibleNodes, visibleEdges]);

  // Pan / Drag handlers
  const handleMouseDown = (e: React.MouseEvent) => {
    if ((e.target as HTMLElement).closest(".node-card") || (e.target as HTMLElement).closest("button")) {
      return;
    }
    setIsDragging(true);
    setDragStart({ x: e.clientX - pan.x, y: e.clientY - pan.y });
  };

  const handleMouseMove = (e: React.MouseEvent) => {
    if (isDragging) {
      setPan({
        x: e.clientX - dragStart.x,
        y: e.clientY - dragStart.y,
      });
    }
  };

  const handleMouseUp = () => {
    setIsDragging(false);
  };

  const handleResetZoom = () => {
    setZoom(1);
    setPan({ x: 0, y: 0 });
  };

  // Inspect node drawer data
  const inspectedNode = useMemo(() => {
    if (!selectedNodeId) return null;
    return processedNodes.find((n) => n.id === selectedNodeId) || null;
  }, [selectedNodeId, processedNodes]);

  const upstreamCallers = useMemo(() => {
    if (!selectedNodeId) return [];
    return processedEdges.filter((e) => e.target === selectedNodeId);
  }, [selectedNodeId, processedEdges]);

  const downstreamCallees = useMemo(() => {
    if (!selectedNodeId) return [];
    return processedEdges.filter((e) => e.source === selectedNodeId);
  }, [selectedNodeId, processedEdges]);

  if (isLoading && !topologyData) {
    return (
      <div
        role="status"
        aria-live="polite"
        className="flex h-96 flex-col items-center justify-center space-y-3"
      >
        <div className="h-8 w-8 animate-spin rounded-full border-2 border-[var(--border)] border-t-[var(--accent)]" />
        <p className="text-xs text-[var(--color-text-secondary)]">Analyzing service dependencies & rollups...</p>
      </div>
    );
  }

  if (error && !topologyData) {
    return (
      <div
        role="alert"
        className="p-6 rounded-2xl border border-rose-500/20 bg-rose-500/10 text-center space-y-3"
      >
        <AlertTriangle className="w-8 h-8 text-rose-500 mx-auto" />
        <h3 className="text-sm font-semibold text-[var(--color-text-primary)]">Topology Error</h3>
        <p className="text-xs text-[var(--color-text-secondary)]">{error}</p>
        <button
          onClick={fetchTopology}
          className="px-3 py-1.5 text-xs font-semibold rounded-xl bg-[var(--color-text-primary)] text-[var(--background)]"
        >
          Retry
        </button>
      </div>
    );
  }

  // Empty State: Org with zero telemetry
  if (processedNodes.length === 0) {
    return (
      <div
        role="region"
        aria-label="Empty Topology State"
        className="p-12 text-center rounded-2xl border border-dashed border-[var(--border)] bg-[var(--surface)] space-y-4 max-w-xl mx-auto my-12"
      >
        <div className="w-12 h-12 rounded-2xl bg-[var(--surface-raised)] border border-[var(--border)] flex items-center justify-center mx-auto text-[var(--color-text-tertiary)]">
          <Network className="w-6 h-6" />
        </div>
        <div className="space-y-1">
          <h2 className="text-base font-semibold text-[var(--color-text-primary)]">
            No Service Topology Discovered
          </h2>
          <p className="text-xs text-[var(--color-text-secondary)] leading-relaxed">
            No service spans or peer dependency relationships have been recorded for this organization.
            Stream telemetry with an API key to automatically construct the dependency graph.
          </p>
        </div>
        <div className="pt-2">
          <button
            onClick={onNavigateToSettings}
            className="inline-flex items-center gap-2 px-4 py-2 text-xs font-semibold rounded-xl bg-[var(--color-text-primary)] text-[var(--background)] hover:opacity-90 transition-opacity"
          >
            <PlusCircle className="w-4 h-4" />
            <span>Generate API Key & Begin Ingestion</span>
          </button>
        </div>
      </div>
    );
  }

  return (
    <div
      className="relative flex flex-col h-[calc(100vh-140px)] rounded-2xl border border-[var(--border)] bg-[var(--surface)] overflow-hidden"
      role="region"
      aria-label="Service Dependency Topology Graph"
    >
      {/* 1. Header Toolbar with Controls */}
      <div className="flex flex-wrap items-center justify-between gap-3 p-4 border-b border-[var(--border)] bg-[var(--surface-raised)] z-10">
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2">
            <Network className="w-4 h-4 text-cyan-500" />
            <h1 className="text-sm font-semibold text-[var(--color-text-primary)]">
              Service Dependency Topology
            </h1>
          </div>
          <span className="px-2 py-0.5 rounded text-[11px] font-mono bg-[var(--surface)] border border-[var(--border)] text-[var(--color-text-secondary)]">
            {visibleNodes.length} nodes · {visibleEdges.length} edges
          </span>
        </div>

        {/* Action Controls */}
        <div className="flex items-center gap-2">
          {/* Highlight Incident Path Dropdown */}
          <div className="flex items-center gap-1.5 text-xs text-[var(--color-text-secondary)]">
            <Flame className="w-3.5 h-3.5 text-rose-500" />
            <label htmlFor="incident-highlight-select" className="sr-only">Highlight Incident</label>
            <select
              id="incident-highlight-select"
              aria-label="Highlight Incident Path"
              value={selectedIncidentId}
              onChange={(e) => setSelectedIncidentId(e.target.value)}
              className="text-xs rounded-xl border border-[var(--border)] bg-[var(--surface)] px-2.5 py-1.5 text-[var(--color-text-primary)] focus:outline-none focus:ring-1 focus:ring-[var(--accent)]"
            >
              <option value="none">Highlight Incident Path (None)</option>
              {incidents.map((inc) => (
                <option key={inc.id} value={inc.id}>
                  {inc.title.slice(0, 36)}... ({inc.root_cause_service})
                </option>
              ))}
            </select>
          </div>

          {/* Filter Unhealthy Nodes */}
          <button
            onClick={() => setFilterUnhealthy((prev) => !prev)}
            className={`flex items-center gap-1 px-3 py-1.5 text-xs font-medium rounded-xl border transition-colors ${
              filterUnhealthy
                ? "bg-rose-500/10 border-rose-500/30 text-rose-600 dark:text-rose-400 font-semibold"
                : "border-[var(--border)] bg-[var(--surface)] text-[var(--color-text-secondary)] hover:bg-[var(--surface-raised)]"
            }`}
          >
            <Filter className="w-3 h-3" />
            <span>Unhealthy Only</span>
          </button>

          {/* Zoom Controls */}
          <div className="flex items-center rounded-xl border border-[var(--border)] bg-[var(--surface)] p-0.5">
            <button
              onClick={() => setZoom((z) => Math.min(2.5, z + 0.15))}
              aria-label="Zoom in"
              className="p-1 hover:bg-[var(--surface-raised)] rounded-lg text-[var(--color-text-secondary)]"
            >
              <ZoomIn className="w-3.5 h-3.5" />
            </button>
            <span className="px-1.5 text-[10px] font-mono text-[var(--color-text-tertiary)]">
              {(zoom * 100).toFixed(0)}%
            </span>
            <button
              onClick={() => setZoom((z) => Math.max(0.4, z - 0.15))}
              aria-label="Zoom out"
              className="p-1 hover:bg-[var(--surface-raised)] rounded-lg text-[var(--color-text-secondary)]"
            >
              <ZoomOut className="w-3.5 h-3.5" />
            </button>
            <button
              onClick={handleResetZoom}
              aria-label="Reset zoom and center"
              className="p-1 hover:bg-[var(--surface-raised)] rounded-lg text-[var(--color-text-secondary)]"
            >
              <Maximize2 className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </div>

      {/* 2. Main Interactive SVG Canvas */}
      <div
        ref={containerRef}
        onMouseDown={handleMouseDown}
        onMouseMove={handleMouseMove}
        onMouseUp={handleMouseUp}
        className={`relative flex-1 w-full h-full overflow-hidden cursor-${isDragging ? "grabbing" : "grab"}`}
      >
        <svg
          className="w-full h-full select-none"
          style={{
            transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
            transformOrigin: "0 0",
            transition: isDragging ? "none" : "transform 0.1s ease-out",
          }}
          width={layout.width}
          height={layout.height}
        >
          <defs>
            {/* Standard Arrow Marker */}
            <marker
              id="edge-arrow"
              viewBox="0 0 10 10"
              refX="10"
              refY="5"
              markerWidth="6"
              markerHeight="6"
              orient="auto-start-reverse"
            >
              <path d="M 0 0 L 10 5 L 0 10 z" fill="var(--color-text-tertiary)" opacity="0.6" />
            </marker>
            {/* Active Incident Path Arrow Marker */}
            <marker
              id="edge-arrow-incident"
              viewBox="0 0 10 10"
              refX="10"
              refY="5"
              markerWidth="7"
              markerHeight="7"
              orient="auto-start-reverse"
            >
              <path d="M 0 0 L 10 5 L 0 10 z" fill="#ef4444" />
            </marker>
            {/* Anomalous Edge Arrow Marker */}
            <marker
              id="edge-arrow-anomalous"
              viewBox="0 0 10 10"
              refX="10"
              refY="5"
              markerWidth="6"
              markerHeight="6"
              orient="auto-start-reverse"
            >
              <path d="M 0 0 L 10 5 L 0 10 z" fill="#f59e0b" />
            </marker>
          </defs>

          {/* Render Directed Edges */}
          {visibleEdges.map((edge) => {
            const srcPos = layout.positions.get(edge.source);
            const tgtPos = layout.positions.get(edge.target);
            if (!srcPos || !tgtPos) return null;

            // Compute connection points (from right edge of source card to left edge of target card)
            const sx = srcPos.x + 190;
            const sy = srcPos.y + 40;
            const tx = tgtPos.x;
            const ty = tgtPos.y + 40;

            const isIncidentEdge =
              activeIncident &&
              (edge.source === activeIncident.root_cause_service ||
                activeIncident.affected_services.includes(edge.source)) &&
              (edge.target === activeIncident.root_cause_service ||
                activeIncident.affected_services.includes(edge.target));

            const isAnomalous = (edge.error_rate || 0) > 5 || edge.is_anomalous;

            const strokeColor = isIncidentEdge
              ? "#ef4444"
              : isAnomalous
              ? "#f59e0b"
              : "var(--border)";
            const strokeWidth = isIncidentEdge ? 3 : isAnomalous ? 2 : 1.5;
            const marker = isIncidentEdge
              ? "url(#edge-arrow-incident)"
              : isAnomalous
              ? "url(#edge-arrow-anomalous)"
              : "url(#edge-arrow)";

            // Cubic bezier control points
            const dx = Math.abs(tx - sx) / 2;
            const pathD = `M ${sx} ${sy} C ${sx + dx} ${sy}, ${tx - dx} ${ty}, ${tx} ${ty}`;

            // Midpoint for edge metric label
            const mx = (sx + tx) / 2;
            const my = (sy + ty) / 2 - 8;

            const isDimmed = activeIncident && !isIncidentEdge;

            return (
              <g
                key={edge.id}
                className="transition-opacity duration-200"
                opacity={isDimmed ? 0.2 : 1}
                onMouseEnter={(e) =>
                  setHoveredItem({
                    type: "edge",
                    data: edge,
                    x: e.clientX,
                    y: e.clientY,
                  })
                }
                onMouseLeave={() => setHoveredItem(null)}
              >
                <path
                  d={pathD}
                  fill="none"
                  stroke={strokeColor}
                  strokeWidth={strokeWidth}
                  markerEnd={marker}
                  className="cursor-pointer hover:stroke-[var(--accent)]"
                />
                {/* Edge volume & error label */}
                <rect
                  x={mx - 32}
                  y={my - 8}
                  width="64"
                  height="16"
                  rx="4"
                  fill="var(--surface-raised)"
                  stroke="var(--border)"
                  strokeWidth="0.5"
                />
                <text
                  x={mx}
                  y={my + 4}
                  textAnchor="middle"
                  fontSize="9"
                  fill={isAnomalous ? "#ef4444" : "var(--color-text-secondary)"}
                  fontWeight="600"
                  fontFamily="monospace"
                >
                  {edge.throughput_rps} rps
                </text>
              </g>
            );
          })}

          {/* Render Nodes as SVG foreignObjects to render full interactive HTML cards */}
          {visibleNodes.map((node) => {
            const pos = layout.positions.get(node.id);
            if (!pos) return null;

            const isRootCause = activeIncident && node.id === activeIncident.root_cause_service;
            const isAffected =
              activeIncident && activeIncident.affected_services.includes(node.id);
            const isDimmed = activeIncident && !isRootCause && !isAffected;

            const isSelected = selectedNodeId === node.id;

            return (
              <foreignObject
                key={node.id}
                x={pos.x}
                y={pos.y}
                width="190"
                height="80"
                className="overflow-visible"
              >
                <div
                  tabIndex={0}
                  role="button"
                  onClick={() => setSelectedNodeId(node.id)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      setSelectedNodeId(node.id);
                    }
                  }}
                  onMouseEnter={(e) => {
                    const rect = (e.currentTarget as HTMLElement).getBoundingClientRect();
                    setHoveredItem({
                      type: "node",
                      data: node,
                      x: rect.right + 10,
                      y: rect.top,
                    });
                  }}
                  onMouseLeave={() => setHoveredItem(null)}
                  className={`node-card group p-2.5 rounded-xl border bg-[var(--surface-raised)] transition-all cursor-pointer focus:outline-none focus:ring-2 focus:ring-[var(--accent)] ${
                    isRootCause
                      ? "border-rose-500 shadow-lg shadow-rose-500/20 ring-2 ring-rose-500"
                      : isAffected
                      ? "border-amber-500 shadow-md shadow-amber-500/10"
                      : isSelected
                      ? "border-[var(--accent)] ring-2 ring-[var(--accent)]"
                      : "border-[var(--border)] hover:border-[var(--color-text-tertiary)]"
                  } ${isDimmed ? "opacity-30" : "opacity-100"}`}
                >
                  {/* Card Header: Node icon, name and inferred label */}
                  <div className="flex items-center justify-between gap-1.5">
                    <div className="flex items-center gap-1.5 truncate">
                      {node.type === "database" ? (
                        <Database className="w-3.5 h-3.5 text-purple-500 shrink-0" />
                      ) : node.type === "cache" ? (
                        <HardDrive className="w-3.5 h-3.5 text-emerald-500 shrink-0" />
                      ) : node.type === "external" || node.id === "unattributed" ? (
                        <Globe className="w-3.5 h-3.5 text-blue-500 shrink-0" />
                      ) : (
                        <Server className="w-3.5 h-3.5 text-cyan-500 shrink-0" />
                      )}
                      <span className="text-xs font-semibold text-[var(--color-text-primary)] truncate">
                        {node.name}
                      </span>
                    </div>

                    <span
                      className={`w-2 h-2 rounded-full shrink-0 ${
                        node.status === "critical"
                          ? "bg-rose-500 animate-pulse"
                          : node.status === "degraded"
                          ? "bg-amber-500"
                          : "bg-emerald-500"
                      }`}
                    />
                  </div>

                  {/* Badges: Inferred badge if applicable */}
                  <div className="flex items-center gap-1 mt-1">
                    {node.is_inferred && (
                      <span className="px-1.5 py-0.2 rounded text-[9px] font-semibold bg-cyan-500/10 text-cyan-800 dark:text-cyan-300 border border-cyan-500/20">
                        Inferred
                      </span>
                    )}
                    {isRootCause && (
                      <span className="px-1.5 py-0.2 rounded text-[9px] font-semibold bg-rose-500/10 text-rose-800 dark:text-rose-300 border border-rose-500/20">
                        Root Cause
                      </span>
                    )}
                  </div>

                  {/* Node Metrics Footer */}
                  <div className="flex items-center justify-between text-[10px] text-[var(--color-text-secondary)] font-mono mt-2 pt-1.5 border-t border-[var(--border)]">
                    <span>{node.throughput_rps || 0} rps</span>
                    <span
                      className={
                        (node.error_rate || 0) > 5
                          ? "text-rose-700 dark:text-rose-400 font-bold"
                          : (node.error_rate || 0) > 1
                          ? "text-amber-800 dark:text-amber-400 font-medium"
                          : "text-emerald-800 dark:text-emerald-400"
                      }
                    >
                      {(node.error_rate || 0).toFixed(1)}% err
                    </span>
                    <span>{(node.p95_latency_ms || 0).toFixed(0)}ms</span>
                  </div>
                </div>
              </foreignObject>
            );
          })}
        </svg>

        {/* 3. Hover Details Tooltip */}
        {hoveredItem && !isDragging && (
          <div
            className="fixed z-50 pointer-events-none p-3 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] shadow-xl text-xs space-y-1.5 max-w-xs"
            style={{ left: hoveredItem.x, top: hoveredItem.y }}
          >
            {hoveredItem.type === "node" ? (
              <>
                <div className="font-semibold text-[var(--color-text-primary)]">
                  {hoveredItem.data.name}
                </div>
                <div className="text-[11px] text-[var(--color-text-secondary)] space-y-0.5">
                  <div>Type: <span className="font-mono">{hoveredItem.data.type}</span></div>
                  <div>Health: <span className="font-mono">{hoveredItem.data.status}</span></div>
                  <div>Throughput: <span className="font-mono">{hoveredItem.data.throughput_rps} rps</span></div>
                  <div>Error Rate: <span className="font-mono">{hoveredItem.data.error_rate}%</span></div>
                  <div>p95 Latency: <span className="font-mono">{hoveredItem.data.p95_latency_ms} ms</span></div>
                  {hoveredItem.data.is_inferred && (
                    <div className="text-cyan-800 dark:text-cyan-300 font-medium">Inferred from client span attributes</div>
                  )}
                </div>
              </>
            ) : (
              <>
                <div className="font-semibold text-[var(--color-text-primary)]">
                  {hoveredItem.data.source} → {hoveredItem.data.target}
                </div>
                <div className="text-[11px] text-[var(--color-text-secondary)] space-y-0.5">
                  <div>Call Volume: <span className="font-mono">{hoveredItem.data.call_volume} calls</span></div>
                  <div>Throughput: <span className="font-mono">{hoveredItem.data.throughput_rps} rps</span></div>
                  <div>Error Rate: <span className="font-mono">{hoveredItem.data.error_rate}%</span></div>
                  <div>p95 Latency: <span className="font-mono">{hoveredItem.data.p95_latency_ms} ms</span></div>
                </div>
              </>
            )}
          </div>
        )}

        {/* 4. Click to Inspect Node Details Side Drawer */}
        {inspectedNode && (
          <div
            role="dialog"
            aria-label="Node Inspector"
            className="absolute top-0 right-0 h-full w-80 border-l border-[var(--border)] bg-[var(--surface)] p-5 shadow-2xl z-20 overflow-y-auto space-y-5 animate-in slide-in-from-right"
          >
            <div className="flex items-start justify-between">
              <div>
                <span className="text-[10px] font-mono text-[var(--color-text-tertiary)] uppercase tracking-wider">
                  Service Inspector
                </span>
                <h2 className="text-sm font-bold text-[var(--color-text-primary)]">
                  {inspectedNode.name}
                </h2>
              </div>
              <button
                onClick={() => setSelectedNodeId(null)}
                aria-label="Close Inspector"
                className="p-1 rounded-lg hover:bg-[var(--surface-raised)] text-[var(--color-text-tertiary)] hover:text-[var(--color-text-primary)]"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {/* Inferred Status */}
            {inspectedNode.is_inferred && (
              <div className="p-3 rounded-xl border border-cyan-500/20 bg-cyan-500/10 text-xs text-cyan-700 dark:text-cyan-300 space-y-1">
                <div className="font-semibold flex items-center gap-1.5">
                  <Info className="w-3.5 h-3.5" />
                  <span>Inferred Dependency</span>
                </div>
                <p className="text-[11px] opacity-90">
                  This database, cache, or external service node was automatically inferred from client-side RPC/HTTP spans.
                </p>
              </div>
            )}

            {/* Metrics Grid */}
            <div className="grid grid-cols-2 gap-2 text-xs">
              <div className="p-2.5 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)]">
                <span className="text-[10px] text-[var(--color-text-tertiary)]">Throughput</span>
                <div className="text-base font-bold text-[var(--color-text-primary)]">
                  {inspectedNode.throughput_rps} <span className="text-xs font-normal">rps</span>
                </div>
              </div>
              <div className="p-2.5 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)]">
                <span className="text-[10px] text-[var(--color-text-tertiary)]">Error Rate</span>
                <div
                  className={`text-base font-bold ${
                    (inspectedNode.error_rate || 0) > 1 ? "text-rose-700 dark:text-rose-400" : "text-emerald-800 dark:text-emerald-400"
                  }`}
                >
                  {(inspectedNode.error_rate || 0).toFixed(2)}%
                </div>
              </div>
              <div className="p-2.5 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)]">
                <span className="text-[10px] text-[var(--color-text-tertiary)]">p95 Latency</span>
                <div className="text-base font-bold text-[var(--color-text-primary)]">
                  {(inspectedNode.p95_latency_ms || 0).toFixed(0)} <span className="text-xs font-normal">ms</span>
                </div>
              </div>
              <div className="p-2.5 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)]">
                <span className="text-[10px] text-[var(--color-text-tertiary)]">Health</span>
                <div className="text-base font-bold text-[var(--color-text-primary)] capitalize">
                  {inspectedNode.status}
                </div>
              </div>
            </div>

            {/* Upstream Callers */}
            <div className="space-y-2">
              <h3 className="text-xs font-semibold text-[var(--color-text-primary)] uppercase tracking-wider">
                Upstream Callers ({upstreamCallers.length})
              </h3>
              {upstreamCallers.length === 0 ? (
                <div className="p-3 text-center text-[11px] text-[var(--color-text-tertiary)] rounded-xl border border-dashed border-[var(--border)]">
                  No upstream callers (Entrypoint service)
                </div>
              ) : (
                <div className="space-y-1.5">
                  {upstreamCallers.map((e) => (
                    <div
                      key={e.id}
                      className="p-2 rounded-lg border border-[var(--border)] bg-[var(--surface-raised)] text-xs flex items-center justify-between"
                    >
                      <span className="font-semibold text-[var(--color-text-primary)]">{e.source}</span>
                      <span className="font-mono text-[10px] text-[var(--color-text-secondary)]">
                        {e.throughput_rps} rps · {e.error_rate}% err
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Downstream Callees */}
            <div className="space-y-2">
              <h3 className="text-xs font-semibold text-[var(--color-text-primary)] uppercase tracking-wider">
                Downstream Dependencies ({downstreamCallees.length})
              </h3>
              {downstreamCallees.length === 0 ? (
                <div className="p-3 text-center text-[11px] text-[var(--color-text-tertiary)] rounded-xl border border-dashed border-[var(--border)]">
                  No downstream dependencies (Terminal leaf node)
                </div>
              ) : (
                <div className="space-y-1.5">
                  {downstreamCallees.map((e) => (
                    <div
                      key={e.id}
                      className="p-2 rounded-lg border border-[var(--border)] bg-[var(--surface-raised)] text-xs flex items-center justify-between"
                    >
                      <span className="font-semibold text-[var(--color-text-primary)]">{e.target}</span>
                      <span className="font-mono text-[10px] text-[var(--color-text-secondary)]">
                        {e.throughput_rps} rps · {e.p95_latency_ms}ms
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

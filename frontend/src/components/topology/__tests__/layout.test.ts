import { describe, it, expect } from "vitest";
import { computeTopologyLayout, GraphNode, GraphEdge } from "../layout";

describe("Dynamic Graph Topology Layout Engine", () => {
  it("1. Lays out a standard multi-tier DAG without hardcoded service names or tiers", () => {
    const nodes: GraphNode[] = [
      { id: "gateway-alpha", name: "Gateway Alpha" },
      { id: "auth-subsystem", name: "Auth Subsystem" },
      { id: "payment-pipeline", name: "Payment Pipeline" },
      { id: "ledger-db", name: "Ledger DB", is_inferred: true },
    ];

    const edges: GraphEdge[] = [
      { id: "e1", source: "gateway-alpha", target: "auth-subsystem" },
      { id: "e2", source: "gateway-alpha", target: "payment-pipeline" },
      { id: "e3", source: "payment-pipeline", target: "ledger-db" },
    ];

    const result = computeTopologyLayout(nodes, edges);

    // Verify all nodes have non-null, finite coordinates
    expect(result.positions.size).toBe(4);
    for (const node of nodes) {
      const pos = result.positions.get(node.id);
      expect(pos).toBeDefined();
      expect(pos!.x).toBeGreaterThan(0);
      expect(pos!.y).toBeGreaterThan(0);
      expect(Number.isFinite(pos!.x)).toBe(true);
      expect(Number.isFinite(pos!.y)).toBe(true);
    }

    // Verify topological ordering: Gateway (Tier 0) < Pipeline (Tier 1) < DB (Tier 2)
    const tierGateway = result.nodeTiers.get("gateway-alpha")!;
    const tierAuth = result.nodeTiers.get("auth-subsystem")!;
    const tierPayment = result.nodeTiers.get("payment-pipeline")!;
    const tierLedger = result.nodeTiers.get("ledger-db")!;

    expect(tierGateway).toBe(0);
    expect(tierAuth).toBe(1);
    expect(tierPayment).toBe(1);
    expect(tierLedger).toBe(2);

    expect(result.positions.get("gateway-alpha")!.x).toBeLessThan(
      result.positions.get("payment-pipeline")!.x
    );
    expect(result.positions.get("payment-pipeline")!.x).toBeLessThan(
      result.positions.get("ledger-db")!.x
    );
  });

  it("2. Correctly handles and lays out a directed graph containing a cycle", () => {
    // Cyclic topology: service-a -> service-b -> service-c -> service-a
    const nodes: GraphNode[] = [
      { id: "service-a", name: "Service A" },
      { id: "service-b", name: "Service B" },
      { id: "service-c", name: "Service C" },
    ];

    const edges: GraphEdge[] = [
      { id: "cycle-1", source: "service-a", target: "service-b" },
      { id: "cycle-2", source: "service-b", target: "service-c" },
      { id: "cycle-3", source: "service-c", target: "service-a" },
    ];

    const result = computeTopologyLayout(nodes, edges);

    // Assert layout does not infinite loop or produce NaN
    expect(result.positions.size).toBe(3);
    for (const node of nodes) {
      const pos = result.positions.get(node.id);
      expect(pos).toBeDefined();
      expect(Number.isFinite(pos!.x)).toBe(true);
      expect(Number.isFinite(pos!.y)).toBe(true);
      expect(pos!.x).toBeGreaterThan(0);
      expect(pos!.y).toBeGreaterThan(0);
    }

    // Assert that every node in the cycle has a distinct or valid tier
    expect(result.nodeTiers.size).toBe(3);
  });

  it("3. Correctly handles and lays out an isolated node with zero incoming or outgoing edges", () => {
    // Graph with connected component + completely isolated service
    const nodes: GraphNode[] = [
      { id: "ingress-proxy", name: "Ingress Proxy" },
      { id: "backend-worker", name: "Backend Worker" },
      { id: "standalone-orphan-svc", name: "Standalone Orphan Svc" },
    ];

    const edges: GraphEdge[] = [
      { id: "e1", source: "ingress-proxy", target: "backend-worker" },
    ];

    const result = computeTopologyLayout(nodes, edges);

    // All 3 nodes must have valid coordinates
    expect(result.positions.size).toBe(3);
    const isolatedPos = result.positions.get("standalone-orphan-svc");
    expect(isolatedPos).toBeDefined();
    expect(isolatedPos!.x).toBeGreaterThan(0);
    expect(isolatedPos!.y).toBeGreaterThan(0);
    expect(Number.isFinite(isolatedPos!.x)).toBe(true);
    expect(Number.isFinite(isolatedPos!.y)).toBe(true);

    // Isolated node gets assigned to a valid tier without errors
    expect(result.nodeTiers.has("standalone-orphan-svc")).toBe(true);

    // Check positions do not overlap exactly
    const posA = result.positions.get("ingress-proxy")!;
    const posB = result.positions.get("backend-worker")!;
    const posIso = isolatedPos!;

    expect(posA.x !== posB.x || posA.y !== posB.y).toBe(true);
    expect(posA.x !== posIso.x || posA.y !== posIso.y).toBe(true);
  });
});

/**
 * MicroInsight Graph Topology Dynamic Layout Engine
 * 
 * Computes multi-tier DAG positions for arbitrary directed graphs G = (V, E).
 * Zero hardcoded service names or tiers.
 * Robust against:
 * 1. Cycles (e.g. A -> B -> C -> A or bidirectional dependencies).
 * 2. Isolated nodes (zero in-degree and zero out-degree).
 * 3. Disconnected subgraphs.
 * 4. Multi-root entrypoints and deep cascading pipelines.
 */

export interface GraphNode {
  id: string;
  name?: string;
  type?: string;
  is_inferred?: boolean;
  [key: string]: any;
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  [key: string]: any;
}

export interface LayoutOptions {
  nodeWidth?: number;
  nodeHeight?: number;
  horizontalSpacing?: number;
  verticalSpacing?: number;
  startX?: number;
  startY?: number;
  minWidth?: number;
  minHeight?: number;
}

export interface TopologyLayoutResult {
  positions: Map<string, { x: number; y: number }>;
  nodeTiers: Map<string, number>;
  tiers: Map<number, GraphNode[]>;
  width: number;
  height: number;
}

/**
 * Computes 2D coordinates (x, y) for nodes using cycle-safe topological longest-path leveling.
 */
export function computeTopologyLayout(
  nodes: GraphNode[],
  edges: GraphEdge[],
  options: LayoutOptions = {}
): TopologyLayoutResult {
  const {
    horizontalSpacing = 300,
    verticalSpacing = 110,
    startX = 100,
    startY = 80,
    minWidth = 1000,
    minHeight = 600,
  } = options;

  const positions = new Map<string, { x: number; y: number }>();
  const nodeTiers = new Map<string, number>();
  const tiers = new Map<number, GraphNode[]>();

  if (nodes.length === 0) {
    return { positions, nodeTiers, tiers, width: minWidth, height: minHeight };
  }

  // 1. Build adjacency list and in-degree map for valid nodes
  const nodeIds = new Set(nodes.map((n) => n.id));
  const adj = new Map<string, string[]>();
  const inDegree = new Map<string, number>();

  for (const n of nodes) {
    adj.set(n.id, []);
    inDegree.set(n.id, 0);
  }

  // Only consider edges where both endpoints exist in the node set
  const validEdges = edges.filter(
    (e) => nodeIds.has(e.source) && nodeIds.has(e.target) && e.source !== e.target
  );

  for (const e of validEdges) {
    adj.get(e.source)!.push(e.target);
    inDegree.set(e.target, (inDegree.get(e.target) || 0) + 1);
  }

  // 2. Identify root nodes (in-degree == 0). If graph is a pure cycle, fallback to first node.
  const roots = nodes.filter((n) => (inDegree.get(n.id) || 0) === 0).map((n) => n.id);
  const startRoots = roots.length > 0 ? roots : [nodes[0].id];

  // 3. Compute topological depth (longest path from entry roots) with cycle detection
  const depth = new Map<string, number>();
  for (const n of nodes) {
    depth.set(n.id, 0);
  }

  // Multi-source BFS / Relaxation with bounded iterations to handle cycles safely
  const queue: string[] = [...startRoots];
  const inQueue = new Set<string>(startRoots);
  const visitCount = new Map<string, number>();

  while (queue.length > 0) {
    const u = queue.shift()!;
    inQueue.delete(u);
    const count = (visitCount.get(u) || 0) + 1;
    visitCount.set(u, count);

    // If a node is visited more than |V| times, break cycle to prevent infinite loop
    if (count > nodes.length) {
      continue;
    }

    const currentDepth = depth.get(u)!;
    const neighbors = adj.get(u) || [];

    for (const v of neighbors) {
      const nextDepth = currentDepth + 1;
      if (nextDepth > (depth.get(v) || 0)) {
        depth.set(v, nextDepth);
        if (!inQueue.has(v) && (visitCount.get(v) || 0) <= nodes.length) {
          queue.push(v);
          inQueue.add(v);
        }
      }
    }
  }

  // 4. Any unvisited nodes (e.g. disconnected components or pure isolated cycles) receive depth
  for (const n of nodes) {
    if (!visitCount.has(n.id)) {
      depth.set(n.id, 0);
    }
  }

  // 5. Group nodes into tier buckets
  for (const n of nodes) {
    const d = depth.get(n.id) || 0;
    nodeTiers.set(n.id, d);
    if (!tiers.has(d)) {
      tiers.set(d, []);
    }
    tiers.get(d)!.push(n);
  }

  // 6. Assign 2D layout coordinates (x, y)
  let maxTierHeight = 0;
  let maxTierIndex = 0;

  const sortedTierIndices = Array.from(tiers.keys()).sort((a, b) => a - b);
  for (const t of sortedTierIndices) {
    if (t > maxTierIndex) maxTierIndex = t;
    const tierNodes = tiers.get(t)!;
    const count = tierNodes.length;
    const totalHeight = count * verticalSpacing;
    if (totalHeight > maxTierHeight) {
      maxTierHeight = totalHeight;
    }

    tierNodes.forEach((node, idx) => {
      positions.set(node.id, {
        x: startX + t * horizontalSpacing,
        y: startY + idx * verticalSpacing,
      });
    });
  }

  const computedWidth = Math.max(minWidth, startX + (maxTierIndex + 1) * horizontalSpacing + 100);
  const computedHeight = Math.max(minHeight, startY + maxTierHeight + 100);

  return {
    positions,
    nodeTiers,
    tiers,
    width: computedWidth,
    height: computedHeight,
  };
}

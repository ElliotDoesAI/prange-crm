export type WorkflowNode = {
  id: string;
  type: string;
  name?: string;
  next?: string | null;

  segments?: WorkflowSegment[];
  default_next?: string | null;

  target?: string;

  delay_minutes?: number;
  before_start_minutes?: number;
  at?: string;

  [k: string]: unknown;
};

export type WorkflowSegment = {
  label?: string;
  logic?: "and" | "or";
  conditions?: WorkflowCondition[];
  next?: string | null;
};

export type WorkflowCondition = {
  field: string;
  op: string;
  value?: unknown;
  key?: string;
};

export type Workflow = {
  id: string;
  name?: string;
  enabled?: boolean;
  trigger?: string;
  event?: string;
  trigger_conditions?: Record<string, unknown>;
  entry?: string;
  nodes: Record<string, WorkflowNode>;
};

export type GraphEdge = {
  from: string;
  to: string;

  label?: string;

  kind: "next" | "branch" | "default" | "goto";
};

export function outgoingEdges(node: WorkflowNode): GraphEdge[] {
  const edges: GraphEdge[] = [];
  if (node.type === "if_else") {
    for (const seg of node.segments ?? []) {
      if (seg.next) {
        edges.push({
          from: node.id,
          to: seg.next,
          label: seg.label || "Branch",
          kind: "branch",
        });
      }
    }
    if (node.default_next) {
      edges.push({
        from: node.id,
        to: node.default_next,
        label: "Else",
        kind: "default",
      });
    }
  } else if (node.type === "goto") {
    if (node.target) {
      edges.push({ from: node.id, to: node.target, kind: "goto" });
    }
  } else {
    if (node.next) {
      edges.push({ from: node.id, to: node.next, kind: "next" });
    }
  }
  return edges;
}

export function incomingCounts(nodes: Record<string, WorkflowNode>): Record<string, number> {
  const counts: Record<string, number> = {};
  for (const node of Object.values(nodes)) {
    for (const e of outgoingEdges(node)) {
      counts[e.to] = (counts[e.to] ?? 0) + 1;
    }
  }
  return counts;
}

export type LayoutNode = {
  node: WorkflowNode;
  depth: number;
  column: number;
};

export type GraphLayout = {

  placed: LayoutNode[];

  maxColumn: number;

  maxDepth: number;

  edges: GraphEdge[];

  mergeIds: Set<string>;

  reachable: Set<string>;

  gotoEdges: GraphEdge[];
};

export function computeLayout(workflow: Workflow): GraphLayout {
  const nodes = workflow.nodes ?? {};
  const entry = workflow.entry;
  const edges: GraphEdge[] = [];
  const gotoEdges: GraphEdge[] = [];
  for (const node of Object.values(nodes)) {
    for (const e of outgoingEdges(node)) {
      if (e.kind === "goto") gotoEdges.push(e);
      else edges.push(e);
    }
  }

  const incoming = incomingCounts(nodes);
  const mergeIds = new Set(
    Object.entries(incoming)
      .filter(([, n]) => n >= 2)
      .map(([id]) => id)
  );

  const reachable = new Set<string>();
  const depth: Record<string, number> = {};
  if (entry && nodes[entry]) {

    depth[entry] = 0;
    reachable.add(entry);
    const adjacency: Record<string, string[]> = {};
    for (const e of edges) {
      (adjacency[e.from] ??= []).push(e.to);
    }

    const queue = [entry];
    const seen = new Set([entry]);
    while (queue.length) {
      const cur = queue.shift()!;
      const all = [
        ...(adjacency[cur] ?? []),
        ...gotoEdges.filter((g) => g.from === cur).map((g) => g.to),
      ];
      for (const to of all) {
        if (nodes[to]) {
          reachable.add(to);
          if (!seen.has(to)) {
            seen.add(to);
            queue.push(to);
          }
        }
      }
    }

    const order = [...reachable];
    for (let pass = 0; pass < order.length; pass++) {
      let changed = false;
      for (const e of edges) {
        if (!reachable.has(e.from) || !nodes[e.to]) continue;
        const cand = (depth[e.from] ?? 0) + 1;
        if (cand > (depth[e.to] ?? -1)) {
          depth[e.to] = cand;
          changed = true;
        }
      }
      if (!changed) break;
    }

    for (const id of reachable) {
      if (depth[id] == null) {
        const src = gotoEdges.find((g) => g.to === id);
        depth[id] = src ? (depth[src.from] ?? 0) + 1 : 0;
      }
    }
  }

  const column: Record<string, number> = {};
  const usedAtDepth: Record<number, Set<number>> = {};
  const claim = (id: string, d: number, preferred: number): number => {
    const used = (usedAtDepth[d] ??= new Set());
    let col = preferred;
    while (used.has(col)) col += 1;
    used.add(col);
    column[id] = col;
    return col;
  };

  if (entry && nodes[entry]) {
    claim(entry, depth[entry] ?? 0, 0);
    const byDepth = [...reachable].sort((a, b) => (depth[a] ?? 0) - (depth[b] ?? 0));
    for (const id of byDepth) {
      const node = nodes[id];
      if (!node) continue;
      const parentCol = column[id] ?? 0;
      const childEdges = outgoingEdges(node).filter((e) => e.kind !== "goto");
      childEdges.forEach((e, i) => {
        const child = nodes[e.to];
        if (!child || column[e.to] != null) return;
        const childDepth = depth[e.to] ?? (depth[id] ?? 0) + 1;

        claim(e.to, childDepth, parentCol + i);
      });
    }
  }

  const placed: LayoutNode[] = [...reachable]
    .filter((id) => nodes[id])
    .map((id) => ({
      node: nodes[id],
      depth: depth[id] ?? 0,
      column: column[id] ?? 0,
    }));

  const maxColumn = placed.reduce((m, p) => Math.max(m, p.column), 0);
  const maxDepth = placed.reduce((m, p) => Math.max(m, p.depth), 0);

  return {
    placed,
    maxColumn,
    maxDepth,
    edges,
    mergeIds,
    reachable,
    gotoEdges,
  };
}

export function orphanNodeIds(workflow: Workflow, layout: GraphLayout): string[] {
  return Object.keys(workflow.nodes ?? {}).filter((id) => !layout.reachable.has(id));
}

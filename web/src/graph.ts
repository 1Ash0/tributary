import type { Edge } from "./data";

/** Downstream closure over column edges (for propagation). Returns depth per reached column. */
export function reach(start: string, edges: Edge[]) {
  const adj = new Map<string, string[]>();
  for (const e of edges) adj.set(e.src, [...(adj.get(e.src) ?? []), e.dst]);
  const dist = new Map<string, number>([[start, 0]]);
  const q = [start];
  while (q.length) {
    const u = q.shift()!;
    for (const v of adj.get(u) ?? []) if (!dist.has(v)) { dist.set(v, dist.get(u)! + 1); q.push(v); }
  }
  return dist;
}

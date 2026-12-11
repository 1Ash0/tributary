import type { All, Edge } from "./data";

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

/**
 * E5's drop_edge fault closes 15 lineage rows sampled from every provenance, so some can land on
 * OpenLineage's rows rather than Parsed SQL's. The result file records targets, not provenance, so
 * pick the reading that reproduces E5's own edge count for the faulted Parsed SQL arm.
 */
export function e5Drops(d: All): { all: string[]; parsed: Set<string>; offTarget: string[] } {
  const e5 = d.results.e5;
  const all = (e5?.fault.injected ?? []).map((x) => String((x as { target: string }).target)).filter((t) => t.includes("->")).map((t) => t.replace("->", ">"));
  const ol = new Set((d.lineage.captured["extracted-ol"] ?? []).filter((e) => e.kind === "lineage_column").map((e) => `${e.src}>${e.dst}`));
  const before = e5?.arms["parsed-sql"]?.lineage_edges, after = e5?.arms["parsed-sql+drop_edge"]?.lineage_edges;
  const shared = all.filter((t) => ol.has(t));
  const offTarget = before != null && after != null && before - after === all.length - shared.length ? shared : [];
  return { all, parsed: new Set(all.filter((t) => !offTarget.includes(t))), offTarget };
}

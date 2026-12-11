import type { Estate, Edge } from "./data";

export interface NodeBox { id: string; schema: string; depth: number; x: number; y: number; w: number; h: number; cols: string[] }
export interface Layout { nodes: Map<string, NodeBox>; width: number; height: number; port: (q: string, side: "in" | "out") => [number, number] | null }

const HEAD = 20;
const ROW = 6.4;
const GAP = 10;
const NODE_W = 138;
const COL_W = 196;
const PAD = 24;
const ORDER = ["file", "raw", "pii", "stg", "mart", "ops"];

/** Dataset a qualified column or dataset name belongs to. */
export const datasetOf = (q: string, known: Set<string>) => {
  if (known.has(q)) return q;
  const i = q.lastIndexOf(".");
  return i > 0 ? q.slice(0, i) : q;
};

export function layout(estate: Estate): Layout {
  const ids = [...estate.files.map((f) => f.name), ...estate.datasets.map((d) => d.name)];
  const cols = new Map<string, string[]>(estate.datasets.map((d) => [d.name, d.columns.map((c) => c.name)]));
  const parents = new Map<string, string[]>();
  for (const e of estate.table_edges) {
    if (!ids.includes(e.src) || !ids.includes(e.dst) || e.src === e.dst) continue;
    parents.set(e.dst, [...(parents.get(e.dst) ?? []), e.src]);
  }
  const depth = new Map<string, number>();
  const visit = (id: string, stack: Set<string>): number => {
    if (depth.has(id)) return depth.get(id)!;
    if (stack.has(id)) return 0;
    stack.add(id);
    const ps = parents.get(id) ?? [];
    const d = ps.length ? Math.max(...ps.map((p) => visit(p, stack) + 1)) : id.startsWith("file:") ? 0 : 1;
    stack.delete(id);
    depth.set(id, d);
    return d;
  };
  ids.forEach((id) => visit(id, new Set()));

  const byDepth = new Map<number, string[]>();
  for (const id of ids) byDepth.set(depth.get(id)!, [...(byDepth.get(depth.get(id)!) ?? []), id]);
  const schema = (id: string) => (id.startsWith("file:") ? "file" : id.split(".")[0]);
  const nodes = new Map<string, NodeBox>();
  let height = 0;
  for (const [d, list] of [...byDepth.entries()].sort((a, b) => a[0] - b[0])) {
    list.sort((a, b) => ORDER.indexOf(schema(a)) - ORDER.indexOf(schema(b)) || a.localeCompare(b));
    let y = PAD + 18;
    for (const id of list) {
      const c = cols.get(id) ?? [];
      const h = HEAD + Math.max(c.length, 1) * ROW + 6;
      nodes.set(id, { id, schema: schema(id), depth: d, x: PAD + d * COL_W, y, w: NODE_W, h, cols: c });
      y += h + GAP;
    }
    height = Math.max(height, y);
  }
  const width = PAD * 2 + (Math.max(...depth.values()) + 1) * COL_W - (COL_W - NODE_W);
  const known = new Set(ids);
  const port = (q: string, side: "in" | "out"): [number, number] | null => {
    const ds = datasetOf(q, known);
    const n = nodes.get(ds);
    if (!n) return null;
    const x = side === "out" ? n.x + n.w : n.x;
    if (ds === q) return [x, n.y + HEAD / 2];
    const i = n.cols.indexOf(q.slice(ds.length + 1));
    return [x, i < 0 ? n.y + HEAD / 2 : n.y + HEAD + i * ROW + ROW / 2 + 2];
  };
  return { nodes, width, height: height + PAD, port };
}

export function curve(a: [number, number], b: [number, number]) {
  const dx = Math.max(40, (b[0] - a[0]) * 0.5);
  return `M${a[0]},${a[1]} C${a[0] + dx},${a[1]} ${b[0] - dx},${b[1]} ${b[0]},${b[1]}`;
}

export const key = (e: Edge) => `${e.src}>${e.dst}`;

export type Status = "match" | "missing" | "false";
export function compare(truth: Edge[], captured: Edge[]) {
  const t = new Map(truth.map((e) => [key(e), e]));
  const c = new Map(captured.map((e) => [key(e), e]));
  const out: { e: Edge; s: Status }[] = [];
  for (const [k, e] of t) out.push({ e, s: c.has(k) ? "match" : "missing" });
  for (const [k, e] of c) if (!t.has(k)) out.push({ e, s: "false" });
  const n = (s: Status) => out.filter((o) => o.s === s).length;
  const tp = n("match"), fn = n("missing"), fp = n("false");
  const p = tp + fp ? tp / (tp + fp) : null, r = tp + fn ? tp / (tp + fn) : null;
  return { out, tp, fn, fp, precision: p, recall: r, f1: p != null && r != null && p + r > 0 ? (2 * p * r) / (p + r) : null };
}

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

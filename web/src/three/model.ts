// The Estate as a set of 3D-placeable things: slabs (tables), ports (columns) and fibres (column flows).
// Pure data, no three.js, so it can be checked on its own.
import type { All } from "../data";

export type Source = "extracted-ol" | "parsed-sql" | "none";

export interface Slab {
  id: string;
  schema: string;
  depth: number;
  cols: string[];
  x: number; y: number; z: number; // centre of the top face
  w: number; h: number; d: number; // size along x, y, z
}

export interface Fibre {
  i: number;
  key: string;
  src: string; dst: string;
  srcDs: string; dstDs: string;
  type: string | null;
  truth: boolean;
  indirect: boolean;
  ol: boolean;
  parsed: boolean;
}

export interface Model {
  slabs: Map<string, Slab>;
  fibres: Fibre[];
  files: { id: string; x: number; z: number; feeds: string[] }[];
  centre: [number, number, number];
  size: number;
  stages: { depth: number; x: number; zMax: number; schemas: string[] }[];
  port(q: string, side: "out" | "in"): [number, number, number] | null;
}

const COL = 0.17; // z per column
const GAP = 0.9; // z gap between slabs
const SX = 6.4; // x per stage
const W = 2.3;
const H = 0.42;
const ORDER = ["raw", "pii", "stg", "mart", "ops"];

export function buildModel(d: All): Model {
  const ds = d.estate.datasets;
  const ids = new Set(ds.map((x) => x.name));
  const parents = new Map<string, string[]>();
  for (const e of d.estate.table_edges) {
    if (!ids.has(e.src) || !ids.has(e.dst) || e.src === e.dst) continue;
    parents.set(e.dst, [...(parents.get(e.dst) ?? []), e.src]);
  }
  const depth = new Map<string, number>();
  const visit = (id: string, stack: Set<string>): number => {
    if (depth.has(id)) return depth.get(id)!;
    if (stack.has(id)) return 0;
    stack.add(id);
    const ps = parents.get(id) ?? [];
    const v = ps.length ? Math.max(...ps.map((p) => visit(p, stack) + 1)) : 0;
    stack.delete(id);
    depth.set(id, v);
    return v;
  };
  ds.forEach((x) => visit(x.name, new Set()));

  const byDepth = new Map<number, typeof ds>();
  for (const x of ds) byDepth.set(depth.get(x.name)!, [...(byDepth.get(depth.get(x.name)!) ?? []), x]);
  const slabs = new Map<string, Slab>();
  const stages: Model["stages"] = [];
  const maxDepth = Math.max(...depth.values());
  for (const [dp, list] of [...byDepth.entries()].sort((a, b) => a[0] - b[0])) {
    list.sort((a, b) => ORDER.indexOf(a.schema) - ORDER.indexOf(b.schema) || a.name.localeCompare(b.name));
    const total = list.reduce((a, x) => a + Math.max(3, x.columns.length) * COL + 0.5, 0) + GAP * (list.length - 1);
    let z = -total / 2;
    const x = (dp - maxDepth / 2) * SX + 1.6;
    for (const t of list) {
      const dd = Math.max(3, t.columns.length) * COL + 0.5;
      // later stages stand a little taller, so the sculpture rises from raw to marts
      const h = H + dp * 0.07;
      slabs.set(t.name, { id: t.name, schema: t.schema, depth: dp, cols: t.columns.map((c) => c.name), x, y: h, z: z + dd / 2, w: W, h, d: dd });
      z += dd + GAP;
    }
    stages.push({ depth: dp, x, zMax: total / 2, schemas: [...new Set(list.map((t) => t.schema))] });
  }

  const known = new Set(slabs.keys());
  const dsOf = (q: string) => {
    if (known.has(q)) return q;
    const i = q.lastIndexOf(".");
    return i > 0 ? q.slice(0, i) : q;
  };
  const port = (q: string, side: "out" | "in"): [number, number, number] | null => {
    const s = slabs.get(dsOf(q));
    if (!s) return null;
    const px = side === "out" ? s.x + s.w * 0.28 : s.x - s.w * 0.28;
    if (s.id === q) return [px, s.y, s.z];
    const i = s.cols.indexOf(q.slice(s.id.length + 1));
    const z0 = s.z - s.d / 2 + 0.25;
    return [px, s.y, i < 0 ? s.z : z0 + (i + 0.5) * COL];
  };

  const map = new Map<string, Fibre>();
  const add = (src: string, dst: string, type: string | null, indirect: boolean): Fibre | null => {
    const key = `${src}>${dst}`;
    const have = map.get(key);
    if (have) return have;
    const srcDs = dsOf(src), dstDs = dsOf(dst);
    if (!slabs.has(srcDs) || !slabs.has(dstDs)) return null;
    const f: Fibre = { i: map.size, key, src, dst, srcDs, dstDs, type, truth: false, indirect, ol: false, parsed: false };
    map.set(key, f);
    return f;
  };
  for (const e of d.lineage.truth) { const f = add(e.src, e.dst, e.type ?? null, false); if (f) f.truth = true; }
  for (const e of d.lineage.truth_indirect) { const f = add(e.src, e.dst, e.type ?? null, true); if (f) f.truth = true; }
  for (const [prov, flag] of [["extracted-ol", "ol"], ["parsed-sql", "parsed"]] as const) {
    for (const e of d.lineage.captured[prov] ?? []) {
      if (e.kind !== "lineage_column" && e.kind !== "lineage_indirect") continue;
      const f = add(e.src, e.dst, e.type ?? null, e.kind === "lineage_indirect");
      if (f) f[flag] = true;
    }
  }

  // source files sit on the floor in front of the raw stage
  const raw = stages[0];
  const files = d.estate.files.map((f, i, all) => ({
    id: f.name,
    x: raw.x - SX * 0.85,
    z: (i - (all.length - 1) / 2) * 2.1,
    feeds: d.estate.table_edges.filter((e) => e.src === f.name).map((e) => e.dst),
  }));

  let x0 = Infinity, x1 = -Infinity, z0 = Infinity, z1 = -Infinity;
  for (const s of slabs.values()) {
    x0 = Math.min(x0, s.x - s.w / 2); x1 = Math.max(x1, s.x + s.w / 2);
    z0 = Math.min(z0, s.z - s.d / 2); z1 = Math.max(z1, s.z + s.d / 2);
  }
  x0 = Math.min(x0, files[0]?.x ?? x0);
  return {
    slabs, fibres: [...map.values()], files, stages, port,
    centre: [(x0 + x1) / 2, 0.8, (z0 + z1) / 2],
    size: Math.max(x1 - x0, z1 - z0),
  };
}

export const captured = (f: Fibre, src: Source) => (src === "extracted-ol" ? f.ol : src === "parsed-sql" ? f.parsed : false);

export function counts(m: Model, src: Source) {
  let tp = 0, fn = 0, fp = 0;
  for (const f of m.fibres) {
    const c = captured(f, src);
    if (f.truth && c) tp++; else if (f.truth) fn++; else if (c) fp++;
  }
  const p = tp + fp ? tp / (tp + fp) : null, r = tp + fn ? tp / (tp + fn) : null;
  return { tp, fn, fp, precision: p, recall: r };
}

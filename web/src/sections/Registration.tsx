import { useMemo, useState } from "react";
import type { All, Edge } from "../data";
import { fx, pct, short } from "../data";
import { R, Sheet, Tip } from "../components/bits";
import { compare, curve, layout, type Layout } from "../graph";

const SOURCES = [
  { id: "extracted-ol", name: "OpenLineage", note: "Airflow's OpenLineage provider, as shipped" },
  { id: "parsed-sql", name: "Parsed SQL", note: "Tributary's sqlglot parser over dbt and task SQL" },
  { id: "none", name: "Nothing", note: "truth plate alone" },
] as const;

export function capturedEdges(d: All, src: string): Edge[] {
  return (d.lineage.captured[src] ?? []).filter((e) => e.kind !== "lineage_table");
}
export const truthEdges = (d: All): Edge[] => [...d.lineage.truth, ...d.lineage.truth_indirect.map((e) => ({ ...e, kind: "indirect" }))];

export function LineagePlates({ d, L, src, focus, setFocus, height }: {
  d: All; L: Layout; src: string; focus: string | null; setFocus: (s: string | null) => void; height?: number;
}) {
  const [tip, setTip] = useState<{ x: number; y: number; q: string } | null>(null);
  const truth = useMemo(() => truthEdges(d), [d]);
  const cap = useMemo(() => (src === "none" ? [] : capturedEdges(d, src)), [d, src]);
  const touches = (e: Edge) => !focus || e.src === focus || e.dst === focus || e.src.startsWith(focus + ".") || e.dst.startsWith(focus + ".") || e.dst === focus.slice(0, focus.lastIndexOf("."));
  const path = (e: Edge) => {
    const a = L.port(e.src, "out"), b = L.port(e.dst, "in");
    return a && b ? curve(a, b) : null;
  };
  const indirect = new Set(d.lineage.truth_indirect.map((e) => `${e.src}>${e.dst}`));
  return (
    <div className="figure" onMouseLeave={() => setTip(null)}>
      <svg viewBox={`0 0 ${L.width} ${L.height}`} style={height ? { maxHeight: height } : undefined} role="img"
        aria-label="Column-level lineage of the Estate. Blue lines are true data flows, pink lines are captured ones.">
        {/* table-level structure in hairline ink */}
        <g stroke="#17161a" strokeOpacity={0.22} fill="none" strokeWidth={0.6}>
          {d.estate.table_edges.map((e, i) => {
            const a = L.nodes.get(e.src), b = L.nodes.get(e.dst);
            return a && b && e.src.startsWith("file:") ? <path key={i} d={curve([a.x + a.w, a.y + 10], [b.x, b.y + 10])} /> : null;
          })}
        </g>
        {/* plate 1: truth, riso blue */}
        <g style={{ mixBlendMode: "multiply" }} fill="none" stroke="#0078bf" strokeWidth={1.25}>
          {truth.map((e, i) => {
            const p = path(e);
            return p && <path key={i} d={p} strokeDasharray={indirect.has(`${e.src}>${e.dst}`) ? "2 3" : undefined}
              strokeOpacity={touches(e) ? 0.9 : 0.08} />;
          })}
        </g>
        {/* plate 2: captured, fluorescent pink; misregisters on change, then settles */}
        <g key={src} className="plate-pink" style={{ mixBlendMode: "multiply" }} fill="none" stroke="#ff48b0" strokeWidth={1.9}>
          {cap.map((e, i) => {
            const p = path(e);
            return p && <path key={i} d={p} strokeOpacity={touches(e) ? 0.95 : 0.1} />;
          })}
        </g>
        {/* type blocks */}
        {[...L.nodes.values()].map((n) => (
          <g key={n.id} transform={`translate(${n.x},${n.y})`}>
            <rect width={n.w} height={n.h} fill="#f7f3ea" stroke="#17161a" strokeWidth={focus === n.id ? 1.6 : 0.7} />
            <rect width={n.w} height={18} fill={n.schema === "pii" ? "#ffe800" : n.schema === "file" ? "#e8e1d2" : "#ded5c2"} />
            <text x={6} y={12.5} fontFamily="IBM Plex Mono" fontSize={9.5} fill="#17161a">{short(n.id).slice(0, 24)}</text>
            <rect width={n.w} height={18} fill="transparent" style={{ cursor: "pointer" }}
              onClick={() => setFocus(focus === n.id ? null : n.id)}
              onMouseMove={(ev) => setTip({ x: ev.clientX, y: ev.clientY, q: n.id })} />
            {n.cols.map((c, i) => {
              const q = `${n.id}.${c}`;
              return (
                <g key={c} transform={`translate(0,${20 + i * 6.4})`}>
                  <line x1={6} x2={n.w - 6} y1={3.2} y2={3.2} stroke={focus === q ? "#17161a" : "#b9ab8f"} strokeWidth={focus === q ? 2.4 : 1.4} />
                  <rect width={n.w} height={6.4} fill="transparent" style={{ cursor: "pointer" }}
                    onClick={() => setFocus(focus === q ? null : q)}
                    onMouseMove={(ev) => setTip({ x: ev.clientX, y: ev.clientY, q })} />
                </g>
              );
            })}
          </g>
        ))}
      </svg>
      {tip && <Tip x={tip.x} y={tip.y}><strong>{short(tip.q)}</strong><br />{d.estate.row_counts[tip.q] != null && `${d.estate.row_counts[tip.q].toLocaleString("en")} rows · `}click to isolate</Tip>}
    </div>
  );
}

export function RegistrationSheet({ d }: { d: All }) {
  const L = useMemo(() => layout(d.estate), [d]);
  const [src, setSrc] = useState<string>("extracted-ol");
  const [focus, setFocus] = useState<string | null>(null);
  const truth = useMemo(() => truthEdges(d), [d]);
  const cmp = useMemo(() => compare(truth, src === "none" ? [] : capturedEdges(d, src)), [truth, d, src]);
  const e1 = d.results.e1;
  const tags = e1 ? Object.entries(e1.by_coverage_tag).filter(([, v]) => v.column.tp + v.column.fn > 0 || v.table.tp + v.table.fn > 0) : [];
  return (
    <Sheet id="registration" n="02" label="Registration · E1 lineage accuracy">
      <h2>Two plates that should line up, and <em>don't</em>.</h2>
      <p className="lede">
        Every line below is one column feeding another, across all {d.estate.datasets.length} tables. The blue plate is
        verified truth: {d.lineage.truth.length} direct flows plus {d.lineage.truth_indirect.length} indirect ones
        (filters and group-bys, dotted). The pink plate is what a capture method recorded. Switch it and watch it come
        into register, or not.
      </p>
      <div style={{ display: "flex", gap: 18, alignItems: "center", flexWrap: "wrap", marginTop: 32 }}>
        <span className="label">Pink plate</span>
        <div className="seg" role="group" aria-label="Capture source">
          {SOURCES.map((s) => (
            <button key={s.id} aria-pressed={src === s.id} onClick={() => setSrc(s.id)} title={s.note}>{s.name}</button>
          ))}
        </div>
        {focus && <button className="btn" onClick={() => setFocus(null)}>Clear focus: {short(focus)}</button>}
      </div>
      <div style={{ marginTop: 22 }}>
        <LineagePlates d={d} L={L} src={src} focus={focus} setFocus={setFocus} />
        <div className="legend">
          <span><i style={{ borderColor: "#0078bf" }} />true, not captured</span>
          <span><i style={{ borderColor: "#ff48b0" }} />captured, not true</span>
          <span><i style={{ borderColor: "var(--overlap)" }} />both: in register</span>
          <span><i style={{ borderColor: "#0078bf", borderTopStyle: "dotted" }} />indirect (filter, group by)</span>
          <span><i style={{ borderColor: "#ffe800", borderTopWidth: 8 }} />PII schema</span>
          <span>click a table or column to isolate its flows</span>
        </div>
      </div>
      <div className="grid-3" style={{ marginTop: 40 }}>
        <div className="panel">
          <h3>This plate, edge by edge</h3>
          <table className="tbl">
            <tbody>
              <tr><td>in register</td><td className="r">{cmp.tp}</td></tr>
              <tr><td>true, missed</td><td className="r ink-blue">{cmp.fn}</td></tr>
              <tr><td>captured, false</td><td className="r ink-pink">{cmp.fp}</td></tr>
              <tr><td>recall · precision</td><td className="r">{pct(cmp.recall)} · {pct(cmp.precision)}</td></tr>
            </tbody>
          </table>
          <p className="figcap">Counted live against direct and indirect truth edges. Descriptive, not a preregistered result.</p>
        </div>
        {e1 && (
          <div className="panel">
            <h3>E1, preregistered · OpenLineage</h3>
            <p style={{ margin: 0, fontSize: 16 }}>
              Column-level F1 <strong><R r={e1.receipt} title="E1">{fx(e1.overall.column.f1, 3)}</R></strong>; table-level{" "}
              {fx(e1.overall.table.f1, 3)}. Precision was perfect: what OpenLineage records is right. It records almost
              nothing. Identical across {e1.runs} scored runs.
            </p>
            <p className="figcap">
              95% CI {fx(e1.ci95_f1.column[0])}–{fx(e1.ci95_f1.column[1])}, bootstrapped over tasks as preregistered. It
              is wide because one dbt task carries most of the edges; whether it is captured decides the score.
            </p>
          </div>
        )}
        {e1 && (
          <div className="panel">
            <h3>By operator kind</h3>
            <table className="tbl">
              <thead><tr><th>Kind</th><th className="r">true</th><th className="r">caught</th></tr></thead>
              <tbody>
                {tags.map(([k, v]) => (
                  <tr key={k}><td>{k}</td><td className="r">{v.column.tp + v.column.fn || v.table.tp + v.table.fn}</td><td className="r">{v.column.tp + v.column.fn ? v.column.tp : v.table.tp}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </Sheet>
  );
}

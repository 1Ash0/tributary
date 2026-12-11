import { useMemo, useState } from "react";
import type { All, Edge } from "../data";
import { pct, short } from "../data";
import { R, Sheet } from "../components/bits";
import { curve, layout, reach } from "../graph";

const ARMS = [
  { id: "parsed-sql", name: "Parsed SQL" },
  { id: "extracted-ol", name: "OpenLineage" },
  { id: "faulty", name: "Parsed SQL, edges dropped" },
] as const;

export function BlastSheet({ d }: { d: All }) {
  const L = useMemo(() => layout(d.estate), [d]);
  const e5 = d.results.e5;
  const [pii, setPii] = useState(d.lineage.pii[0]?.column ?? "");
  const [arm, setArm] = useState<string>("extracted-ol");
  const injected = useMemo(
    () => (e5?.fault.injected ?? []).map((x) => String((x as { target: string }).target)).filter((t) => t.includes("->")),
    [e5],
  );
  const [dropN, setDropN] = useState(injected.length);
  // E5's rule: a PII tag crosses an edge only if its transformation type carries values (aggregations don't)
  const carries = useMemo(() => new Set(d.lineage.carries ?? []), [d]);
  const truthCols = useMemo(() => d.lineage.truth.filter((e) => carries.has(e.type ?? "")), [d, carries]);
  const armEdges: Edge[] = useMemo(() => {
    const base = (d.lineage.captured[arm === "faulty" ? "parsed-sql" : arm] ?? []).filter((e) => e.kind === "lineage_column" && carries.has(e.type ?? ""));
    if (arm !== "faulty") return base;
    const drop = new Set(injected.slice(0, dropN).map((t) => t.replace("->", ">")));
    return base.filter((e) => !drop.has(`${e.src}>${e.dst}`));
  }, [d, arm, dropN, injected, carries]);
  const tReach = useMemo(() => reach(pii, truthCols), [pii, truthCols]);
  const aReach = useMemo(() => reach(pii, armEdges), [pii, armEdges]);
  const targets = d.lineage.pii.find((p) => p.column === pii)?.propagates_to ?? [];
  const allTargets = d.lineage.pii.flatMap((p) => p.propagates_to.map((t) => [p.column, t] as const));
  const caught = allTargets.filter(([s, t]) => reach(s, armEdges).has(t)).length;
  const measured = arm === "faulty" ? e5?.arms["parsed-sql+drop_edge"] : e5?.arms[arm];
  const edgeOn = (e: Edge, r: Map<string, number>) => r.has(e.src) && r.has(e.dst) && r.get(e.dst)! === r.get(e.src)! + 1;
  return (
    <Sheet id="blast" n="04" label="Blast radius · E5 governance under lineage error">
      <h2>Governance can only protect what lineage <em>admits</em> exists.</h2>
      <p className="lede">
        {d.lineage.pii.length} synthetic PII columns were injected into the Estate. Policy follows lineage: a column derived from an email
        address is treated as an email address. Pick a column. Blue is where its data really travels. Pink is where a
        governance layer, believing the chosen lineage, thinks it travels. Every blue line without pink over it is
        personal data nobody is guarding.
      </p>
      <div style={{ display: "flex", gap: 18, flexWrap: "wrap", alignItems: "center", marginTop: 30 }}>
        <select value={pii} onChange={(e) => setPii(e.target.value)} style={{ width: 300 }} aria-label="PII column">
          {d.lineage.pii.map((p) => <option key={p.column} value={p.column}>{p.column} ({p.kind})</option>)}
        </select>
        <div className="seg" role="group" aria-label="Lineage the governance layer uses">
          {ARMS.map((a) => <button key={a.id} aria-pressed={arm === a.id} onClick={() => setArm(a.id)}>{a.name}</button>)}
        </div>
      </div>
      {arm === "faulty" && (
        <div style={{ maxWidth: 520, marginTop: 18 }}>
          <label className="label" htmlFor="drop">Edges dropped: {dropN} of {injected.length} (the exact faults E5 injected, seed {e5?.fault.seed})</label>
          <input id="drop" type="range" min={0} max={injected.length} value={dropN} onChange={(e) => setDropN(+e.target.value)} />
        </div>
      )}
      <div style={{ marginTop: 22 }}>
        <div className="figure">
          <svg viewBox={`0 0 ${L.width} ${L.height}`} role="img" aria-label="Propagation of the selected PII column">
            {[...L.nodes.values()].map((n) => {
              const hot = n.cols.some((c) => tReach.has(`${n.id}.${c}`));
              return (
                <g key={n.id} transform={`translate(${n.x},${n.y})`} opacity={hot ? 1 : 0.35}>
                  <rect width={n.w} height={n.h} fill="#f7f3ea" stroke="#17161a" strokeWidth={0.6} />
                  <rect width={n.w} height={18} fill={n.schema === "pii" ? "#ffe800" : "#ded5c2"} />
                  <text x={6} y={12.5} fontFamily="IBM Plex Mono" fontSize={9.5}>{short(n.id).slice(0, 24)}</text>
                  {n.cols.map((c, i) => {
                    const q = `${n.id}.${c}`;
                    const t = tReach.has(q), a = aReach.has(q);
                    return <rect key={c} x={6} y={20 + i * 6.4 + 1} width={n.w - 12} height={3.4}
                      fill={t && a ? "var(--overlap)" : t ? "#0078bf" : a ? "#ff48b0" : "#d8cdb7"} />;
                  })}
                </g>
              );
            })}
            <g key={`${pii}|t`} fill="none" stroke="#0078bf" strokeWidth={2} style={{ mixBlendMode: "multiply" }}>
              {truthCols.filter((e) => edgeOn(e, tReach)).map((e, i) => {
                const a = L.port(e.src, "out"), b = L.port(e.dst, "in");
                return a && b && <path key={i} d={curve(a, b)} className="draw" style={{ animationDelay: `${tReach.get(e.src)! * 0.45}s` }} />;
              })}
            </g>
            <g key={`${pii}|${arm}|${dropN}`} fill="none" stroke="#ff48b0" strokeWidth={3} style={{ mixBlendMode: "multiply" }}>
              {armEdges.filter((e) => edgeOn(e, aReach)).map((e, i) => {
                const a = L.port(e.src, "out"), b = L.port(e.dst, "in");
                return a && b && <path key={i} d={curve(a, b)} className="draw" style={{ animationDelay: `${0.25 + aReach.get(e.src)! * 0.45}s` }} />;
              })}
            </g>
          </svg>
        </div>
      </div>
      <div className="grid-3" style={{ marginTop: 36 }}>
          <div className="panel">
            <h3>{short(pii)} · should be protected in</h3>
            {targets.map((t) => (
              <div key={t} className="mono" style={{ fontSize: 12.5, color: aReach.has(t) ? "var(--overlap)" : "#0078bf" }}>
                {aReach.has(t) ? "■ guarded" : "◧ unguarded"} · {t}
              </div>
            ))}
          </div>
          <div className="panel">
            <h3>All {d.lineage.pii.length} columns, this lineage</h3>
            <div className="stat"><span className="v">{caught}/{allTargets.length}</span><span className="k">downstream copies of personal data the governance layer knows about ({pct(caught / Math.max(1, allTargets.length))}).</span></div>
          </div>
          {e5 && (
            <div className="panel">
              <h3>E5, preregistered</h3>
              <table className="tbl">
                <thead><tr><th>Lineage</th><th className="r">edges</th><th className="r">recall</th></tr></thead>
                <tbody>
                  {Object.entries(e5.arms).map(([k, v]) => (
                    <tr key={k} style={{ fontWeight: (arm === "faulty" ? "parsed-sql+drop_edge" : arm) === k ? 600 : 400 }}>
                      <td>{k}</td><td className="r">{v.lineage_edges}</td><td className="r"><R r={e5.receipt} title={`E5 · ${k}`}>{pct(v.recall)}</R></td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {measured && <p className="figcap">E5's recall counts all {d.lineage.pii.length + allTargets.length} PII tags, including the {d.lineage.pii.length} declared source columns every arm knows by definition. Here: {d.lineage.pii.length + caught} of {d.lineage.pii.length + allTargets.length}{arm === "faulty" ? `, matching the measured ${measured.tp} with the dial at ${injected.length}` : `, measured ${measured.tp}`}.</p>}
            </div>
          )}
      </div>
    </Sheet>
  );
}

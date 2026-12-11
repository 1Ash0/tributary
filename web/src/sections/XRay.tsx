import { Fragment, useMemo, useState } from "react";
import type { All, Edge } from "../data";
import { Sheet } from "../components/bits";

const KW = new Set("select from where group by order having join left right inner outer full on as and or not case when then else end with distinct union all over partition coalesce cast sum count avg min max nullif lower upper trim round date_trunc interval is null in between like limit filter".split(" "));
const last = (q: string) => q.slice(q.lastIndexOf(".") + 1);

function Sql({ text, blue, pink }: { text: string; blue: Set<string>; pink: Set<string> }) {
  const parts = text.split(/([A-Za-z_][A-Za-z0-9_]*)/);
  return (
    <pre className="sql" tabIndex={0} aria-label="Model SQL">
      {parts.map((p, i) => {
        if (i % 2 === 0) return <Fragment key={i}>{p}</Fragment>;
        const lc = p.toLowerCase();
        if (KW.has(lc)) return <span key={i} className="kw">{p}</span>;
        const cls = `${blue.has(lc) ? "hit-t " : ""}${pink.has(lc) ? "hit-c" : ""}`.trim();
        return cls ? <span key={i} className={`col ${cls}`}>{p}</span> : <Fragment key={i}>{p}</Fragment>;
      })}
    </pre>
  );
}

export function XRaySheet({ d }: { d: All }) {
  const models = Object.keys(d.estate.sql).sort((a, b) => a.localeCompare(b));
  const [model, setModel] = useState(models.includes("mart.monthly_kpis") ? "mart.monthly_kpis" : models[0]);
  const ds = d.estate.datasets.find((x) => x.name === model);
  const parsed = d.lineage.captured["parsed-sql"] ?? [];
  const inModel = (e: Edge) => e.dst.startsWith(model + ".") || e.dst === model;
  const truth = useMemo(() => [...d.lineage.truth, ...d.lineage.truth_indirect].filter(inModel), [d, model]);
  const mine = useMemo(() => parsed.filter(inModel), [parsed, model]);
  const [col, setCol] = useState<string | null>(null);
  const forCol = (es: Edge[], c: string | null) => es.filter((e) => (c ? e.dst === `${model}.${c}` : true));
  const tSrc = forCol(truth.filter((e) => e.dst !== model), col);
  const pSrc = forCol(mine.filter((e) => e.dst !== model), col);
  const ind = truth.filter((e) => e.dst === model);
  const pInd = new Set(mine.filter((e) => e.dst === model).map((e) => e.src));
  const status = (c: string) => {
    const t = new Set(truth.filter((e) => e.dst === `${model}.${c}`).map((e) => e.src));
    const p = new Set(mine.filter((e) => e.dst === `${model}.${c}`).map((e) => e.src));
    const miss = [...t].some((s) => !p.has(s)), extra = [...p].some((s) => !t.has(s));
    return miss ? "#0078bf" : extra ? "#ff48b0" : t.size ? "var(--overlap)" : "var(--ink-3)";
  };
  return (
    <Sheet id="xray" n="03" label="X-ray · how lineage is read out of SQL">
      <h2>Lineage is <em>read</em>, not observed.</h2>
      <p className="lede">
        Most column lineage is reconstructed by parsing SQL. Pick a model and an output column: blue marks the source
        columns that truly feed it, pink marks what Tributary's parser extracted. The dotted list underneath is the
        lineage most tools skip: columns that never appear in the output but decide every row, through filters and
        group-bys.
      </p>
      <div style={{ marginTop: 30, display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
        <span className="label">Model</span>
        <select value={model} onChange={(e) => { setModel(e.target.value); setCol(null); }} style={{ width: 280 }} aria-label="dbt model">
          {models.map((m) => <option key={m} value={m}>{m}</option>)}
        </select>
      </div>
      <div className="grid-2" style={{ gridTemplateColumns: "minmax(0,1fr) 300px", marginTop: 20 }}>
        <Sql text={d.estate.sql[model]} blue={new Set(tSrc.map((e) => last(e.src)))} pink={new Set(pSrc.map((e) => last(e.src)))} />
        <aside>
          <h3>Output columns</h3>
          <div className="outcols" role="listbox" aria-label="Output columns">
            {(ds?.columns ?? []).map((c) => (
              <button key={c.name} aria-pressed={col === c.name} onClick={() => setCol(col === c.name ? null : c.name)}>
                <span className="dot" style={{ background: status(c.name) }} />{c.name}
              </button>
            ))}
          </div>
          <div className="panel" style={{ marginTop: 20 }}>
            <h3>{col ? `Feeds ${col}` : "All column flows"}</h3>
            <div className="mono" style={{ fontSize: 12 }}>
              {[...new Set([...tSrc, ...pSrc].map((e) => e.src))].map((s) => {
                const t = tSrc.some((e) => e.src === s), p = pSrc.some((e) => e.src === s);
                return <div key={s} style={{ color: t && p ? "var(--overlap)" : t ? "#0078bf" : "#ff48b0" }}>{t && p ? "■" : t ? "◧" : "◨"} {s}</div>;
              })}
            </div>
          </div>
          {ind.length > 0 && (
            <div className="panel">
              <h3>Shapes every row</h3>
              <div className="mono" style={{ fontSize: 12 }}>
                {ind.map((e) => (
                  <div key={e.src + e.type}>
                    <span style={{ color: pInd.has(e.src) ? "var(--overlap)" : "#0078bf" }}>{pInd.has(e.src) ? "■" : "◧"}</span> {e.type} · {last(e.src)}
                  </div>
                ))}
              </div>
            </div>
          )}
        </aside>
      </div>
    </Sheet>
  );
}

import { useEffect, useMemo, useRef, useState } from "react";
import type { All, Edge } from "../data";
import { reach } from "../graph";
import { bus, Pills } from "./ui";

type Src = "extracted-ol" | "parsed-sql";
const SRC = [["extracted-ol", "OpenLineage"], ["parsed-sql", "Parsed SQL"]] as const;
const SCHEMA_NAME: Record<string, string> = { raw: "Raw", pii: "Personal data (synthetic)", stg: "Staging", mart: "Mart", ops: "Ops" };
const col = (q: string) => q.slice(q.lastIndexOf(".") + 1);
const table = (q: string) => q.slice(0, q.lastIndexOf("."));
const rev = (es: Edge[]) => es.map((e) => ({ ...e, src: e.dst, dst: e.src }));

/** Where a column's change lands (or where it comes from): truth against what each capture source claims. */
function Impact({ d, q, dir }: { d: All; q: string; dir: "down" | "up" }) {
  const flip = (es: Edge[]) => (dir === "down" ? es : rev(es));
  const cap = (s: Src) => flip((d.lineage.captured[s] ?? []).filter((e) => e.kind === "lineage_column"));
  const truth = [...reach(q, flip(d.lineage.truth)).keys()].filter((x) => x !== q);
  const ol = reach(q, cap("extracted-ol"));
  const ps = reach(q, cap("parsed-sql"));
  const extra = (m: Map<string, number>) => [...m.keys()].filter((x) => x !== q && !truth.includes(x));
  const score = (m: Map<string, number>) => truth.filter((x) => m.has(x)).length;
  if (!truth.length && !ol.size && !ps.size) return <p className="small">{dir === "down" ? "Nothing downstream reads this column." : "Nothing upstream: this column is a source."}</p>;
  return (
    <>
      <div className="imp-score">
        <div><b>{truth.length}</b><span>really {dir === "down" ? "affected" : "feed it"}</span></div>
        <div><b style={{ color: "var(--accent-text)" }}>{score(ol)}</b><span>OpenLineage knows</span></div>
        <div><b style={{ color: "var(--accent-text)" }}>{score(ps)}</b><span>Parsed SQL knows</span></div>
      </div>
      <ul className="imp">
        {truth.map((x) => (
          <li key={x}>
            <span className="id">{x}</span>
            <i className={ol.has(x) ? "on" : ""} title={ol.has(x) ? "OpenLineage knows" : "OpenLineage misses it"}>OL</i>
            <i className={ps.has(x) ? "on" : ""} title={ps.has(x) ? "Parsed SQL knows" : "Parsed SQL misses it"}>SQL</i>
          </li>
        ))}
        {[...new Set([...extra(ol), ...extra(ps)])].map((x) => (
          <li key={x} className="bad"><span className="id">{x}</span><em>claimed, not real</em></li>
        ))}
      </ul>
    </>
  );
}

export function Inspector({ d, id, column, onClose }: { d: All; id: string; column?: string; onClose: () => void }) {
  const ds = d.estate.datasets.find((x) => x.name === id);
  const [src, setSrc] = useState<Src>("extracted-ol");
  const [sel, setSel] = useState<string | null>(column ?? null);
  const [dir, setDir] = useState<"down" | "up">("down");
  const [copied, setCopied] = useState(false);
  const head = useRef<HTMLHeadingElement>(null);
  useEffect(() => { setSel(column ?? null); }, [id, column]);
  useEffect(() => { head.current?.focus(); }, [id]);
  // hand focus back to whatever opened the inspector (a search result is gone by then, so fall back to the search button)
  const opener = useRef(document.activeElement as HTMLElement | null); // captured on first render, before focus moves
  useEffect(() => () => {
    const prev = opener.current;
    const back = prev && prev.isConnected && prev !== document.body ? prev : document.querySelector<HTMLElement>(".nav .search");
    back?.focus({ preventScroll: true });
  }, []);
  useEffect(() => {
    const esc = (e: KeyboardEvent) => e.key === "Escape" && !document.querySelector(".palette") && onClose();
    addEventListener("keydown", esc);
    return () => removeEventListener("keydown", esc);
  }, [onClose]);
  const pii = useMemo(() => {
    const m = new Map<string, string>();
    for (const p of d.lineage.pii) { m.set(p.column, `planted ${p.kind.replace("_", " ")}`); for (const t of p.propagates_to) if (!m.has(t)) m.set(t, `copy of ${col(p.column)}`); }
    return m;
  }, [d]);
  if (!ds) return null;
  const into = (e: Edge) => table(e.dst) === id || e.dst === id;
  const truthIn = [...d.lineage.truth, ...d.lineage.truth_indirect].filter(into);
  const capIn = (d.lineage.captured[src] ?? []).filter((e) => (e.kind === "lineage_column" || e.kind === "lineage_indirect") && into(e));
  const key = (e: Edge) => `${e.src}>${e.dst}`;
  const tk = new Set(truthIn.map(key)), ck = new Set(capIn.map(key));
  const caught = [...tk].filter((k) => ck.has(k)).length, wrong = [...ck].filter((k) => !tk.has(k)).length;
  const ups = [...new Set(d.estate.table_edges.filter((e) => e.dst === id && e.src !== id).map((e) => e.src))];
  const downs = [...new Set(d.estate.table_edges.filter((e) => e.src === id && e.dst !== id).map((e) => e.dst))];
  const status = (c: string) => {
    const q = `${id}.${c}`;
    const t = truthIn.filter((e) => e.dst === q).map(key), cc = capIn.filter((e) => e.dst === q).map(key);
    if (cc.some((k) => !tk.has(k))) return ["var(--false)", "has a false input"];
    if (!t.length) return ["var(--track-2)", "no inputs (a source column)"];
    const n = t.filter((k) => ck.has(k)).length;
    return n === t.length ? ["var(--cobalt)", "every input recorded"] : n ? ["linear-gradient(90deg, var(--cobalt) 50%, var(--glass) 50%)", `${n} of ${t.length} inputs recorded`] : ["var(--glass)", "inputs not recorded"];
  };
  const rows = d.estate.row_counts[id];
  const go = (chapter: string, ev: string, arg: string) => { bus.emit(ev, arg); onClose(); requestAnimationFrame(() => document.getElementById(chapter)?.scrollIntoView()); };
  const q = sel ? `${id}.${sel}` : null;
  return (
    <aside className="inspector" role="dialog" aria-modal="false" aria-labelledby="ins-h">
      <div className="ins-top">
        <span className={`chip s-${ds.schema}`}>{SCHEMA_NAME[ds.schema] ?? ds.schema}</span>
        <span style={{ display: "flex", gap: 6 }}>
          <button className="btn ghost sm" onClick={() => { navigator.clipboard?.writeText(location.href).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1400); }); }}>{copied ? "Link copied" : "Copy link"}</button>
          <button className="x" onClick={onClose} aria-label="Close inspector">×</button>
        </span>
      </div>
      <h2 id="ins-h" ref={head} tabIndex={-1} className="id">{id}</h2>
      <p className="small" style={{ margin: "4px 0 16px" }}>
        {ds.columns.length} columns{rows != null ? ` · ${rows.toLocaleString("en")} rows` : ""}{ds.built_by ? ` · built by ${ds.built_by}` : ""}
      </p>
      <div className="row" style={{ marginTop: 0 }}>
        {d.estate.sql[id] && <button className="btn ghost sm" onClick={() => go("xray", "xray-model", id)}>Read its SQL</button>}
        {q && <button className="btn ghost sm" onClick={() => go("facts", "facts-entity", q)}>Fact history</button>}
        {q && d.lineage.pii.some((p) => p.column === q) && <button className="btn ghost sm" onClick={() => go("blast", "pii-col", q)}>Trace this personal data</button>}
      </div>

      <section className="ins-sec">
        <h3>What the catalog knows about flows into it</h3>
        <Pills label="Capture source" value={src} options={SRC} onChange={setSrc} />
        <div className="meter" aria-hidden><i style={{ width: `${truthIn.length ? (caught / truthIn.length) * 100 : 0}%` }} /></div>
        <p className="small" style={{ margin: 0 }}>
          {truthIn.length ? <><strong>{caught} of {truthIn.length}</strong> true column flows recorded</> : "No column flows into this table: it is loaded from files."}
          {wrong ? <>, plus <strong style={{ color: "var(--false)" }}>{wrong} that are not real</strong></> : null}.
        </p>
      </section>

      <section className="ins-sec">
        <h3>Columns <span className="small">· pick one for impact analysis</span></h3>
        <div className="ins-cols">
          {ds.columns.map((c) => {
            const [bg, why] = status(c.name);
            const p = pii.get(`${id}.${c.name}`);
            return (
              <button key={c.name} aria-pressed={sel === c.name} onClick={() => setSel(sel === c.name ? null : c.name)} title={why}>
                <i className="dot" style={{ background: bg }} />
                <span className="id">{c.name}</span>
                {p && <em className="pii" title={p}>PII</em>}
                <span className="t">{c.type ?? ""}</span>
              </button>
            );
          })}
        </div>
      </section>

      {q && (
        <section className="ins-sec">
          <h3>{dir === "down" ? `If ${sel} changes, what breaks?` : `Where does ${sel} come from?`}</h3>
          <Pills label="Direction" value={dir} options={[["down", "Downstream impact"], ["up", "Upstream sources"]] as const} onChange={setDir} />
          <div style={{ marginTop: 12 }}><Impact d={d} q={q} dir={dir} /></div>
          <p className="small" style={{ marginTop: 10 }}>This is the question an agent asks before changing a pipeline. Each column a catalog misses is a break nobody is warned about.</p>
        </section>
      )}

      {(ups.length > 0 || downs.length > 0) && (
        <section className="ins-sec">
          <h3>Neighbours</h3>
          <div className="nb">
            {ups.map((u) => <button key={u} className="tag" onClick={() => bus.emit("inspect", u)}>← {u}</button>)}
            {downs.map((u) => <button key={u} className="tag" onClick={() => bus.emit("inspect", u)}>{u} →</button>)}
          </div>
        </section>
      )}
    </aside>
  );
}

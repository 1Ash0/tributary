import { useMemo, useState } from "react";
import type { All, Fact } from "../data";
import { PROVENANCE } from "../data";
import { Sheet, inkLevel } from "../components/bits";

function Source({ d, f }: { d: All; f: Fact }) {
  const ref = f.source_ref ?? "";
  if (f.agent) {
    const b = f.body ?? {};
    const verdict = b.is_pii === true ? `PII: ${b.kind}` : b.is_pii === false ? "not PII" : b.term ? `means "${b.term}"` : "—";
    return (
      <div>
        <p style={{ margin: "0 0 8px" }}>Suggested by <span className="mono">{f.agent}</span> ({String(b.model ?? "")}). Verdict:{" "}
          <strong style={{ filter: inkLevel(f.confidence) }}>{verdict}</strong>, confidence {f.confidence?.toFixed(2)}.</p>
        <p className="figcap" style={{ marginTop: 0 }}>Stored as <em>agent-suggested</em>: never trusted until a human approves it. Lower confidence prints with worse ink.</p>
      </div>
    );
  }
  if (ref.startsWith("ol:")) {
    const ev = d.raw[ref];
    return ev ? <pre className="sql" style={{ maxHeight: 320, fontSize: 11.5 }}>{JSON.stringify(ev, null, 2)}</pre> : <p className="mono">{ref}</p>;
  }
  const sqlKey = ref.match(/^estate:sql:dbt:(.+)$/)?.[1];
  if (sqlKey && d.estate.sql[sqlKey])
    return <><p style={{ margin: "0 0 8px" }}>Parsed from the dbt model <span className="mono">{sqlKey}</span>:</p><pre className="sql" style={{ maxHeight: 300, fontSize: 11.5 }}>{d.estate.sql[sqlKey]}</pre></>;
  if (ref.startsWith("estate:sql:")) return <p>Parsed from SQL inside the Airflow task <span className="mono">{ref.slice(11)}</span>.</p>;
  if (ref.startsWith("estate:information_schema")) return <p>Crawled from the warehouse's own catalog: <span className="mono">{ref.slice(7)}</span>.</p>;
  if (ref.startsWith("gov:")) return <p>Declared in the governance spec for <span className="mono">{ref.slice(4)}</span>.</p>;
  return <p className="mono">{ref || "no source reference"}</p>;
}

export function FactStackSheet({ d }: { d: All }) {
  const entities = useMemo(() => Object.keys(d.facts.by_entity).filter((k) => !k.startsWith("agent:") && !k.startsWith("classification:")).sort(), [d]);
  const [q, setQ] = useState("pii.customer_contacts.email");
  const facts = d.facts.by_entity[q] ?? [];
  const all = useMemo(() => Object.values(d.facts.by_entity).flat().map((f) => Date.parse(f.t)).filter(Number.isFinite), [d]);
  const tMin = Math.min(...all), tMax = Math.max(...all);
  const [scrub, setScrub] = useState(1);
  const asOf = tMin + scrub * (tMax - tMin);
  const [sel, setSel] = useState<Fact | null>(null);
  const reads = d.facts.agent_reads[q] ?? 0;
  const snaps = d.facts.snapshots.edges ?? [];
  const counts = facts.reduce<Record<string, number>>((a, f) => ((a[f.provenance] = (a[f.provenance] ?? 0) + 1), a), {});
  return (
    <Sheet id="facts" n="05" label="Fact stack · the metadata lakehouse">
      <h2>Every fact remembers <em>who said it</em>, and when.</h2>
      <p className="lede">
        Tributary stores metadata in an append-only Iceberg lakehouse. Nothing is overwritten and every fact carries
        exactly one provenance label, so a crawled column, a parsed edge and an agent's guess never blur into one
        "truth". Choose a column and read its core sample. Drag time back to see the catalog as it stood then.
      </p>
      <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 420px) 1fr", gap: 28, marginTop: 30, alignItems: "end" }}>
        <div>
          <label className="label" htmlFor="ent">Column or table</label>
          <input id="ent" type="search" list="ents" value={q} onChange={(e) => { setQ(e.target.value); setSel(null); }} />
          <datalist id="ents">{entities.map((e) => <option key={e} value={e} />)}</datalist>
        </div>
        <div>
          <label className="label" htmlFor="asof">As of {new Date(asOf).toISOString().slice(0, 16).replace("T", " ")} UTC</label>
          <input id="asof" type="range" min={0} max={1} step={0.001} value={scrub} onChange={(e) => setScrub(+e.target.value)} />
          <svg viewBox="0 0 1000 8" width="100%" height="8" aria-hidden>
            {snaps.map((s, i) => { const x = ((Date.parse(s) - tMin) / (tMax - tMin)) * 1000; return x >= 0 && x <= 1000 ? <line key={i} x1={x} x2={x} y1={0} y2={8} stroke="#17161a" strokeOpacity={0.25} /> : null; })}
          </svg>
          <span className="figcap">{snaps.length} Iceberg snapshots of the edges table, one tick each.</span>
        </div>
      </div>
      <div className="grid-2" style={{ marginTop: 26 }}>
        <div>
          {facts.length === 0 && <p className="muted">No facts recorded for this name.</p>}
          <div className="strata" role="list">
            {facts.map((f, i) => (
              <button key={i} role="listitem" className={`stratum ${Date.parse(f.t) > asOf ? "future" : ""}`} aria-pressed={sel === f}
                style={{ borderLeftColor: PROVENANCE[f.provenance]?.color ?? "#999" }} onClick={() => setSel(f)}>
                <span className="t">{f.t.slice(0, 19)}</span>
                <span className="f" style={{ filter: inkLevel(f.confidence) }}>{f.fact}{f.agent ? ` · ${f.agent}` : ""}</span>
                <span className="c">{f.confidence != null ? f.confidence.toFixed(2) : ""}</span>
              </button>
            ))}
          </div>
        </div>
        <aside>
          <div className="panel">
            <h3>Source of the selected fact</h3>
            {sel ? <Source d={d} f={sel} /> : <p className="muted" style={{ margin: 0 }}>Click a layer to trace it back to the raw thing that produced it.</p>}
          </div>
          <div className="panel">
            <h3>Provenance in this sample</h3>
            {Object.entries(counts).map(([k, n]) => (
              <div key={k} style={{ fontSize: 14 }}><span className="prov" style={{ background: PROVENANCE[k]?.color }} />{PROVENANCE[k]?.label ?? k} · {n}</div>
            ))}
            {reads > 0 && <p className="figcap">Agents under test read this through the context server {reads} times, each read recorded as lineage of its own.</p>}
          </div>
        </aside>
      </div>
    </Sheet>
  );
}

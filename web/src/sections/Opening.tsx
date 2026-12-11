import { useEffect, useMemo, useState } from "react";
import type { All } from "../data";
import { short } from "../data";
import { R, Sheet, useInView } from "../components/bits";

export function Cover({ d }: { d: All }) {
  const [reg, setReg] = useState(false);
  useEffect(() => { const t = setTimeout(() => setReg(true), 700); return () => clearTimeout(t); }, []);
  const e1 = d.results.e1;
  const e5 = d.results.e5;
  const gates = Object.values(d.results.audit?.gates ?? {});
  const truthCols = d.lineage.truth.length;
  const copies = d.lineage.pii.reduce((a, p) => a + p.propagates_to.length, 0);
  return (
    <section id="cover" className={`sheet cover ${reg ? "registered" : ""}`} aria-label="Cover">
      <div className="inner">
        <div className="plate-head"><span className="num">PLATE 00</span><span className="label">Proof · Tributary benchmark · {d.estate.tier} truth</span></div>
        <h1 aria-label="When the context lies.">
          <span className="p1" aria-hidden>When the context lies.</span>
          <span className="p2" aria-hidden>When the context lies.</span>
        </h1>
        <p className="lede">
          Data agents answer questions by reading metadata: lineage, classifications, glossary links. Tributary runs a real
          company on real Airflow, captures that metadata the way production systems do, and measures how often it
          disagrees with the warehouse underneath. This page is printed from two plates. <span className="ink-blue">Blue is
          what is true.</span> <span className="ink-pink">Pink is what was captured.</span> Where they agree, the ink
          goes dark.
        </p>
        <div className="cover-figures">
          <div className="stat">
            <span className="v"><span className="ink-blue overprint">{truthCols}</span></span>
            <span className="k">column-level data flows actually exist in the warehouse (verified truth).</span>
          </div>
          <div className="stat">
            <span className="v"><span className="ink-pink overprint"><R r={e1?.receipt} title="E1">{e1?.overall.column.tp ?? "—"}</R></span></span>
            <span className="k">of them reached the catalog through the OpenLineage Airflow provider (column F1 {e1 ? e1.overall.column.f1!.toFixed(3) : "—"}).</span>
          </div>
          <div className="stat">
            <span className="v"><R r={e5?.receipt} title="E5">{e5 ? e5.arms["extracted-ol"].tp - d.lineage.pii.length : "—"}</R><span style={{ fontSize: "0.45em", color: "var(--ink-2)" }}> / {copies}</span></span>
            <span className="k">downstream copies of injected personal data a governance layer can see by following that lineage.</span>
          </div>
        </div>
        <p className="scroll-cue">{gates.filter((g) => g.status === "pass").length}/{gates.length} data-quality gates pass · every number is clickable · press <span className="mono">J</span> / <span className="mono">K</span> to move between plates</p>
      </div>
    </section>
  );
}

export function EstateSheet({ d }: { d: All }) {
  const { estate } = d;
  const [ref, seen] = useInView<HTMLDivElement>(0.2);
  const spans = estate.run.spans.filter((s) => s.start && s.end);
  const t0 = Math.min(...spans.map((s) => Date.parse(s.start!)));
  const t1 = Math.max(...spans.map((s) => Date.parse(s.end!)));
  const span = Math.max(1, t1 - t0);
  // square-root time: the human-approval sensor waits for minutes, the real work takes seconds
  const pos = (ms: number) => Math.sqrt(Math.max(0, ms) / span);
  const ticks = [1e3, 1e4, 6e4, 3e5, 6e5, 18e5].filter((t) => t < span);
  const fmt = (ms: number) => (ms < 6e4 ? `${ms / 1e3}s` : `${ms / 6e4}m`);
  const bySchema = useMemo(() => {
    const m = new Map<string, number>();
    for (const ds of estate.datasets) m.set(ds.schema, (m.get(ds.schema) ?? 0) + 1);
    return m;
  }, [estate.datasets]);
  const rows = (s: string) => estate.datasets.filter((x) => x.schema === s).reduce((a, x) => a + (estate.row_counts[x.name] ?? 0), 0);
  const nCols = estate.datasets.reduce((a, x) => a + x.columns.length, 0);
  const dags = new Set(estate.tasks.map((t) => t.dag));
  const minutes = ((Date.parse(estate.run.finished) - Date.parse(estate.run.started)) / 60000).toFixed(1);
  return (
    <Sheet id="estate" n="01" label="The Estate">
      <h2>A real company, run on <em>real</em> Airflow.</h2>
      <p className="lede">
        The Estate is the Olist Brazilian e-commerce dataset: nine public files, a hundred thousand orders, loaded and
        modelled the way a data team would: Airflow {dags.size} DAGs, dbt models, a Postgres warehouse with raw,
        staging, mart, PII and ops schemas. Synthetic personal data is injected on purpose, so we know exactly where it
        should travel.
      </p>
      <div className="grid-3" style={{ marginTop: 44 }}>
        {(["raw", "stg", "mart"] as const).map((s) => (
          <div className="stat" key={s}>
            <span className="v">{rows(s).toLocaleString("en")}</span>
            <span className="k">rows across {bySchema.get(s) ?? 0} <span className="mono">{s}</span> tables</span>
          </div>
        ))}
      </div>
      <div className="grid-2">
        <div>
          <h3>The press run · {estate.run.started.slice(0, 16).replace("T", " ")} UTC · {minutes} min</h3>
          <div className="press" ref={ref} role="img" aria-label={`Timeline of ${spans.length} Airflow task runs`}>
            {spans.map((s, i) => {
              const a = pos(Date.parse(s.start!) - t0), b = pos(Date.parse(s.end!) - t0);
              return (
                <div className="press-row" key={s.task + i} title={`${s.task}\n${s.state}\nin: ${s.inputs.join(", ") || "—"}\nout: ${s.outputs.join(", ") || "—"}`}>
                  <span className="nm"><span style={{ color: "var(--ink-3)" }}>{s.task.split(".")[0].replace(/^estate_/, "")} · </span>{s.task.split(".").slice(1).join(".")}</span>
                  <span className="press-track">
                    <span className={`press-bar ${s.state === "FAIL" ? "fail" : ""}`} style={{
                      left: `${a * 100}%`, width: `${Math.max(0.4, (b - a) * 100)}%`,
                      transform: `scaleX(${seen ? 1 : 0})`, transition: `transform .7s cubic-bezier(.2,.7,0,1) ${a * 2.4}s`,
                    }} />
                  </span>
                </div>
              );
            })}
            <div className="press-row" aria-hidden>
              <span />
              <span style={{ position: "relative", height: 18 }}>
                {[0, ...ticks].map((t) => (
                  <span key={t} className="mono" style={{ position: "absolute", left: `${pos(t) * 100}%`, top: 4, fontSize: 10, color: "var(--ink-3)", borderLeft: "1px solid var(--rule)", paddingLeft: 3 }}>{t ? fmt(t) : "0"}</span>
                ))}
              </span>
            </div>
          </div>
          <p className="figcap">
            Every bar is one task of the latest full run, placed by the timestamps of its own OpenLineage START and
            COMPLETE events, on a square-root time axis so seconds-long tasks stay visible beside the approval step, which waits on a human. <R r={estate.run.receipt} title="run record">Run record</R>.
          </p>
        </div>
        <aside>
          <div className="panel">
            <h3>Sources</h3>
            {estate.files.map((f) => <div key={f.name} className="mono">{short(f.name)}</div>)}
          </div>
          <div className="panel">
            <h3>Built</h3>
            <p className="muted" style={{ margin: 0, fontSize: 15 }}>
              {estate.datasets.length} tables · {nCols} columns · {estate.tasks.length} tasks across {dags.size} DAGs ·{" "}
              {Object.keys(estate.sql).length} dbt models · {estate.metrics.length} governed metrics · {estate.glossary.length} glossary terms
            </p>
          </div>
          <div className="panel">
            <h3>Licence</h3>
            <p className="muted" style={{ margin: 0, fontSize: 14 }}>
              Olist data is CC BY-NC-SA 4.0. This site shows names, counts, lineage and results only: no rows.
            </p>
          </div>
        </aside>
      </div>
    </Sheet>
  );
}

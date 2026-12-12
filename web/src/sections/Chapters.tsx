import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import type { All, Edge } from "../data";
import { fx, pct } from "../data";
import { e5Drops, reach } from "../graph";
import { counts, type Source } from "../three/model";
import type { StreamEvent } from "../three/scene";
import { bus, Count, Pills, R, useScene } from "../components/ui";

const piiCopies = (d: All) => d.lineage.pii.reduce((a, p) => a + p.propagates_to.length, 0);

export function Cover({ d }: { d: All }) {
  const e1 = d.results.e1, e5 = d.results.e5;
  const e2 = d.results.experiments.find((x) => x.id === "E2" && !x.graded && x.arms?.length);
  const e2done = e2?.arms?.reduce((a, x) => a + x.done, 0) ?? 0, e2plan = e2?.arms?.reduce((a, x) => a + (x.planned ?? 0), 0) ?? 0;
  return (
    <section id="cover" className="cover" aria-label="When the context lies">
      <div>
        {e2 && (
          <a className="live" href="#interrogation">
            <i aria-hidden /><b>E2 in progress</b><span>{e2done} of {e2plan} agent answers recorded</span><span aria-hidden>→</span>
          </a>
        )}
        <h1>When the context <span className="lie">lies.</span></h1>
        <p className="lede">
          Data agents answer from metadata: lineage, tags, glossary links. Tributary runs a real company on real Airflow,
          captures that metadata the way production tools do, and measures how often it is <mark className="hl lie">wrong</mark>. It is for anyone
          choosing a catalog, building a context layer, or pointing an agent at one.{" "}
          <strong>Every glass fibre is a column that really feeds another. The <mark className="hl sql">lit ones</mark> are the few the catalog knows.</strong>
        </p>
        <div className="ctas">
          <a className="btn primary" href="#estate">Start the tour <span aria-hidden>↓</span></a>
          <a className="btn ghost" href="#scoreboard">Open the leaderboard</a>
          <button className="btn ghost" onClick={() => bus.emit("search")}>Search the Estate <kbd>⌘K</kbd></button>
        </div>
        <ul className="stack" aria-label="Runs on">
          <li>Runs on</li>{["Airflow", "dbt", "OpenLineage", "Postgres", "Apache Iceberg", "MCP", "Groq free tier"].map((t) => <li key={t}>{t}</li>)}
        </ul>
        <div className="hint"><i />{matchMedia("(hover: hover)").matches ? "Move your cursor: inside the lens is the warehouse as the catalog believes it is. Click any table to inspect it." : "Inside the drifting lens is the warehouse as the catalog believes it is. Tap a table to inspect it."}</div>
      </div>
      <div className="figs" role="group" aria-label="The Estate, measured">
        <div className="fhead"><span>The Estate, measured</span><span className="tier" title="Truth tier: measured, not declared">truth tier {d.results.tier}</span></div>
        <div className="fig" style={{ ["--fc" as string]: "var(--ink)" }}>
          <div className="v"><Count to={d.lineage.truth.length} /><small>+ {d.lineage.truth_indirect.length} indirect</small></div>
          <div className="k">column-level flows really exist, verified by changing source data and watching what moves.</div>
        </div>
        <div className="fig" style={{ ["--fc" as string]: "var(--ol)" }}>
          <div className="v" style={{ color: "var(--ol)" }}><R r={e1?.receipt} title="E1">{e1 ? <Count to={e1.overall.column.tp} ms={1500} /> : "—"}</R><small>of {d.lineage.truth.length}</small></div>
          <div className="k">reached the catalog through Airflow's OpenLineage provider. What it records is right; it records almost nothing.</div>
        </div>
        <div className="fig" style={{ ["--fc" as string]: "var(--orange)" }}>
          <div className="v" style={{ color: "var(--orange)" }}><R r={e5?.receipt} title="E5">{e5 ? e5.arms["extracted-ol"].tp - d.lineage.pii.length : "—"}</R><small>of {piiCopies(d)}</small></div>
          <div className="k">downstream copies of personal data a governance layer can see by following that lineage.</div>
        </div>
      </div>
    </section>
  );
}

/** The run's own OpenLineage events, newest first, as the replay passes them. */
function EventStream() {
  const [evs, setEvs] = useState<(StreamEvent & { k: number })[]>([]);
  const k = useRef(0);
  useEffect(() => bus.on("stream", (ev) => {
    if (!ev) { setEvs([]); return; }
    const e = ev as StreamEvent;
    if (/\.hll_query\.\d+$/.test(e.task)) return; // hook-lineage child runs: real, but they bury their parent task
    setEvs((xs) => [{ ...e, k: k.current++ }, ...xs].slice(0, 3));
  }), []);
  return (
    <ol className="stream" aria-label="OpenLineage events from the run" aria-live="off">
      {evs.length === 0 && <li className="idle">OpenLineage events appear here as the run replays.</li>}
      {evs.map((e) => (
        <li key={e.k} className={e.type === "COMPLETE" ? "done" : ""}>
          <time>{e.at.slice(11, 22)}</time>
          <span className="ty">{e.type}</span>
          <span className="job">{e.task}</span>
          {e.outputs.length > 0 && <span className="out">→ {e.outputs[0]}{e.outputs.length > 1 ? ` +${e.outputs.length - 1}` : ""}</span>}
        </li>
      ))}
    </ol>
  );
}

/** The last run as lanes of task bars on square-root time (the human approval wait would otherwise hide everything). */
function Timeline({ d }: { d: All }) {
  const scene = useScene();
  const head = useRef<SVGGElement>(null);
  const svg = useRef<SVGSVGElement>(null);
  const [p, setP] = useState(0);
  const lanes = useMemo(() => {
    const spans = d.estate.run.spans.filter((s) => s.start && s.end);
    const t0 = Math.min(...spans.map((s) => Date.parse(s.start!)));
    const span = Math.max(1, Math.max(...spans.map((s) => Date.parse(s.end!))) - t0);
    const TOTAL = 11, END = TOTAL + 0.8; // matches the scene's replay clock
    const at = (ms: number) => (Math.sqrt(Math.max(0, ms - t0) / span) * TOTAL) / END;
    const m = new Map<string, { a: number; b: number; task: string }[]>();
    for (const s of spans) {
      const dag = s.task.split(".")[0];
      const a = at(Date.parse(s.start!));
      m.set(dag, [...(m.get(dag) ?? []), { a, b: Math.max(at(Date.parse(s.end!)), a + 0.012), task: s.task }]);
    }
    return [...m.entries()].sort((x, y) => Math.min(...x[1].map((z) => z.a)) - Math.min(...y[1].map((z) => z.a)));
  }, [d]);
  useEffect(() => bus.on("replay", (v) => setP(v as number)), []);
  const W = 400, LH = 13, H = lanes.length * LH + 6;
  const scrub = (e: React.PointerEvent) => {
    if (!svg.current || (e.type === "pointermove" && e.buttons !== 1)) return;
    const r = svg.current.getBoundingClientRect();
    scene?.scrub((e.clientX - r.left) / r.width);
  };
  return (
    <div className="timeline">
      <svg ref={svg} viewBox={`0 0 ${W} ${H}`} width="100%" role="slider" aria-label="Run timeline" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(p * 100)} tabIndex={0}
        onPointerDown={(e) => { (e.target as Element).setPointerCapture?.(e.pointerId); scrub(e); }} onPointerMove={scrub}
        onKeyDown={(e) => { if (e.key === "ArrowRight" || e.key === "ArrowLeft") scene?.scrub(p + (e.key === "ArrowRight" ? 0.04 : -0.04)); }}>
        {lanes.map(([dag, bars], i) => (
          <g key={dag} transform={`translate(0 ${i * LH + 3})`}>
            <title>{dag}</title>
            <rect x={0} y={4} width={W} height={1} fill="var(--line)" />
            {bars.map((b) => (
              <rect key={b.task + b.a} x={b.a * W} y={0} width={Math.max(3, (b.b - b.a) * W)} height={9} rx={4.5}
                fill={p >= b.a ? (p <= b.b ? "var(--cobalt)" : "var(--ink)") : "var(--track-2)"}><title>{b.task}</title></rect>
            ))}
          </g>
        ))}
        <g ref={head} transform={`translate(${p * W} 0)`}><rect x={-1} y={0} width={2} height={H} rx={1} fill="var(--orange)" /></g>
      </svg>
      <div className="tl-legend"><span>{lanes.length} DAGs · start</span><span>drag to scrub · square-root time</span><span>end</span></div>
    </div>
  );
}

export function EstateChapter({ d }: { d: All }) {
  const scene = useScene();
  const rows = (s: string) => d.estate.datasets.filter((x) => x.schema === s).reduce((a, x) => a + (d.estate.row_counts[x.name] ?? 0), 0);
  const dags = new Set(d.estate.tasks.map((t) => t.dag)).size;
  const mins = ((Date.parse(d.estate.run.finished) - Date.parse(d.estate.run.started)) / 60000).toFixed(1);
  const fmt = (n: number) => (n >= 1e6 ? `${(n / 1e6).toFixed(2)}M` : n >= 1e3 ? `${Math.round(n / 1e3)}k` : String(n));
  return (
    <section id="estate" className="chapter tall left" aria-label="The Estate">
      <div className="stick card">
        <h2>A real company, run on real Airflow.</h2>
        <p>
          The Estate is the public Olist e-commerce dataset, loaded and modelled the way a data team would: {dags} Airflow
          DAGs, {Object.keys(d.estate.sql).length} dbt models, {d.estate.datasets.length} Postgres tables. Synthetic personal
          data is planted on purpose, so we know exactly where it should travel.
        </p>
        <div className="trio">
          <div><b>{rows("raw") ? fmt(rows("raw")) : "—"}</b><span>raw rows loaded</span></div>
          <div><b><Count to={d.estate.datasets.reduce((a, x) => a + x.columns.length, 0)} /></b><span>columns tracked</span></div>
          <div><b><Count to={d.lineage.truth.length + d.lineage.truth_indirect.length} /></b><span>true flows between them</span></div>
        </div>
        <p className="small" style={{ marginBottom: 8 }}>
          The last full run ({mins} min, {d.estate.run.spans.length} tasks), replayed from its own OpenLineage timestamps.
          Each fibre fills as the task that writes it runs.
        </p>
        <Timeline d={d} />
        <EventStream />
        <div className="row" style={{ marginBottom: 0 }}>
          <button className="btn" onClick={() => scene?.replay()}>Replay the run</button>
          <button className="btn ghost" onClick={() => bus.emit("search")}>Find a table</button>
          <R r={d.estate.run.receipt} title="run record"><span className="small">run record</span></R>
        </div>
      </div>
    </section>
  );
}

const SOURCES = [["extracted-ol", "OpenLineage"], ["parsed-sql", "Parsed SQL"], ["none", "Nothing"]] as const;

export function RegistrationChapter({ d }: { d: All }) {
  const scene = useScene();
  const [src, setSrc] = useState<Source>("extracted-ol");
  const [lens, setLens] = useState(false);
  const c = useMemo(() => (scene ? counts(scene.model, src) : null), [scene, src]);
  const live = useRef({ src, lens });
  live.current = { src, lens };
  const here = useRef(false);
  useEffect(() => { if (here.current) { scene?.setSource(src); scene?.setLens(lens); } }, [scene, src, lens]);
  // the scene is shared: apply this chapter's choices only while it is the one on screen
  useEffect(() => bus.on("chapter", (ch) => {
    here.current = ch === "registration";
    if (here.current) { scene?.setSource(live.current.src); scene?.setLens(live.current.lens); }
  }), [scene]);
  const e1 = d.results.e1;
  const tags = e1 ? Object.entries(e1.by_coverage_tag).filter(([, v]) => v.column.tp + v.column.fn + v.table.tp + v.table.fn > 0) : [];
  return (
    <section id="registration" data-src={src} className="chapter tall right" aria-label="What the catalog captured">
      <div className="stick card">
        <h2>The catalog sees a sliver.</h2>
        <p>
          Switch what fills the fibres. <mark className="hl ol">OpenLineage</mark> is what Airflow emits out of the box.{" "}
          <mark className="hl sql">Parsed SQL</mark> is Tributary's own parser reading dbt and task SQL. Dotted fibres are filters and
          group-bys: columns that never reach the output but decide which rows exist or are combined.
        </p>
        <div className="row"><Pills label="Capture source" value={src} options={SOURCES} onChange={setSrc} /></div>
        <label className="toggle"><input type="checkbox" checked={lens} onChange={(e) => setLens(e.target.checked)} />Look through the catalog's lens</label>
        {c && (
          <div className="trio">
            <div><b style={{ color: "var(--acc)" }}>{c.tp}</b><span>true and captured</span></div>
            <div><b>{c.fn}</b><span>true, missed</span></div>
            <div><b style={{ color: c.fp ? "var(--false)" : undefined }}>{c.fp}</b><span>captured, false</span></div>
          </div>
        )}
        <div className="keys">
          <span><i className="sw glass" />a true flow nobody recorded</span>
          <span><i className="sw acc" />recorded and true</span>
          <span><i className="sw false" />recorded but not real</span>
          <span><i className="sw dots" />filter or group-by (indirect)</span>
        </div>
        {e1 && (
          <details className="more">
            <summary>E1, the preregistered measurement</summary>
            <p className="small">
              OpenLineage column F1 <strong><R r={e1.receipt} title="E1">{fx(e1.overall.column.f1, 3)}</R></strong>, precision{" "}
              {pct(e1.overall.column.precision)}, recall {pct(e1.overall.column.recall, 1)}, identical across {e1.runs} runs.
              95% CI {fx(e1.ci95_f1.column[0])}–{fx(e1.ci95_f1.column[1])}, bootstrapped over tasks; it is wide because one
              dbt task carries most edges.
            </p>
            <div className="scroll">
              <table className="tbl">
                <thead><tr><th>Operator kind</th><th className="r">true</th><th className="r">caught</th></tr></thead>
                <tbody>{tags.map(([k, v]) => (
                  <tr key={k}><td>{k.replace(/-/g, " ")}</td><td className="r">{v.column.tp + v.column.fn || v.table.tp + v.table.fn}</td><td className="r">{v.column.tp + v.column.fn ? v.column.tp : v.table.tp}</td></tr>
                ))}</tbody>
              </table>
            </div>
          </details>
        )}
      </div>
    </section>
  );
}

const KW = new Set("select from where group by order having join left right inner outer full on as and or not case when then else end with distinct union all over partition coalesce cast sum count avg min max nullif lower upper trim round date_trunc interval is null in between like limit filter ref".split(" "));
const last = (q: string) => q.slice(q.lastIndexOf(".") + 1);

export function XRayChapter({ d }: { d: All }) {
  const scene = useScene();
  const models = useMemo(() => Object.keys(d.estate.sql).sort(), [d]);
  const [model, setModel] = useState(models.includes("mart.monthly_kpis") ? "mart.monthly_kpis" : models[0]);
  const [col, setCol] = useState<string | null>(null);
  useEffect(() => bus.on("pick", (id) => { if (d.estate.sql[id as string]) { setModel(id as string); setCol(null); } }), [d]);
  useEffect(() => bus.on("xray-model", (id) => { if (d.estate.sql[id as string]) { setModel(id as string); setCol(null); } }), [d]);
  const active = useRef(false);
  useEffect(() => bus.on("chapter", (c) => { active.current = c === "xray"; if (active.current) scene?.setFocus(model); }), [scene, model]);
  useEffect(() => { if (active.current) scene?.setFocus(model); }, [scene, model]);
  const inModel = (e: Edge) => e.dst.startsWith(model + ".") || e.dst === model;
  const truth = [...d.lineage.truth, ...d.lineage.truth_indirect].filter(inModel);
  const mine = (d.lineage.captured["parsed-sql"] ?? []).filter(inModel);
  const sel = (es: Edge[]) => es.filter((e) => e.dst !== model && (!col || e.dst === `${model}.${col}`));
  const tSrc = sel(truth), pSrc = sel(mine);
  const blue = new Set(tSrc.map((e) => last(e.src))), cob = new Set(pSrc.map((e) => last(e.src)));
  const indirect = truth.filter((e) => e.dst === model);
  const pInd = new Set(mine.filter((e) => e.dst === model).map((e) => e.src));
  const ds = d.estate.datasets.find((x) => x.name === model);
  const status = (c: string) => {
    const t = new Set(truth.filter((e) => e.dst === `${model}.${c}`).map((e) => e.src));
    const p = new Set(mine.filter((e) => e.dst === `${model}.${c}`).map((e) => e.src));
    if ([...t].some((s) => !p.has(s))) return "var(--glass)";
    if ([...p].some((s) => !t.has(s))) return "var(--false)";
    return t.size ? "var(--cobalt)" : "var(--track-2)";
  };
  const parts = d.estate.sql[model].split(/([A-Za-z_][A-Za-z0-9_]*)/);
  return (
    <section id="xray" className="chapter tall right" aria-label="How lineage is read out of SQL">
      <div className="stick card" style={{ width: "min(640px, 100%)" }}>
        <h2>Lineage is read, not observed.</h2>
        <p>
          Most column lineage is reconstructed by parsing SQL. Pick a model (or click a slab in the scene) and an output
          column. <strong style={{ color: "var(--cobalt)" }}>Green</strong> marks the source columns the parser found; <strong>grey</strong> marks true sources it missed.
        </p>
        <div className="row" style={{ marginTop: 0 }}>
          <select aria-label="dbt model" value={model} onChange={(e) => { setModel(e.target.value); setCol(null); }} style={{ width: "auto", flex: 1 }}>
            {models.map((m) => <option key={m} value={m}>{m}</option>)}
          </select>
        </div>
        <pre className="sql" tabIndex={0} aria-label={`SQL of ${model}`}>
          {parts.map((p, i) => {
            if (i % 2 === 0) return <Fragment key={i}>{p}</Fragment>;
            const lc = p.toLowerCase();
            if (KW.has(lc)) return <span key={i} className="kw">{p}</span>;
            const cls = cob.has(lc) ? "hit-c" : blue.has(lc) ? "hit-t" : "";
            return cls ? <span key={i} className={cls}>{p}</span> : <Fragment key={i}>{p}</Fragment>;
          })}
        </pre>
        <div className="cols even" style={{ marginTop: 18, gap: 18 }}>
          <div>
            <span className="label">Output columns</span>
            <div className="outcols">
              {(ds?.columns ?? []).map((c) => (
                <button key={c.name} aria-pressed={col === c.name} onClick={() => setCol(col === c.name ? null : c.name)}>
                  <i className="dot" style={{ background: status(c.name) }} />{c.name}
                </button>
              ))}
            </div>
          </div>
          <div>
            <span className="label">{col ? `What feeds ${col}` : "Every flow into this model"}</span>
            <div className="flows">
              {[...new Set([...tSrc, ...pSrc].map((e) => e.src))].map((s) => {
                const t = tSrc.some((e) => e.src === s), p = pSrc.some((e) => e.src === s);
                return <div key={s} style={{ color: t && p ? "var(--cobalt)" : t ? "var(--ink-3)" : "var(--false)" }}>{t && p ? "●" : t ? "○" : "×"} {s}</div>;
              })}
              {indirect.length > 0 && !col && <div style={{ marginTop: 10, color: "var(--ink-2)" }}>Decides which rows:</div>}
              {!col && indirect.map((e) => (
                <div key={e.src + e.type} style={{ color: pInd.has(e.src) ? "var(--cobalt)" : "var(--ink-3)" }}>{pInd.has(e.src) ? "●" : "○"} {e.type} · {last(e.src)}</div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

const ARMS = [["parsed-sql", "Parsed SQL"], ["extracted-ol", "OpenLineage"], ["faulty", "Faults injected"]] as const;
type Arm = (typeof ARMS)[number][0];

export function BlastChapter({ d }: { d: All }) {
  const scene = useScene();
  const e5 = d.results.e5;
  const [pii, setPii] = useState(d.lineage.pii[0]?.column ?? "");
  useEffect(() => bus.on("pii-col", (c) => setPii(c as string)), []);
  const [arm, setArm] = useState<Arm>("extracted-ol");
  const faults = useMemo(() => e5Drops(d), [d]);
  const injected = useMemo(() => faults.all.filter((t) => faults.parsed.has(t)), [faults]);
  const [dropN, setDropN] = useState(injected.length);
  const carries = useMemo(() => new Set(d.lineage.carries ?? []), [d]);
  const armEdges = useMemo(() => {
    const base = (d.lineage.captured[arm === "faulty" ? "parsed-sql" : arm] ?? []).filter((e) => e.kind === "lineage_column" && carries.has(e.type ?? ""));
    if (arm !== "faulty") return base;
    const drop = new Set(injected.slice(0, dropN));
    return base.filter((e) => !drop.has(`${e.src}>${e.dst}`));
  }, [d, arm, dropN, injected, carries]);
  const all = d.lineage.pii.flatMap((p) => p.propagates_to.map((t) => [p.column, t] as const));
  const caught = all.filter(([s, t]) => reach(s, armEdges).has(t)).length;
  const targets = d.lineage.pii.find((p) => p.column === pii)?.propagates_to ?? [];
  const mine = reach(pii, armEdges);
  const active = useRef(false);
  const push = () => scene?.setPII({ seed: pii, known: new Set(armEdges.map((e) => `${e.src}>${e.dst}`)), targets, guarded: new Set(targets.filter((t) => mine.has(t))), carries: [...carries] });
  const pushRef = useRef(push);
  pushRef.current = push;
  useEffect(() => bus.on("chapter", (c) => { active.current = c === "blast"; if (active.current) pushRef.current(); }), []);
  useEffect(() => { if (active.current) push(); }, [scene, pii, arm, dropN]); // eslint-disable-line react-hooks/exhaustive-deps
  const measured = arm === "faulty" ? e5?.arms["parsed-sql+drop_edge"] : e5?.arms[arm];
  return (
    <section id="blast" className="chapter tall left" aria-label="Personal data and governance">
      <div className="stick card">
        <h2>Governance only guards what lineage admits.</h2>
        <p>
          {d.lineage.pii.length} synthetic personal-data columns were planted. Policy follows lineage: whatever is derived
          from an email is treated as an email. Watch one spread. <strong style={{ color: "var(--orange)" }}>Orange</strong> is
          personal data moving where no policy follows; <strong style={{ color: "var(--cobalt)" }}>green</strong> is movement the
          governance layer can see.
        </p>
        <select aria-label="Personal-data column" value={pii} onChange={(e) => setPii(e.target.value)}>
          {d.lineage.pii.map((p) => <option key={p.column} value={p.column}>{p.column} ({p.kind.replace("_", " ")})</option>)}
        </select>
        <div className="row"><Pills label="Lineage the governance layer uses" value={arm} options={ARMS} onChange={setArm} /></div>
        {arm === "faulty" && (
          <div style={{ marginBottom: 12 }}>
            <label className="label" htmlFor="drop">{dropN} of {injected.length} edges removed: E5's exact faults on Parsed SQL, seed {e5?.fault.seed}</label>
            <input id="drop" type="range" min={0} max={injected.length} value={dropN} onChange={(e) => setDropN(+e.target.value)} />
          </div>
        )}
        <div style={{ display: "flex", alignItems: "baseline", gap: 14, margin: "6px 0 8px" }}>
          <span className="big" style={{ color: caught < all.length ? "var(--orange)" : "var(--cobalt)" }}>{caught}/{all.length}</span>
          <span className="small">downstream copies of personal data under policy, across all {d.lineage.pii.length} planted columns</span>
        </div>
        <div className="flows">
          {targets.map((t) => <div key={t} style={{ color: mine.has(t) ? "var(--cobalt)" : "var(--orange)" }}>{mine.has(t) ? "● guarded" : "○ unguarded"} · {t}</div>)}
        </div>
        {e5 && measured && (
          <details className="more">
            <summary>E5, the preregistered measurement</summary>
            <div className="scroll">
              <table className="tbl">
                <thead><tr><th>Lineage</th><th className="r">edges</th><th className="r">PII recall</th></tr></thead>
                <tbody>{Object.entries(e5.arms).map(([k, v]) => (
                  <tr key={k}><td>{k}</td><td className="r">{v.lineage_edges}</td><td className="r"><R r={e5.receipt} title={`E5 · ${k}`}>{pct(v.recall)}</R></td></tr>
                ))}</tbody>
              </table>
            </div>
            <p className="small" style={{ marginTop: 10 }}>
              E5's recall counts all {d.lineage.pii.length + all.length} tags, including the {d.lineage.pii.length} declared source
              columns every arm knows. Here that is {d.lineage.pii.length + caught} of {d.lineage.pii.length + all.length}; measured {measured.tp}.
            </p>
          </details>
        )}
      </div>
    </section>
  );
}

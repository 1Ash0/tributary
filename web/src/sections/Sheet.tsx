import { useEffect, useMemo, useRef, useState } from "react";
import type { All, E3Run, Fact } from "../data";
import { fx, pct, PROVENANCE } from "../data";
import { e5Drops, reach } from "../graph";
import { bus, Count, R } from "../components/ui";
import type { SurveyResult } from "../survey.worker";

// ------------------------------------------------------------------------------------------------ scoreboard

type Row = { id: string; name: string; what: string; recall: number; tp: number; n: number; precision: number | null; ind: number; nInd: number; fp: number; pii: number; nPii: number };

function scoreboard(d: All): Row[] {
  const key = (e: { src: string; dst: string }) => `${e.src}>${e.dst}`;
  const T = new Set(d.lineage.truth.map(key)), TI = new Set(d.lineage.truth_indirect.map(key));
  const carries = new Set(d.lineage.carries ?? []);
  const pairs = d.lineage.pii.flatMap((p) => p.propagates_to.map((t) => [p.column, t] as const));
  const faults = e5Drops(d), drop = faults.parsed;
  const arms: [string, string, string, (e: { src: string; dst: string }) => boolean, string][] = [
    ["extracted-ol", "OpenLineage", "Airflow's provider, out of the box", () => true, "extracted-ol"],
    ["parsed-sql", "Parsed SQL", "Tributary's parser over dbt and task SQL", () => true, "parsed-sql"],
    ["faulty", "Parsed SQL, with faults", faults.offTarget.length ? `the same after E5's fault run: ${drop.size} of its ${faults.all.length} dropped edges hit Parsed SQL` : `the same, with E5's ${drop.size} dropped edges`, (e) => !drop.has(key(e)), "parsed-sql"],
    ["none", "No lineage", "what an agent has with no catalog", () => false, "none"],
  ];
  return arms.map(([id, name, what, keep, src]) => {
    const es = (d.lineage.captured[src] ?? []).filter(keep);
    const C = new Set(es.filter((e) => e.kind === "lineage_column").map(key));
    const CI = new Set(es.filter((e) => e.kind === "lineage_indirect").map(key));
    const tp = [...C].filter((k) => T.has(k)).length;
    const ind = [...CI].filter((k) => TI.has(k)).length;
    const fp = [...C].filter((k) => !T.has(k)).length + [...CI].filter((k) => !TI.has(k)).length;
    const carry = es.filter((e) => e.kind === "lineage_column" && carries.has(e.type ?? ""));
    return {
      id, name, what, tp, n: T.size, recall: tp / Math.max(1, T.size),
      // precision over everything the source recorded, direct and indirect, so it agrees with the false-edge count
      precision: C.size + CI.size ? (tp + ind) / (tp + ind + fp) : null,
      ind, nInd: TI.size, fp,
      pii: pairs.filter(([a, b]) => reach(a, carry).has(b)).length, nPii: pairs.length,
    };
  });
}

function Copy({ text, bare, label }: { text: string; bare?: boolean; label?: string }) {
  const [ok, setOk] = useState(false);
  const btn = <button onClick={() => { navigator.clipboard?.writeText(text).then(() => { setOk(true); setTimeout(() => setOk(false), 1400); }); }} aria-label={label ?? `Copy ${text}`}>{ok ? "Copied" : "Copy"}</button>;
  if (bare) return <span className="cmd bare">{btn}</span>;
  return (
    <span className="cmd">
      <code>{text}</code>
      {btn}
    </span>
  );
}

const QUICK: [string, string][] = [
  ["git clone https://github.com/1Ash0/tributary && cd tributary", ""],
  ["make setup", "local environment, no paid services"],
  ["make estate", "build the Estate and its truth manifest"],
  ["make run", "run the Airflow Dags, capture events"],
  ["make score", "score captured metadata against truth"],
];

const FAQ: [string, string][] = [
  ["Is Tributary a product I can buy?", "No. It is an open benchmark and the harness that runs it. Everything runs on one laptop with free tools, and every number on this page can be regenerated from the repository."],
  ["Whose data is in the Estate?", "The public Olist Brazilian e-commerce dataset (CC BY-NC-SA 4.0). The personal data is synthetic and planted on purpose, so governance can be scored. This site shows metadata only, never rows."],
  ["How do you know what the true lineage is?", "By perturbation: change a source column, re-run everything downstream, and count a column as fed only if its output moves. The spec is checked against that, not the other way round."],
  ["Can I test my own catalog or lineage tool?", "Yes. Run the Estate, point your tool at it and run make score. For a quick coverage check, drop an OpenLineage log into the survey on this page; it never leaves your browser."],
  ["Why can't I see E2's accuracy yet?", "E2 is preregistered. Looking at partial accuracy while it runs is how results get bent, so it is graded once, when every arm has finished."],
  ["What does it cost to run?", "Nothing. Postgres, Airflow, dbt and Iceberg run locally; the agents use open models on Groq's free tier with no payment method attached."],
];

const HARNESS: [string, string, string][] = [
  ["Estate", "Olist on Postgres, built by Airflow and dbt, with synthetic PII planted", "estate"],
  ["Capture", "OpenLineage events, SQL parsing, warehouse crawls", "registration"],
  ["Lakehouse", "Iceberg, append-only; one provenance per fact", "facts"],
  ["Context server", "MCP tools agents query; every read logged", "agents"],
  ["Agents", "open models on Groq's free tier answer real questions", "interrogation"],
  ["Score", "against truth measured by perturbation", "method"],
];

export function ScoreboardSection({ d }: { d: All }) {
  const rows = useMemo(() => scoreboard(d).sort((a, b) => b.tp - a.tp || (b.precision ?? 0) - (a.precision ?? 0)), [d]); // ranked by true flows found
  const e1 = d.results.e1, e5 = d.results.e5;
  const best = rows.reduce((a, r) => (r.pii > a.pii ? r : a), rows[0]);
  const bestP = Math.max(...rows.map((r) => r.precision ?? 0));
  const [tab, setTab] = useState<"lineage" | "agents">("lineage");
  const agents = useMemo(() => {
    const m = new Map<string, E3Run>();
    for (const r of d.results.e3) m.set(`${r.task}|${r.model}`, r);
    return [...m.values()].sort((a, b) => b.f1 - a.f1 || a.ece - b.ece);
  }, [d]);
  const bestEce = Math.min(...agents.map((r) => r.ece));
  return (
    <section id="scoreboard" className="sec" aria-label="Scoreboard">
      <h2>The <em>leaderboard</em>.</h2>
      <p className="lede">
        Every source of metadata scored against the same measured truth. Precision tells you whether you can trust what is
        there; coverage tells you how much is missing. An agent can't tell the two apart, so both decide what it gets wrong.
      </p>
      <div className="tabs" role="tablist" aria-label="Leaderboard"
        onKeyDown={(e) => {
          if (e.key !== "ArrowLeft" && e.key !== "ArrowRight" && e.key !== "Home" && e.key !== "End") return;
          e.preventDefault();
          const el = e.currentTarget;
          const n = tab === "lineage" ? "agents" : "lineage";
          setTab(e.key === "Home" ? "lineage" : e.key === "End" ? "agents" : n);
          setTimeout(() => (el.querySelector('[aria-selected="true"]') as HTMLElement | null)?.focus(), 0);
        }}>
        <button role="tab" id="lb-tab-lineage" aria-controls="lb-panel" tabIndex={tab === "lineage" ? 0 : -1} aria-selected={tab === "lineage"} onClick={() => setTab("lineage")}>Lineage sources <span>{rows.length}</span></button>
        <button role="tab" id="lb-tab-agents" aria-controls="lb-panel" tabIndex={tab === "agents" ? 0 : -1} aria-selected={tab === "agents"} onClick={() => setTab("agents")}>Metadata agents <span>{agents.length}</span></button>
      </div>
      <div role="tabpanel" id="lb-panel" aria-labelledby={`lb-tab-${tab}`}>
      {tab === "lineage" ? (<>
      <div className="board scroll" role="table" aria-label="Lineage sources scored against truth">
        <div className="br head" role="row">
          <span role="columnheader" aria-label="Rank">#</span>
          <span role="columnheader">Source</span>
          <span role="columnheader">Column flows found <span className="small">(ranked)</span></span>
          <span role="columnheader" className="r">Precision</span>
          <span role="columnheader" className="r">Filters, group-bys</span>
          <span role="columnheader" className="r">PII copies governed</span>
          <span role="columnheader" className="r">False edges</span>
        </div>
        {rows.map((r, i) => (
          <div className="br" role="row" key={r.id} data-src={r.id}>
            <span role="cell" className="rank">{i + 1}</span>
            <span role="cell" className="who"><i className="sw" aria-hidden /><b>{r.name}</b><span className="small">{r.what}</span></span>
            <span role="cell" className="cov">
              <span className="track"><i style={{ width: `${r.recall * 100}%` }} /></span>
              <span className="n">{r.id === "extracted-ol" ? <R r={e1?.receipt} title="E1">{r.tp}</R> : r.tp}/{r.n}</span>
            </span>
            <span role="cell" className="r" data-l="Precision">{r.precision == null ? "—" : <span className={r.precision === bestP ? "best" : ""}>{pct(r.precision)}</span>}</span>
            <span role="cell" className="r" data-l="Filters, group-bys"><span className={r.ind === r.nInd ? "best" : ""}>{r.ind}/{r.nInd}</span></span>
            <span role="cell" className="r" data-l="PII governed" style={{ color: r.pii < r.nPii ? "var(--orange)" : "var(--accent-text)" }}>
              {r.id !== "none" && e5 ? <R r={e5.receipt} title="E5">{r.pii}/{r.nPii}</R> : `${r.pii}/${r.nPii}`}
            </span>
            <span role="cell" className="r" data-l="False edges" style={{ color: r.fp ? "var(--false)" : undefined }}>{r.fp}</span>
          </div>
        ))}
      </div>
      <p className="small" style={{ marginTop: 12 }}>
        Computed in your browser from this page's lineage snapshot (truth manifest <code>{d.lineage.manifest_sha256.slice(0, 12)}</code>).
        The dotted figures are the preregistered measurements they reproduce: E1 for OpenLineage, E5 for personal data.
        {best && best.pii < best.nPii ? ` Even the best source governs ${best.pii} of ${best.nPii} copies of personal data.` : ""}
      </p>
      </>) : (<>
      <div className="board scroll" role="table" aria-label="Methods that write metadata, scored against truth">
        <div className="br ag head" role="row">
          <span role="columnheader" aria-label="Rank">#</span>
          <span role="columnheader">Method · task</span>
          <span role="columnheader">F1 with 95% interval <span className="small">(ranked)</span></span>
          <span role="columnheader" className="r">Precision</span>
          <span role="columnheader" className="r">Recall</span>
          <span role="columnheader" className="r">Calibration error</span>
        </div>
        {agents.map((r, i) => (
          <div className="br ag" role="row" key={r.task + r.model} style={{ ["--rc" as string]: modelColor(r.model) }}>
            <span role="cell" className="rank">{i + 1}</span>
            <span role="cell" className="who"><i className="sw" aria-hidden /><b>{r.model.replace("openai/", "")}</b><span className="small">{r.task === "pii" ? "classify personal-data columns" : "link columns to glossary terms"}</span></span>
            <span role="cell" className="cov">
              <span className="track ci"><i style={{ width: `${r.f1 * 100}%` }} /><em style={{ left: `${r.f1_ci95[0] * 100}%`, width: `${Math.max(0.5, (r.f1_ci95[1] - r.f1_ci95[0]) * 100)}%` }} /></span>
              <span className="n"><R r={r.receipt} title={`E3 · ${r.model}`}>{fx(r.f1, 2)}</R></span>
            </span>
            <span role="cell" className="r" data-l="Precision">{pct(r.precision)}</span>
            <span role="cell" className="r" data-l="Recall">{pct(r.recall)}</span>
            <span role="cell" className="r" data-l="Calibration error"><span className={r.ece === bestEce ? "best" : ""}>{fx(r.ece, 3)}</span></span>
          </div>
        ))}
      </div>
      <p className="small" style={{ marginTop: 12 }}>
        E3, preregistered: open models on Groq's free tier and a regex baseline write PII classifications and glossary links;
        each suggestion is scored against truth. The outlined bracket on each bar is the bootstrapped 95% interval. Calibration error says
        how far stated confidence sits from how often the method is right; lower is more honest.
      </p>
      </>)}
      </div>

      <h3 className="sub">How the harness works</h3>
      <ol className="harness">
        {HARNESS.map(([t, s, to]) => (
          <li key={t}><a href={`#${to}`}><b>{t}</b><span>{s}</span></a></li>
        ))}
      </ol>

      <h3 className="sub" id="use">Use it</h3>
      <div className="use">
        <div className="panel term-panel">
          <h3>Score your own catalog</h3>
          <p>Run the Estate on your laptop, point your capture tool at it, and score what it records against the same truth.</p>
          <div className="term" aria-label="Quickstart commands">
            <div className="bar"><span>quickstart</span><Copy bare label="Copy the quickstart commands" text={QUICK.map(([c]) => c).join("\n")} /></div>
            <pre>{QUICK.map(([c, n]) => <span key={c}><b>$</b> {c}{n && <i>  # {n}</i>}{"\n"}</span>)}</pre>
          </div>
        </div>
        <div className="panel">
          <h3>Check your lineage today</h3>
          <p>Drop an OpenLineage log into this page. It is read on your machine and nothing is uploaded.</p>
          <a className="btn" href="#survey">Survey a log</a>
        </div>
        <div className="panel">
          <h3>Reproduce every number</h3>
          <p>Free stack, one laptop, preregistered experiments. Each dotted number opens the artifact behind it.</p>
          <div className="row" style={{ gap: 8 }}>
            <a className="btn ghost" href="https://github.com/1Ash0/tributary">Read the code</a>
            <Cite commit={d.results.site_commit} />
          </div>
        </div>
      </div>
    </section>
  );
}

function Cite({ commit }: { commit?: string }) {
  const [done, setDone] = useState(false);
  const bib = `@misc{tributary2026,
  title  = {Tributary: an open benchmark for data context layers},
  author = {{Tributary contributors}},
  year   = {2026},
  note   = {Commit ${(commit ?? "").slice(0, 7) || "unknown"}},
  url    = {https://github.com/1Ash0/tributary}
}`;
  return (
    <button className="btn ghost" title={bib} onClick={() => navigator.clipboard?.writeText(bib).then(() => { setDone(true); setTimeout(() => setDone(false), 1400); })}>
      {done ? "BibTeX copied" : "Cite (BibTeX)"}
    </button>
  );
}

// ------------------------------------------------------------------------------------------------ fact stack

function Source({ d, f }: { d: All; f: Fact }) {
  const ref = f.source_ref ?? "";
  if (f.agent) {
    const b = f.body ?? {};
    const verdict = b.is_pii === true ? `personal data (${b.kind})` : b.is_pii === false ? "not personal data" : b.term ? `means "${b.term}"` : "no verdict";
    return <p>Suggested by <code>{f.agent}</code> using {String(b.model ?? "a model")}: <strong>{verdict}</strong>, confidence {f.confidence?.toFixed(2)}. Stored as <em>agent-suggested</em> and never trusted until a person approves it.</p>;
  }
  if (ref.startsWith("ol:")) {
    const ev = d.raw[ref];
    return ev ? <><p>The OpenLineage event it came from, names and lineage only:</p><pre className="src">{JSON.stringify(ev, null, 2)}</pre></> : <p><code>{ref}</code></p>;
  }
  const key = ref.match(/^estate:sql:dbt:(.+)$/)?.[1];
  if (key && d.estate.sql[key]) return <><p>Parsed from the dbt model <code>{key}</code>:</p><pre className="src">{d.estate.sql[key]}</pre></>;
  if (ref.startsWith("estate:sql:")) return <p>Parsed from SQL inside the Airflow task <code>{ref.slice(11)}</code>.</p>;
  if (ref.startsWith("estate:information_schema")) return <p>Crawled from the warehouse's own catalog: <code>{ref.slice(7)}</code>.</p>;
  if (ref.startsWith("gov:")) return <p>Declared in the governance spec for <code>{ref.slice(4)}</code>.</p>;
  return <p><code>{ref || "no source reference"}</code></p>;
}

export function FactsSection({ d }: { d: All }) {
  const entities = useMemo(() => Object.keys(d.facts.by_entity).filter((k) => !k.startsWith("agent:") && !k.startsWith("classification:")).sort(), [d]);
  const [q, setQ] = useState("pii.customer_contacts.email");
  const facts = d.facts.by_entity[q] ?? [];
  const times = useMemo(() => Object.values(d.facts.by_entity).flat().map((f) => Date.parse(f.t)).filter(Number.isFinite), [d]);
  const tMin = Math.min(...times), tMax = Math.max(...times);
  const [scrub, setScrub] = useState(1);
  const asOf = tMin + scrub * (tMax - tMin);
  const [sel, setSel] = useState<Fact | null>(null);
  useEffect(() => bus.on("facts-entity", (e) => { setQ(e as string); setSel(null); }), []);
  const snaps = d.facts.snapshots.edges ?? [];
  const counts = facts.reduce<Record<string, number>>((a, f) => ((a[f.provenance] = (a[f.provenance] ?? 0) + 1), a), {});
  return (
    <section id="facts" className="sec" aria-label="The metadata lakehouse">
      <h2>Every fact remembers <em>who said it</em>.</h2>
      <p className="lede">
        Tributary keeps metadata in an append-only Iceberg lakehouse. Nothing is overwritten, and every fact carries exactly
        one provenance, so a crawled column, a parsed edge and a model's guess never blur into one "truth". Pick a column and
        read its history; drag time back to see the catalog as it stood.
      </p>
      <div className="cols">
        <div>
          <div className="cols even" style={{ gap: 16, marginBottom: 18 }}>
            <div>
              <label className="label" htmlFor="ent">Column or table</label>
              <input id="ent" type="search" list="ents" value={q} onChange={(e) => { setQ(e.target.value); setSel(null); }} />
              <datalist id="ents">{entities.map((e) => <option key={e} value={e} />)}</datalist>
            </div>
            <div>
              <label className="label" htmlFor="asof">As of {new Date(asOf).toISOString().slice(0, 16).replace("T", " ")} UTC</label>
              <input id="asof" type="range" min={0} max={1} step={0.001} value={scrub} onChange={(e) => setScrub(+e.target.value)} />
              <svg className="ticks" viewBox="0 0 1000 10" preserveAspectRatio="none" aria-hidden>
                {snaps.map((s, i) => { const x = ((Date.parse(s) - tMin) / Math.max(1, tMax - tMin)) * 1000; return x >= 0 && x <= 1000 ? <line key={i} x1={x} x2={x} y1={0} y2={10} stroke="var(--ink)" strokeOpacity={0.25} /> : null; })}
              </svg>
            </div>
          </div>
          {facts.length === 0 && <p className="small">No facts recorded under that name. Try a qualified column such as <code>stg.customers.email</code>.</p>}
          <div className="strata" role="list">
            {facts.map((f, i) => (
              <button key={i} role="listitem" className={`stratum ${Date.parse(f.t) > asOf ? "future" : ""}`} aria-pressed={sel === f} onClick={() => setSel(f)}>
                <i className="gem" style={{ background: PROVENANCE[f.provenance]?.color ?? "var(--ink-3)" }} />
                <span><span className="t">{PROVENANCE[f.provenance]?.label ?? f.provenance} · {f.t.slice(0, 16).replace("T", " ")}</span><span className="f">{f.fact}{f.agent ? ` · ${f.agent}` : ""}</span></span>
                <span className="c">{f.confidence != null ? f.confidence.toFixed(2) : ""}</span>
              </button>
            ))}
          </div>
        </div>
        <div>
          <div className="panel">
            <h3>Where this fact came from</h3>
            {sel ? <Source d={d} f={sel} /> : <p>Pick a layer to trace it back to the raw thing that produced it.</p>}
          </div>
          <div className="panel">
            <h3>Provenance in this column's history</h3>
            {Object.entries(counts).map(([k, n]) => (
              <div key={k} style={{ display: "flex", gap: 10, alignItems: "center", fontSize: 14.5, padding: "3px 0" }}>
                <i className="gem" style={{ width: 12, height: 12, borderRadius: 99, background: PROVENANCE[k]?.color }} />{PROVENANCE[k]?.label ?? k}<span style={{ marginLeft: "auto" }} className="small">{n}</span>
              </div>
            ))}
            {(d.facts.agent_reads[q] ?? 0) > 0 && <p className="small" style={{ marginTop: 10 }}>Agents under test read this {d.facts.agent_reads[q]} times through the context server; each read is itself recorded.</p>}
          </div>
        </div>
      </div>
    </section>
  );
}

// ------------------------------------------------------------------------------------------------ agents

function Reliability({ run }: { run: E3Run }) {
  const w = 320, h = 230, P = 30;
  const x = (v: number) => P + v * (w - P - 10);
  const y = (v: number) => h - P - v * (h - P - 12);
  return (
    <svg viewBox={`0 0 ${w} ${h}`} width="100%" role="img" aria-label={`Reliability of ${run.model}: stated confidence against accuracy`}>
      <line x1={x(0)} y1={y(0)} x2={x(1)} y2={y(1)} stroke="var(--ink-3)" strokeDasharray="4 4" />
      <line x1={x(0)} y1={y(0)} x2={x(1)} y2={y(0)} stroke="var(--track-2)" />
      {[0, 0.5, 1].map((t) => (
        <g key={t} fontFamily="Geist Mono" fontSize={10} fill="var(--ink-3)">
          <text x={x(t)} y={h - 10} textAnchor="middle">{t}</text>
          <text x={6} y={y(t) + 3}>{t}</text>
        </g>
      ))}
      <text transform={`translate(${x(0.4)},${y(0.4) - 6}) rotate(${(-Math.atan2(y(0) - y(1), x(1) - x(0)) * 180) / Math.PI})`} fontFamily="Host Grotesk" fontSize={11} fill="var(--ink-3)">honest confidence</text>
      {run.reliability.map((b, i) => {
        const bw = Math.max(10, x(b.bin[1]) - x(b.bin[0]) - 3);
        return (
          <g key={i}>
            <rect x={x(b.bin[0]) + 1.5} y={y(b.accuracy)} width={bw} height={y(0) - y(b.accuracy)} rx={6} fill={modelColor(run.model)} />
            <rect x={x(b.bin[0]) + 1.5} y={y(b.mean_confidence)} width={bw} height={3} rx={1.5} fill="var(--orange)" />
            <text x={x(b.bin[0]) + 1.5 + bw / 2} y={y(b.accuracy) + 16} textAnchor="middle" fontFamily="Geist Mono" fontSize={10} fill="var(--pop-ink)">{b.n}</text>
          </g>
        );
      })}
    </svg>
  );
}

/** Each method that writes metadata keeps one identity colour across every chart. */
const modelColor = (m: string) => (m.includes("120b") ? "var(--m120)" : m.includes("20b") ? "var(--m20)" : "var(--regex)");

export function AgentsSection({ d }: { d: All }) {
  const runs = useMemo(() => {
    const m = new Map<string, E3Run>();
    for (const r of d.results.e3) m.set(`${r.task}|${r.model}`, r);
    return [...m.values()];
  }, [d]);
  const [pick, setPick] = useState(Math.max(0, runs.findIndex((r) => r.task === "pii" && r.model.includes("20b"))));
  const run = runs[pick];
  const reads = Object.entries(d.facts.agent_reads).sort((a, b) => b[1] - a[1]).slice(0, 8);
  const name = (r: E3Run) => `${r.task === "pii" ? "PII" : "Glossary"} · ${r.model.replace("openai/", "")}`;
  return (
    <section id="agents" className="sec" aria-label="Agents writing metadata">
      <h2>When a model writes metadata, should you <em>believe it</em>?</h2>
      <p className="lede">
        Agents don't only read the catalog; they fill it in. Open models on Groq's free tier classified personal data and
        linked glossary terms, and every suggestion was scored against truth. Accuracy is half the story. The other half is
        whether a model's stated confidence means anything, because that is what a reviewer uses to decide what to check.
      </p>
      <div className="cols">
        <div className="panel">
          <h3>F1 against truth</h3>
          <div className="bars">
            {runs.map((r, i) => (
              <button key={i} className="bar" onClick={() => setPick(i)} style={{ border: 0, background: i === pick ? "var(--tint-2)" : "transparent", borderRadius: 12, padding: "6px 8px", cursor: "pointer", font: "inherit", color: "inherit", textAlign: "left" }}>
                <span>{name(r)}</span>
                <span className="track"><i style={{ width: `${r.f1 * 100}%`, background: modelColor(r.model), opacity: r.task === "pii" ? 1 : 0.62 }} /></span>
                <span className="n"><R r={r.receipt} title={`E3 · ${r.model}`}>{fx(r.f1, 2)}</R></span>
              </button>
            ))}
          </div>
          <h3 style={{ marginTop: 24 }}>Calibration error (lower is more honest)</h3>
          <div className="bars">
            {runs.map((r, i) => (
              <div key={i} className="bar" style={{ padding: "0 8px" }}>
                <span>{name(r)}</span>
                <span className="track"><i style={{ width: `${Math.min(1, r.ece / 0.5) * 100}%`, background: modelColor(r.model), opacity: r.task === "pii" ? 1 : 0.62 }} /></span>
                <span className="n">{fx(r.ece, 3)}</span>
              </div>
            ))}
          </div>
          {(() => {
            // computed from the runs, so the sentence cannot drift from the bars above it
            const links = runs.filter((r) => r.task === "links");
            const pii = runs.filter((r) => r.task === "pii");
            const allPii = pii.length > 0 && pii.every((r) => r.recall === 1);
            const lo = Math.min(...links.map((r) => r.precision)), hi = Math.max(...links.map((r) => r.precision));
            const bins = links.flatMap((r) => r.reliability);
            const n = bins.reduce((a, b) => a + b.n, 0);
            const conf = n ? bins.reduce((a, b) => a + b.n * b.mean_confidence, 0) / n : null;
            return (
              <p className="small" style={{ marginTop: 14 }}>
                {allPii ? "Every method, the regex rules included, found every personal-data column; the models were far better calibrated about it. " : ""}
                {links.length > 0 && conf != null && (
                  <>On glossary links the models were right {pct(lo)}{hi - lo > 0.005 ? `–${pct(hi)}` : ""} of the time while stating about {pct(conf)} confidence.</>
                )}
              </p>
            );
          })()}
        </div>
        <div>
          {run && (
            <div className="panel">
              <h3>{name(run)}: stated confidence vs how often right</h3>
              <Reliability run={run} />
              <div className="keys"><span><i className="sw" style={{ background: modelColor(run.model) }} />how often right in that confidence bin</span><span><i className="sw orange" />the confidence it claimed</span></div>
            </div>
          )}
          <div className="panel">
            <h3>What agents under test read most</h3>
            <div className="bars">
              {reads.map(([k, n]) => (
                <div key={k} className="bar" style={{ gridTemplateColumns: "minmax(0,1fr) 40px" }}>
                  <span><code>{k}</code><span className="track" style={{ display: "block", marginTop: 4, height: 6 }}><i style={{ width: `${(n / reads[0][1]) * 100}%`, background: "var(--sql)" }} /></span></span>
                  <span className="n">{n}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

// ------------------------------------------------------------------------------------------------ E2 status

export function InterrogationSection({ d }: { d: All }) {
  const e2 = d.results.experiments.find((e) => e.id === "E2");
  const e7 = d.results.experiments.find((e) => e.id === "E7");
  const ARM: Record<string, [string, string]> = {
    true_llm: ["Truth as context", "the ceiling: what a perfect catalog is worth"],
    captured_llm: ["Captured context", "what agents get today"],
    no_context_llm: ["No context", "the floor: the model and SQL alone"],
    captured_baseline: ["Deterministic baseline", "no model; reads captured lineage literally"],
  };
  const arms = e2?.arms?.length ? e2.arms : Object.keys(ARM).map((name) => ({ name, done: 0, planned: null }));
  return (
    <section id="interrogation" className="sec" aria-label="The headline experiment">
      <h2>The headline question is <em>still running</em>.</h2>
      <p className="lede">
        E2 asks what everything else serves: when lineage is wrong, how many more wrong answers do agents give? The same
        agent answers the same impact questions with four kinds of context, graded by checkers that run against truth. It is
        preregistered and running on free-tier rate limits, so this shows how far it has got and nothing more.
      </p>
      <div className="arms">
        {arms.map((a) => {
          const [t, n] = ARM[a.name] ?? [a.name, ""];
          const f = a.planned ? a.done / a.planned : 0;
          return (
            <div className="arm" key={a.name} data-arm={a.name}>
              <span className="pc">{a.planned ? <Count to={Math.round(f * 100)} /> : "—"}<small>%</small></span>
              <b>{t}</b><span>{n}</span>
              <span className="lane" role="img" aria-label={`${a.done} of ${a.planned ?? "?"} answers`}><i style={{ width: `${f * 100}%` }} /></span>
              <span className="small">{a.done}{a.planned ? ` of ${a.planned}` : ""} answers · accuracy hidden until graded</span>
            </div>
          );
        })}
      </div>
      <div className="cols even" style={{ marginTop: 22 }}>
        <div className="panel">
          <h3>E2 progress</h3>
          <div className="big">{e2?.answers ?? "—"}</div>
          <p className="small">answers recorded as of {d.results.exported_at.slice(0, 16).replace("T", " ")} UTC; preregistration {e2?.prereg}. No partial accuracy is shown: peeking at a running preregistered experiment is how results get bent.</p>
        </div>
        <div className="panel">
          <h3>Next on the queue</h3>
          <p><strong>E7, fault robustness:</strong> {e7?.answers ? `${e7.answers} answers so far.` : "starts when E2 finishes."} It injects known faults into the captured context and measures how much each one costs.</p>
          <div className="note">When E2 is graded, this section becomes a browser of every question, every arm's answer, and the lineage edge each wrong answer trusted.</div>
        </div>
      </div>
    </section>
  );
}

// ------------------------------------------------------------------------------------------------ survey

export function SurveySection({ d }: { d: All }) {
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<{ name: string; r: SurveyResult } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const [base, setBase] = useState<SurveyResult | null>(null);
  const survey = (text: string) => new Promise<{ ok: boolean; result?: SurveyResult; error?: string }>((done) => {
    const w = new Worker(new URL("../survey.worker.ts", import.meta.url), { type: "module" });
    w.onmessage = (ev: MessageEvent<{ ok: boolean; result?: SurveyResult; error?: string }>) => { w.terminate(); done(ev.data); };
    w.postMessage(text);
  });
  const run = async (name: string, text: string) => {
    setBusy(true); setErr(null);
    const out = await survey(text);
    setBusy(false);
    if (out.ok && out.result) setRes({ name, r: out.result }); else setErr(out.error ?? "Could not read that file.");
    // the benchmark to compare against: the same survey over Tributary's own Airflow run
    if (!base) {
      const r = await fetch("./data/ol_sample.jsonl");
      if (r.ok) { const b = await survey(await r.text()); if (b.ok && b.result) setBase(b.result); }
    }
  };
  const onFile = async (f: File | undefined) => {
    if (!f) return;
    if (f.size > 200 * 1024 * 1024) { setErr("That file is over 200 MB; survey a slice of it."); return; }
    run(f.name, await f.text());
  };
  const ours = async () => {
    setBusy(true);
    const r = await fetch("./data/ol_sample.jsonl");
    if (!r.ok) { setBusy(false); setErr("The sample is not in this build."); return; }
    run("Tributary's latest Airflow run", await r.text());
  };
  const r = res?.r;
  const e1 = d.results.e1;
  return (
    <section id="survey" className="sec" aria-label="Survey your own lineage">
      <h2>Check <em>your own</em> lineage.</h2>
      <p className="lede">
        Drop an OpenLineage event log (JSON lines, or a JSON array exported from Marquez). It is read in a worker inside your
        browser; nothing is uploaded, and this site has no server to upload to. It can't tell you whether your lineage is
        true, which needs a truth manifest like Tributary's, but it shows how much is missing before you get that far.
      </p>
      <div className="cols even">
        <div>
          <div className={`drop ${over ? "over" : ""}`} role="button" tabIndex={0}
            onClick={() => input.current?.click()} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); input.current?.click(); } }}
            onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
            onDrop={(e) => { e.preventDefault(); setOver(false); onFile(e.dataTransfer.files[0]); }}>
            <div className="orb" />
            <p style={{ margin: "0 0 4px", font: "500 22px/1.2 var(--display)" }}>{busy ? "Reading…" : "Drop an OpenLineage log"}</p>
            <p className="small" style={{ margin: 0 }}>or click to choose a .jsonl or .json file; it stays on this machine</p>
            <input ref={input} type="file" aria-label="OpenLineage log file" accept=".jsonl,.json,.ndjson,.txt" hidden onChange={(e) => onFile(e.target.files?.[0])} />
          </div>
          <div className="row">
            <button className="btn" onClick={ours}>Survey Tributary's own run</button>
            <a className="btn ghost" href="./data/ol_sample.jsonl" download>Download that sample</a>
          </div>
          {err && <p style={{ color: "var(--false)" }}>{err}</p>}
        </div>
        <div className="panel cert">
          {r ? (
            <>
              <h3>{res!.name}</h3>
              <div className="v">{Math.round((r.colsWithLineage / Math.max(1, r.schemaCols)) * 100)}%</div>
              <p>of output columns ({r.colsWithLineage} of {r.schemaCols}) carry any column lineage.</p>
              {base && (
                <div className="cmp" aria-label="Comparison">
                  {[["This log", r, "var(--cobalt)"], ["Tributary's Airflow run", base, "var(--ink-3)"]].map(([n, x, c]) => {
                    const v = (x as SurveyResult).colsWithLineage / Math.max(1, (x as SurveyResult).schemaCols);
                    return <div key={n as string}><span>{n as string}</span><span className="track"><i style={{ width: `${v * 100}%`, background: c as string }} /></span><b>{Math.round(v * 100)}%</b></div>;
                  })}
                </div>
              )}
              <table className="tbl"><tbody>
                <tr><td>Events</td><td className="r">{r.events.toLocaleString("en")}{r.unparsed ? ` (+${r.unparsed} unreadable)` : ""}</td></tr>
                <tr><td>Jobs</td><td className="r">{r.jobs}</td></tr>
                <tr><td>Output datasets</td><td className="r">{r.datasetsOut}</td></tr>
                <tr><td>… with a schema</td><td className="r">{r.withSchema}</td></tr>
                <tr><td>… with column lineage</td><td className="r">{r.withColumnLineage}</td></tr>
                <tr><td>Input-field links</td><td className="r">{r.inputFields}</td></tr>
              </tbody></table>
              {r.worstJobs.length > 0 && <details className="more"><summary>Jobs with the least lineage</summary>
                {r.worstJobs.map((j) => <div key={j.job} className="flows">{j.lineage}/{j.outputs} · {j.job}</div>)}</details>}
            </>
          ) : (
            <>
              <h3>For comparison</h3>
              <p>On the Estate, OpenLineage captured {e1?.overall.column.tp ?? "—"} of {e1 ? e1.overall.column.tp + e1.overall.column.fn : "—"} true column flows. Coverage is a ceiling on correctness: lineage that was never emitted cannot be right.</p>
            </>
          )}
        </div>
      </div>
    </section>
  );
}

// ------------------------------------------------------------------------------------------------ method

const GATES: Record<string, string> = {
  DQ1: "Every raw file has a data card, licence and checksum",
  DQ2: "Loaded tables match their declared schemas",
  DQ3: "Null rates within declared bounds",
  DQ4: "Declared keys are unique",
  DQ5: "Foreign keys resolve; orphans reported",
  DQ6: "Row counts, ranges and dates within bounds",
  DQ7: "Every truth edge points at a real column; graph acyclic",
  DQ8: "Truth verified by perturbation: change a source, see what moves",
  DQ9: "Agents under test cannot read truth; a test tries and fails",
  DQ10: "Every question has a checker that passes on truth",
  DQ11: "Same seed, same hashes for Estate, manifest and questions",
  DQ12: "Human labels meet agreement thresholds",
};
const REPO = "https://github.com/1Ash0/tributary";

export function MethodSection({ d }: { d: All }) {
  const gates = d.results.audit?.gates ?? {};
  const passed = Object.values(gates).filter((g) => g.status === "pass").length;
  return (
    <section id="method" className="sec" aria-label="Method">
      <h2>Every number here <em>can be checked</em>.</h2>
      <div className="cols even">
        <div style={{ display: "grid", gap: 14 }}>
          <p><strong>Truth is measured, not declared.</strong> The truth manifest comes from the Estate's own code and is then verified by perturbation: change a source column, re-run what depends on it, and a downstream column counts only if its output moves. The first full sweep is how the group-by flows among the {d.lineage.truth_indirect.length} indirect ones were discovered; the spec had missed them (ADR-019).</p>
          <p><strong>Agents can't peek.</strong> Models under test run in their own processes under a read-only database role, with a guard that refuses any path under <code>truth/</code>. A test tries to read it and has to fail.</p>
          <p><strong>Preregistered, negatives included.</strong> Hypotheses, metrics and stopping rules are committed before a run; amendments are appended, never edited. OpenLineage's {fx(d.results.e1?.overall.column.f1, 3)} column F1 is reported as measured.</p>
          <p><strong>Free to reproduce.</strong> Postgres, Airflow, dbt, Iceberg and the MCP server run on one laptop; models run on Groq's free tier; this site is static files.</p>
          <p className="small">Dotted numbers open a receipt: the artifact, commit, data version, model and seed behind them. This page was exported from commit <code>{d.results.site_commit.slice(0, 12)}</code>{d.results.site_dirty ? " (uncommitted changes)" : ""}, truth manifest <code>{d.lineage.manifest_sha256.slice(0, 12)}</code>, tier {d.results.tier}. Source and preregistrations: <a href={REPO}>{REPO.replace("https://", "")}</a>.</p>
        </div>
        <div>
          <div className="panel">
            <h3>Experiments</h3>
            <table className="tbl"><tbody>
              {d.results.experiments.map((e) => (
                <tr key={e.id}>
                  <td style={{ width: 44 }}><code>{e.id}</code></td>
                  <td>{e.title.replace(/^E\d+\s*/, "").split(/ [–—-] |�/)[0]}</td>
                  <td className="r">{(() => { const st = e.prereg === "draft" ? "draft" : e.answers === 0 && !e.graded ? "queued" : e.answers != null && !e.graded ? "running" : "reported"; return <span className={`st ${st}`}>{st}</span>; })()}</td>
                </tr>
              ))}
            </tbody></table>
          </div>
        </div>
      </div>
      <h3 style={{ margin: "40px 0 14px", font: "600 16px var(--sans)" }}>Data-quality gates: {passed} of {Object.keys(gates).length} pass in the <R r={d.results.audit?.receipt} title="make data-audit">latest audit</R></h3>
      <div className="gates">
        {Object.entries(gates).map(([k, g]) => (
          <div className="gate" key={k}><b>{k}</b><span>{GATES[k] ?? g.name} <span className={g.status === "pass" ? "ok" : ""}>· {g.status}</span></span></div>
        ))}
      </div>
      <h3 className="sub">Questions</h3>
      <div className="faq">
        {FAQ.map(([q, a]) => <details key={q}><summary>{q}</summary><p>{a}</p></details>)}
      </div>
    </section>
  );
}

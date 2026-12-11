import { useMemo, useState } from "react";
import type { All, E3Run } from "../data";
import { fx } from "../data";
import { R, Sheet, inkLevel } from "../components/bits";

/** Reliability diagram drawn as a proof strip: a bar per confidence bin, the diagonal is perfect calibration. */
function Reliability({ run, w = 300, h = 220 }: { run: E3Run; w?: number; h?: number }) {
  const P = 28;
  const x = (v: number) => P + v * (w - P - 8);
  const y = (v: number) => h - P - v * (h - P - 10);
  return (
    <svg viewBox={`0 0 ${w} ${h}`} width="100%" role="img" aria-label={`Reliability of ${run.model}: confidence against accuracy`}>
      <line x1={x(0)} y1={y(0)} x2={x(1)} y2={y(1)} stroke="#17161a" strokeDasharray="3 3" strokeWidth={0.8} />
      <line x1={x(0)} y1={y(0)} x2={x(1)} y2={y(0)} stroke="#17161a" strokeWidth={0.8} />
      <line x1={x(0)} y1={y(0)} x2={x(0)} y2={y(1)} stroke="#17161a" strokeWidth={0.8} />
      {[0, 0.5, 1].map((t) => (
        <g key={t} fontFamily="IBM Plex Mono" fontSize={9} fill="#4b4740">
          <text x={x(t)} y={h - 10} textAnchor="middle">{t}</text>
          <text x={6} y={y(t) + 3}>{t}</text>
        </g>
      ))}
      {run.reliability.map((b, i) => {
        const bw = Math.max(6, x(b.bin[1]) - x(b.bin[0]) - 2);
        return (
          <g key={i} style={{ mixBlendMode: "multiply" }}>
            <rect x={x(b.bin[0]) + 1} y={y(b.accuracy)} width={bw} height={y(0) - y(b.accuracy)} fill="#0078bf" fillOpacity={0.75} />
            <rect x={x(b.bin[0]) + 1} y={y(b.mean_confidence)} width={bw} height={y(0) - y(b.mean_confidence)} fill="none" stroke="#ff48b0" strokeWidth={2} />
            <text x={x(b.bin[0]) + 1 + bw / 2} y={y(Math.max(b.accuracy, b.mean_confidence)) - 4} textAnchor="middle" fontFamily="IBM Plex Mono" fontSize={9}>n={b.n}</text>
          </g>
        );
      })}
      <text transform={`translate(${x(0.42)},${y(0.42) - 5}) rotate(${(-Math.atan2(y(0) - y(1), x(1) - x(0)) * 180) / Math.PI})`}
        fontFamily="Newsreader" fontStyle="italic" fontSize={11} fill="#4b4740">perfectly calibrated</text>
    </svg>
  );
}

export function AgentsSheet({ d }: { d: All }) {
  const runs = useMemo(() => {
    const m = new Map<string, E3Run>();
    for (const r of d.results.e3) m.set(`${r.task}|${r.model}`, r);
    return [...m.values()];
  }, [d]);
  const [pick, setPick] = useState(runs.findIndex((r) => r.task === "pii" && r.model.includes("20b")));
  const run = runs[Math.max(0, pick)];
  const reads = Object.entries(d.facts.agent_reads).sort((a, b) => b[1] - a[1]).slice(0, 8);
  const maxReads = reads[0]?.[1] ?? 1;
  return (
    <Sheet id="agents" n="06" label="Agents · E3 enrichment and calibration">
      <h2>When an agent writes metadata, <em>how sure</em> should we be?</h2>
      <p className="lede">
        Agents don't only read the catalog; they fill it in. Tributary asked open models on Groq's free tier to classify
        PII and link glossary terms, then scored every suggestion against truth. Accuracy is half of it. The other half is
        whether their stated confidence means anything, because that is what a reviewer uses to decide what to check.
        Confidence is printed here as ink quality: <span style={{ filter: inkLevel(0.97) }}>certain</span>,{" "}
        <span style={{ filter: inkLevel(0.8) }}>fairly sure</span>, <span style={{ filter: inkLevel(0.6) }}>guessing</span>,{" "}
        <span style={{ filter: inkLevel(0.3) }}>noise</span>.
      </p>
      <div className="grid-2" style={{ marginTop: 34 }}>
        <div>
          <table className="tbl">
            <thead><tr><th>Task</th><th>Agent</th><th className="r">F1</th><th className="r">95% CI</th><th className="r">ECE</th></tr></thead>
            <tbody>
              {runs.map((r, i) => (
                <tr key={i} onClick={() => setPick(i)} style={{ cursor: "pointer", background: i === pick ? "var(--paper-2)" : undefined }}>
                  <td>{r.task === "pii" ? "PII classification" : "glossary links"}</td>
                  <td>{r.model.replace("openai/", "")}</td>
                  <td className="r"><R r={r.receipt} title={`E3 · ${r.model}`}>{fx(r.f1, 3)}</R></td>
                  <td className="r">{fx(r.f1_ci95[0])}–{fx(r.f1_ci95[1])}</td>
                  <td className="r" style={{ filter: inkLevel(1 - r.ece) }}>{fx(r.ece, 3)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="figcap">
            ECE is expected calibration error: the average gap between how confident a suggestion was and how often
            suggestions at that confidence were right. Lower is better. Every model found every PII column; only the
            models' confidence was honest about it. On glossary links the models were right about two times in three and
            sure of themselves every time. Click a row.
          </p>
        </div>
        <aside>
          {run && (
            <div className="panel">
              <h3>{run.model.replace("openai/", "")} · {run.task}</h3>
              <Reliability run={run} />
              <div className="legend" style={{ marginTop: 6 }}>
                <span><i style={{ borderColor: "#0078bf", borderTopWidth: 8 }} />how often right</span>
                <span><i style={{ borderColor: "#ff48b0" }} />how sure it said it was</span>
              </div>
            </div>
          )}
          <div className="panel">
            <h3>What the agents under test read most</h3>
            {reads.map(([k, n]) => (
              <div key={k} style={{ display: "grid", gridTemplateColumns: "1fr 44px", gap: 8, alignItems: "center", fontSize: 12 }} className="mono">
                <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                  {k}
                  <span style={{ display: "block", height: 3, background: "#17161a", width: `${(n / maxReads) * 100}%`, marginTop: 2 }} />
                </span>
                <span style={{ textAlign: "right" }}>{n}</span>
              </div>
            ))}
            <p className="figcap">Each read through the MCP context server is itself recorded as a <em>runtime</em> fact, so the catalog knows who looked.</p>
          </div>
        </aside>
      </div>
    </Sheet>
  );
}

export function InterrogationSheet({ d }: { d: All }) {
  const ex = d.results.experiments;
  const e2 = ex.find((e) => e.id === "E2");
  const e7 = ex.find((e) => e.id === "E7");
  const arms = [
    { k: "true", t: "context built from truth", note: "ceiling: what a perfect catalog is worth" },
    { k: "captured", t: "context as captured", note: "what agents get today" },
    { k: "none", t: "no context at all", note: "floor: the model and SQL alone" },
    { k: "baseline", t: "deterministic baseline", note: "no model; reads captured lineage literally" },
  ];
  return (
    <Sheet id="interrogation" n="07" label="Interrogation · E2 the cost of lineage error (in press)">
      <h2>The headline question is <em>still on the press</em>.</h2>
      <p className="lede">
        E2 asks the question everything else serves: when lineage is wrong, how many more wrong answers do agents give?
        The same agent answers the same impact questions ("if this column breaks, what breaks with it?") with four
        different contexts, each graded by a checker that runs against truth. It is preregistered, and it is running now
        on free-tier rate limits, so this plate shows exactly how far it has got and nothing more.
      </p>
      <div className="grid-2" style={{ marginTop: 36 }}>
        <div>
          <div className="grid-2" style={{ gridTemplateColumns: "1fr 1fr", gap: 18, marginTop: 0 }}>
            {arms.map((a, i) => (
              <div key={a.k} className="certificate" style={{ padding: "22px 24px", opacity: 0.92 }}>
                <span className="label">Arm {String.fromCharCode(65 + i)}</span>
                <p style={{ margin: "8px 0 6px", fontSize: 20 }}>{a.t}</p>
                <p className="muted" style={{ margin: 0, fontSize: 14 }}>{a.note}</p>
                <svg viewBox="0 0 200 18" width="100%" height="18" style={{ marginTop: 14 }} aria-hidden>
                  {Array.from({ length: 40 }, (_, j) => <rect key={j} x={j * 5} y={4} width={3} height={10} fill="#17161a" fillOpacity={0.12} />)}
                </svg>
                <span className="mono muted" style={{ fontSize: 11 }}>accuracy: not yet graded</span>
              </div>
            ))}
          </div>
        </div>
        <aside>
          <div className="panel">
            <h3>Press status</h3>
            <table className="tbl"><tbody>
              <tr><td>E2 preregistration</td><td className="r">{e2?.prereg}</td></tr>
              <tr><td>E2 answers so far</td><td className="r">{e2?.answers ?? "—"}</td></tr>
              <tr><td>E2 graded</td><td className="r">{e2?.graded ? "yes" : "not yet"}</td></tr>
              <tr><td>E7 fault robustness</td><td className="r">{e7?.answers ? `${e7.answers} answers` : "queued after E2"}</td></tr>
            </tbody></table>
            <p className="figcap">Counts as of the export at {d.results.exported_at.slice(0, 16).replace("T", " ")} UTC. No partial accuracy is shown: peeking at a running preregistered experiment is how results get bent.</p>
          </div>
          <div className="note">When E2 is graded this plate becomes an interactive table of every question, every arm's answer, and the lineage edge each wrong answer trusted.</div>
        </aside>
      </div>
    </Sheet>
  );
}

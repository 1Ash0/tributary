import { useRef, useState } from "react";
import type { All } from "../data";
import { pct } from "../data";
import { Sheet, RegMark } from "../components/bits";
import type { SurveyResult } from "../survey.worker";

export function SurveySheet({ d }: { d: All }) {
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<{ name: string; r: SurveyResult } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const run = (name: string, text: string) => {
    setBusy(true); setErr(null);
    const w = new Worker(new URL("../survey.worker.ts", import.meta.url), { type: "module" });
    w.onmessage = (ev: MessageEvent<{ ok: boolean; result?: SurveyResult; error?: string }>) => {
      setBusy(false); w.terminate();
      if (ev.data.ok && ev.data.result) setRes({ name, r: ev.data.result }); else setErr(ev.data.error ?? "could not read file");
    };
    w.postMessage(text);
  };
  const onFile = async (f: File | undefined) => {
    if (!f) return;
    if (f.size > 200 * 1024 * 1024) { setErr("That file is over 200 MB; survey a slice of it."); return; }
    run(f.name, await f.text());
  };
  const ours = async () => {
    setBusy(true);
    const r = await fetch("./data/ol_sample.jsonl");
    if (!r.ok) { setBusy(false); setErr("The sample isn't in this build."); return; }
    run("Tributary's latest Airflow run (ol_sample.jsonl)", await r.text());
  };
  const r = res?.r;
  const e1 = d.results.e1;
  return (
    <Sheet id="survey" n="08" label="Survey · check your own lineage">
      <h2>Bring your own <em>proof</em>.</h2>
      <p className="lede">
        Drop an OpenLineage event log (JSON lines, or a JSON array exported from Marquez) and this page surveys how much
        of it is column lineage at all. It runs in a worker inside your browser; nothing is uploaded, and the page has no
        server to upload to. It cannot tell you whether your lineage is <em>true</em>, which needs a truth manifest like
        Tributary's, but it tells you how much is missing before you ever get to that question.
      </p>
      <div className="grid-2" style={{ marginTop: 34 }}>
        <div>
          <div className={`drop ${over ? "over" : ""}`} role="button" tabIndex={0}
            onClick={() => input.current?.click()} onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && input.current?.click()}
            onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
            onDrop={(e) => { e.preventDefault(); setOver(false); onFile(e.dataTransfer.files[0]); }}>
            <RegMark size={28} />
            <p style={{ margin: "12px 0 4px", fontSize: 20 }}>{busy ? "Reading…" : "Drop an OpenLineage log here"}</p>
            <p className="muted" style={{ margin: 0, fontSize: 14 }}>or click to choose a file · .jsonl / .json · stays on this machine</p>
            <input ref={input} type="file" accept=".jsonl,.json,.ndjson,.txt" hidden onChange={(e) => onFile(e.target.files?.[0])} />
          </div>
          <p style={{ marginTop: 14, display: "flex", gap: 14, alignItems: "center", flexWrap: "wrap" }}>
            <button className="btn" onClick={ours}>Survey Tributary's own run</button>
            <a className="mono" href="./data/ol_sample.jsonl" download>download it (names, schemas and lineage only)</a>
          </p>
          {err && <p className="ink-pink">{err}</p>}
        </div>
        <aside>
          {r ? (
            <div className="certificate">
              <span className="label">Survey certificate</span>
              <p className="mono" style={{ margin: "6px 0 16px", fontSize: 12, overflowWrap: "anywhere" }}>{res!.name}</p>
              <div className="stat"><span className="v">{pct(r.colsWithLineage / Math.max(1, r.schemaCols))}</span>
                <span className="k">of output columns ({r.colsWithLineage} of {r.schemaCols}) carry any column lineage.</span></div>
              <table className="tbl" style={{ marginTop: 18 }}><tbody>
                <tr><td>events</td><td className="r">{r.events.toLocaleString("en")}{r.unparsed ? ` (+${r.unparsed} unreadable)` : ""}</td></tr>
                <tr><td>jobs</td><td className="r">{r.jobs}</td></tr>
                <tr><td>output datasets</td><td className="r">{r.datasetsOut}</td></tr>
                <tr><td>…with a schema</td><td className="r">{r.withSchema}</td></tr>
                <tr><td>…with column lineage</td><td className="r">{r.withColumnLineage}</td></tr>
                <tr><td>input-field links</td><td className="r">{r.inputFields}</td></tr>
              </tbody></table>
              {r.worstJobs.length > 0 && <>
                <h3 style={{ marginTop: 18 }}>Jobs with least lineage</h3>
                {r.worstJobs.slice(0, 5).map((j) => <div key={j.job} className="mono" style={{ fontSize: 11.5 }}>{j.lineage}/{j.outputs} · {j.job}</div>)}
              </>}
            </div>
          ) : (
            <div className="panel">
              <h3>For comparison</h3>
              <p style={{ margin: 0, fontSize: 16 }}>
                On the Estate, the OpenLineage provider captured {e1?.overall.column.tp ?? "—"} of{" "}
                {e1 ? e1.overall.column.tp + e1.overall.column.fn : "—"} true column flows. Coverage is a ceiling on
                correctness: lineage that was never emitted cannot be right.
              </p>
            </div>
          )}
        </aside>
      </div>
    </Sheet>
  );
}

import type { All } from "../data";
import { R, Sheet } from "../components/bits";

const GATES: Record<string, string> = {
  DQ1: "every raw file has a data card, licence and sha256",
  DQ2: "loaded tables match their declared schemas",
  DQ3: "null rates within declared bounds",
  DQ4: "declared keys are unique",
  DQ5: "foreign keys resolve; orphans reported",
  DQ6: "row counts, ranges and dates within bounds",
  DQ7: "every truth edge points at a real column; graph acyclic",
  DQ8: "truth verified by perturbation: change a source, see what moves",
  DQ9: "agents under test cannot read truth; a test tries and fails",
  DQ10: "every question has a checker that passes on truth",
  DQ11: "same seed, same hashes: Estate, manifest, questions",
  DQ12: "human labels meet agreement thresholds",
};
const REPO = "https://github.com/1Ash0/tributary";

export function MethodSheet({ d }: { d: All }) {
  const gates = d.results.audit?.gates ?? {};
  return (
    <Sheet id="method" n="09" label="Method · how to check every number here">
      <h2>Every number is <em>owed</em> a receipt.</h2>
      <div className="grid-2" style={{ gridTemplateColumns: "minmax(0,1fr) minmax(0,1fr)", marginTop: 34, gap: 56 }}>
        <div className="prose">
          <p>
            <strong>Truth is measured, not declared.</strong> The truth manifest is built from the Estate's own code
            and then verified by perturbation (DQ8): change values in a source column, re-run the affected tasks, and a
            downstream column counts as dependent only if its output changes. That is how the {d.lineage.truth_indirect.length}{" "}
            indirect edges were found, the filters and group-bys that SELECT-only parsers cannot see.
          </p>
          <p>
            <strong>Agents can't peek.</strong> Models under test run in their own processes under a read-only
            database role, with an audit hook that refuses any path under <span className="mono">truth/</span>. A test
            tries to read it and has to fail (DQ9).
          </p>
          <p>
            <strong>Preregistered, negatives included.</strong> Each experiment's hypotheses, metrics and stopping rule
            are committed before it runs; amendments are appended, never edited. OpenLineage's {d.results.e1?.overall.column.f1?.toFixed(3)}{" "}
            column F1 is reported as measured, and so is every arm that came out worse than hoped.
          </p>
          <p>
            <strong>Zero cost, by rule.</strong> Postgres, Airflow, dbt, Iceberg and the MCP server run on one laptop. The
            only model calls go to Groq's free tier. This page is static files on GitHub Pages.
          </p>
          <p>
            <strong>Click any dotted number</strong> on this sheet to see the artifact, commit, data version, model and
            seed behind it. This page itself was exported from commit <span className="mono">{d.results.site_commit.slice(0, 12)}</span>
            {d.results.site_dirty ? " (with uncommitted changes)" : ""}, manifest <span className="mono">{d.lineage.manifest_sha256.slice(0, 12)}</span>.
          </p>
          <p className="muted" style={{ fontSize: 15 }}>
            Source, preregistrations and the decision log: <a href={REPO}>{REPO.replace("https://", "")}</a>.
            Truth tier on this site: {d.results.tier} (verified synthetic Estate; no hand-labelled T1 results yet).
          </p>
        </div>
        <div>
          <h3>Data-quality gates · <R r={d.results.audit?.receipt} title="make data-audit">latest audit</R></h3>
          <table className="tbl">
            <tbody>
              {Object.entries(gates).map(([k, g]) => (
                <tr key={k}>
                  <td style={{ width: 52 }}>{k}</td>
                  <td style={{ fontFamily: "var(--serif)", fontSize: 14 }}>{GATES[k] ?? g.name}</td>
                  <td className="r" style={{ color: g.status === "pass" ? "var(--ink)" : "var(--pink)" }}>{g.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <h3 style={{ marginTop: 32 }}>Experiments</h3>
          <table className="tbl">
            <tbody>
              {d.results.experiments.map((e) => (
                <tr key={e.id}>
                  <td style={{ width: 40 }}>{e.id}</td>
                  <td style={{ fontFamily: "var(--serif)", fontSize: 14 }}>{e.title.replace(/^E\d+\s*/, "").split(/ [–—-] |�/)[0]}</td>
                  <td className="r">{e.prereg === "draft" ? "draft" : e.answers != null && !e.graded ? "running" : "reported"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </Sheet>
  );
}

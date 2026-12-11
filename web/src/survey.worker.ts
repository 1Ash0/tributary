/// <reference lib="webworker" />
// Reads an OpenLineage event log entirely in the browser. Nothing leaves the page.

export interface SurveyResult {
  events: number;
  unparsed: number;
  byType: Record<string, number>;
  jobs: number;
  producers: string[];
  datasetsOut: number;
  withSchema: number;
  withColumnLineage: number;
  schemaCols: number;
  colsWithLineage: number;
  inputFields: number;
  withSqlFacet: number;
  worstJobs: { job: string; outputs: number; lineage: number }[];
}

type Obj = Record<string, unknown>;
const obj = (v: unknown): Obj => (v && typeof v === "object" && !Array.isArray(v) ? (v as Obj) : {});
const arr = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);

function survey(text: string): SurveyResult {
  let events: unknown[] = [];
  let unparsed = 0;
  const trimmed = text.trimStart();
  if (trimmed.startsWith("[")) {
    try { events = JSON.parse(trimmed); } catch { unparsed++; }
  } else {
    for (const line of text.split(/\r?\n/)) {
      if (!line.trim()) continue;
      try { events.push(JSON.parse(line)); } catch { unparsed++; }
    }
  }
  const byType: Record<string, number> = {};
  const jobs = new Map<string, { outputs: Set<string>; lineage: Set<string> }>();
  const producers = new Set<string>();
  const outs = new Map<string, { schema: Set<string>; lineage: Set<string> }>();
  let inputFields = 0, withSqlFacet = 0;
  for (const raw of events) {
    const e = obj(raw);
    const t = String(e.eventType ?? "UNKNOWN");
    byType[t] = (byType[t] ?? 0) + 1;
    if (typeof e.producer === "string") producers.add(e.producer);
    const job = obj(e.job);
    const jn = `${job.namespace ?? ""}:${job.name ?? "?"}`;
    if (!jobs.has(jn)) jobs.set(jn, { outputs: new Set(), lineage: new Set() });
    if (obj(job.facets).sql || obj(obj(e.run).facets).sql) withSqlFacet++;
    for (const o of arr(e.outputs)) {
      const ds = obj(o);
      const dn = `${ds.namespace ?? ""}:${ds.name ?? "?"}`;
      const f = obj(ds.facets);
      const rec = outs.get(dn) ?? { schema: new Set<string>(), lineage: new Set<string>() };
      for (const fld of arr(obj(f.schema).fields)) rec.schema.add(String(obj(fld).name));
      const cl = obj(obj(f.columnLineage).fields);
      for (const [col, spec] of Object.entries(cl)) {
        const n = arr(obj(spec).inputFields).length;
        inputFields += n;
        if (n) rec.lineage.add(col);
      }
      outs.set(dn, rec);
      jobs.get(jn)!.outputs.add(dn);
      if (Object.keys(cl).length) jobs.get(jn)!.lineage.add(dn);
    }
  }
  const recs = [...outs.values()];
  const worstJobs = [...jobs.entries()]
    .filter(([, v]) => v.outputs.size > 0)
    .map(([job, v]) => ({ job, outputs: v.outputs.size, lineage: v.lineage.size }))
    .sort((a, b) => a.lineage / a.outputs - b.lineage / b.outputs || b.outputs - a.outputs)
    .slice(0, 8);
  return {
    events: events.length, unparsed, byType, jobs: jobs.size, producers: [...producers].slice(0, 6),
    datasetsOut: outs.size,
    withSchema: recs.filter((r) => r.schema.size).length,
    withColumnLineage: recs.filter((r) => r.lineage.size).length,
    schemaCols: recs.reduce((a, r) => a + r.schema.size, 0),
    colsWithLineage: recs.reduce((a, r) => a + [...r.lineage].filter((c) => r.schema.size === 0 || r.schema.has(c)).length, 0),
    inputFields, withSqlFacet, worstJobs,
  };
}

self.onmessage = (ev: MessageEvent<string>) => {
  try { self.postMessage({ ok: true, result: survey(ev.data) }); }
  catch (err) { self.postMessage({ ok: false, error: String(err) }); }
};

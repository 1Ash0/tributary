// Types and loader for the JSON written by `python -m tools.export_web` (metadata only; see ADR-007).

export interface Receipt {
  file?: string | null;
  commit?: string;
  dirty?: boolean | null;
  data_version?: string;
  model?: string | null;
  seed?: number | null;
  tier?: string | null;
}

export interface Meta {
  exported_at: string;
  site_commit: string;
  site_dirty: boolean;
  tier: string;
  manifest_sha256: string;
  licence: string;
}

export interface Dataset { name: string; schema: string; built_by: string | null; columns: { name: string; type: string | null }[] }
export interface Task { id: string; dag: string; operator: string; inputs: string[]; outputs: string[]; coverage: string | null }
export interface Span { task: string; start: string | null; end: string | null; state: string | null; inputs: string[]; outputs: string[] }

export interface Estate extends Meta {
  files: { name: string }[];
  datasets: Dataset[];
  table_edges: { src: string; dst: string; via: string }[];
  tasks: Task[];
  metrics: { name: string; columns: string[]; decision: string }[];
  glossary: { term: string; definition: string; links: string[] }[];
  sql: Record<string, string>;
  row_counts: Record<string, number>;
  run: { started: string; finished: string; commit: string; dag_states: Record<string, string>; spans: Span[]; receipt: Receipt };
}

export interface Edge { src: string; dst: string; type?: string | null; kind?: string; source_ref?: string | null }
export interface Lineage extends Meta {
  truth: Edge[];
  truth_indirect: Edge[];
  captured: Record<string, Edge[]>;
  pii: { column: string; kind: string; propagates_to: string[] }[];
  carries?: string[];
}

export interface Fact {
  t: string;
  fact: string;
  provenance: string;
  confidence?: number;
  source_ref?: string;
  agent?: string;
  body?: Record<string, string | number | boolean | null>;
}
export interface Facts extends Meta { by_entity: Record<string, Fact[]>; agent_reads: Record<string, number>; snapshots: Record<string, string[]> }

export interface Prf { tp: number; fp: number; fn: number; precision: number | null; recall: number | null; f1: number | null; over_approximation?: number | null }
export interface E3Run { agent: string; provider: string; model: string; task: string; precision: number; recall: number; f1: number; f1_ci95: [number, number]; ece: number; reliability: { bin: [number, number]; n: number; mean_confidence: number; accuracy: number }[]; receipt: Receipt; n_columns?: number; positives?: number; n_terms?: number }
export interface E5Arm { lineage_edges: number; precision: number; recall: number; f1: number; tp: number; fp: number; fn: number; missed: [string, string][]; extra: [string, string][] }
export interface Results extends Meta {
  e1?: { source: string; overall: { table: Prf; column: Prf }; ci95_f1: { table: [number, number]; column: [number, number] }; by_coverage_tag: Record<string, { table: Prf; column: Prf }>; per_task: Record<string, { table: Prf; column: Prf }>; runs: number; receipt: Receipt };
  e5?: { arms: Record<string, E5Arm>; fault: { recipe: string; n: number; seed: number; injected: unknown[] }; part?: string; receipt: Receipt };
  e3: E3Run[];
  audit?: { gates: Record<string, { status: string; name: string | null }>; receipt: Receipt };
  experiments: { id: string; title: string; prereg: string; answers: number | null; graded: boolean; arms?: { name: string; done: number; planned: number | null }[] }[];
}
export interface RawEvent { eventType: string; eventTime: string; producer: string; job: string; run: string; facets: string[]; inputs: unknown[]; outputs: unknown[] }

export interface All { estate: Estate; lineage: Lineage; facts: Facts; raw: Record<string, RawEvent> & Meta; results: Results }

export async function loadAll(): Promise<All> {
  const get = async <T,>(name: string): Promise<T> => {
    const r = await fetch(`./data/${name}.json`);
    if (!r.ok) throw new Error(`${name}.json: HTTP ${r.status} (run \`make web\` to export the data)`);
    return (await r.json()) as T;
  };
  const [estate, lineage, facts, raw, results] = await Promise.all([
    get<Estate>("estate"),
    get<Lineage>("lineage"),
    get<Facts>("facts"),
    get<All["raw"]>("raw"),
    get<Results>("results"),
  ]);
  return { estate, lineage, facts, raw, results };
}

export const PROVENANCE: Record<string, { color: string; label: string }> = {
  declared: { color: "#7a7f8c", label: "declared" },
  "extracted-ol": { color: "var(--ol)", label: "extracted from OpenLineage" },
  "parsed-sql": { color: "var(--sql)", label: "parsed from SQL" },
  "query-log": { color: "#8a5cff", label: "query log" },
  runtime: { color: "#9aa6b8", label: "runtime (agent access)" },
  crawled: { color: "#c9b48a", label: "crawled from the warehouse" },
  "agent-suggested": { color: "var(--fault)", label: "suggested by an agent" },
  "human-approved": { color: "var(--ok)", label: "approved by a human" },
};

export const pct = (x: number | null | undefined, d = 0) => (x == null ? "—" : `${(x * 100).toFixed(d)}%`);
export const fx = (x: number | null | undefined, d = 2) => (x == null ? "—" : x.toFixed(d));
export const short = (q: string) => q.replace(/^file:raw\/olist\//, "").replace(/_dataset\.csv$/, ".csv");

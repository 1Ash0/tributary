import { useEffect, useMemo, useRef, useState } from "react";
import type { All } from "../data";

/** The label with every query token marked, so you see why a row matched. */
function Hl({ text, toks }: { text: string; toks: string[] }) {
  if (!toks.length) return <>{text}</>;
  const low = text.toLowerCase(), on = new Array(text.length).fill(false);
  for (const t of toks) for (let k = low.indexOf(t); k >= 0; k = low.indexOf(t, k + 1)) for (let j = k; j < k + t.length; j++) on[j] = true;
  const out: JSX.Element[] = [];
  for (let a = 0; a < text.length; ) { let b = a; while (b < text.length && on[b] === on[a]) b++; out.push(on[a] ? <mark key={a}>{text.slice(a, b)}</mark> : <span key={a}>{text.slice(a, b)}</span>); a = b; }
  return <>{out}</>;
}

export interface Item { kind: string; label: string; hint: string; run: () => void; pii?: boolean }

/** ⌘K: one box for every chapter, table, column and action on the page. */
export function Search({ d, chapters, actions, inspect, onClose }: { d: All; chapters: Item[]; actions: Item[]; inspect: (t: string, c?: string) => void; onClose: () => void }) {
  const [q, setQ] = useState("");
  const [i, setI] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const all = useMemo<Item[]>(() => {
    const pii = new Set(d.lineage.pii.flatMap((p) => [p.column, ...p.propagates_to]));
    const tables: Item[] = d.estate.datasets.map((x) => ({ kind: "Table", label: x.name, hint: `${x.columns.length} columns`, run: () => inspect(x.name) }));
    const cols: Item[] = d.estate.datasets.flatMap((x) => x.columns.map((c) => ({ kind: "Column", label: `${x.name}.${c.name}`, hint: c.type ?? "", pii: pii.has(`${x.name}.${c.name}`), run: () => inspect(x.name, c.name) })));
    return [...chapters, ...actions, ...tables, ...cols];
  }, [d, chapters, actions, inspect]);
  const toks = useMemo(() => q.toLowerCase().split(/\s+/).filter(Boolean), [q]);
  const hits = useMemo(() => {
    if (!toks.length) return [...chapters, ...actions];
    const scored = all
      .map((it) => {
        const hay = `${it.label} ${it.hint} ${it.kind} ${it.pii ? "pii personal" : ""}`.toLowerCase();
        if (!toks.every((t) => hay.includes(t))) return null;
        const l = it.label.toLowerCase(), last = l.slice(l.lastIndexOf(".") + 1);
        const s = (last.startsWith(toks[0]) ? 0 : l.startsWith(toks[0]) ? 1 : l.includes(toks[0]) ? 2 : 3) * 1000 + (it.kind === "Chapter" ? 0 : it.kind === "Table" ? 100 : 200) + l.length;
        return { it, s };
      })
      .filter(Boolean) as { it: Item; s: number }[];
    return scored.sort((a, b) => a.s - b.s).slice(0, 50).map((x) => x.it);
  }, [toks, all, chapters, actions]);
  useEffect(() => { input.current?.focus(); }, []);
  useEffect(() => { setI(0); }, [q]);
  useEffect(() => { list.current?.querySelector(`[data-i="${i}"]`)?.scrollIntoView({ block: "nearest" }); }, [i]);
  const pick = (it: Item | undefined) => { if (!it) return; onClose(); it.run(); };
  return (
    <div className="palette-bg" onMouseDown={onClose}>
      <div className="palette" role="dialog" aria-modal="true" aria-label="Search the Estate" onMouseDown={(e) => e.stopPropagation()}>
        <div className="pal-in"><svg aria-hidden viewBox="0 0 20 20" width="18" height="18"><circle cx="8.5" cy="8.5" r="5.5" fill="none" stroke="currentColor" strokeWidth="1.8" /><path d="M13 13l4 4" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" /></svg>
        <input ref={input} type="text" role="combobox" aria-expanded aria-controls="pal-list" aria-activedescendant={`pal-${i}`}
          placeholder="Search tables, columns, chapters…" value={q} onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") { e.preventDefault(); setI((x) => Math.min(hits.length - 1, x + 1)); }
            else if (e.key === "ArrowUp") { e.preventDefault(); setI((x) => Math.max(0, x - 1)); }
            else if (e.key === "Enter") { e.preventDefault(); pick(hits[i]); }
            else if (e.key === "Escape") { e.preventDefault(); onClose(); }
          }} /><kbd>Esc</kbd></div>
        <ul id="pal-list" role="listbox" ref={list}>
          {hits.map((it, j) => (
            <li key={it.kind + it.label} id={`pal-${j}`} data-i={j} role="option" aria-selected={j === i} onMouseEnter={() => setI(j)} onClick={() => pick(it)}>
              <span className={`k k-${it.kind.toLowerCase()}`}>{it.kind}</span>
              <span className={it.kind === "Column" || it.kind === "Table" ? "id l" : "l"}><Hl text={it.label} toks={toks} /></span>
              {it.pii && <em className="pii">PII</em>}
              <span className="h">{it.hint}</span>
            </li>
          ))}
          {!hits.length && <li className="none">Nothing matches “{q}”.</li>}
        </ul>
        <div className="pal-foot"><span className="n">{q ? `${hits.length}${hits.length === 50 ? "+" : ""} results` : "Jump to"}</span><span><kbd>↑</kbd><kbd>↓</kbd> move</span><span><kbd>Enter</kbd> open</span><span><kbd>Esc</kbd> close</span></div>
      </div>
    </div>
  );
}

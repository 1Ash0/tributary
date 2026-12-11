import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import type { Receipt } from "../data";
import type { EstateScene } from "../three/scene";

/** The one 3D scene every chapter drives. Null until WebGL is up (or if it never is). */
export const SceneCtx = createContext<EstateScene | null>(null);
export const useScene = () => useContext(SceneCtx);

/** Tiny event bus for scene events that should not re-render React (replay progress, slab picks). */
type Handler = (...a: unknown[]) => void;
const handlers = new Map<string, Set<Handler>>();
export const bus = {
  on(ev: string, h: Handler) { if (!handlers.has(ev)) handlers.set(ev, new Set()); handlers.get(ev)!.add(h); return () => { handlers.get(ev)!.delete(h); }; },
  emit(ev: string, ...a: unknown[]) { handlers.get(ev)?.forEach((h) => h(...a)); },
};

/** A number that shows what produced it (rule 3: no number without an artifact). */
export function R({ children, r, title }: { children: ReactNode; r?: Receipt; title?: string }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [open]);
  if (!r) return <>{children}</>;
  return (
    <span ref={ref} className="num-r" tabIndex={0} role="button" aria-expanded={open} title="Show what produced this number"
      onClick={() => setOpen((o) => !o)} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setOpen((o) => !o); } }}>
      {children}
      {open && (
        <span className="receipt" role="dialog" onClick={(e) => e.stopPropagation()}>
          <span className="t">Receipt{title ? ` · ${title}` : ""}</span>
          <dl>
            {r.file && (<><dt>artifact</dt><dd>{r.file}</dd></>)}
            {r.commit && (<><dt>commit</dt><dd>{r.commit}{r.dirty ? " (dirty)" : ""}</dd></>)}
            {r.data_version && (<><dt>data version</dt><dd>{r.data_version}</dd></>)}
            <dt>model</dt><dd>{r.model ?? "none (deterministic)"}</dd>
            {r.seed != null && (<><dt>seed</dt><dd>{r.seed}</dd></>)}
            {r.tier && (<><dt>truth tier</dt><dd>{r.tier}</dd></>)}
          </dl>
        </span>
      )}
    </span>
  );
}

export function Pills<T extends string>({ value, options, onChange, label }: { value: T; options: readonly (readonly [T, string])[]; onChange: (v: T) => void; label: string }) {
  return (
    <div className="pills" role="group" aria-label={label}>
      {options.map(([v, t]) => <button key={v} aria-pressed={value === v} onClick={() => onChange(v)}>{t}</button>)}
    </div>
  );
}

export function Tip({ x, y, children }: { x: number; y: number; children: ReactNode }) {
  return <div className="tooltip" style={{ left: Math.min(x + 14, innerWidth - 360), top: y + 16 }}>{children}</div>;
}

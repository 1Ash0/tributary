import { useEffect, useRef, useState, type ReactNode } from "react";
import type { Receipt } from "../data";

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
    <span ref={ref} className="num-r" tabIndex={0} role="button" aria-expanded={open}
      onClick={() => setOpen((o) => !o)} onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), setOpen((o) => !o))}>
      {children}
      {open && (
        <span className="receipt" role="dialog" onClick={(e) => e.stopPropagation()}>
          <span className="label">Receipt{title ? ` · ${title}` : ""}</span>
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

export function RegMark({ size = 16 }: { size?: number }) {
  return (
    <svg className="reg-mark" width={size} height={size} viewBox="0 0 16 16" aria-hidden>
      <circle cx="8" cy="8" r="5" fill="none" stroke="currentColor" strokeWidth="1" />
      <path d="M8 0v16M0 8h16" stroke="currentColor" strokeWidth="1" />
    </svg>
  );
}

export function Sheet({ id, n, label, children, className = "" }: { id: string; n: string; label: string; children: ReactNode; className?: string }) {
  return (
    <section id={id} className={`sheet ${className}`} aria-label={label}>
      <div className="inner">
        <div className="plate-head">
          <span className="num">PLATE {n}</span>
          <span className="label">{label}</span>
          <span className="reg"><RegMark /></span>
        </div>
        {children}
      </div>
    </section>
  );
}

/** Ink degradation: level 0 (crisp) .. 4 (barely legible). Used where the metadata is uncertain. */
export function InkFilters() {
  const levels = [0.6, 1.4, 2.4, 3.6];
  return (
    <svg width="0" height="0" style={{ position: "absolute" }} aria-hidden>
      <defs>
        {levels.map((s, i) => (
          <filter id={`ink-${i + 1}`} key={i} x="-5%" y="-20%" width="110%" height="140%">
            <feTurbulence type="fractalNoise" baseFrequency={0.9 - i * 0.12} numOctaves={2} seed={7 + i} result="n" />
            <feDisplacementMap in="SourceGraphic" in2="n" scale={s} xChannelSelector="R" yChannelSelector="G" result="d" />
            <feComponentTransfer in="d"><feFuncA type="discrete" tableValues={i < 2 ? "0 1 1 1" : "0 0 1 1"} /></feComponentTransfer>
          </filter>
        ))}
        <filter id="paper-grain">
          <feTurbulence type="fractalNoise" baseFrequency="0.85" numOctaves={3} stitchTiles="stitch" />
          <feColorMatrix values="0 0 0 0 0.35  0 0 0 0 0.31  0 0 0 0 0.25  0 0 0 0.55 0" />
        </filter>
      </defs>
    </svg>
  );
}

export const inkLevel = (confidence: number | undefined | null) =>
  confidence == null ? undefined : confidence >= 0.95 ? undefined : `url(#ink-${confidence >= 0.85 ? 1 : confidence >= 0.7 ? 2 : confidence >= 0.5 ? 3 : 4})`;

export function Grain() {
  return (
    <svg className="grain" aria-hidden width="100%" height="100%">
      <rect width="100%" height="100%" filter="url(#paper-grain)" />
    </svg>
  );
}

export function useInView<T extends Element>(threshold = 0.25) {
  const ref = useRef<T>(null);
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el || seen) return;
    const io = new IntersectionObserver(([e]) => e.isIntersecting && setSeen(true), { threshold });
    io.observe(el);
    return () => io.disconnect();
  }, [seen, threshold]);
  return [ref, seen] as const;
}

export function Tip({ x, y, children }: { x: number; y: number; children: ReactNode }) {
  const left = Math.min(x + 16, window.innerWidth - 380);
  return <div className="tooltip" style={{ left, top: y + 16 }}>{children}</div>;
}

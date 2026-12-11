import { useEffect, useState } from "react";
import { loadAll, type All } from "./data";
import { Grain, InkFilters } from "./components/bits";
import { Cover, EstateSheet } from "./sections/Opening";
import { RegistrationSheet } from "./sections/Registration";
import { XRaySheet } from "./sections/XRay";
import { BlastSheet } from "./sections/Blast";
import { FactStackSheet } from "./sections/FactStack";
import { AgentsSheet, InterrogationSheet } from "./sections/Agents";
import { SurveySheet } from "./sections/Survey";
import { MethodSheet } from "./sections/Method";

const PLATES = [
  ["cover", "00", "Cover"],
  ["estate", "01", "The Estate"],
  ["registration", "02", "Registration"],
  ["xray", "03", "SQL X-ray"],
  ["blast", "04", "Blast radius"],
  ["facts", "05", "Fact stack"],
  ["agents", "06", "Agents"],
  ["interrogation", "07", "Interrogation"],
  ["survey", "08", "Survey yours"],
  ["method", "09", "Method"],
] as const;

function useCurrentPlate() {
  const [cur, setCur] = useState<string>(PLATES[0][0]);
  useEffect(() => {
    const io = new IntersectionObserver(
      (es) => es.forEach((e) => e.isIntersecting && setCur(e.target.id)),
      { rootMargin: "-45% 0px -50% 0px" },
    );
    PLATES.forEach(([id]) => { const el = document.getElementById(id); if (el) io.observe(el); });
    return () => io.disconnect();
  });
  return cur;
}

export function App() {
  const [d, setD] = useState<All | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { loadAll().then(setD, (e) => setErr(String(e))); }, []);
  const cur = useCurrentPlate();

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (e.metaKey || e.ctrlKey || e.altKey || /INPUT|SELECT|TEXTAREA/.test(t.tagName)) return;
      const i = PLATES.findIndex(([id]) => id === cur);
      const go = (j: number) => { const id = PLATES[Math.max(0, Math.min(PLATES.length - 1, j))][0]; document.getElementById(id)?.scrollIntoView(); history.replaceState(null, "", `#${id}`); };
      if (e.key === "j") go(i + 1);
      else if (e.key === "k") go(i - 1);
      else if (/^[0-9]$/.test(e.key)) go(+e.key);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [cur]);

  useEffect(() => {
    if (d && location.hash) requestAnimationFrame(() => document.getElementById(location.hash.slice(1))?.scrollIntoView());
  }, [d]);

  return (
    <>
      <InkFilters />
      <Grain />
      <nav className="rail" aria-label="Plates">
        <div className="rail-brand">Tributary<small>a benchmark for the metadata data agents trust</small></div>
        <ol>
          {PLATES.map(([id, n, t]) => (
            <li key={id}><a href={`#${id}`} aria-current={cur === id}><span className="n">{n}</span><span className="t">{t}</span></a></li>
          ))}
        </ol>
        <div className="rail-foot">
          <kbd>J</kbd> <kbd>K</kbd> next · previous<br /><kbd>0</kbd>–<kbd>9</kbd> jump to plate<br />
          <a href="https://github.com/1Ash0/tributary">source on GitHub</a>
        </div>
      </nav>
      <main>
        {err && <section className="sheet"><div className="inner"><h2>The plates didn't load.</h2><p className="lede mono">{err}</p></div></section>}
        {!d && !err && <section className="sheet cover"><div className="inner"><p className="label">Inking the plates…</p></div></section>}
        {d && (
          <>
            <Cover d={d} />
            <EstateSheet d={d} />
            <RegistrationSheet d={d} />
            <XRaySheet d={d} />
            <BlastSheet d={d} />
            <FactStackSheet d={d} />
            <AgentsSheet d={d} />
            <InterrogationSheet d={d} />
            <SurveySheet d={d} />
            <MethodSheet d={d} />
            <footer style={{ padding: "40px 64px 60px", fontSize: 14 }} className="muted">
              Tributary · exported {d.results.exported_at.slice(0, 10)} · {d.results.licence}
            </footer>
          </>
        )}
      </main>
    </>
  );
}

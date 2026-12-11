import { useEffect, useRef, useState } from "react";
import { loadAll, type All } from "./data";
import { Stage } from "./components/Stage";
import { bus, useScene } from "./components/ui";
import type { Chapter } from "./three/scene";
import { BlastChapter, Cover, EstateChapter, RegistrationChapter, XRayChapter } from "./sections/Chapters";
import { AgentsSection, FactsSection, InterrogationSection, MethodSection, SurveySection } from "./sections/Sheet";

const CHAPTERS: [Chapter, string][] = [
  ["cover", "Overview"],
  ["estate", "Estate"],
  ["registration", "Capture"],
  ["xray", "SQL"],
  ["blast", "PII"],
  ["facts", "Facts"],
  ["agents", "Agents"],
  ["interrogation", "E2"],
  ["survey", "Survey"],
  ["method", "Method"],
];

function Director() {
  const scene = useScene();
  const [cur, setCur] = useState<Chapter>("cover");
  const curRef = useRef(cur);
  useEffect(() => {
    const io = new IntersectionObserver((es) => {
      for (const e of es) if (e.isIntersecting) setCur(e.target.id as Chapter);
    }, { rootMargin: "-45% 0px -50% 0px" });
    CHAPTERS.forEach(([id]) => { const el = document.getElementById(id); if (el) io.observe(el); });
    return () => io.disconnect();
  }, []);
  useEffect(() => {
    curRef.current = cur;
    scene?.setChapter(cur);
    bus.emit("chapter", cur);
    history.replaceState(null, "", cur === "cover" ? location.pathname : `#${cur}`);
    document.querySelector('.nav a[aria-current="true"]')?.scrollIntoView({ inline: "nearest", block: "nearest" });
  }, [cur, scene]);
  useEffect(() => {
    if (!scene) return;
    const sheet = document.querySelector(".sheet");
    const check = () => scene.setPaused(!!sheet && sheet.getBoundingClientRect().top <= 0);
    addEventListener("scroll", check, { passive: true });
    check();
    return () => removeEventListener("scroll", check);
  }, [scene]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (e.metaKey || e.ctrlKey || e.altKey || /INPUT|SELECT|TEXTAREA/.test(t.tagName)) return;
      const i = CHAPTERS.findIndex(([id]) => id === curRef.current);
      const go = (j: number) => document.getElementById(CHAPTERS[Math.max(0, Math.min(CHAPTERS.length - 1, j))][0])?.scrollIntoView();
      if (e.key === "j" || e.key === "ArrowDown" && e.shiftKey) go(i + 1);
      else if (e.key === "k" || e.key === "ArrowUp" && e.shiftKey) go(i - 1);
    };
    addEventListener("keydown", onKey);
    return () => removeEventListener("keydown", onKey);
  }, []);
  return (
    <nav className="nav" aria-label="Chapters">
      <a className="brand" href="#cover" onClick={(e) => { e.preventDefault(); scrollTo({ top: 0 }); }}><i /><span>Tributary</span></a>
      <ol>
        {CHAPTERS.map(([id, t]) => <li key={id}><a href={`#${id}`} aria-current={cur === id}>{t}</a></li>)}
      </ol>
      <a className="gh" href="https://github.com/1Ash0/tributary">GitHub</a>
    </nav>
  );
}

export function App() {
  const [d, setD] = useState<All | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { loadAll().then(setD, (e) => setErr(String(e))); }, []);
  useEffect(() => {
    if (d && location.hash) requestAnimationFrame(() => document.getElementById(location.hash.slice(1))?.scrollIntoView());
  }, [d]);
  if (err) return <div className="nogl"><div><h2>The data didn't load.</h2><p>{err}</p></div></div>;
  if (!d) return <div className="nogl">Building the Estate…</div>;
  return (
    <Stage d={d}>
      <Director />
      <main>
        <Cover d={d} />
        <EstateChapter d={d} />
        <RegistrationChapter d={d} />
        <XRayChapter d={d} />
        <BlastChapter d={d} />
        <div className="sheet">
          <FactsSection d={d} />
          <AgentsSection d={d} />
          <InterrogationSection d={d} />
          <SurveySection d={d} />
          <MethodSection d={d} />
          <footer className="foot">
            <span>Tributary · an open benchmark for data context layers</span>
            <span>Exported {d.results.exported_at.slice(0, 10)} · {d.results.licence}</span>
          </footer>
        </div>
      </main>
    </Stage>
  );
}

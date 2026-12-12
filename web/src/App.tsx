import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { loadAll, type All } from "./data";
import { Stage } from "./components/Stage";
import { Inspector } from "./components/Inspector";
import { Search, type Item } from "./components/Search";
import { bus, useScene } from "./components/ui";
import type { Chapter, Theme } from "./three/scene";
import { BlastChapter, Cover, EstateChapter, RegistrationChapter, XRayChapter } from "./sections/Chapters";
import { AgentsSection, FactsSection, InterrogationSection, MethodSection, ScoreboardSection, SurveySection } from "./sections/Sheet";

const REPO = "https://github.com/1Ash0/tributary";

// [id, nav label, full title, group]
const CHAPTERS: [Chapter, string, string, "story" | "evidence"][] = [
  ["cover", "Overview", "When the context lies", "story"],
  ["estate", "Estate", "The Estate, run on real Airflow", "story"],
  ["registration", "Capture", "What the catalog captured", "story"],
  ["xray", "SQL", "Lineage read out of SQL", "story"],
  ["blast", "PII", "Personal data and governance", "story"],
  ["scoreboard", "Scoreboard", "How each context source scores", "evidence"],
  ["facts", "Facts", "Every fact and who said it", "evidence"],
  ["agents", "Agents", "Agents writing metadata", "evidence"],
  ["interrogation", "Live run", "The headline experiment, running", "evidence"],
  ["survey", "Try yours", "Check your own lineage", "evidence"],
  ["method", "Method", "How every number can be checked", "evidence"],
];
// the nav: six destinations; the tour groups the story chapters
const GROUPS: [string, Chapter, Chapter[]][] = [
  ["Tour", "estate", ["cover", "estate", "registration", "xray", "blast"]],
  ["Leaderboard", "scoreboard", ["scoreboard"]],
  ["Evidence", "facts", ["facts", "agents"]],
  ["Live run", "interrogation", ["interrogation"]],
  ["Try it", "survey", ["survey"]],
  ["Method", "method", ["method"]],
];
const RAIL_COL: Partial<Record<Chapter, string>> = { registration: "var(--ol)", blast: "var(--orange)" };
const go = (id: string) => document.getElementById(id)?.scrollIntoView();
// read once at start: the shell rewrites the URL as soon as it mounts
const START_HASH = location.hash.slice(1);

function initialTheme(): Theme {
  return document.documentElement.dataset.theme === "dark" ? "dark" : "light";
}

interface Inspect { table: string; col?: string }

function Shell({ d }: { d: All }) {
  const scene = useScene();
  const [cur, setCur] = useState<Chapter>("cover");
  const [theme, setTheme] = useState<Theme>(initialTheme);
  const [search, setSearch] = useState(false);
  const [menu, setMenu] = useState(false);
  const menuBtn = useRef<HTMLButtonElement>(null);
  const closeMenu = () => { setMenu(false); setTimeout(() => menuBtn.current?.focus(), 0); };
  const [help, setHelp] = useState(false);
  const [ins, setIns] = useState<Inspect | null>(() => {
    const p = new URLSearchParams(location.search);
    const t = p.get("table");
    return t && d.estate.datasets.some((x) => x.name === t) ? { table: t, col: p.get("col") ?? undefined } : null;
  });
  const curRef = useRef(cur);
  const bar = useRef<HTMLElement>(null);

  // chapter tracking drives the camera, the nav and the URL
  useEffect(() => {
    const io = new IntersectionObserver((es) => { for (const e of es) if (e.isIntersecting) setCur(e.target.id as Chapter); }, { rootMargin: "-45% 0px -50% 0px" });
    CHAPTERS.forEach(([id]) => { const el = document.getElementById(id); if (el) io.observe(el); });
    return () => io.disconnect();
  }, []);
  useEffect(() => {
    curRef.current = cur;
    scene?.setChapter(cur);
    bus.emit("chapter", cur);
    document.querySelector('.nav a[aria-current="true"]')?.scrollIntoView({ inline: "nearest", block: "nearest" });
  }, [cur, scene]);
  useEffect(() => {
    const p = new URLSearchParams();
    if (ins) { p.set("table", ins.table); if (ins.col) p.set("col", ins.col); }
    const qs = p.toString();
    history.replaceState(null, "", `${location.pathname}${qs ? `?${qs}` : ""}${cur === "cover" ? "" : `#${cur}`}`);
  }, [cur, ins]);

  // sections get .seen the first time they are a fifth on screen: headlines settle and bars fill once
  useEffect(() => {
    const io = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { e.target.classList.add("seen"); io.unobserve(e.target); } }), { threshold: 0.2 });
    document.querySelectorAll("section").forEach((el) => io.observe(el));
    return () => io.disconnect();
  }, []);

  // a soft light that follows the cursor across cards (styled in dark only)
  useEffect(() => {
    if (!matchMedia("(hover: hover)").matches) return;
    let last: HTMLElement | null = null;
    const on = (e: PointerEvent) => {
      const el = (e.target as Element | null)?.closest?.<HTMLElement>(".card, .panel, .fig, .board .br:not(.head)") ?? null;
      if (last && last !== el) last.classList.remove("lit");
      last = el;
      if (!el) return;
      const r = el.getBoundingClientRect();
      el.style.setProperty("--mx", `${e.clientX - r.left}px`);
      el.style.setProperty("--my", `${e.clientY - r.top}px`);
      el.classList.add("lit");
    };
    addEventListener("pointermove", on, { passive: true });
    return () => removeEventListener("pointermove", on);
  }, []);

  // scroll progress, and pause the renderer once the sheet covers the stage
  useEffect(() => {
    const sheet = document.querySelector(".sheet");
    const on = () => {
      const max = document.documentElement.scrollHeight - innerHeight;
      if (bar.current) bar.current.style.transform = `scaleX(${max > 0 ? scrollY / max : 0})`;
      const top = sheet ? sheet.getBoundingClientRect().top : Infinity;
      scene?.setPaused(top <= 0 && !ins);
      // the Next pill steps aside once the evidence sheet rises into view
      document.documentElement.classList.toggle("sheet-near", top < innerHeight - 40);
    };
    addEventListener("scroll", on, { passive: true });
    on();
    return () => removeEventListener("scroll", on);
  }, [scene, ins]);

  // theme
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", theme === "dark" ? "#0a0a0b" : "#ecebe7");
    scene?.setTheme(theme);
  }, [theme, scene]);
  useEffect(() => {
    const mq = matchMedia("(prefers-color-scheme: dark)");
    const on = () => { if (!localStorage.getItem("theme")) setTheme(mq.matches ? "dark" : "light"); };
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  const flipTheme = useCallback(() => setTheme((t) => { const n = t === "dark" ? "light" : "dark"; localStorage.setItem("theme", n); return n; }), []);

  // inspector
  const inspect = useCallback((table: string, col?: string) => setIns({ table, col }), []);
  useEffect(() => { scene?.setInspect(ins?.table ?? null); if (ins) scene?.setPaused(false); }, [scene, ins]);
  useEffect(() => bus.on("inspect", (t, c) => inspect(t as string, c as string | undefined)), [inspect]);
  useEffect(() => bus.on("pick", (id) => { if (curRef.current !== "xray") inspect(id as string); }), [inspect]);
  useEffect(() => bus.on("search", () => setSearch(true)), []);

  // keyboard
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setSearch((s) => !s); return; }
      const t = e.target as HTMLElement;
      if (e.metaKey || e.ctrlKey || e.altKey || /INPUT|SELECT|TEXTAREA/.test(t.tagName)) return;
      const i = CHAPTERS.findIndex(([id]) => id === curRef.current);
      const to = (j: number) => go(CHAPTERS[Math.max(0, Math.min(CHAPTERS.length - 1, j))][0]);
      if (e.key === "j") to(i + 1);
      else if (e.key === "k") to(i - 1);
      else if (e.key === "/") { e.preventDefault(); setSearch(true); }
      else if (e.key === "t") flipTheme();
      else if (e.key === "?") setHelp((h) => !h);
      else if (e.key === "Escape") setHelp(false);
    };
    addEventListener("keydown", onKey);
    return () => removeEventListener("keydown", onKey);
  }, [flipTheme]);

  const chapterItems = useMemo<Item[]>(() => CHAPTERS.map(([id, , title]) => ({ kind: "Chapter", label: title, hint: "", run: () => go(id) })), []);
  const actions = useMemo<Item[]>(() => [
    { kind: "Action", label: theme === "dark" ? "Switch to light mode" : "Switch to dark mode", hint: "T", run: flipTheme },
    { kind: "Action", label: "Replay the last Airflow run", hint: "", run: () => { go("estate"); setTimeout(() => scene?.replay(), 600); } },
    { kind: "Action", label: "Survey my own OpenLineage log", hint: "", run: () => go("survey") },
    { kind: "Action", label: "Open the repository on GitHub", hint: "", run: () => window.open(REPO, "_blank", "noopener") },
  ], [theme, flipTheme, scene]);

  const idx = CHAPTERS.findIndex(([id]) => id === cur);
  const next = CHAPTERS[idx + 1];
  return (
    <>
      <a className="skip" href="#scoreboard">Skip to the evidence</a>
      <nav className="nav" aria-label="Chapters">
        <a className="brand" href="#cover" onClick={(e) => { e.preventDefault(); scrollTo({ top: 0 }); }}><i /><span>Tributary</span></a>
        <ol className="groups">
          {GROUPS.map(([t, to, members]) => (
            <li key={t}><a href={`#${to}`} aria-current={members.includes(cur) && !(t === "Tour" && cur === "cover")}>{t}</a></li>
          ))}
        </ol>
        <button className="nav-btn search" onClick={() => setSearch(true)} aria-label="Search the Estate (Ctrl K)"><span className="mag" aria-hidden /><span className="lbl">Search</span><kbd>⌘K</kbd></button>
        <button className="nav-btn theme" onClick={flipTheme} aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"} title="Theme (T)"><span className="moon" aria-hidden /></button>
        <a className="gh" href={REPO}>GitHub</a>
        <a className="cta" href="#use">Run it</a>
        <button ref={menuBtn} className="nav-btn menu" aria-expanded={menu} aria-controls="menu-sheet" aria-label="Menu" onClick={() => setMenu(true)}><span aria-hidden /></button>
        <i className="progress-line" ref={bar} aria-hidden />
      </nav>

      {menu && (
        <div className="menu-bg" onMouseDown={closeMenu}>
          <div id="menu-sheet" className="menu-sheet" role="dialog" aria-modal="true" aria-label="Menu" onMouseDown={(e) => e.stopPropagation()}
            onKeyDown={(e) => {
              if (e.key === "Escape") { e.stopPropagation(); closeMenu(); return; }
              if (e.key !== "Tab") return;
              const f = [...e.currentTarget.querySelectorAll<HTMLElement>("a, button")];
              const first = f[0], last = f[f.length - 1];
              if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
              else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
            }}
            onClick={(e) => { if ((e.target as HTMLElement).closest("a")) setMenu(false); }}>
            <div className="mhead"><span className="brand"><i /><span>Tributary</span></span><button className="nav-btn" autoFocus onClick={closeMenu} aria-label="Close menu">✕</button></div>
            <ol>
              {GROUPS.map(([t, to, members]) => (
                <li key={t}>
                  <a href={`#${to}`} aria-current={members.includes(cur)}>{t}</a>
                  {members.length > 1 && t === "Tour" && (
                    <ol className="sub">{CHAPTERS.filter((c) => members.includes(c[0]) && c[0] !== "cover").map(([id, n]) => <li key={id}><a href={`#${id}`} aria-current={cur === id}>{n}</a></li>)}</ol>
                  )}
                </li>
              ))}
            </ol>
            <div className="mfoot">
              <button className="btn ghost" onClick={() => { setMenu(false); setSearch(true); }}>Search the Estate</button>
              <button className="btn ghost" onClick={flipTheme}>{theme === "dark" ? "Light mode" : "Dark mode"}</button>
              <a className="btn ghost" href={REPO}>GitHub</a>
              <a className="btn primary" href="#use">Run it</a>
            </div>
          </div>
        </div>
      )}

      {!ins && cur !== "cover" && CHAPTERS[idx]?.[3] === "story" && (
        <nav className="tour" aria-label="Tour">
          <ol>
            {CHAPTERS.filter((c) => c[3] === "story").map(([id, t], j) => (
              <li key={id}><a href={`#${id}`} aria-current={cur === id} title={t} style={{ ["--rc" as string]: RAIL_COL[id] }}><i /><span className="vh">{j + 1}. {t}</span></a></li>
            ))}
          </ol>
          {next && (
            <button className="next" onClick={() => go(next[0])} aria-label={`Next: ${next[2]}`}>
              <span className="small">Next</span><b>{next[2]}</b><span className="arr" aria-hidden>↓</span>
            </button>
          )}
        </nav>
      )}

      {ins && <Inspector d={d} id={ins.table} column={ins.col} onClose={() => setIns(null)} />}
      {search && <Search d={d} chapters={chapterItems} actions={actions} inspect={inspect} onClose={() => setSearch(false)} />}
      {help && (
        <div className="palette-bg" onMouseDown={() => setHelp(false)}>
          <div className="palette keys-help" role="dialog" aria-modal="true" aria-label="Keyboard shortcuts" onMouseDown={(e) => e.stopPropagation()}>
            <h3>Keyboard</h3>
            <dl>
              <dt><kbd>J</kbd> <kbd>K</kbd></dt><dd>next and previous chapter</dd>
              <dt><kbd>/</kbd> or <kbd>⌘K</kbd></dt><dd>search tables, columns and chapters</dd>
              <dt><kbd>T</kbd></dt><dd>light or dark</dd>
              <dt><kbd>Esc</kbd></dt><dd>close the inspector or a dialog</dd>
              <dt><kbd>?</kbd></dt><dd>this list</dd>
            </dl>
          </div>
        </div>
      )}
    </>
  );
}

export function App() {
  const [d, setD] = useState<All | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { loadAll().then(setD, (e) => setErr(String(e))); }, []);
  useEffect(() => {
    if (d && START_HASH) requestAnimationFrame(() => document.getElementById(START_HASH)?.scrollIntoView());
  }, [d]);
  if (err) return <div className="nogl"><div><h2>The data didn't load.</h2><p>{err}</p></div></div>;
  if (!d) return <div className="nogl loading"><i />Building the Estate…</div>;
  return (
    <Stage d={d}>
      <Shell d={d} />
      <main>
        <Cover d={d} />
        <EstateChapter d={d} />
        <RegistrationChapter d={d} />
        <XRayChapter d={d} />
        <BlastChapter d={d} />
        <div className="sheet">
          <ScoreboardSection d={d} />
          <FactsSection d={d} />
          <AgentsSection d={d} />
          <InterrogationSection d={d} />
          <SurveySection d={d} />
          <MethodSection d={d} />
          <footer className="foot big">
            <div className="brandline">
              <b><i />Tributary</b>
              <span>The open benchmark for data context layers: how often the metadata your agents read is wrong, and what it costs them.</span>
            </div>
            <div><h4>Benchmark</h4><ul><li><a href="#scoreboard">Leaderboard</a></li><li><a href="#interrogation">Live run</a></li><li><a href="#method">Method</a></li></ul></div>
            <div><h4>Explore</h4><ul><li><a href="#estate">The Estate</a></li><li><a href="#registration">What was captured</a></li><li><a href="#facts">Fact history</a></li><li><a href="#agents">Agents</a></li></ul></div>
            <div><h4>Use it</h4><ul><li><a href="#use">Score your catalog</a></li><li><a href="#survey">Survey a log</a></li><li><button onClick={() => bus.emit("search")}>Search the Estate</button></li></ul></div>
            <div><h4>Project</h4><ul><li><a href={REPO}>GitHub</a></li><li><a href={`${REPO}/blob/main/docs/DECISIONS.md`}>Decisions</a></li><li><a href={`${REPO}/tree/main/docs/experiments`}>Preregistrations</a></li></ul></div>
            <div className="legal">
              <span>Exported {d.results.exported_at.slice(0, 10)} · {d.results.licence}</span>
              <span>Press <kbd>?</kbd> for shortcuts</span>
            </div>
          </footer>
        </div>
      </main>
    </Stage>
  );
}

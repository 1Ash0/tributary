import * as THREE from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import type { All } from "../data";
import { buildModel, captured, type Fibre, type Model, type Source } from "./model";
import { BEAM, CORE, SHEATH } from "./shaders";

export type Chapter = "cover" | "estate" | "registration" | "xray" | "blast" | "scoreboard" | "facts" | "agents" | "interrogation" | "survey" | "method";

export const COLORS = { bg: "#ecebe7", ink: "#0d0e11", cobalt: "#2b3cff", orange: "#ff5a1f", false: "#ff2e7a" };

export type Theme = "light" | "dark";
/** Per-theme stage settings. Dark is a graphite studio at night: same objects, lower key light, brighter glass rims. */
const THEMES = {
  light: { bg: "#ecebe7", shadow: ["#2a2f3a", 0.16], hemi: 0.55, env: 0.85, exposure: 1.05, mart: "#121318", port: "#7d8594", line: "#9aa2b0",
    body: [0.8, 0.85, 0.92], rim: [0.22, 0.27, 0.36], hi: [0.08, 0.09, 0.12], base: 0.28, ink: "#22252d", cobalt: "#2b3cff" },
  dark: { bg: "#0b0e18", shadow: ["#000000", 0.6], hemi: 0.22, env: 0.6, exposure: 1.0, mart: "#262b3b", port: "#a3abb9", line: "#454d66",
    body: [0.3, 0.36, 0.47], rim: [0.78, 0.85, 0.98], hi: [0.55, 0.6, 0.95], base: 0.16, ink: "#eceef3", cobalt: "#5466ff" },
} as const;

const SCHEMA: Record<string, THREE.MeshPhysicalMaterialParameters> = {
  raw: { color: "#f6f4ef", roughness: 0.42, clearcoat: 1, clearcoatRoughness: 0.14 },
  pii: { color: "#ff5a1f", roughness: 0.32, clearcoat: 1, clearcoatRoughness: 0.06 },
  stg: { color: "#cfd5df", roughness: 0.2, clearcoat: 1, clearcoatRoughness: 0.04, iridescence: 0.55, iridescenceIOR: 1.35 },
  mart: { color: "#121318", roughness: 0.26, clearcoat: 1, clearcoatRoughness: 0.03 },
  ops: { color: "#d6d9de", metalness: 1, roughness: 0.14 },
};

interface PIIState { seed: string; known: Set<string>; targets: string[]; guarded: Set<string>; carries: Set<string> }

export interface StreamEvent { type: "START" | "COMPLETE"; task: string; at: string; outputs: string[]; state: string | null }

export interface SceneEvents {
  hover?: (slab: string | null) => void;
  pick?: (slab: string) => void;
  replay?: (progress: number, task: string | null) => void;
  /** One OpenLineage run event as the replay passes it; null when the replay rewinds. */
  stream?: (ev: StreamEvent | null) => void;
}

const damp = (a: number, b: number, k: number, dt: number) => a + (b - a) * (1 - Math.exp(-k * dt));

export class EstateScene {
  readonly model: Model;
  private renderer: THREE.WebGLRenderer;
  private scene = new THREE.Scene();
  private camera = new THREE.PerspectiveCamera(30, 1, 0.5, 600);
  private clock = new THREE.Clock();
  private state: THREE.DataTexture;
  private cur: Float32Array;
  private tgt: Float32Array;
  private delay: Float32Array;
  private dyeDelay: Float32Array;
  private sheath: THREE.ShaderMaterial;
  private core: THREE.ShaderMaterial;
  private slabMeshes: THREE.Mesh[] = [];
  private lens: THREE.Group;
  private lensPos = new THREE.Vector3();
  private lensGoal = new THREE.Vector3();
  private lensOn = 1;
  private lensWanted = true;
  private pointer: THREE.Vector2 | null = null;
  private ray = new THREE.Raycaster();
  private camPos = new THREE.Vector3();
  private camTgt = new THREE.Vector3();
  private wantPos = new THREE.Vector3();
  private wantTgt = new THREE.Vector3();
  private chapter: Chapter = "cover";
  private source: Source = "extracted-ol";
  private focus: string | null = null;
  private hovered: string | null = null;
  private pii: PIIState | null = null;
  private rings: THREE.InstancedMesh;
  private ringInfo: { q: string; guarded: boolean }[] = [];
  private replayT = -1;
  private replayHold = false;
  private replayPlan: { start: number[]; dur: number[]; spans: { t0: number; t1: number; task: string; i: number }[]; total: number } | null = null;
  private replayPrev = -1;
  private pingColor = new THREE.Color(COLORS.cobalt);
  private beamCol = new THREE.Color(COLORS.cobalt);
  private dyeColor = new THREE.Color(COLORS.orange);
  private pings: { mesh: THREE.Mesh; t: number; base: number }[] = [];
  private labels: { el: HTMLElement; at: THREE.Vector3; show: (c: Chapter) => boolean }[] = [];
  private hoverLabel: HTMLElement;
  private raf = 0;
  private visible = true;
  private motion: boolean;
  private time = 0;
  private dim = 1;
  private disposed = false;
  private overCanvas = false;
  private paused = false;
  private inspect: string | null = null;
  private mid!: Float32Array; // fibre midpoints (x, z) for the lens readout
  private lensTag!: HTMLElement;
  private lensTick = 0;
  private fpts!: Float32Array; // 11 sample points per fibre, for screen-space hover picking
  private hoverFibre = -1;
  private fibreTag!: HTMLElement;
  private pickTick = 0;
  private dpr = 1;
  private perf = { frames: 0, sum: 0 }; // adaptive quality: step resolution down if frames run slow
  private pointerPx = new THREE.Vector2();
  private hemi!: THREE.HemisphereLight;
  private floorMat!: THREE.ShadowMaterial;
  private mats = new Map<string, THREE.MeshPhysicalMaterial>();
  private portMat!: THREE.MeshPhysicalMaterial;
  private lineMat!: THREE.LineDashedMaterial;

  constructor(private canvas: HTMLCanvasElement, private overlay: HTMLElement, private d: All, private events: SceneEvents = {}) {
    this.motion = !matchMedia("(prefers-reduced-motion: reduce)").matches;
    this.model = buildModel(d);
    const r = (this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: "high-performance" }));
    this.dpr = Math.min(devicePixelRatio, innerWidth < 720 ? 1.5 : 1.8);
    r.setPixelRatio(this.dpr);
    r.toneMapping = THREE.ACESFilmicToneMapping;
    r.toneMappingExposure = 1.05;
    r.shadowMap.enabled = true;
    r.shadowMap.type = THREE.PCFSoftShadowMap;

    const bg = new THREE.Color(COLORS.bg);
    this.scene.background = bg;
    const S = this.model.size;
    this.scene.fog = new THREE.Fog(bg, S * 1.1, S * 2.9);
    const pm = new THREE.PMREMGenerator(r);
    this.scene.environment = pm.fromScene(new RoomEnvironment(), 0.04).texture;
    this.scene.environmentIntensity = 0.85;
    pm.dispose();

    this.hemi = new THREE.HemisphereLight("#ffffff", "#cfd3da", 0.55);
    this.scene.add(this.hemi);
    const sun = new THREE.DirectionalLight("#ffffff", 1.7);
    const [cx, , cz] = this.model.centre;
    sun.position.set(cx - S * 0.25, S * 0.7, cz + S * 0.35);
    sun.target.position.set(cx, 0, cz);
    sun.castShadow = true;
    sun.shadow.mapSize.set(2048, 2048);
    const sc = sun.shadow.camera;
    sc.left = -S * 0.75; sc.right = S * 0.75; sc.top = S * 0.75; sc.bottom = -S * 0.75; sc.near = 1; sc.far = S * 2.5;
    sun.shadow.radius = 5;
    sun.shadow.bias = -0.0004;
    this.scene.add(sun, sun.target);

    const floor = new THREE.Mesh(new THREE.PlaneGeometry(S * 8, S * 8), (this.floorMat = new THREE.ShadowMaterial({ color: "#2a2f3a", opacity: 0.16 })));
    floor.rotation.x = -Math.PI / 2;
    floor.receiveShadow = true;
    this.scene.add(floor);

    this.buildSlabs();
    this.buildFiles();
    const n = this.model.fibres.length;
    this.cur = new Float32Array(n * 4);
    this.tgt = new Float32Array(n * 4);
    this.delay = new Float32Array(n);
    this.dyeDelay = new Float32Array(n);
    for (let i = 0; i < n; i++) { this.cur[i * 4 + 3] = -1; this.tgt[i * 4 + 3] = -1; }
    this.state = new THREE.DataTexture(this.cur, n, 1, THREE.RGBAFormat, THREE.FloatType);
    this.state.needsUpdate = true;
    const uniforms = {
      uState: { value: this.state },
      uLens: { value: new THREE.Vector3(0, 0, 3.4) },
      uLensOn: { value: 1 },
      uDim: { value: 1 },
      uMode: { value: 0 },
      uTime: { value: 0 },
      uMotion: { value: this.motion ? 1 : 0 },
      uCobalt: { value: new THREE.Color(COLORS.cobalt) },
      uFalseCol: { value: new THREE.Color(COLORS.false) },
      uDye: { value: new THREE.Color(COLORS.orange) },
      uInk: { value: new THREE.Color("#22252d") },
      uBody: { value: new THREE.Color() },
      uRim: { value: new THREE.Color() },
      uHi: { value: new THREE.Color() },
      uBase: { value: 0.28 },
    };
    this.sheath = new THREE.ShaderMaterial({ ...SHEATH, uniforms, transparent: true, depthWrite: false });
    this.core = new THREE.ShaderMaterial({ ...CORE, uniforms });
    const [sheathGeo, coreGeo] = this.buildFibres();
    const coreMesh = new THREE.Mesh(coreGeo, this.core);
    const sheathMesh = new THREE.Mesh(sheathGeo, this.sheath);
    sheathMesh.renderOrder = 2;
    this.scene.add(coreMesh, sheathMesh);

    this.lens = this.buildLens();
    this.scene.add(this.lens);
    this.rings = new THREE.InstancedMesh(new THREE.TorusGeometry(0.2, 0.035, 12, 40), new THREE.MeshPhysicalMaterial({ roughness: 0.2, clearcoat: 1 }), 40);
    this.rings.count = 0;
    this.scene.add(this.rings);

    this.lensTag = document.createElement("div");
    this.lensTag.className = "hud-tag lens";
    this.lensTag.innerHTML = "<span class=\"lt\">Inside the lens</span><b></b><span class=\"lb\"></span>";
    overlay.appendChild(this.lensTag);
    this.fibreTag = document.createElement("div");
    this.fibreTag.className = "hud-tag fibre";
    overlay.appendChild(this.fibreTag);
    this.hoverLabel = document.createElement("div");
    this.hoverLabel.className = "hud-tag hover";
    overlay.appendChild(this.hoverLabel);
    this.buildStageLabels();

    const [x, , z] = this.model.centre;
    this.lensPos.set(x, 0, z);
    this.lensGoal.copy(this.lensPos);
    this.setTheme(document.documentElement.dataset.theme === "dark" ? "dark" : "light");
    this.pose(true);
    this.applySource(true);

    addEventListener("pointermove", this.onMove);
    document.documentElement.addEventListener("pointerleave", this.onLeave);
    canvas.addEventListener("click", this.onClick);
    addEventListener("resize", this.resize);
    document.addEventListener("visibilitychange", this.onVis);
    this.resize();
    this.loop();
  }

  // ------------------------------------------------------------------------------------------------ build

  private buildSlabs() {
    const mats = this.mats;
    const portGeo = new THREE.CylinderGeometry(0.045, 0.045, 0.03, 12);
    const total = [...this.model.slabs.values()].reduce((a, s) => a + s.cols.length, 0);
    const ports = new THREE.InstancedMesh(portGeo, (this.portMat = new THREE.MeshPhysicalMaterial({ color: "#7d8594", roughness: 0.3, metalness: 0.6 })), total);
    const m = new THREE.Matrix4();
    let k = 0;
    for (const s of this.model.slabs.values()) {
      if (!mats.has(s.schema)) mats.set(s.schema, new THREE.MeshPhysicalMaterial(SCHEMA[s.schema] ?? SCHEMA.raw));
      const geo = new RoundedBoxGeometry(s.w, s.h, s.d, 5, Math.min(0.16, s.h * 0.4));
      const mesh = new THREE.Mesh(geo, mats.get(s.schema)!);
      mesh.position.set(s.x, s.h / 2, s.z);
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      mesh.userData.id = s.id;
      this.slabMeshes.push(mesh);
      this.scene.add(mesh);
      s.cols.forEach((c) => {
        for (const side of ["in", "out"] as const) {
          const p = this.model.port(`${s.id}.${c}`, side)!;
          if (side === "in" && k < total) { m.makeTranslation(p[0], p[1] + 0.012, p[2]); ports.setMatrixAt(k++, m); }
        }
      });
    }
    ports.count = k;
    this.scene.add(ports);
  }

  private buildFiles() {
    const glass = new THREE.MeshPhysicalMaterial({ color: "#ffffff", transmission: 1, thickness: 0.8, roughness: 0.12, ior: 1.4, clearcoat: 1 });
    const lineMat = (this.lineMat = new THREE.LineDashedMaterial({ color: "#9aa2b0", dashSize: 0.25, gapSize: 0.18 }));
    for (const f of this.model.files) {
      const box = new THREE.Mesh(new RoundedBoxGeometry(1.1, 0.7, 1.5, 4, 0.12), glass);
      box.position.set(f.x, 0.35, f.z);
      box.castShadow = true;
      this.scene.add(box);
      for (const t of f.feeds) {
        const s = this.model.slabs.get(t);
        if (!s) continue;
        const g = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(f.x + 0.55, 0.05, f.z), new THREE.Vector3(s.x - s.w / 2, 0.05, s.z)]);
        const line = new THREE.Line(g, lineMat);
        line.computeLineDistances();
        this.scene.add(line);
      }
    }
  }

  private buildFibres(): [THREE.BufferGeometry, THREE.BufferGeometry] {
    const sheaths: THREE.BufferGeometry[] = [];
    const cores: THREE.BufferGeometry[] = [];
    this.mid = new Float32Array(this.model.fibres.length * 2);
    this.fpts = new Float32Array(this.model.fibres.length * 33);
    for (const f of this.model.fibres) {
      const a = this.model.port(f.src, "out")!, b = this.model.port(f.dst, "in")!;
      const A = new THREE.Vector3(...a), B = new THREE.Vector3(...b);
      const dx = B.x - A.x;
      const span = A.distanceTo(B);
      const lift = 0.7 + span * 0.16 + ((f.i * 37) % 11) * 0.03;
      const reach = Math.max(1.2, Math.abs(dx) * 0.38);
      const curve = new THREE.CubicBezierCurve3(A, new THREE.Vector3(A.x + reach * 0.5, A.y + lift, A.z), new THREE.Vector3(B.x - reach * 0.5, B.y + lift, B.z), B);
      const seg = Math.max(24, Math.round(span * 4));
      curve.getPoints(10).forEach((q, j) => { this.fpts.set([q.x, q.y, q.z], f.i * 33 + j * 3); });
      const mp = curve.getPoint(0.5);
      this.mid[f.i * 2] = mp.x;
      this.mid[f.i * 2 + 1] = mp.z;
      for (const [list, radius, radial] of [[sheaths, 0.085, 10], [cores, 0.04, 8]] as const) {
        const g = new THREE.TubeGeometry(curve, seg, radius, radial, false);
        const nv = g.attributes.position.count;
        const uv = g.attributes.uv;
        const aT = new Float32Array(nv), aId = new Float32Array(nv), aFalse = new Float32Array(nv), aInd = new Float32Array(nv);
        for (let v = 0; v < nv; v++) { aT[v] = uv.getX(v); aId[v] = f.i; aFalse[v] = f.truth ? 0 : 1; aInd[v] = f.indirect ? 1 : 0; }
        g.setAttribute("aT", new THREE.BufferAttribute(aT, 1));
        g.setAttribute("aId", new THREE.BufferAttribute(aId, 1));
        g.setAttribute("aFalse", new THREE.BufferAttribute(aFalse, 1));
        g.setAttribute("aInd", new THREE.BufferAttribute(aInd, 1));
        g.deleteAttribute("uv");
        list.push(g);
      }
    }
    return [mergeGeometries(sheaths)!, mergeGeometries(cores)!];
  }

  private buildLens() {
    const R = 3.4;
    const g = new THREE.Group();
    const glass = new THREE.Mesh(
      new THREE.SphereGeometry(1, 72, 36),
      new THREE.MeshPhysicalMaterial({
        color: "#ffffff", transmission: 1, thickness: 0.9, roughness: 0.03, ior: 1.5, clearcoat: 1,
        iridescence: 1, iridescenceIOR: 1.3, iridescenceThicknessRange: [180, 820], envMapIntensity: 1.3,
        attenuationColor: new THREE.Color("#dfe4ff"), attenuationDistance: 4,
      }),
    );
    glass.scale.set(R, 0.16 * R, R);
    glass.position.y = 4.6;
    glass.castShadow = true;
    const rim = new THREE.Mesh(new THREE.TorusGeometry(R, 0.05, 16, 120), new THREE.MeshPhysicalMaterial({ color: "#d8dbe2", metalness: 1, roughness: 0.12 }));
    rim.rotation.x = Math.PI / 2;
    rim.position.y = 4.6;
    const ring = new THREE.Mesh(new THREE.RingGeometry(R - 0.06, R, 128), new THREE.MeshBasicMaterial({ color: this.pingColor, transparent: true, opacity: 0.55 }));
    ring.rotation.x = -Math.PI / 2;
    ring.position.y = 0.015;
    const beam = new THREE.Mesh(
      new THREE.CylinderGeometry(R, R, 4.6, 96, 1, true),
      new THREE.ShaderMaterial({ ...BEAM, uniforms: { uCol: { value: this.beamCol }, uOpacity: { value: 1 } }, transparent: true, depthWrite: false, side: THREE.DoubleSide }),
    );
    beam.position.y = 2.3;
    (beam.material as THREE.ShaderMaterial).uniforms.uOpacity.value = 0.45;
    g.add(glass, rim, ring, beam);
    return g;
  }

  private buildStageLabels() {
    const rows = this.d.estate.row_counts;
    const names: Record<string, string> = { raw: "Raw", pii: "PII (synthetic)", stg: "Staging", mart: "Marts", ops: "Ops" };
    for (const st of this.model.stages) {
      const tables = [...this.model.slabs.values()].filter((s) => s.depth === st.depth);
      const total = tables.reduce((a, s) => a + (rows[s.id] ?? 0), 0);
      const el = document.createElement("div");
      el.className = "hud-tag zone";
      el.innerHTML = `<b></b><span></span>`;
      el.querySelector("b")!.textContent = st.schemas.map((s) => names[s] ?? s).join(" · ");
      el.querySelector("span")!.textContent = `${tables.length} table${tables.length > 1 ? "s" : ""}${total ? ` · ${total.toLocaleString("en")} rows` : ""}`;
      this.overlay.appendChild(el);
      this.labels.push({ el, at: new THREE.Vector3(st.x, 0, st.zMax + 1.3), show: (c) => c === "estate" || c === "registration" });
    }
    const f = this.model.files[0];
    if (f) {
      const el = document.createElement("div");
      el.className = "hud-tag zone";
      el.innerHTML = `<b>Source files</b><span>${this.model.files.length} Olist CSVs</span>`;
      this.overlay.appendChild(el);
      const zMax = Math.max(...this.model.files.map((x) => x.z));
      this.labels.push({ el, at: new THREE.Vector3(f.x, 0, zMax + 1.6), show: (c) => c === "estate" });
    }
  }

  // ------------------------------------------------------------------------------------------------ state

  setChapter(c: Chapter) {
    if (c === this.chapter) return;
    const was = this.chapter;
    this.chapter = c;
    if (c === "cover") { this.lensWanted = true; this.source = "extracted-ol"; }
    else if (c !== "registration") this.lensWanted = false;
    if (c !== "xray" && c !== "facts") this.focus = null;
    if (c === "estate") this.replay();
    else this.replayT = -1;
    if (c !== "blast") this.pii = null;
    this.applySource(was === "estate" || was === "blast" || c === "registration");
    this.pose(false);
  }

  /** Stop drawing while something opaque covers the whole stage. */
  setPaused(p: boolean) {
    if (p === this.paused) return;
    this.paused = p;
    if (!p) this.clock.getDelta();
  }

  /** Each capture source has its own identity colour, shared with the page: OpenLineage cyan, Parsed SQL cobalt. */
  private themeName: Theme = "light";
  /** Colours come from the page's design tokens when it sets them, so one palette drives page and scene. */
  private tok(name: string, fallback: string) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;
  }
  private srcColor() {
    const T = THEMES[this.themeName];
    return this.source === "extracted-ol" ? this.tok("--ol", this.themeName === "dark" ? "#3fd8f3" : "#0a93bd") : this.tok("--sql", T.cobalt);
  }
  private paintSource() {
    const c = this.srcColor();
    this.sheath.uniforms.uCobalt.value.set(c);
    this.core.uniforms.uCobalt.value.set(c);
  }

  setTheme(t: Theme) {
    this.themeName = t;
    const T = THEMES[t];
    const bg = new THREE.Color(this.tok("--scene-fog", T.bg));
    const sql = this.tok("--sql", T.cobalt);
    // dark draws over the page's own gradient; fog fades slabs into its average tone
    this.scene.background = t === "dark" ? null : bg;
    this.renderer.setClearColor(bg, t === "dark" ? 0 : 1);
    (this.scene.fog as THREE.Fog).color = bg;
    this.pingColor.set(sql);
    this.beamCol.set(sql);
    for (const p of this.pings) (p.mesh.material as THREE.MeshBasicMaterial).color.set(sql);
    this.floorMat.color.set(T.shadow[0]);
    this.floorMat.opacity = T.shadow[1];
    this.hemi.intensity = T.hemi;
    this.scene.environmentIntensity = T.env;
    this.renderer.toneMappingExposure = T.exposure;
    this.mats.get("mart")?.color.set(this.tok("--scene-mart", T.mart));
    this.portMat.color.set(T.port);
    this.lineMat?.color.set(this.tok("--scene-line", T.line));
    const u = this.sheath.uniforms;
    const rgb = (name: string, f: readonly [number, number, number]) => { const v = this.tok(name, ""); return v ? new THREE.Color(v) : new THREE.Color().setRGB(...f); };
    u.uBody.value.copy(rgb("--glass-body", T.body));
    u.uRim.value.copy(rgb("--glass-rim", T.rim));
    u.uHi.value.copy(rgb("--glass-hi", T.hi));
    u.uBase.value = T.base;
    u.uInk.value.set(T.ink);
    u.uCobalt.value.set(sql);
    this.paintSource();
  }

  /** Open a table in the inspector: the camera frames it and its fibres light up, in any chapter. */
  setInspect(id: string | null) {
    this.inspect = id && this.model.slabs.has(id) ? id : null;
    this.applySource(false);
    this.pose(false);
  }

  setSource(s: Source) { this.source = s; this.paintSource(); this.applySource(false); }
  setLens(on: boolean) { this.lensWanted = on; }
  get lensEnabled() { return this.lensWanted; }

  setFocus(id: string | null) {
    this.focus = id && this.model.slabs.has(id) ? id : id ? this.dsOf(id) : null;
    this.applySource(false);
    this.pose(false);
  }

  setPII(p: Omit<PIIState, "carries"> & { carries: string[] } | null) {
    if (!p) { this.pii = null; this.applySource(true); return; }
    this.pii = { ...p, carries: new Set(p.carries) };
    const n = this.model.fibres.length;
    // hop distance from the seed column, through truth edges whose transformation carries the value
    const adj = new Map<string, Fibre[]>();
    for (const f of this.model.fibres) if (f.truth && !f.indirect && this.pii.carries.has(f.type ?? "")) adj.set(f.src, [...(adj.get(f.src) ?? []), f]);
    const hop = new Map<string, number>([[p.seed, 0]]);
    const q = [p.seed];
    for (let i = 0; i < n * 4; i += 4) { this.tgt[i + 3] = -1; this.cur[i + 3] = -1; }
    while (q.length) {
      const u = q.shift()!;
      for (const f of adj.get(u) ?? []) {
        this.tgt[f.i * 4 + 3] = 1;
        this.cur[f.i * 4 + 3] = 0;
        this.dyeDelay[f.i] = 0.35 + hop.get(u)! * 0.75;
        this.tgt[f.i * 4 + 2] = p.known.has(f.key) ? 1 : 0;
        this.cur[f.i * 4 + 2] = this.tgt[f.i * 4 + 2];
        if (!hop.has(f.dst)) { hop.set(f.dst, hop.get(u)! + 1); q.push(f.dst); }
      }
    }
    for (const f of this.model.fibres) {
      this.tgt[f.i * 4] = f.truth ? (this.tgt[f.i * 4 + 3] > 0 ? 1 : 0.35) : 0;
      if (this.tgt[f.i * 4 + 3] < 0) this.tgt[f.i * 4 + 2] = 0;
    }
    this.ringInfo = [...p.targets.map((t) => ({ q: t, guarded: p.guarded.has(t) })), { q: p.seed, guarded: true }];
    this.focus = null;
    this.pose(false);
  }

  replay() {
    const spans = this.d.estate.run.spans.filter((s) => s.start && s.end);
    if (!spans.length) return;
    const t0 = Math.min(...spans.map((s) => Date.parse(s.start!)));
    const span = Math.max(1, Math.max(...spans.map((s) => Date.parse(s.end!))) - t0);
    const TOTAL = 11; // seconds of replay; square-root time so seconds-long tasks are not lost beside the human approval wait
    const at = (ms: number) => Math.sqrt(Math.max(0, ms - t0) / span) * TOTAL;
    const tasks = this.d.estate.tasks;
    const plan = spans.map((s, i) => ({ t0: at(Date.parse(s.start!)), t1: Math.max(at(Date.parse(s.end!)), at(Date.parse(s.start!)) + 0.35), task: s.task, i }));
    const start: number[] = [], dur: number[] = [];
    for (const f of this.model.fibres) {
      let best: { t0: number; t1: number } | null = null;
      spans.forEach((s, i) => {
        const t = tasks.find((x) => s.task === x.id || s.task.startsWith(x.id + "."));
        if (t && t.outputs.includes(f.dstDs) && (!best || plan[i].t0 < best.t0)) best = plan[i];
      });
      const b = best as { t0: number; t1: number } | null;
      start[f.i] = b ? b.t0 : TOTAL;
      dur[f.i] = b ? Math.max(0.6, b.t1 - b.t0) : 0.8;
    }
    this.replayPlan = { start, dur, spans: plan, total: TOTAL + 0.8 };
    this.replayPrev = -1;
    this.events.stream?.(null);
    this.replayT = this.motion ? 0 : this.replayPlan.total;
    this.replayHold = false;
  }

  /** Events whose replay time was crossed since the last frame (forward only; a rewind clears the stream). */
  private emitStream(p: NonNullable<EstateScene["replayPlan"]>) {
    const now = this.replayT, prev = this.replayPrev;
    this.replayPrev = now;
    if (now < prev - 1e-6) { this.events.stream?.(null); return; }
    if (now === prev) return;
    const spans = this.d.estate.run.spans.filter((s) => s.start && s.end);
    const out: [number, StreamEvent][] = [];
    for (const ps of p.spans) {
      const sp = spans[ps.i];
      const task = this.d.estate.tasks.find((x) => sp.task === x.id || sp.task.startsWith(x.id + "."));
      const named = sp.outputs.map((o) => o.replace(/^estate\./, "")).filter((o) => this.model.slabs.has(o));
      const outputs = named.length ? named : (task?.outputs ?? []).filter((o) => this.model.slabs.has(o));
      if (prev < ps.t0 && ps.t0 <= now) out.push([ps.t0, { type: "START", task: sp.task, at: sp.start!, outputs, state: null }]);
      if (prev < ps.t1 && ps.t1 <= now) out.push([ps.t1, { type: "COMPLETE", task: sp.task, at: sp.end!, outputs, state: sp.state }]);
    }
    out.sort((a, b) => a[0] - b[0]);
    for (const [, ev] of out.slice(-6)) {
      this.events.stream?.(ev);
      if (ev.type === "COMPLETE") for (const o of ev.outputs.slice(0, 4)) this.ping(o);
    }
  }

  /** A ring that spreads from a slab's top face and fades: a table just got written. */
  private ping(id: string) {
    const s = this.model.slabs.get(id);
    if (!s || !this.motion) return;
    let p = this.pings.find((x) => x.t >= 1);
    if (!p) {
      if (this.pings.length >= 10) return;
      const mesh = new THREE.Mesh(new THREE.RingGeometry(0.86, 1, 56), new THREE.MeshBasicMaterial({ color: COLORS.cobalt, transparent: true, depthWrite: false, side: THREE.DoubleSide }));
      mesh.rotation.x = -Math.PI / 2;
      mesh.renderOrder = 5;
      this.scene.add(mesh);
      p = { mesh, t: 1, base: 1 };
      this.pings.push(p);
    }
    p.t = 0;
    p.base = Math.max(s.w, s.d) * 0.62;
    p.mesh.position.set(s.x, s.h + 0.04, s.z);
    p.mesh.visible = true;
  }

  private stepPings(dt: number) {
    for (const p of this.pings) {
      if (p.t >= 1) { p.mesh.visible = false; continue; }
      p.t = Math.min(1, p.t + dt / 1.3);
      const e = 1 - Math.pow(1 - p.t, 3);
      p.mesh.scale.setScalar(p.base * (0.7 + e * 0.9));
      (p.mesh.material as THREE.MeshBasicMaterial).opacity = (1 - p.t) * 0.9;
    }
  }

  /** Hold the replay at a point of the run (0..1), as a scrubber does. */
  scrub(p: number) {
    if (!this.replayPlan) this.replay();
    if (!this.replayPlan) return;
    this.replayT = Math.max(0, Math.min(1, p)) * this.replayPlan.total;
    this.replayHold = true;
  }

  private dsOf(q: string) {
    const i = q.lastIndexOf(".");
    return i > 0 ? q.slice(0, i) : q;
  }

  /** Recompute targets from chapter, source and focus. `refill` restarts the core sweep from empty. */
  private applySource(refill: boolean) {
    if (this.pii && this.chapter === "blast") return;
    const fx = this.inspect ?? this.focus;
    const order = (f: Fibre) => (this.model.slabs.get(f.srcDs)?.depth ?? 0) * 0.18 + ((f.i * 13) % 7) * 0.03;
    for (const f of this.model.fibres) {
      const o = f.i * 4;
      const touches = !fx || f.srcDs === fx || f.dstDs === fx;
      const c = captured(f, this.source);
      this.tgt[o] = (f.truth || c ? 1 : 0) * (touches ? 1 : 0.18);
      this.tgt[o + 1] = c && this.chapter !== "estate" ? 1 : 0;
      this.tgt[o + 2] = fx && touches ? 0.6 : 0;
      this.tgt[o + 3] = -1;
      this.cur[o + 3] = -1;
      if (refill) { this.cur[o + 1] = 0; this.delay[f.i] = order(f); }
      else if (this.tgt[o + 1] > this.cur[o + 1]) this.delay[f.i] = order(f) * 0.6;
    }
    this.ringInfo = [];
  }

  private pose(snap: boolean) {
    const [cx, cy, cz] = this.model.centre;
    const S = this.model.size;
    const C = new THREE.Vector3(cx, cy, cz);
    const aspect = innerWidth / Math.max(1, innerHeight);
    const far = Math.min(2.1, Math.max(1, 1.45 / aspect));
    let pos: THREE.Vector3, tgt: THREE.Vector3;
    const slab = (id: string | null) => (id ? this.model.slabs.get(id) : undefined);
    const ins = slab(this.inspect);
    if (ins) {
      // the inspector covers the right of the screen (the bottom on phones): keep the table left of it
      const phone = innerWidth < 720;
      tgt = new THREE.Vector3(ins.x + (phone ? 0 : 2.4), ins.y, ins.z + (phone ? 4 : 1));
      pos = tgt.clone().add(new THREE.Vector3(-8, 21, 25).multiplyScalar(far));
      this.wantPos.copy(pos);
      this.wantTgt.copy(tgt);
      if (snap || !this.motion) { this.camPos.copy(pos); this.camTgt.copy(tgt); }
      return;
    }
    switch (this.chapter) {
      case "cover":
        tgt = C.clone().add(new THREE.Vector3(-S * 0.16, innerWidth < 720 ? -S * 0.5 : -1.5, S * 0.02));
        pos = tgt.clone().add(new THREE.Vector3(-S * 0.36, S * 0.6, S * 0.92).multiplyScalar(far));
        break;
      case "estate":
        tgt = C.clone().add(new THREE.Vector3(S * 0.04, 0, 0));
        pos = tgt.clone().add(new THREE.Vector3(-S * 0.62, S * 0.3, S * 0.6).multiplyScalar(far));
        break;
      case "registration":
        tgt = C.clone().add(new THREE.Vector3(S * 0.12, 0, S * 0.03));
        pos = tgt.clone().add(new THREE.Vector3(S * 0.05, S * 0.88, S * 0.52).multiplyScalar(far));
        break;
      case "xray":
      case "facts": {
        const s = slab(this.focus);
        if (s) {
          // the slab sits in the left third; the card covers the right
          tgt = new THREE.Vector3(s.x + 4.2, s.y + 0.4, s.z + 1.2);
          pos = tgt.clone().add(new THREE.Vector3(-6, 13, 17).multiplyScalar(far));
        } else {
          tgt = C.clone();
          pos = C.clone().add(new THREE.Vector3(0, S * 0.9, S * 0.7));
        }
        break;
      }
      case "blast": {
        const pts = (this.pii ? [this.pii.seed, ...this.pii.targets] : []).map((q) => this.model.port(q, "in")).filter(Boolean) as [number, number, number][];
        if (pts.length) {
          const m = pts.reduce((a, p) => [a[0] + p[0] / pts.length, 0, a[2] + p[2] / pts.length], [0, 0, 0]);
          tgt = new THREE.Vector3(m[0] + 1, 0.6, m[2]);
          pos = tgt.clone().add(new THREE.Vector3(-S * 0.22, S * 0.42, S * 0.4).multiplyScalar(far));
        } else {
          tgt = C.clone();
          pos = C.clone().add(new THREE.Vector3(0, S * 0.8, S * 0.6));
        }
        break;
      }
      default:
        tgt = C.clone().add(new THREE.Vector3(S * 0.1, 0, 0));
        pos = tgt.clone().add(new THREE.Vector3(S * 0.55, S * 0.75, S * 0.85).multiplyScalar(far));
    }
    this.wantPos.copy(pos);
    this.wantTgt.copy(tgt);
    if (snap || !this.motion) { this.camPos.copy(pos); this.camTgt.copy(tgt); }
  }

  // ------------------------------------------------------------------------------------------------ input

  private onMove = (e: PointerEvent) => {
    if (e.pointerType === "touch" && e.target !== this.canvas) return;
    this.pointer = new THREE.Vector2((e.clientX / innerWidth) * 2 - 1, -(e.clientY / innerHeight) * 2 + 1);
    this.pointerPx.set(e.clientX, e.clientY);
    this.overCanvas = e.target === this.canvas;
  };
  private onLeave = () => { this.pointer = null; this.setHover(null); this.setHoverFibre(-1); };
  private onClick = () => {
    if (this.hovered) this.events.pick?.(this.hovered);
    else if (this.hoverFibre >= 0) this.events.pick?.(this.model.fibres[this.hoverFibre].dstDs);
  };

  /** Nearest visible fibre to the pointer in screen space (cheap: 11 projected points per fibre). */
  private pickFibre() {
    if (!this.pointer || !this.overCanvas || this.hovered || (this.pii && this.chapter === "blast") || this.replayT >= 0) return -1;
    const w = innerWidth, h = innerHeight, v = new THREE.Vector3();
    let best = -1, bd = 12 * 12;
    for (const f of this.model.fibres) {
      const o = f.i * 4;
      if (this.cur[o] < 0.3 || (!f.truth && this.cur[o + 1] < 0.5)) continue;
      for (let j = 0; j < 11; j++) {
        v.fromArray(this.fpts, f.i * 33 + j * 3).project(this.camera);
        const dx = ((v.x + 1) / 2) * w - this.pointerPx.x, dy = ((1 - v.y) / 2) * h - this.pointerPx.y;
        const dd = dx * dx + dy * dy;
        if (dd < bd) { bd = dd; best = f.i; }
      }
    }
    return best;
  }

  private setHoverFibre(i: number) {
    if (i === this.hoverFibre) return;
    const prev = this.hoverFibre;
    this.hoverFibre = i;
    if (prev >= 0) this.tgt[prev * 4 + 2] = 0;
    if (i >= 0) this.tgt[i * 4 + 2] = 1;
    this.canvas.style.cursor = i >= 0 || this.hovered ? "pointer" : "";
    if (i < 0) { this.fibreTag.style.opacity = "0"; return; }
    const f = this.model.fibres[i];
    const name = this.source === "extracted-ol" ? "OpenLineage" : this.source === "parsed-sql" ? "Parsed SQL" : "the catalog";
    const c = captured(f, this.source);
    const [verdict, cls] = !f.truth ? [`not a real flow: ${name} invented it`, "bad"] : c ? [`recorded by ${name}`, "ok"] : [`missed by ${name}`, "miss"];
    this.fibreTag.className = `hud-tag fibre ${cls}`;
    this.fibreTag.innerHTML = "<b></b><span class=\"arrow\"></span><span class=\"meta\"></span><em></em>";
    this.fibreTag.querySelector("b")!.textContent = f.src;
    this.fibreTag.querySelector(".arrow")!.textContent = `→ ${f.dst}`;
    this.fibreTag.querySelector(".meta")!.textContent = `${f.indirect ? "filter or group-by (indirect)" : f.type ?? "flow"}`;
    this.fibreTag.querySelector("em")!.textContent = verdict;
  }
  private onVis = () => { this.visible = document.visibilityState === "visible"; };

  private setHover(id: string | null) {
    if (id === this.hovered) return;
    this.hovered = id;
    this.canvas.style.cursor = id ? "pointer" : "";
    this.events.hover?.(id);
    if (!this.pii && this.chapter !== "estate") {
      for (const f of this.model.fibres) {
        const touch = id && (f.srcDs === id || f.dstDs === id);
        const fx = this.inspect ?? this.focus;
        this.tgt[f.i * 4 + 2] = touch ? 0.9 : fx && (f.srcDs === fx || f.dstDs === fx) ? 0.6 : 0;
      }
      if (this.hoverFibre >= 0) this.tgt[this.hoverFibre * 4 + 2] = 1;
    }
  }

  resize = () => {
    const w = innerWidth, h = innerHeight;
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
    this.camera.fov = w < 720 ? 38 : 30;
    this.camera.updateProjectionMatrix();
    this.pose(false);
  };

  // ------------------------------------------------------------------------------------------------ frame

  private loop = () => {
    if (this.disposed) return;
    this.raf = requestAnimationFrame(this.loop);
    if (!this.visible || this.paused) return;
    const raw = this.clock.getDelta();
    const dt = Math.min(0.05, raw);
    this.adapt(raw);
    this.time += dt;
    this.step(dt);
    this.renderer.render(this.scene, this.camera);
    this.placeLabels();
  };

  private adapt(raw: number) {
    if (raw > 0.25 || this.dpr <= 1) return; // ignore stalls (tab switches) and stop at 1x
    const p = this.perf;
    p.frames++; p.sum += raw;
    if (p.frames < 90) return;
    if (p.sum / p.frames > 1 / 40) {
      this.dpr = Math.max(1, this.dpr - 0.4);
      this.renderer.setPixelRatio(this.dpr);
      this.resize();
    }
    p.frames = 0; p.sum = 0;
  }

  private step(dt: number) {
    const n = this.model.fibres.length;
    this.stepPings(dt);
    // replay drives the core fill directly
    if (this.replayT >= 0 && this.replayPlan) {
      const p = this.replayPlan;
      if (this.replayT < p.total && !this.replayHold) this.replayT += dt;
      for (let i = 0; i < n; i++) this.cur[i * 4 + 1] = Math.min(1, Math.max(0, (this.replayT - p.start[i]) / p.dur[i]));
      const active = p.spans.filter((s) => this.replayT >= s.t0 && this.replayT <= s.t1).pop();
      this.emitStream(p);
      this.events.replay?.(Math.min(1, this.replayT / p.total), active?.task ?? null);
      this.core.uniforms.uMode.value = 1;
    } else {
      this.core.uniforms.uMode.value = this.pii ? 2 : 0;
    }
    for (let i = 0; i < n; i++) {
      const o = i * 4;
      this.cur[o] = damp(this.cur[o], this.tgt[o], 5, dt);
      this.cur[o + 2] = damp(this.cur[o + 2], this.tgt[o + 2], 9, dt);
      if (this.replayT < 0) {
        if (this.delay[i] > 0) this.delay[i] -= dt;
        else {
          const g = this.tgt[o + 1];
          const sp = (this.motion ? 1.25 : 100) * dt;
          this.cur[o + 1] = g > this.cur[o + 1] ? Math.min(g, this.cur[o + 1] + sp) : Math.max(g, this.cur[o + 1] - sp * 1.6);
        }
      }
      if (this.tgt[o + 3] >= 0) {
        if (this.dyeDelay[i] > 0 && this.motion) this.dyeDelay[i] -= dt;
        else this.cur[o + 3] = Math.min(1, this.cur[o + 3] + (this.motion ? 1.1 : 100) * dt);
      }
    }
    this.state.needsUpdate = true;
    const u = this.core.uniforms;
    u.uTime.value = this.time;
    u.uMode.value = this.core.uniforms.uMode.value;

    // camera: eased flight plus a little parallax and, on the cover, a slow drift
    const par = this.pointer && this.motion ? this.pointer : new THREE.Vector2();
    const drift = this.chapter === "cover" && this.motion ? Math.sin(this.time * 0.12) * this.model.size * 0.04 : 0;
    const want = this.wantPos.clone().add(new THREE.Vector3(par.x * 0.9 + drift, par.y * 0.5, 0));
    const k = this.motion ? 2.1 : 50;
    this.camPos.set(damp(this.camPos.x, want.x, k, dt), damp(this.camPos.y, want.y, k, dt), damp(this.camPos.z, want.z, k, dt));
    this.camTgt.set(damp(this.camTgt.x, this.wantTgt.x, k, dt), damp(this.camTgt.y, this.wantTgt.y, k, dt), damp(this.camTgt.z, this.wantTgt.z, k, dt));
    this.camera.position.copy(this.camPos);
    this.camera.lookAt(this.camTgt);

    // pointer: lens target on the fibre plane, and slab hover
    let onPlane: THREE.Vector3 | null = null;
    if (this.pointer) {
      this.ray.setFromCamera(this.pointer, this.camera);
      const hit = this.overCanvas ? this.ray.intersectObjects(this.slabMeshes, false)[0] : undefined;
      this.setHover(hit ? (hit.object.userData.id as string) : null);
      if (this.pickTick++ % 3 === 0) this.setHoverFibre(this.pickFibre());
      onPlane = new THREE.Vector3();
      if (!this.ray.ray.intersectPlane(new THREE.Plane(new THREE.Vector3(0, 1, 0), -1.2), onPlane)) onPlane = null;
    }
    const [cx, , cz] = this.model.centre;
    const S = this.model.size;
    if (onPlane) this.lensGoal.set(onPlane.x, 0, onPlane.z);
    else if (this.motion) this.lensGoal.set(cx + Math.sin(this.time * 0.23) * S * 0.28, 0, cz + Math.sin(this.time * 0.31) * S * 0.18);
    this.lensPos.x = damp(this.lensPos.x, this.lensGoal.x, 6, dt);
    this.lensPos.z = damp(this.lensPos.z, this.lensGoal.z, 6, dt);
    this.lensOn = damp(this.lensOn, this.lensWanted && !this.inspect ? 1 : 0, 6, dt);
    this.lens.position.set(this.lensPos.x, 0, this.lensPos.z);
    this.lens.scale.setScalar(Math.max(0.001, this.lensOn));
    this.lens.visible = this.lensOn > 0.01;
    this.sheath.uniforms.uLens.value.set(this.lensPos.x, this.lensPos.z, 3.4 * this.lensOn);
    this.sheath.uniforms.uLensOn.value = this.lensOn;
    this.dim = damp(this.dim, ["scoreboard", "agents", "interrogation", "survey", "method"].includes(this.chapter) ? 0.55 : 1, 3, dt);
    this.sheath.uniforms.uDim.value = this.dim;

    // guard rings around the columns personal data reaches
    const m = new THREE.Matrix4();
    const q = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(1, 0, 0), Math.PI / 2);
    this.rings.count = this.ringInfo.length;
    this.ringInfo.forEach((r, i) => {
      const p = this.model.port(r.q, "in");
      if (!p) return;
      const s = r.guarded ? 1 : 1 + 0.25 * Math.sin(this.time * 6) * (this.motion ? 1 : 0);
      m.compose(new THREE.Vector3(p[0], p[1] + 0.06, p[2]), q, new THREE.Vector3(s, s, s));
      this.rings.setMatrixAt(i, m);
      this.rings.setColorAt(i, r.guarded ? this.pingColor : this.dyeColor);
    });
    this.rings.instanceMatrix.needsUpdate = true;
    if (this.rings.instanceColor) this.rings.instanceColor.needsUpdate = true;
  }

  /** What the lens covers: true direct flows whose midpoint is under it, and how many the current source recorded. */
  private lensCount() {
    const r = 3.4 * this.lensOn;
    let n = 0, k = 0;
    for (const f of this.model.fibres) {
      if (!f.truth || f.indirect) continue;
      const dx = this.mid[f.i * 2] - this.lensPos.x, dz = this.mid[f.i * 2 + 1] - this.lensPos.z;
      if (dx * dx + dz * dz > r * r) continue;
      n++;
      if (captured(f, this.source)) k++;
    }
    return [n, k];
  }

  private placeLabels() {
    const w = innerWidth, h = innerHeight;
    const v = new THREE.Vector3();
    const lensShown = this.lensOn > 0.6 && (this.chapter === "cover" || this.chapter === "registration") && w >= 720;
    if (!lensShown) this.lensTag.style.opacity = "0";
    if (lensShown) {
      v.set(this.lensPos.x + 3.4, 4.6, this.lensPos.z).project(this.camera);
      const ty = ((1 - v.y) / 2) * h;
      const tx = Math.min(((v.x + 1) / 2) * w + 14, w - (this.lensTag.offsetWidth || 220) - 16);
      this.lensTag.style.transform = `translate(${tx}px, ${ty}px)`;
      if (this.lensTick % 6 === 0) {
        // hide rather than sit under the page's own cards and figures
        const tw = this.lensTag.offsetWidth || 220, th = this.lensTag.offsetHeight || 56;
        const hit = [...document.querySelectorAll<HTMLElement>(".cover .figs .fig, .chapter .stick, .nav")].some((el) => {
          const r = el.getBoundingClientRect();
          return r.width > 0 && tx < r.right + 8 && tx + tw > r.left - 8 && ty - th / 2 < r.bottom + 8 && ty + th / 2 > r.top - 8;
        });
        this.lensTag.style.opacity = hit ? "0" : "1";
      }
      if (this.lensTick++ % 6 === 0) {
        const [n, k] = this.lensCount();
        const name = this.source === "extracted-ol" ? "OpenLineage" : this.source === "parsed-sql" ? "Parsed SQL" : "no catalog";
        this.lensTag.querySelector("b")!.textContent = n ? `${k} of ${n} flows known` : "no column flows here";
        this.lensTag.querySelector(".lb")!.textContent = n ? `to ${name} · ${n - k} invisible` : "move it over the fibres";
        this.lensTag.classList.toggle("blind", n > 0 && k === 0);
      }
    }
    for (const l of this.labels) {
      const show = l.show(this.chapter);
      v.copy(l.at).project(this.camera);
      const on = show && v.z < 1 && Math.abs(v.x) < 1.05 && Math.abs(v.y) < 1.05;
      l.el.style.opacity = on ? "1" : "0";
      if (on) l.el.style.transform = `translate(${((v.x + 1) / 2) * w}px, ${((1 - v.y) / 2) * h}px)`;
    }
    if (this.hoverFibre >= 0) {
      this.fibreTag.style.opacity = "1";
      this.fibreTag.style.transform = `translate(${Math.min(this.pointerPx.x + 16, w - 340)}px, ${this.pointerPx.y + 18}px)`;
    }
    const s = this.hovered ? this.model.slabs.get(this.hovered) : null;
    if (s) {
      v.set(s.x, s.y + 0.3, s.z - s.d / 2).project(this.camera);
      this.hoverLabel.style.opacity = "1";
      this.hoverLabel.style.transform = `translate(${((v.x + 1) / 2) * w}px, ${((1 - v.y) / 2) * h}px)`;
      const rows = this.d.estate.row_counts[s.id];
      if (this.hoverLabel.dataset.id !== s.id) {
        this.hoverLabel.dataset.id = s.id;
        this.hoverLabel.innerHTML = "<b></b><span></span><em>Click to inspect</em>";
        this.hoverLabel.querySelector("b")!.textContent = s.id;
        this.hoverLabel.querySelector("span")!.textContent = `${s.cols.length} columns${rows != null ? ` · ${rows.toLocaleString("en")} rows` : ""}`;
      }
    } else this.hoverLabel.style.opacity = "0";
  }

  dispose() {
    this.disposed = true;
    cancelAnimationFrame(this.raf);
    removeEventListener("pointermove", this.onMove);
    document.documentElement.removeEventListener("pointerleave", this.onLeave);
    this.canvas.removeEventListener("click", this.onClick);
    removeEventListener("resize", this.resize);
    document.removeEventListener("visibilitychange", this.onVis);
    this.renderer.dispose();
    this.overlay.innerHTML = "";
  }
}

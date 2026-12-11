import { useEffect, useRef, useState, type ReactNode } from "react";
import type { All } from "../data";
import type { EstateScene } from "../three/scene";
import { bus, SceneCtx } from "./ui";

/** Fixed full-screen WebGL stage behind the page, with its HUD layer. Children get the scene through context. */
export function Stage({ d, children }: { d: All; children: ReactNode }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const hud = useRef<HTMLDivElement>(null);
  const [scene, setScene] = useState<EstateScene | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!canvas.current || !hud.current) return;
    // three.js loads as its own chunk, so the words on the page paint before the 3D arrives
    let s: EstateScene | null = null, gone = false;
    import("../three/scene").then(({ EstateScene }) => {
      if (gone || !canvas.current || !hud.current) return;
      try {
        s = new EstateScene(canvas.current, hud.current, d, {
          pick: (id) => bus.emit("pick", id),
          replay: (p, task) => bus.emit("replay", p, task),
          stream: (ev) => bus.emit("stream", ev),
        });
      } catch (err) {
        console.error(err);
        setFailed(true);
        return;
      }
      if (import.meta.env.DEV) (window as unknown as { __scene: EstateScene }).__scene = s;
      setScene(s);
    }, (err) => { console.error(err); setFailed(true); });
    return () => { gone = true; s?.dispose(); };
  }, [d]);
  return (
    <SceneCtx.Provider value={scene}>
      <div className="stage" aria-hidden>
        <canvas ref={canvas} />
      </div>
      <div className="hud" ref={hud} aria-hidden />
      {failed && (
        <div className="nogl poster">
          <img src="./og.jpg" alt="The Estate in 3D: tables as glossy slabs, column flows as glass fibres, the few the catalog recorded lit in cobalt." />
          <p>This browser could not start WebGL, so this is a still of the 3D Estate. Every number, search and inspector below still works.</p>
        </div>
      )}
      {children}
    </SceneCtx.Provider>
  );
}

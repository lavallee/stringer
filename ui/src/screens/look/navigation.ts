// Pan and zoom for the maps in "This figure", shared by every map on the page so they move
// together. Drag to pan, wheel or pinch
// to zoom, double-click to zoom in (shift to zoom out), arrows / + / - / Home from the keyboard.
// The camera is kept in the address (`zoom`, `cx`, `cy`) without adding history entries.
import { useLayoutEffect, useRef } from "react";

type Point = { x: number; y: number };
export type Camera = Point & { zoom: number };

const clamp = (n: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, n));

export function bounded(x: number, y: number, scale: number): Camera {
  const zoom = clamp(scale, 1, 16);
  const edge = 0.5 / zoom;
  return { zoom, x: clamp(x, edge, 1 - edge), y: clamp(y, edge, 1 - edge) };
}

/** The viewBox a camera shows of a width × height frame. */
export function viewBox(camera: Camera, width: number, height: number): string {
  const { zoom, x, y } = camera;
  return [(x - 0.5 / zoom) * width, (y - 0.5 / zoom) * height, width / zoom, height / zoom].join(" ");
}

export type Navigation = ReturnType<typeof mapNavigation>;

/** `save(camera)` writes the camera where it is kept (the address); `restore` reads it back. */
export function mapNavigation(width: number, height: number, save: (camera: Camera) => void = () => {}) {
  const nodes = new Set<SVGSVGElement>();
  let camera = bounded(0.5, 0.5, 1);
  const paint = () => {
    const box = viewBox(camera, width, height);
    for (const node of nodes) node.setAttribute("viewBox", box);
  };
  return {
    get camera() {
      return camera;
    },
    width,
    height,
    move(x: number, y: number, zoom: number) {
      camera = bounded(x, y, zoom);
      paint();
    },
    restore(q: URLSearchParams) {
      const read = (k: string, d: number) => {
        const n = q.get(k);
        return n?.trim() && Number.isFinite(+n) ? +n : d;
      };
      camera = bounded(read("cx", 0.5), read("cy", 0.5), read("zoom", 1));
      paint();
    },
    save() {
      save(camera);
    },
    attach(node: SVGSVGElement) {
      nodes.add(node);
      paint();
      return () => {
        nodes.delete(node);
      };
    },
  };
}

export function useMapGestures(map: Navigation) {
  const ref = useRef<SVGSVGElement>(null);
  useLayoutEffect(() => {
    const svg = ref.current!;
    const detach = map.attach(svg);
    const points = new Map<number, Point>();
    let start: Point = { x: 0, y: 0 };
    let dragged = false;
    const pos = (e: PointerEvent | MouseEvent): Point => ({ x: e.clientX, y: e.clientY });
    const midpoint = (a: Point, b: Point) => ({ x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 });
    const distance = (a: Point, b: Point) => Math.hypot(a.x - b.x, a.y - b.y);
    function transform(from: Point, to: Point, factor: number) {
      const { x, y, zoom } = map.camera;
      const rect = svg.getBoundingClientRect();
      const pixels = Math.min(rect.width / map.width, rect.height / map.height);
      if (!pixels) return;
      const scale = clamp(zoom * factor, 1, 16);
      const mx = rect.left + rect.width / 2;
      const my = rect.top + rect.height / 2;
      map.move(x + ((from.x - mx) / zoom - (to.x - mx) / scale) / (pixels * map.width), y + ((from.y - my) / zoom - (to.y - my) / scale) / (pixels * map.height), scale);
    }
    function down(e: PointerEvent) {
      if (e.button !== 0 || points.size >= 2) return;
      if (!points.size) {
        start = pos(e);
        dragged = false;
      } else dragged = true;
      points.set(e.pointerId, pos(e));
      // Capture on the hit polygon so a tap keeps its original click target.
      (e.target as Element).setPointerCapture(e.pointerId);
    }
    function move(e: PointerEvent) {
      const prev = points.get(e.pointerId);
      if (!prev) return;
      const next = pos(e);
      if (!dragged && distance(start, next) < 4) return;
      dragged = true;
      points.set(e.pointerId, next);
      const peer = [...points].find(([id]) => id !== e.pointerId)?.[1];
      if (peer) {
        const before = distance(prev, peer);
        if (before > 0) transform(midpoint(prev, peer), midpoint(next, peer), distance(next, peer) / before);
      } else transform(prev, next, 1);
    }
    function end(e: PointerEvent) {
      if (points.delete(e.pointerId) && !points.size && dragged) map.save();
    }
    function click(e: MouseEvent) {
      if (dragged) {
        e.stopPropagation();
        e.preventDefault();
      }
    }
    let timer: ReturnType<typeof setTimeout> | undefined;
    function scheduleSave() {
      if (timer !== undefined) clearTimeout(timer);
      timer = setTimeout(() => map.save(), 150);
    }
    function wheel(e: WheelEvent) {
      e.preventDefault();
      const unit = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? svg.clientHeight : 1;
      transform(pos(e), pos(e), Math.exp(clamp(-e.deltaY * unit * (e.ctrlKey ? 0.012 : 0.0025), -2, 2)));
      scheduleSave();
    }
    function doubleClick(e: MouseEvent) {
      transform(pos(e), pos(e), e.shiftKey ? 0.5 : 2);
      map.save();
    }
    function key(e: KeyboardEvent) {
      const { x, y, zoom } = map.camera;
      const step = 0.2 / zoom;
      switch (e.key) {
        case "ArrowLeft":
          map.move(x - step, y, zoom);
          break;
        case "ArrowRight":
          map.move(x + step, y, zoom);
          break;
        case "ArrowUp":
          map.move(x, y - step, zoom);
          break;
        case "ArrowDown":
          map.move(x, y + step, zoom);
          break;
        case "+":
        case "=":
          map.move(x, y, zoom * 2);
          break;
        case "-":
          map.move(x, y, zoom / 2);
          break;
        case "Home":
          map.move(0.5, 0.5, 1);
          break;
        default:
          return;
      }
      e.preventDefault();
      e.stopPropagation();
      map.save();
    }
    const events = new AbortController();
    const options = { signal: events.signal };
    svg.addEventListener("pointerdown", down, options);
    svg.addEventListener("pointermove", move, options);
    for (const event of ["pointerup", "pointercancel", "lostpointercapture"] as const) svg.addEventListener(event, end, options);
    svg.addEventListener("click", click, { ...options, capture: true });
    svg.addEventListener("dblclick", doubleClick, options);
    svg.addEventListener("wheel", wheel, { ...options, passive: false });
    svg.addEventListener("keydown", key, options);
    return () => {
      clearTimeout(timer);
      events.abort();
      detach();
    };
  }, [map]);
  return ref;
}

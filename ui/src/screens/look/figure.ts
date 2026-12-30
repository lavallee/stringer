// A figure in the notebook's explorer format (`analysis/figures/<id>/figure.json` and its parts),
// read through the notebook's page read and checked before it is drawn. `checkFigure` and `checkAreas` are pure so they are tested.
import { readJSON } from "@/lib/transport";

export type Metric = { id: string; label: string; unit: string; period: string; digits: number };
export type Area = { id: string; label: string; region: string; values: Record<string, number | null>; path: string; detail?: string };
export type Figure = { title: string; geography: string; regionLabel: string; method: string; sources: string[]; metrics: Metric[]; width: number; height: number; rows: Area[] };
export type IndexItem = { id: string; title: string; kind?: "chart" };

const KEY = /^[a-z][a-z0-9-]{0,63}$/;

/** The figure index (`analysis/figures/index.json`), checked. */
export function checkIndex(index: unknown): IndexItem[] {
  const i = index as { version?: unknown; figures?: unknown };
  if (!i || i.version !== 1 || !Array.isArray(i.figures) || !i.figures.every((f: IndexItem) => f && KEY.test(f.id) && typeof f.title === "string")) throw new Error("The figure index is not one this screen can read.");
  return i.figures as IndexItem[];
}

type Definition = Omit<Figure, "rows"> & { parts: string[] };

/** A figure's definition, checked: at least two metrics, parts named as JSON files beside it. */
export function checkFigure(f: unknown): Definition {
  const d = f as Definition;
  if (
    !d ||
    !Array.isArray(d.parts) ||
    !d.parts.every((v) => typeof v === "string" && /^[\w-]+\.json$/.test(v)) ||
    !Array.isArray(d.metrics) ||
    d.metrics.length < 2 ||
    !d.metrics.every((m) => KEY.test(m.id) && typeof m.label === "string" && typeof m.period === "string" && typeof m.unit === "string" && Number.isInteger(m.digits) && m.digits >= 0 && m.digits <= 6) ||
    !Array.isArray(d.sources) ||
    !d.sources.every((id) => typeof id === "string") ||
    new Set(d.metrics.map((m) => m.id)).size !== d.metrics.length
  )
    throw new Error("The figure's definition is not one this screen can draw.");
  return d;
}

/** The figure's areas, checked against its metrics; a map needs its frame's size. */
export function checkAreas(def: Definition, rows: Area[]): Figure {
  if (
    !rows.length ||
    new Set(rows.map((r) => r.id)).size !== rows.length ||
    !rows.every(
      (r) =>
        typeof r.id === "string" &&
        typeof r.region === "string" &&
        typeof r.label === "string" &&
        (r.path === undefined || typeof r.path === "string") &&
        r.values &&
        typeof r.values === "object" &&
        def.metrics.every((m) => r.values[m.id] == null || Number.isFinite(r.values[m.id])),
    )
  )
    throw new Error("The figure's areas are not ones this screen can draw.");
  if (rows.some((r) => r.path) && !(Number.isFinite(def.width) && Number.isFinite(def.height) && def.width > 0 && def.height > 0)) throw new Error("The figure has map outlines but no frame size.");
  const { parts: _parts, ...rest } = def;
  void _parts;
  return { ...rest, rows };
}

async function page(base: string, path: string): Promise<unknown> {
  const read = await readJSON<{ text: string; truncated?: boolean }>(`${base}/page?path=${encodeURIComponent("analysis/figures/" + path)}`);
  if (read.truncated) throw new Error("A file of this figure is larger than the notebook's page limit. Split its rows into smaller files.");
  return JSON.parse(read.text);
}

export async function readIndex(base: string): Promise<IndexItem[]> {
  try {
    return checkIndex(await page(base, "index.json"));
  } catch (e) {
    if (e instanceof Error && /not found|no such page|404/i.test(e.message)) return [];
    throw e;
  }
}

export async function readFigure(base: string, id: string): Promise<Figure> {
  if (!KEY.test(id)) throw new Error("That is not a figure id.");
  const def = checkFigure(await page(base, `${id}/figure.json`));
  const rows = (await Promise.all(def.parts.map((part) => page(base, `${id}/${part}`)))).flat() as Area[];
  return checkAreas(def, rows);
}

// Pure helpers for the sources table: one row per source with what cites it, who has read it,
// its origin and whether it is an exception; the filters and the sort the address carries.
import type { Assessment, Claim, Source } from "@/logic/types";

export type SourceRow = {
  source: Source;
  assessment: Assessment | null;
  /** Claims that cite it, as evidence or as their subject. */
  citedBy: string[];
  /** People (not agents) who have opened it, by name. */
  readers: string[];
  /** Other sources the standards count as the same origin. */
  sameOrigin: string[];
  /** Why a person must look at its grade, when it is an exception. */
  exception: string | null;
  held: boolean;
  n: number;
};

export const idNumber = (id: string) => Number(id.replace(/\D+/g, "")) || 0;

export function sourceRows(sources: Source[], claims: Claim[], assessments: Map<string, Assessment> | null): SourceRow[] {
  const cites = new Map<string, Set<string>>();
  const add = (sid: string, cid: string) => {
    if (!cites.has(sid)) cites.set(sid, new Set());
    cites.get(sid)!.add(cid);
  };
  for (const c of claims) for (const sid of [...(c.sources ?? []), ...(c.about ?? []), ...(c.citations ?? []).map((x) => x.ref.split("§")[0])]) add(sid, c.id);
  return sources.map((source) => {
    for (const cid of source.cited_by ?? []) add(source.id, cid);
    const a = assessments?.get(source.id) ?? null;
    const evidence = (a?.evidence ?? {}) as { same_origin_as?: string[] };
    const readers = [...new Set((source.read_by ?? []).filter((r) => r.actor?.startsWith("human:")).map((r) => r.actor.slice(6)))];
    return {
      source,
      assessment: a,
      citedBy: [...(cites.get(source.id) ?? [])].sort((x, y) => idNumber(x) - idNumber(y)),
      readers,
      sameOrigin: Array.isArray(evidence.same_origin_as) ? evidence.same_origin_as : [],
      exception: a && (a.way === "exception" || (a.way === "person" && a.awaiting)) ? (a.why ?? "A person must check this grade.") : null,
      held: Boolean(source.custody?.sha256),
      n: idNumber(source.id),
    };
  });
}

export type SourceFilters = { grade: string; cited: string; read: string; kind: string; q: string; flag: string };

/** The grade filter's values: a letter, or "?" for not graded. */
export const GRADES = ["A", "B", "C", "D", "?"];

export function kindOfSource(s: Source): string {
  return s.kind || "not recorded";
}

export function filterRows(rows: SourceRow[], f: SourceFilters): SourceRow[] {
  const term = f.q.trim().toLowerCase();
  return rows.filter(
    (r) =>
      (!f.grade || (r.source.grade || "?") === f.grade) &&
      (!f.cited || (f.cited === "yes" ? r.citedBy.length > 0 : r.citedBy.length === 0)) &&
      (!f.read || (f.read === "person" ? r.readers.length > 0 : r.readers.length === 0)) &&
      (!f.kind || kindOfSource(r.source) === f.kind) &&
      (!f.flag || r.exception !== null) &&
      (!term ||
        r.source.id.toLowerCase() === term ||
        r.source.title.toLowerCase().includes(term) ||
        (r.source.url ?? "").toLowerCase().includes(term) ||
        (r.source.notes ?? "").toLowerCase().includes(term) ||
        r.citedBy.some((c) => c.toLowerCase() === term)),
  );
}

const GRADE_ORDER: Record<string, number> = { A: 0, B: 1, C: 2, D: 3, "?": 4 };

export const SORTERS: Record<string, (r: SourceRow) => unknown> = {
  id: (r) => r.n,
  title: (r) => r.source.title.toLowerCase(),
  grade: (r) => GRADE_ORDER[r.source.grade] ?? 5,
  cited: (r) => r.citedBy.length,
  read: (r) => r.readers.length,
  held: (r) => r.source.custody?.ts ?? r.source.at ?? "",
};

/** The address a host shows for a source, without "www.". */
export function domain(url?: string): string {
  if (!url) return "";
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return "";
  }
}

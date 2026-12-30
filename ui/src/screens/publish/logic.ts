// The package feature as the Publish screen reads it (`GET /api/nb/{slug}/package`), and the
// pure parts of the checklist: blocks grouped by what they are about and put in the order a
// person would fix them, how each fact was settled, the rights still to decide once the rules
// are applied, and the reproduce coverage in words. The id the next release will carry and where
// it goes come from the server (`next`), which numbers it as the builder does.

export type Item = { code: string; ref?: string; text: string };
export type Rights = { decided: boolean; publish: boolean; reason: string | null; licence?: string | null; basis?: string | null; by?: string; at?: string };
export type Suggestion = { redistribute: boolean | null; licence: string | null; basis: string };
export type SourceRow = { id: string; title: string; url: string | null; grade: string; kind: string | null; held: boolean; bytes: number | null; dataset: boolean; figure: string[]; rights: Rights; suggestion: Suggestion | null };
export type FigureRow = { id: string; title: string; sources: string[]; rows: number; include: boolean; error: string | null; stats: number };
export type Settled = {
  id: string;
  text: string;
  cited: boolean;
  standing: string | null;
  way: "standard" | "sample" | "person" | "default" | "exception" | null;
  by: string | null;
  rule: string | null;
  standards: { id?: string; version?: number | string } | null;
  at: string | null;
  checks: { method?: string; by?: string; at?: string }[];
  how: string;
};
export type ReproduceRow = { check: string; item: string; result: string; detail: string };
export type Coverage = { total: number; reproduced: number; traced: number; notDerivable: number; mismatched: number };
export type Last = {
  id: string;
  release: string;
  at: string;
  by: string;
  counts?: Record<string, number>;
  reproduce: { ok: boolean; rows: ReproduceRow[]; files: number; counts: Record<string, number>; coverage: Coverage | null };
  blocks?: Item[];
};
export type Rule = { id: string; says: string; licence: string; sources: string[]; skipped: { source: string; why: string }[] };
export type Preflight = {
  piece: { kind: string; path: string | null; title: string; cited: string[] };
  ok: boolean;
  blocks: Item[];
  warnings: Item[];
  claims: { id: string; status: string; established: boolean; setAside?: boolean; standing?: string | null }[];
  sources: SourceRow[];
  figures: FigureRow[];
  numbers: { total: number; derivation: number; file: number; claim: number; ambiguous: number; none: number; figureStats: number };
  leftOut: { claims: number; sources: number };
};
export type PackageRead = {
  preflight: Preflight;
  settled: Settled[];
  rights: { sources: Record<string, unknown>; figures: Record<string, unknown> };
  rules: Rule[];
  last: Last | null;
  releases: { id: string; date?: string; dir?: string }[];
  /** The release a release would write now: its id, its directory inside the notebook, and the release it corrects. */
  next: { id: string; dir: string; corrects: string | null };
  gate: { standards: boolean };
};

export const PIECE: Record<string, string> = { projection: "the accepted projection of the outline", draft: "the current draft", answers: "the recorded answers", none: "nothing yet" };

/** What one thing on the checklist is about, and what clears it. */
export type Blocker = { ref: string | null; kind: "person" | "standard" | "rights" | "other"; texts: string[]; clear: string; where: "queue" | "claims" | "rights" | "outline" | "none"; order: number };

const ORDER: Record<Blocker["kind"], number> = { rights: 3, standard: 1, person: 0, other: 2 };

/**
 * The blocks, one entry per thing they are about, in the order a person would fix them: what
 * waits on a person first (only they can clear it), then claims the standards do not establish
 * (the agent's next move), then the rest, then rights (one decision each, further down the page).
 */
export function checklist(blocks: Item[]): Blocker[] {
  const by = new Map<string, Blocker>();
  for (const b of blocks) {
    const key = b.ref ?? b.text;
    const kind: Blocker["kind"] = b.code === "person" ? "person" : b.code === "standards" || b.code === "not-established" ? "standard" : /rights/.test(b.code) ? "rights" : "other";
    const current = by.get(key);
    if (current) {
      if (!current.texts.includes(b.text)) current.texts.push(b.text);
      if (ORDER[kind] < ORDER[current.kind]) Object.assign(current, describe(kind, b.ref ?? null));
      continue;
    }
    by.set(key, { ref: b.ref ?? null, texts: [b.text], ...describe(kind, b.ref ?? null) });
  }
  return [...by.values()].sort((a, b) => a.order - b.order || natural(a.ref ?? "", b.ref ?? ""));
}

function describe(kind: Blocker["kind"], ref: string | null): Pick<Blocker, "kind" | "clear" | "where" | "order"> {
  switch (kind) {
    case "person":
      return { kind, clear: "A person rules on it, in the queue on the overview.", where: "queue", order: ORDER[kind] };
    case "standard":
      return { kind, clear: "The agent's next move settles it (a passage, a second source or a derivation), or it comes out of the piece.", where: "claims", order: ORDER[kind] };
    case "rights":
      return { kind, clear: "Decide the rights of its sources below, or withhold its rows.", where: "rights", order: ORDER[kind] };
    default:
      return { kind, clear: ref && /^P\d+/.test(ref) ? "Settle it in the outline." : "Fix it where the note says.", where: ref && /^P\d+/.test(ref) ? "outline" : "none", order: ORDER[kind] };
  }
}

const natural = (a: string, b: string) => a.localeCompare(b, "en", { numeric: true });

/** How each cited fact was settled, the open ones first. */
export function settledOrder(rows: Settled[]): Settled[] {
  const rank = (r: Settled) => (r.way === "person" && r.standing !== "established" ? 0 : r.standing !== "established" ? 1 : 2);
  return rows.filter((r) => r.cited).sort((a, b) => rank(a) - rank(b) || natural(a.id, b.id));
}

/** The rights still to decide one by one: undecided sources no rule covers. */
export function remaining(sources: SourceRow[], rules: Rule[]): SourceRow[] {
  const covered = new Set(rules.flatMap((r) => r.sources));
  return sources.filter((s) => !s.rights.decided && !covered.has(s.id));
}

/** The reproduce coverage in words: recomputed, only traced, neither. */
export function coverageLine(c: Coverage | null | undefined): string {
  if (!c) return "The preview did not report how many printed numbers it could check.";
  const neither = c.notDerivable;
  const parts = [`${c.reproduced} recomputed from the data`, `${c.traced} only traced to a source or a claim`, `${neither} neither`];
  return `Of ${c.total} number${c.total === 1 ? "" : "s"} the piece prints: ${parts.join(", ")}${c.mismatched ? `, and ${c.mismatched} did not match` : ""}.`;
}

/** A reproduce result as a tone: failed, checked, or only traced. */
export function resultTone(result: string): "failed" | "passed" | "quiet" {
  if (/MISMATCH|FAIL|MISSING/i.test(result)) return "failed";
  if (/reproduced|verified/i.test(result)) return "passed";
  return "quiet";
}

// The chronology and cast screens' pure logic: the shapes the reads return, headings for a
// timeline of mixed precision, the quiet line that says how the record was built, and the dates
// a picked passage states (so adding an event by hand needs one line and a passage, not a form).

export type SourcePassage = { source: string; passage: string; extract?: string | null; event?: string };
export type When = { date: string | null; precision: "day" | "month" | "year" | "range" | "undated"; end?: string; as_stated: string };
export type Hold = { code: string; says: string };
export type Ruled = { by: string; at: string; status: string; reason?: string; seen?: string[] };

export type EventRow = {
  id: string;
  what: string;
  when: When;
  label: string;
  support: { level: "stated" | "inferred" | "over-precise" | "contradicts" | "undated"; why: string };
  year: number | null;
  month: number | null;
  status: "proposed" | "kept" | "set aside";
  by: string;
  at: string;
  held: Hold[];
  ruled?: Ruled | null;
  merged_from: string[];
  sources: SourcePassage[];
  cast: string[];
  names: string[];
  claims: string[];
  members: { id: string; what: string; label: string; by: string; status: string; sources: string[] }[];
  conflicts: Conflict[];
};

export type Conflict = { ids: [string, string]; kind: "date" | "figures" | "near-date"; says: string; ruled?: { ruling: string; reason: string; by: string; at: string } };
export type ExceptionItem = { code: string; ids: string[]; says: string };
export type Exceptions = { open: number; cap: number; overflow: number; items: ExceptionItem[] };
export type Gap = { from: string; to: string; question: string; words: string; says: string };
export type CastRef = { name: string; kind: "person" | "organisation"; sensitivity?: string | null };
export type BuildRow = { ts: string; by: string; id: string; mode?: string };

export type Chronology = {
  events: EventRow[];
  undated: EventRow[];
  set_aside: { id: string; what: string; label: string; ruled?: Ruled | null; by: string }[];
  total: { rows: number; undated: number; events: number; shown: number };
  conflicts: Conflict[];
  gaps: Gap[];
  residue: { claims: { claim: string; dates: string[] }[]; sources: string[]; names: { name: string; claims: string[]; events: string[] }[] };
  exceptions: Exceptions;
  built: { events: number; sources: number; held_sources: number; by_agent: number; by_people: number; kept_by_default: number; need_you: number; last_build: BuildRow | null };
  cast: Record<string, CastRef>;
  sources: string[];
  titles: Record<string, string | null>;
  settings: { keep_matched_by_default: boolean; exceptions_cap: number };
};

export type CastEntryRow = {
  id: string;
  kind: "person" | "organisation";
  name: string;
  also_known_as: string[];
  role: string;
  sensitivity?: string | null;
  status: "proposed" | "kept" | "set aside";
  by: string;
  at: string;
  held: Hold[];
  ruled?: Ruled | null;
  events: number;
  claims: number;
  sources: string[];
  relationships: number;
  appears_with: string[];
  merged_from: string[];
  adverse: number;
};

export type Merge = { ids: [string, string]; kind: string; why: string; says: string };

export type Cast = {
  entries: CastEntryRow[];
  merges: Merge[];
  clashes: { ids: [string, string]; says: string }[];
  exceptions: Exceptions;
  set_aside: { id: string; name: string; kind: string; ruled?: Ruled | null }[];
  residue: { names: { name: string; claims: string[]; events: string[] }[] };
  built: { entries: number; people: number; organisations: number; sources: number; by_agent: number; kept_by_default: number; need_you: number; last_build: BuildRow | null };
  lookup: Record<string, { name: string; kind: "person" | "organisation" }>;
  settings: { keep_matched_by_default: boolean; exceptions_cap: number };
};

export type Mention = { source: string; before: string; name: string; after: string; extract: string };
export type Relationship = { id: string; from: string; to: string; how: string; sources: SourcePassage[]; by: string; at: string };

export type CastDetail = {
  entry: {
    id: string;
    kind: "person" | "organisation";
    name: string;
    also_known_as: string[];
    role: string;
    sensitivity?: string | null;
    status: string;
    by: string;
    at: string;
    held?: Hold[];
    ruled?: Ruled | null;
    sources: SourcePassage[];
    merged_from?: string[];
  };
  events: { id: string; what: string; label: string; status: string; by: string; sources: SourcePassage[] }[];
  relationships: Relationship[];
  mentions: Mention[];
  claims: { claim: string; named: boolean; via_event: boolean; adverse: "adverse" | "cannot-tell" | "not-adverse"; why: string; set_aside: boolean }[];
  adverse: { event?: string; claim?: string; adverse: string; why: string; seen: boolean }[];
  appears_with: { id: string; events: string[]; sources: string[] }[];
  merges: Merge[];
  lookup: Record<string, { name: string; kind: "person" | "organisation" }>;
  protected: boolean;
};

export const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

export type MonthGroup = { month: number | null; rows: EventRow[] };
export type YearGroup = { year: number; months: MonthGroup[]; count: number };

/**
 * Rows (already in order) under year and month headings. A year-only event is under its year
 * with no month ("Month not stated"), a month-only one heads its month; the order the server
 * gave is kept within each heading.
 */
export function headings(rows: EventRow[]): YearGroup[] {
  const out: YearGroup[] = [];
  for (const row of rows) {
    if (row.year == null) continue;
    let y = out.at(-1);
    if (!y || y.year !== row.year) out.push((y = { year: row.year, months: [], count: 0 }));
    const month = row.when.precision === "year" || (row.when.precision === "range" && row.month == null) ? null : row.month;
    let m = y.months.find((g) => g.month === month);
    if (!m) y.months.push((m = { month, rows: [] }));
    m.rows.push(row);
    y.count += 1;
  }
  return out;
}

export function monthHeading(year: number, month: number | null): string {
  return month == null ? `${year}, month not stated` : `${MONTHS[month - 1]} ${year}`;
}

const plural = (n: number, one: string, many = one + "s") => `${n.toLocaleString("en-US")} ${n === 1 ? one : many}`;

/** "142 events from 31 sources, read by the agent; 6 need you." */
export function builtLine(b: { events?: number; entries?: number; sources: number; by_agent: number; need_you: number }, what: "events" | "cast"): string {
  const n = what === "events" ? (b.events ?? 0) : (b.entries ?? 0);
  const head = what === "events" ? plural(n, "event") : plural(n, "person or organisation", "people and organisations");
  const who = b.by_agent === n ? "read by the agent" : b.by_agent ? `${b.by_agent.toLocaleString("en-US")} read by the agent, the rest added by people` : "added by people";
  const need = b.need_you ? `${b.need_you.toLocaleString("en-US")} ${b.need_you === 1 ? "needs" : "need"} you` : "nothing needs you";
  return `${head} from ${plural(b.sources, "source")}, ${who}; ${need}.`;
}

// --- dates in a passage ------------------------------------------------------------------------

const MON: Record<string, number> = Object.fromEntries(
  MONTHS.flatMap((m, i) => [
    [m.toLowerCase(), i + 1],
    [m.slice(0, 3).toLowerCase(), i + 1],
  ]),
);
MON.sept = 9;
const MONTH_RE = "(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept|Sep|Oct|Nov|Dec)\\.?";
const pad = (n: number) => String(n).padStart(2, "0");

export type DateGuess = { as_stated: string; date: string; precision: "day" | "month" | "year" | "range"; end?: string };

/**
 * The dates a passage states, in the order they appear, each as the words (to record as
 * `as_stated`) and the date they say, at the precision they say it. Nothing is guessed: "on May
 * 4" without a year is offered with no year, so the person supplies it and the server holds it.
 */
export function datesIn(text: string): DateGuess[] {
  const out: (DateGuess & { at: number; endAt: number })[] = [];
  const taken = (a: number, b: number) => out.some((d) => d.at < b && a < d.endAt);
  const add = (m: RegExpExecArray, g: DateGuess) => {
    if (!taken(m.index, m.index + m[0].length)) out.push({ ...g, at: m.index, endAt: m.index + m[0].length });
  };
  const each = (re: RegExp, fn: (m: RegExpExecArray) => DateGuess | null) => {
    for (const m of text.matchAll(re)) {
      const g = fn(m as RegExpExecArray);
      if (g) add(m as RegExpExecArray, g);
    }
  };
  const mon = (s: string) => MON[s.toLowerCase().replace(/\.$/, "")];
  each(new RegExp(`\\b${MONTH_RE}\\s+(\\d{1,2})(?:st|nd|rd|th)?,?\\s+(\\d{4})\\b`, "gi"), (m) =>
    Number(m[2]) <= 31 ? { as_stated: m[0], date: `${m[3]}-${pad(mon(m[1]))}-${pad(Number(m[2]))}`, precision: "day" } : null,
  );
  each(new RegExp(`\\b(\\d{1,2})(?:st|nd|rd|th)?\\s+${MONTH_RE},?\\s+(\\d{4})\\b`, "gi"), (m) =>
    Number(m[1]) <= 31 ? { as_stated: m[0], date: `${m[3]}-${pad(mon(m[2]))}-${pad(Number(m[1]))}`, precision: "day" } : null,
  );
  each(/\b(\d{4})([-.])(\d{2})\2(\d{2})\b/g, (m) => ({ as_stated: m[0], date: `${m[1]}-${m[3]}-${m[4]}`, precision: "day" }));
  each(/\b(\d{1,2})\/(\d{1,2})\/(\d{4})\b/g, (m) => ({ as_stated: m[0], date: `${m[3]}-${pad(Number(m[1]))}-${pad(Number(m[2]))}`, precision: "day" }));
  each(new RegExp(`\\b${MONTH_RE},?\\s+(?:of\\s+)?(\\d{4})\\b`, "gi"), (m) => ({ as_stated: m[0], date: `${m[2]}-${pad(mon(m[1]))}`, precision: "month" }));
  each(/\b(?:FY\s?)?(\d{4})\s?[-–/]\s?(\d{2}|\d{4})\b(?!-\d)/gi, (m) => {
    const a = Number(m[1]);
    const b = m[2].length === 4 ? Number(m[2]) : Math.floor(a / 100) * 100 + Number(m[2]);
    return b === a + 1 ? { as_stated: m[0], date: String(a), end: String(b), precision: "range" } : null;
  });
  each(/\b(1[89]\d{2}|20\d{2})\b/g, (m) => ({ as_stated: m[0], date: m[0], precision: "year" }));
  return out.sort((a, b) => a.at - b.at).map(({ at: _a, endAt: _b, ...g }) => g);
}

/** The sentence (or line) around a span of a held text, widened by `more` sentences each way. */
export function sentenceAround(text: string, start: number, end: number, more = 0): { start: number; end: number } {
  const stop = /[.!?]\s|\n\s*\n/g;
  let a = start;
  let b = end;
  for (let i = 0; i <= more; i++) {
    const before = text.slice(0, Math.max(0, a - 1));
    let last = -1;
    for (const m of before.matchAll(stop)) last = (m.index ?? 0) + m[0].length;
    a = last < 0 ? 0 : last;
    stop.lastIndex = b;
    const next = stop.exec(text);
    b = next ? next.index + 1 : text.length;
  }
  return { start: a, end: Math.min(text.length, Math.max(b, end)) };
}

/** Every place an exact phrase occurs in a text, case aside, as [start, end] pairs. */
export function findAll(text: string, phrase: string, most = 20): [number, number][] {
  const out: [number, number][] = [];
  const needle = phrase.trim().toLowerCase();
  if (needle.length < 3) return out;
  const hay = text.toLowerCase();
  let at = hay.indexOf(needle);
  while (at >= 0 && out.length < most) {
    out.push([at, at + needle.length]);
    at = hay.indexOf(needle, at + needle.length);
  }
  return out;
}

/** The query string for a screen's filters, keeping only what is set. */
export function query(params: Record<string, string | undefined | null>): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v) q.set(k, v);
  const s = q.toString();
  return s ? `?${s}` : "";
}

/** What an exception's code means, in a few words for its heading. */
export const EXCEPTION_WORD: Record<string, string> = {
  conflict: "Sources disagree",
  "adverse-private": "Unfavourable, about a private person",
  sensitive: "About a private person, a minor or a victim",
  "date-inferred": "Date not in the source's words",
  "thin-passage": "Passage says little of it",
  undated: "No date",
  merge: "May be the same",
  "kind-clash": "Person or organisation?",
  proposed: "Waiting",
};

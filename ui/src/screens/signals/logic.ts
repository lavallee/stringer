// What the signals screen computes from the desk's read: the groups in the order to read
// them, which watched signals are overdue, and the eight triage dimensions side by side.
// Nothing here adds the dimensions up: they are eight separate judgments.

export type Mark = "strong" | "some" | "weak" | "unknown";
export type Move = "watch" | "route" | "close" | "reopen" | "commission";
export type State = "observed" | "watching" | "routed" | "commissioned" | "closed";

export type Marked = { mark: Mark; note?: string; by?: string; at?: string };
export type Recommendation = { action: "watch" | "route" | "close" | "commission"; reason: string };
export type Draft = { by?: string; at?: string; triage: Record<string, Marked>; recommendation?: Recommendation | null };

export type Signal = {
  id: string;
  text: string;
  source?: { url?: string; note?: string };
  state: State;
  triage: Record<string, Marked>;
  added_by?: string;
  added_at?: string;
  updated_at?: string;
  watch?: { note: string; until?: string; by?: string; at?: string };
  routed?: { to: string; note?: string; by?: string; at?: string };
  closed?: { reason: string; by?: string; at?: string };
  notebook?: string;
  draft?: Draft;
  history?: HistoryRow[];
};

export type HistoryRow = { event: string; by?: string; at?: string; note?: string; reason?: string; to?: string; until?: string; notebook?: string; dimension?: string; mark?: string };

/** The eight dimensions, as the backend names them. Separate judgments; never summed. */
export const DIMENSIONS: { id: string; label: string; ask: string }[] = [
  { id: "audience", label: "Audience and moment", ask: "Who needs this, and why now?" },
  { id: "consequence", label: "Consequence", ask: "What changes for people if it is true?" },
  { id: "novelty", label: "Novelty", ask: "What is not already known or published?" },
  { id: "timing", label: "Timing", ask: "Is there a clock, and whose is it?" },
  { id: "distinctive", label: "Distinctive value", ask: "What can this desk add that others cannot?" },
  { id: "evidence", label: "Evidence path", ask: "What records or people could settle it?" },
  { id: "burden", label: "Maintenance burden", ask: "What does keeping it current cost?" },
  { id: "harm", label: "Harm", ask: "Who could be hurt by pursuing or publishing this?" },
];

export const MARKS: Mark[] = ["strong", "some", "weak", "unknown"];

/** Observed first; then watching; routed; commissioned; closed last (and collapsed). */
export const STATE_ORDER: State[] = ["observed", "watching", "routed", "commissioned", "closed"];

export const STATE_TITLE: Record<State, string> = {
  observed: "New and unsorted",
  watching: "Watching",
  routed: "Routed",
  commissioned: "Commissioned",
  closed: "Closed",
};

export const STATE_HELP: Record<State, string> = {
  observed: "Nobody has decided what to do with these yet.",
  watching: "Worth keeping an eye on. Each says what would make it worth a second look.",
  routed: "Handed to someone else or another desk, with a note on where it went.",
  commissioned: "Became a notebook.",
  closed: "Looked at and set down, with the reason kept so nobody chases it again without knowing.",
};

export const ACTION_WORDS: Record<Recommendation["action"], string> = {
  watch: "Watch it",
  route: "Route it",
  close: "Close it",
  commission: "Commission it",
};

const DAY = 86400000;

function parseDay(value: string | undefined | null): number | null {
  if (!value || !/^\d{4}-\d{2}-\d{2}/.test(value)) return null;
  const t = Date.parse(value.slice(0, 10) + "T00:00:00Z");
  return Number.isNaN(t) ? null : t;
}

/** Whole days from `today` to `until` (negative: past). Null without a usable date. */
export function daysTo(until: string | undefined | null, today: string): number | null {
  const a = parseDay(until);
  const b = parseDay(today);
  return a === null || b === null ? null : Math.round((a - b) / DAY);
}

export function isOverdue(s: Pick<Signal, "state" | "watch">, today: string): boolean {
  const d = s.state === "watching" ? daysTo(s.watch?.until, today) : null;
  return d !== null && d < 0;
}

/** "Look again 12 Dec, in 18 days" / "overdue by 3 days" / "no date set". */
export function lookAgain(s: Pick<Signal, "watch">, today: string): { text: string; overdue: boolean } {
  const until = s.watch?.until;
  const d = daysTo(until, today);
  if (!until || d === null) return { text: "No date to look again", overdue: false };
  if (d < 0) return { text: `Overdue by ${-d} day${d === -1 ? "" : "s"}`, overdue: true };
  if (d === 0) return { text: "Look again today", overdue: false };
  return { text: `Look again in ${d} day${d === 1 ? "" : "s"}`, overdue: false };
}

function newest(a: Signal, b: Signal): number {
  return (b.updated_at ?? "").localeCompare(a.updated_at ?? "") || b.id.localeCompare(a.id, undefined, { numeric: true });
}

/** The desk's list by state, in the order to read it: watched signals by look-again date, soonest (so overdue) first and undated last; the rest newest first. */
export function groupSignals(signals: Signal[]): Record<State, Signal[]> {
  const out = Object.fromEntries(STATE_ORDER.map((s) => [s, [] as Signal[]])) as Record<State, Signal[]>;
  for (const s of signals) (out[s.state] ?? (out[s.state] = [])).push(s);
  for (const state of STATE_ORDER) out[state].sort(newest);
  out.watching.sort((a, b) => (a.watch?.until ?? "9999-99-99").localeCompare(b.watch?.until ?? "9999-99-99") || newest(a, b));
  return out;
}

export function filterSignals(signals: Signal[], q: string): Signal[] {
  const term = q.trim().toLowerCase();
  if (!term) return signals;
  return signals.filter((s) => [s.id, s.text, s.source?.note, s.source?.url, s.watch?.note, s.routed?.to, s.routed?.note, s.closed?.reason].some((x) => x?.toLowerCase().includes(term)));
}

export type TriageRow = { id: string; label: string; ask: string; mine?: Marked; draft?: Marked };

/** The eight dimensions in a fixed order, each with the person's mark and the agent's draft, side by side. */
export function triageRows(s: Signal): TriageRow[] {
  return DIMENSIONS.map((d) => ({ ...d, mine: s.triage?.[d.id], draft: s.draft?.triage?.[d.id] }));
}

/** What accepting the draft would take: the dimensions the person has not marked. */
export function acceptable(s: Signal): { take: string[]; keep: string[] } {
  const take: string[] = [];
  const keep: string[] = [];
  for (const d of DIMENSIONS) {
    if (!s.draft?.triage?.[d.id]) continue;
    (s.triage?.[d.id] ? keep : take).push(d.id);
  }
  return { take, keep };
}

/** A source link's host, for showing a link compactly. */
export function hostOf(url: string | undefined): string {
  try {
    return new URL(url ?? "").hostname.replace(/^www\./, "");
  } catch {
    return "";
  }
}

/** Where to look again: today plus `days`, as YYYY-MM-DD. */
export function inDays(today: string, days: number): string {
  const t = parseDay(today);
  return t === null ? "" : new Date(t + days * DAY).toISOString().slice(0, 10);
}

const VERB: Record<string, string> = { add: "added it", edit: "edited it", watch: "set it to watch", route: "routed it", close: "closed it", reopen: "reopened it", commission: "commissioned it" };

/** The history, newest first, with a run of marks by one person made into one line. */
export function historyLines(history: HistoryRow[] | undefined): { at?: string; by?: string; text: string }[] {
  const out: { at?: string; by?: string; text: string; marks?: string[] }[] = [];
  for (const h of history ?? []) {
    if (h.event === "triage") {
      const label = DIMENSIONS.find((d) => d.id === h.dimension)?.label ?? h.dimension ?? "a dimension";
      const last = out.at(-1);
      if (last?.marks && last.by === h.by && Math.abs(Date.parse(h.at ?? "") - Date.parse(last.at ?? "")) < 120000) {
        if (!last.marks.includes(label)) last.marks.push(label);
        last.at = h.at;
        continue;
      }
      out.push({ at: h.at, by: h.by, text: "", marks: [label] });
      continue;
    }
    const extra = [h.note, h.reason, h.to && `to ${h.to}`, h.until && `look again ${h.until}`].filter(Boolean).join(": ");
    out.push({ at: h.at, by: h.by, text: (VERB[h.event] ?? h.event) + (extra ? `, ${extra}` : "") });
  }
  return out.map((o) => ({ at: o.at, by: o.by, text: o.marks ? (o.marks.length === 1 ? `marked ${o.marks[0]}` : `marked ${o.marks.length} dimensions`) : o.text })).reverse();
}

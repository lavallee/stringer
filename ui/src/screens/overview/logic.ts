// Pure helpers for the notebook's overview: the one line of standing, the established claims
// grouped by the question they answer, what does not fit, whose move each next action is, the
// digest grouped by way and rule, and "last looked" kept per person in the browser.
import type { Claim, Question, Snapshot } from "@/logic/types";
import type { StandingView } from "@/logic/standing";
import type { SettlementRow } from "@/screens/overview/reads";

const plural = (n: number, one: string, many = one + "s") => `${n} ${n === 1 ? one : many}`;

export type StandingCounts = Record<StandingView["standing"], number>;

export function standingCounts(views: StandingView[]): StandingCounts {
  const out: StandingCounts = { established: 0, probable: 0, contested: 0, "not established": 0, "set aside": 0 };
  for (const v of views) out[v.standing] += 1;
  return out;
}

/** One line for the whole inquiry: its claims by standing, what waits on a person, its questions. */
export function inquiryLine(counts: StandingCounts, waiting: number, questions: Pick<Question, "status">[]): string {
  const total = counts.established + counts.probable + counts.contested + counts["not established"];
  const parts: string[] = [];
  if (!total) parts.push("No claims yet.");
  else {
    const by = (["established", "probable", "contested", "not established"] as const).filter((s) => counts[s]).map((s) => `${counts[s]} ${s}`);
    parts.push(`${plural(total, "claim")}: ${by.join(", ")}.`);
  }
  parts.push(waiting ? `${plural(waiting, "item waits", "items wait")} on a person.` : "Nothing waits on a person.");
  if (questions.length) {
    const open = questions.filter((q) => q.status === "open").length;
    parts.push(`${open} of ${plural(questions.length, "question")} open.`);
  }
  return parts.join(" ");
}

const CLAIM_ID = /\bC\d+\b/g;

/** The claims a recorded answer cites. */
export function citedBy(answer: string | null | undefined): Set<string> {
  return new Set(answer?.match(CLAIM_ID) ?? []);
}

export type QuestionGroup = { question: Pick<Question, "id" | "text"> | null; ids: string[] };

/**
 * Claims grouped by the question whose recorded answer cites them, in the notebook's order of
 * questions; claims no answer cites come last, under `question: null`. A claim cited by two
 * answers is listed under the first.
 */
export function byQuestion(ids: string[], questions: Pick<Question, "id" | "text" | "answer">[], answers: Record<string, string> = {}): QuestionGroup[] {
  const left = new Set(ids);
  const groups: QuestionGroup[] = [];
  for (const q of questions) {
    const cites = citedBy(q.answer ?? answers[q.id]);
    const mine = ids.filter((id) => left.has(id) && cites.has(id));
    if (!mine.length) continue;
    for (const id of mine) left.delete(id);
    groups.push({ question: { id: q.id, text: q.text }, ids: mine });
  }
  if (left.size) groups.push({ question: null, ids: ids.filter((id) => left.has(id)) });
  return groups;
}

const ASIDE = ["false-positive", "retracted", "superseded"];

/** What does not fit: claims that cite no source at all, and sources no claim cites. */
export function doesNotFit(snap: Pick<Snapshot, "claims" | "sources">): { unsourced: string[]; uncited: string[] } {
  const live = snap.claims.filter((c: Claim) => !ASIDE.includes(c.status));
  const cited = new Set<string>();
  for (const c of snap.claims) for (const id of [...(c.sources ?? []), ...(c.about ?? []), ...(c.citations ?? []).map((x) => x.ref.split("§")[0])]) cited.add(id);
  return {
    unsourced: live.filter((c) => !(c.sources?.length || c.about?.length)).map((c) => c.id),
    uncited: snap.sources.filter((s) => !cited.has(s.id) && !(s.cited_by ?? []).length).map((s) => s.id),
  };
}

/** Whose move an action is, and its words without the "agent:" marker the record carries. */
export function move(who: string | undefined, text: string): { who: "you" | "agent"; text: string } {
  const marked = /^\s*agent:\s*/i.test(text);
  const words = text.replace(/^\s*agent:\s*/i, "");
  const sentence = words.charAt(0).toUpperCase() + words.slice(1);
  return { who: who === "person" ? "you" : who === "agent" || marked ? "agent" : "you", text: sentence };
}

// --- ruling on a queued claim ------------------------------------------------------------------

/** The rule a claim meets that is held for a person anyway ("Meets background.v2, but a person must read it"). */
export function meetsButHeld(reasons: string[] | undefined): string | null {
  for (const r of reasons ?? []) {
    const m = /^Meets ([\w.+-]+), but a person must read it/.exec(r);
    if (m) return m[1];
  }
  return null;
}

export type Ruling = {
  standing: "established" | "probable" | "not established" | "contested";
  label: string;
  /** True for the standing the rules derive: choosing it needs no reason. */
  derived: boolean;
  /** A reason sent on the person's behalf when the choice agrees with a rule the claim meets. */
  given?: string;
};

const RULING_LABEL: Record<Ruling["standing"], string> = { established: "Established", probable: "Probable", "not established": "Not established", contested: "Contested" };

/**
 * The standings a person may rule a queued claim to. Ruling to the standing the rules derive is
 * one act; ruling against it needs a reason, except establishing a claim that meets a rule and
 * was held only because a person must read it, which agrees with the rule.
 */
export function rulings(derived: string | null | undefined, reasons?: string[]): Ruling[] {
  const d = (derived ?? "not established") as Ruling["standing"];
  const met = meetsButHeld(reasons);
  return (["established", "probable", "not established", "contested"] as const).map((standing) => ({
    standing,
    label: RULING_LABEL[standing],
    derived: standing === d,
    ...(standing === "established" && standing !== d && met ? { given: `Read by a person; it meets ${met}.` } : {}),
  }));
}

// --- the digest --------------------------------------------------------------------------------

/** The settlement standing for each item: its last settle row, unless a reopen or a ruling came after. */
export function activeSettlements(rows: SettlementRow[]): Map<string, SettlementRow> {
  const out = new Map<string, SettlementRow>();
  for (const r of [...rows].sort((a, b) => String(a.at ?? "").localeCompare(String(b.at ?? "")))) {
    if (r.act === "settle") out.set(r.item, r);
    else if ((r.act === "reopen" || r.act === "person") && out.has(r.item)) out.delete(r.item);
  }
  return out;
}

export const RULE_WORDS: Record<string, string> = {
  grade: "source grades",
  background: "background claims",
  document: "claims about what a document says",
  number: "computed numbers",
  quotation: "quotations",
};

/** "document.v2" in plain words: "claims about what a document says". Combined rules join with "and". */
export function ruleWords(rule: string | null | undefined): string {
  if (!rule) return "no rule";
  return rule
    .split("+")
    .map((part) => RULE_WORDS[part.replace(/\.v\d+$/, "")] ?? part)
    .join(" and ");
}

export type DigestGroup = { key: string; way: string; rule: string | null; rows: (SettlementRow & { inForce: boolean })[] };

export type Digest = {
  /** Settled items, by way and rule, largest group first. */
  settled: DigestGroup[];
  /** A person's rulings and undos. */
  ruled: SettlementRow[];
  reopened: SettlementRow[];
  audits: SettlementRow[];
  refused: SettlementRow[];
  total: number;
};

/** What the journal recorded after `since` (ISO; empty for ever), grouped for the digest. */
export function digestGroups(rows: SettlementRow[], since: string): Digest {
  const active = activeSettlements(rows);
  const fresh = rows.filter((r) => String(r.at ?? "") > since);
  const groups = new Map<string, DigestGroup>();
  const out: Digest = { settled: [], ruled: [], reopened: [], audits: [], refused: [], total: 0 };
  for (const r of fresh) {
    if (r.act === "settle") {
      const way = r.way ?? "standard";
      const key = `${way}|${r.rule ?? ""}`;
      if (!groups.has(key)) groups.set(key, { key, way, rule: r.rule ?? null, rows: [] });
      groups.get(key)!.rows.push({ ...r, inForce: active.get(r.item)?.id === r.id });
    } else if (r.act === "person") out.ruled.push(r);
    else if (r.act === "reopen") out.reopened.push(r);
    else if (r.act === "audit") out.audits.push(r);
    else if (r.act === "refused") out.refused.push(r);
  }
  // Claims before sources in a group; then by id number.
  const n = (id: string) => Number(id.replace(/\D+/g, "")) || 0;
  for (const g of groups.values()) g.rows.sort((a, b) => Number(a.item_type === "source") - Number(b.item_type === "source") || a.item.localeCompare(b.item, undefined, { numeric: true }) || n(a.item) - n(b.item));
  out.settled = [...groups.values()].sort((a, b) => b.rows.length - a.rows.length || a.key.localeCompare(b.key));
  out.total = fresh.filter((r) => ["settle", "person", "reopen", "audit"].includes(r.act)).length;
  return out;
}

// --- last looked -------------------------------------------------------------------------------

export type Looked = { last: string; previous: string };

/**
 * "Since you last looked", kept in the browser. A visit more than `gap` minutes after the last
 * one moves the window on: what was new last time is now seen. Reloading within a sitting keeps
 * the same window. With nothing stored, the window is everything (`previous` empty).
 */
export function advanceLooked(stored: Looked | null, now: string, gap = 30): Looked {
  if (!stored?.last) return { last: now, previous: "" };
  const elapsed = (Date.parse(now) - Date.parse(stored.last)) / 60000;
  if (Number.isFinite(elapsed) && elapsed > gap) return { last: now, previous: stored.last };
  return { last: now, previous: stored.previous ?? "" };
}

export function lookedKey(slug: string, person: string): string {
  return `stringer:looked:${person}:${slug}`;
}

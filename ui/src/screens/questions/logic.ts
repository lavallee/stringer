// The Questions screen's own logic, kept pure so it can be tested without a browser: what a
// note's scope means, filtering notes, which claims bear on a question and how they stand,
// what changed since an answer was written, the reporting timeline, and what the question is
// linked to. Nothing here reads the network or the clock.
import { citedProse, findReferences, quotedMarkdown } from "@/logic/prose-refs";
import { fromAssessment, standingOf, type StandingView } from "@/logic/standing";
import { matchesNote } from "@/logic/note-search";
import type { Assessment, Claim, Question, QuestionEvidence, Snapshot, TrailEvent } from "@/logic/types";

// --- questions ---------------------------------------------------------------------------------

export const STATUS_WORD: Record<string, string> = {
  open: "Open",
  answered: "Answered",
  dormant: "Parked",
  closed: "Closed",
};

export const statusWord = (status: string) => STATUS_WORD[status] ?? status.replace(/-/g, " ");

/** Open first, then parked, then answered, then closed; by number within each. */
export function orderQuestions<T extends { id: string; status: string }>(questions: T[]): T[] {
  const rank: Record<string, number> = { open: 0, dormant: 1, answered: 2, closed: 3 };
  const n = (id: string) => Number(id.replace(/\D+/g, "")) || 0;
  return [...questions].sort((a, b) => (rank[a.status] ?? 4) - (rank[b.status] ?? 4) || n(a.id) - n(b.id));
}

/** The recorded answer: the question's own field when the snapshot carries it, else the notebook's index. */
export function answerOf(question: Question, answers: Record<string, string> | undefined): string | null {
  const text = question.answer === undefined ? answers?.[question.id] : question.answer;
  return text?.trim() ? text : null;
}

/** Ids cited in prose: bracketed groups always, bare ids only when the notebook holds them. Quotations are skipped. */
export function citedIds(text: string | null | undefined, known: (id: string) => boolean): string[] {
  if (!text) return [];
  const out = new Set<string>();
  for (const hit of findReferences(citedProse(text), known)) for (const ref of hit.refs) out.add(ref.id.split("§")[0]);
  return [...out];
}

// --- notes -------------------------------------------------------------------------------------

export type ScopeKey = "as-worded" | "narrower" | "adjacent" | "empty" | "unspecified";

export const SCOPES: { key: ScopeKey; label: string; meaning: string }[] = [
  { key: "as-worded", label: "As worded", meaning: "Answers the question as it is worded." },
  { key: "narrower", label: "Narrower", meaning: "Answers a narrower question than the one asked." },
  { key: "adjacent", label: "Adjacent", meaning: "Bears on a related question, not this one." },
  { key: "empty", label: "Empty probe", meaning: "A search that came back with nothing usable." },
  { key: "unspecified", label: "Scope not recorded", meaning: "The note does not say how it bears on the question." },
];

export const SCOPE_BY_KEY = new Map(SCOPES.map((s) => [s.key, s]));

/** Why a probe came back empty, in plain words. flip's own causes. */
export const EMPTY_CAUSES: Record<string, string> = {
  "corpus-gap": "the available records lack the evidence",
  "bad-reformulation": "the search asked the wrong question",
  "entity-collision": "the search found a different person or thing",
  saturated: "further searching only repeated what was held",
};

export function scopeOf(note: Pick<QuestionEvidence, "answers" | "zero_yield">): ScopeKey {
  if (note.zero_yield) return "empty";
  if (note.answers === "as-worded" || note.answers === "narrower" || note.answers === "adjacent") return note.answers;
  return "unspecified";
}

/** The scope in words, with the cause of an empty probe. */
export function scopeLabel(note: Pick<QuestionEvidence, "answers" | "zero_yield">): string {
  const key = scopeOf(note);
  if (key === "empty") return `Empty probe: ${EMPTY_CAUSES[note.zero_yield!] ?? note.zero_yield!.replace(/-/g, " ")}`;
  return SCOPE_BY_KEY.get(key)!.label;
}

export type NoteFilter = { scope?: string; cites?: string; term?: string };
export type IndexedNote = { note: QuestionEvidence; index: number };

/** Notes in recorded order, filtered by scope, by a cited source and by words. Each keeps its position. */
export function filterNotes(notes: QuestionEvidence[], filter: NoteFilter, sources: Map<string, { title?: string }>): IndexedNote[] {
  return notes
    .map((note, index) => ({ note, index }))
    .filter(({ note }) => (!filter.scope || scopeOf(note) === filter.scope) && (!filter.cites || note.sources.includes(filter.cites)) && matchesNote(note, filter.term ?? "", sources));
}

export function scopeCounts(notes: QuestionEvidence[]): Map<ScopeKey, number> {
  const counts = new Map<ScopeKey, number>();
  for (const note of notes) counts.set(scopeOf(note), (counts.get(scopeOf(note)) ?? 0) + 1);
  return counts;
}

/** A note's address on the page; notes written before flip gave them anchors use their position. */
export const noteKey = (note: QuestionEvidence, index: number) => note.anchor || `n${index + 1}`;

/**
 * Who wrote a note, when the trail says. flip's note record carries no author; the trail does
 * when the note was added through the workbench. Matched on the question, the day, and the
 * start of the text; anything ambiguous is left unattributed.
 */
export function noteAuthors(qid: string, notes: QuestionEvidence[], events: TrailEvent[]): Map<number, string> {
  const out = new Map<number, string>();
  const candidates = events.filter((e) => e.ref === qid && (e.op === "question.evidence" || e.op === "question.note") && e.by);
  notes.forEach((note, index) => {
    const head = note.text.slice(0, 40).trim();
    const hits = candidates.filter((e) => e.at.slice(0, 10) === note.date && head && e.text.includes(head.slice(0, 24)));
    if (hits.length === 1) out.set(index, hits[0].by!);
  });
  return out;
}

// --- what bears on a question ------------------------------------------------------------------

/**
 * The claims that bear on a question: those its recorded answer cites, those cited in its notes,
 * and those whose evidence includes a source its notes cite. Each with the reason it is here.
 */
export function bearingClaims(question: Question, snap: Pick<Snapshot, "claims" | "answers">, known: (id: string) => boolean): { claim: Claim; why: "answer" | "note" | "source" }[] {
  const answer = answerOf(question, snap.answers);
  const inAnswer = new Set(citedIds(answer, known));
  const notes = question.evidence ?? [];
  const inNotes = new Set(notes.flatMap((n) => citedIds(n.text, known)));
  const sources = new Set(notes.flatMap((n) => n.sources));
  const out: { claim: Claim; why: "answer" | "note" | "source" }[] = [];
  for (const claim of snap.claims) {
    if (inAnswer.has(claim.id)) out.push({ claim, why: "answer" });
    else if (inNotes.has(claim.id)) out.push({ claim, why: "note" });
    else if ([...claim.sources, ...(claim.about ?? [])].some((s) => sources.has(s))) out.push({ claim, why: "source" });
  }
  return out;
}

export type QuestionStanding = {
  claims: number;
  established: number;
  /** Items (claims, and sources they rest on) a person must look at now. */
  needsYou: number;
  provisional: boolean;
  line: string;
};

/** One line on where a question stands: "2 of 5 claims established; 1 item needs you". */
export function questionStanding(question: Question, snap: Pick<Snapshot, "claims" | "answers">, assessments: Map<string, Assessment> | null, known: (id: string) => boolean): QuestionStanding {
  const bearing = bearingClaims(question, snap, known);
  const views = bearing.map(({ claim }) => standingOf(claim, assessments));
  const established = views.filter((v) => v.standing === "established").length;
  const waiting = new Set<string>();
  if (assessments) {
    bearing.forEach(({ claim }, i) => {
      if (views[i].settled === "waiting") waiting.add(claim.id);
      for (const sid of claim.sources) {
        const a = assessments.get(sid);
        if (a && fromAssessment(a).settled === "waiting") waiting.add(sid);
      }
    });
  }
  const parts: string[] = [];
  if (!bearing.length) parts.push((question.evidence?.length ?? 0) ? "No claim bears on it yet" : "Nothing recorded yet");
  else parts.push(`${established} of ${bearing.length} claim${bearing.length === 1 ? "" : "s"} established`);
  if (waiting.size) parts.push(`${waiting.size} item${waiting.size === 1 ? " needs" : "s need"} you`);
  return { claims: bearing.length, established, needsYou: waiting.size, provisional: !assessments, line: parts.join("; ") };
}

/** The standards' next move in plain words: no actor prefix, no command line. */
export function plainMove(next: string | null | undefined): string {
  return (next ?? "")
    .replace(/^\s*(agent|person|you)\s*:\s*/i, "")
    .replace(/\s*\((?:flip|stringer)\s[^)]*\)/g, "")
    .replace(/\s+/g, " ")
    .trim()
    .replace(/^./, (c) => c.toUpperCase());
}

export type Missing = { claim: Claim; view: StandingView; need: string };

/**
 * For a question without an answer: what is established, and for the rest what is missing,
 * split by whose move it is: a person's (an exception or a call only a person makes), contested,
 * or the agent's next step (shown together, since nobody has to decide anything about them).
 */
export function towardAnAnswer(bearing: { claim: Claim }[], assessments: Map<string, Assessment> | null) {
  const established: { claim: Claim; view: StandingView }[] = [];
  const yours: Missing[] = [];
  const contested: Missing[] = [];
  const agents: Missing[] = [];
  for (const { claim } of bearing) {
    const view = standingOf(claim, assessments);
    if (view.standing === "set aside") continue;
    if (view.standing === "established") {
      established.push({ claim, view });
      continue;
    }
    const row = { claim, view, need: plainMove(view.why || view.next || view.reasons[0]) || "Not recorded." };
    if (view.standing === "contested") contested.push(row);
    else if (view.settled === "waiting") yours.push(row);
    else agents.push(row);
  }
  return { established, yours, contested, agents, missing: [...yours, ...contested, ...agents] };
}

// --- since the answer was written ----------------------------------------------------------------

export type Receipt = { kind?: string; status?: string; grade?: string };

export type SinceRow = { id: string; was?: string; now: string; standing?: StandingView; detail: string };

/**
 * Claims the answer cites whose record has moved since it was written. With an evidence receipt
 * saved alongside the version, compare flip's status then and now; without one, list the
 * changes the trail records on those claims since then. A cited claim that is now contested
 * or set aside is always listed.
 */
export function sinceWritten({
  cited,
  claims,
  assessments,
  receipt,
  at,
  events,
}: {
  cited: string[];
  claims: Claim[];
  assessments: Map<string, Assessment> | null;
  receipt?: Record<string, Receipt> | null;
  at?: string | null;
  events: TrailEvent[];
}): { rows: SinceRow[]; basis: "receipt" | "trail" | "none" } {
  const byId = new Map(claims.map((c) => [c.id, c]));
  const rows = new Map<string, SinceRow>();
  const ids = cited.filter((id) => byId.has(id));
  const basis = receipt ? "receipt" : at ? "trail" : "none";
  for (const id of ids) {
    const claim = byId.get(id)!;
    const standing = standingOf(claim, assessments);
    const then = receipt?.[id]?.status;
    if (receipt && then && then !== claim.status) rows.set(id, { id, was: then, now: claim.status, standing, detail: `flip recorded it as ${then} when this was written; it is ${claim.status} now.` });
    if (standing.standing === "contested" || standing.standing === "set aside") {
      const prior = rows.get(id);
      rows.set(id, { id, was: prior?.was, now: claim.status, standing, detail: [prior?.detail, `It is ${standing.standing} now.`].filter(Boolean).join(" ") });
    }
  }
  if (!receipt && at) {
    for (const e of events) {
      if (!e.ref || !ids.includes(e.ref) || e.at <= at || !e.op?.startsWith("claim.")) continue;
      const claim = byId.get(e.ref)!;
      const prior = rows.get(e.ref);
      const line = `${e.verb} ${e.text}`.trim();
      rows.set(e.ref, { id: e.ref, now: claim.status, standing: standingOf(claim, assessments), detail: [prior?.detail, line].filter(Boolean).join(" · ") });
    }
  }
  return { rows: [...rows.values()], basis };
}

// --- reporting ---------------------------------------------------------------------------------

export type Step = { kind: string; text: string; by?: string; at?: string; source?: string; attribution?: string };
export type Assignment = { id: string; route: string; holder: string; prompt: string; test?: string; terms?: string; by?: string; at?: string; steps: Step[] };

export const STEP_WORD: Record<string, string> = {
  asked: "Asked",
  reply: "Reply",
  declined: "Declined",
  "no-reply": "No reply",
  finding: "Finding",
};

export const ROUTE_WORD: Record<string, string> = {
  records: "Trace the record",
  interview: "Interview",
  response: "Seek a response",
  replicate: "Reproduce a result",
  rival: "Test a rival explanation",
};

export function assignmentsOf(question: Question): Assignment[] {
  const list = Array.isArray(question.reporting) ? question.reporting : [];
  return list
    .filter((a) => a && typeof a.id === "string")
    .map((a) => ({ ...a, steps: Array.isArray(a.steps) ? a.steps : [] }));
}

/** Where an assignment has got to, in a few words. */
export function assignmentState(a: Assignment): string {
  const last = a.steps.at(-1);
  if (!last) return "Assigned; nothing done yet";
  if (last.kind === "reply") return "Replied";
  if (last.kind === "asked") return "Asked; waiting";
  return STEP_WORD[last.kind] ?? last.kind;
}

/**
 * flip records a paired exchange (`--asked` with a reply) as an `asked` step followed by the
 * reply at the same moment. Show each pair once: the question asked, and the reply under it.
 */
export function timeline(a: Assignment): { step: Step; asked?: string }[] {
  const out: { step: Step; asked?: string }[] = [];
  a.steps.forEach((step, i) => {
    const next = a.steps[i + 1];
    if (step.kind === "asked" && next?.kind === "reply" && next.at === step.at && next.by === step.by) return;
    const prev = a.steps[i - 1];
    if (step.kind === "reply" && prev?.kind === "asked" && prev.at === step.at && prev.by === step.by) out.push({ step, asked: prev.text });
    else out.push({ step });
  });
  return out;
}

// --- links -------------------------------------------------------------------------------------

/* eslint-disable @typescript-eslint/no-explicit-any */
export type Linked = {
  readerQuestions: { id: string; text: string; audience?: string; audienceName?: string }[];
  beats: { projection: string; title?: string; id: string; says?: string; why: string }[];
  claims: string[];
  siblings: Question[];
};

/** The question in context, from the notebook and the story records the picture carries. */
export function linkedTo(question: Question, snap: Pick<Snapshot, "claims" | "answers" | "questions">, story: Record<string, any> | undefined, known: (id: string) => boolean): Linked {
  const audiences: any[] = Array.isArray(story?.audiences?.audiences) ? story!.audiences.audiences : [];
  const fromAudiences = [...audiences.flatMap((a) => (Array.isArray(a.questions) ? a.questions.map((q: any) => ({ ...q, audienceName: a.name })) : [])), ...(Array.isArray(story?.audiences?.orphans) ? story!.audiences.orphans : [])];
  const fromOutline: any[] = Array.isArray(story?.outline?.readerQuestions) ? story!.outline.readerQuestions : [];
  const seen = new Set<string>();
  const readerQuestions = [...fromAudiences, ...fromOutline]
    .filter((rq) => rq && rq.question === question.id && !rq.withdrawn && !seen.has(rq.id) && seen.add(rq.id))
    .map((rq) => ({ id: rq.id, text: rq.text, audience: rq.audience, audienceName: rq.audienceName }));
  const claims = citedIds(answerOf(question, snap.answers), known).filter((id) => snap.claims.some((c) => c.id === id));
  const rqs = new Set(readerQuestions.map((r) => r.id));
  const projections: any[] = Array.isArray(story?.outline?.projections) ? story!.outline.projections : [];
  const beats: Linked["beats"] = [];
  for (const p of projections) {
    for (const b of Array.isArray(p.beats) ? p.beats : []) {
      const serves = (b.reader_questions ?? []).filter((id: string) => rqs.has(id));
      const rests = (b.claims ?? []).filter((id: string) => claims.includes(id));
      if (serves.length || rests.length)
        beats.push({
          projection: p.id,
          title: p.title,
          id: b.id,
          says: b.says,
          why: [serves.length && `answers ${serves.join(", ")}`, rests.length && `uses ${rests.join(", ")}`].filter(Boolean).join("; "),
        });
    }
  }
  return { readerQuestions, beats, claims, siblings: orderQuestions(snap.questions.filter((q) => q.id !== question.id)) };
}

// --- a passage brought from the reader ---------------------------------------------------------

/** The note text for a passage quoted from the reader: the quotation, fenced, and a link back to it. */
export function quotedNote(quote: string, reference: string, address: string): string {
  return `${quotedMarkdown(quote)}\n\n[${reference}](<${address}>)`;
}

// --- answers -----------------------------------------------------------------------------------

/** The version an edit is based on: the last saved revision, or v0 for an answer never revised. */
export const baseVersion = (question: Question) => question.answer_revisions?.at(-1)?.version ?? "v0";

/** An edit is stale when the answer moved under it: another version was saved, or the text changed. */
export const isStale = (draft: { base: string; original: string }, base: string, current: string) => draft.base !== base || draft.original.trim() !== current.trim();

/** The comparison pair in the address, `v1..v2`. */
export function parsePair(value: string | null, versions: string[]): [string, string] | null {
  if (!value) return null;
  const [a, b] = value.split("..");
  return versions.includes(a) && versions.includes(b) ? [a, b] : null;
}

/** The pair to open first: the last two versions. */
export function defaultPair(versions: string[]): [string, string] | null {
  if (versions.length < 2) return null;
  return [versions.at(-2)!, versions.at(-1)!];
}

/** Ids cited in one text and not the other. */
export function citationChanges(before: string, after: string, known: (id: string) => boolean) {
  const a = citedIds(before, known),
    b = citedIds(after, known);
  return { added: b.filter((id) => !a.includes(id)), removed: a.filter((id) => !b.includes(id)) };
}

/** The next day the reporter might look again: an ISO date `days` after `from`. */
export function plusDays(from: Date, days: number): string {
  return new Date(from.getTime() + days * 864e5).toISOString().slice(0, 10);
}

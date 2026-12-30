// The audience screen's reading of the backend's picture: how many of an audience's questions
// are answered (by the standing of the claims that answer them), and what each question needs next.

export type StandingWord = "established" | "probable" | "contested" | "not established";

export type Coverage = {
  state: "answered" | "in play" | "set aside" | "unlinked";
  verified: string[];
  open: string[];
  aside: string[];
  missing: string[];
  standing?: StandingWord | null;
  standings?: Record<string, StandingWord>;
};

export type ReaderQuestion = {
  id: string;
  audience: string;
  text: string;
  question?: string;
  claims: string[];
  locked_at?: string;
  locked_by?: string;
  withdrawn?: { at: string; by: string; reason: string };
  coverage: Coverage;
};

export type Audience = {
  id: string;
  name: string;
  who: string;
  wants: string;
  loses_them: string;
  register: string;
  knows: string[];
  lacks: string[];
  believes_wrongly: string[];
  outcome: string;
  form: string;
  questions: ReaderQuestion[];
  counts: { total: number; locked: number; withdrawn: number };
};

export type Picture = { audiences: Audience[]; orphans: ReaderQuestion[] };

export const live = (q: ReaderQuestion): boolean => !q.withdrawn;

/** The weakest standing first, for sorting a table of questions by what needs attention. */
export const ORDER: Record<string, number> = { contested: 0, "not established": 1, probable: 2, established: 3 };

export type Tally = { total: number; answered: number; locked: number; unlocked: number; unlinked: number; by: Record<StandingWord, number> };

/** "Answered" means the claims that answer the question are established, by standard or by a person. */
export function tally(a: Pick<Audience, "questions">): Tally {
  const qs = a.questions.filter(live);
  const by: Tally["by"] = { established: 0, probable: 0, contested: 0, "not established": 0 };
  let unlinked = 0;
  for (const q of qs) {
    const s = q.coverage.standing;
    if (!q.claims.length || !s) unlinked++;
    else by[s]++;
  }
  return { total: qs.length, answered: by.established, locked: qs.filter((q) => q.locked_at).length, unlocked: qs.filter((q) => !q.locked_at).length, unlinked, by };
}

/** "4 of 7 answered", or what to do when there is nothing to count. */
export function headline(t: Tally): string {
  if (!t.total) return "No questions yet";
  return `${t.answered} of ${t.total} answered`;
}

/** The rest of the header line, only the parts that are not zero. */
export function breakdown(t: Tally): string[] {
  const out: string[] = [];
  if (t.by.contested) out.push(`${t.by.contested} contested`);
  if (t.by.probable) out.push(`${t.by.probable} probable`);
  if (t.by["not established"]) out.push(`${t.by["not established"]} not established`);
  if (t.unlinked) out.push(`${t.unlinked} not pursued yet`);
  return out;
}

/** What a question needs, in a sentence: the next move on it. */
export function nextMove(q: ReaderQuestion): string {
  if (q.withdrawn) return "Withdrawn, kept as it was.";
  const s = q.coverage.standing;
  if (!q.question && !q.claims.length) return "Not pursued yet. Pursue it to open a notebook question for it.";
  if (!q.claims.length) return "Pursued, but no claim answers it yet.";
  if (q.coverage.missing.length && !q.coverage.verified.length && !q.coverage.open.length) return "Linked claims are not in this notebook.";
  if (s === "established") return "Answered.";
  if (s === "contested") return "A linked claim is contested. Look at it before anything is said.";
  if (s === "probable") return "The evidence leans, but no standard or person has settled it.";
  return "The claims that answer it are not established yet.";
}

/** What to say under the standing, only where the standing alone does not: the answer is on its way but not there. */
export function standingNote(q: ReaderQuestion): string {
  if (q.withdrawn || !q.claims.length) return "";
  const s = q.coverage.standing;
  if (s === "established") return "";
  return nextMove(q);
}

export const FORM_WORDS: Record<string, string> = {
  answer: "Answer",
  alert: "Alert",
  update: "Update",
  explainer: "Explainer",
  comparison: "Comparison",
  review: "Review",
  dispatch: "Dispatch",
  investigation: "Investigation",
  correction: "Correction",
  data: "Data release",
};

export const splitLines = (text: string): string[] =>
  text
    .split(/\r?\n/)
    .map((l) => l.replace(/\s+/g, " ").trim())
    .filter(Boolean);

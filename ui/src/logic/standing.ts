// Where a claim stands and how it was settled, in the design's vocabulary: established,
// probable, contested, not established; settled by standard, by default, by sample, by a
// person, or waiting on a person. The desk's standards decide this on the server
// (`GET /api/nb/{slug}/assessments`). Where that read is not available, `provisional` reads
// flip's own status instead and says that it did, and what it could not determine.
import type { Assessment, Check, Claim, StandingWord } from "@/logic/types";
import { adverseFinding } from "@/logic/claim-review";

/** How an item was settled. `waiting` is an item a person must act on now; `unknown` is "not recorded". */
export type Settled = "standard" | "default" | "sample" | "person" | "waiting" | "unknown";

export type StandingView = {
  /** One of the four words, or `set aside` for a claim flip has withdrawn. */
  standing: StandingWord | "set aside";
  settled: Settled;
  rule: string | null;
  reasons: string[];
  checks: Check[];
  /** True when read from flip's status because the desk's standards were not available. */
  provisional: boolean;
  next?: string | null;
  why?: string | null;
  loadBearing?: string[];
  adverse?: string;
};

export const SET_ASIDE = ["false-positive", "retracted", "superseded"];

export const STANDING_LABEL: Record<StandingView["standing"], string> = {
  established: "Established",
  probable: "Probable",
  contested: "Contested",
  "not established": "Not established",
  "set aside": "Set aside",
};

export const STANDING_MEANING: Record<StandingView["standing"], string> = {
  established: "Meets a written standard, or a person has ruled it so.",
  probable: "The evidence leans this way, but no standard or person has settled it.",
  contested: "Something contrary is on record, or a check found a mismatch.",
  "not established": "The evidence held so far does not settle it either way.",
  "set aside": "Withdrawn in the notebook; kept on the record so the reasoning survives.",
};

export const SETTLED_LABEL: Record<Settled, string> = {
  standard: "By standard",
  default: "By default",
  sample: "By sample",
  person: "By a person",
  waiting: "Waiting on a person",
  unknown: "Not recorded",
};

export const SETTLED_MEANING: Record<Settled, string> = {
  standard: "A written rule the desk owns, checked mechanically.",
  default: "The agent goes ahead; the work appears in its digest and can be stopped or undone.",
  sample: "Settled by standard and then checked by a person in a random sample.",
  person: "A person made this call.",
  waiting: "A person must look at this: no rule can settle it, or a check could not decide.",
  unknown: "How this was settled is not recorded here.",
};

/** The server's assessment, in the words the interface shows. */
export function fromAssessment(a: Assessment): StandingView {
  const settled: Settled = a.way === "exception" || (a.way === "person" && a.awaiting) ? "waiting" : a.way;
  return {
    standing: a.set_aside ? "set aside" : (a.standing ?? "not established"),
    settled,
    rule: a.rule,
    reasons: a.reasons ?? [],
    checks: a.checks ?? [],
    provisional: false,
    next: a.next,
    why: a.why,
    loadBearing: a.load_bearing,
    adverse: a.adverse,
  };
}

/**
 * A claim's standing read from flip's own record, for when the standards are not available.
 * Verified reads as established and a refuting test as contested; everything else is not
 * established. How it was settled is known only when a person's verification is recorded.
 */
export function provisional(claim: Claim): StandingView {
  const base = { rule: null, checks: [] as Check[], provisional: true };
  if (SET_ASIDE.includes(claim.status)) {
    return { ...base, standing: "set aside", settled: "unknown", reasons: [`flip records this claim as ${claim.status}.`] };
  }
  const adverse = adverseFinding(claim);
  if (adverse) {
    return { ...base, standing: "contested", settled: "unknown", reasons: [adverse, `flip records its status as ${claim.status}.`] };
  }
  const people = (claim.verified ?? []).filter((v) => v.by?.startsWith("human:"));
  if (claim.status === "verified") {
    const who = people.at(-1)?.by?.replace(/^human:/, "");
    return {
      ...base,
      standing: "established",
      settled: people.length ? "person" : "unknown",
      reasons: [
        "flip records this claim as verified.",
        people.length ? `Verified by ${who}.` : "Who verified it, and under which standard, is not recorded in the snapshot.",
      ],
    };
  }
  const sources = claim.sources?.length ?? 0;
  return {
    ...base,
    standing: "not established",
    settled: "unknown",
    reasons: [
      `flip records this claim as ${claim.status === "needs-2nd" ? "needing a second source" : claim.status}.`,
      sources ? `It cites ${sources} source${sources === 1 ? "" : "s"}; whether they meet a standard has not been checked here.` : "It cites no supporting source.",
    ],
  };
}

/** The claim's standing: the server's assessment when there is one, else the provisional reading. */
export function standingOf(claim: Claim, assessments: Map<string, Assessment> | null): StandingView {
  const assessed = assessments?.get(claim.id);
  return assessed ? fromAssessment(assessed) : provisional(claim);
}

/** Assessments by item id, from whatever shape the read returns. */
export function indexAssessments(data: unknown): Map<string, Assessment> | null {
  if (!data) return null;
  const list = Array.isArray(data) ? data : ((data as { assessments?: unknown }).assessments ?? (data as { items?: unknown }).items);
  if (!Array.isArray(list)) return null;
  return new Map((list as Assessment[]).filter((a) => a && typeof a.item === "string").map((a) => [a.item, a]));
}

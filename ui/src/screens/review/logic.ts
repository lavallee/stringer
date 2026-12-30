// Pure helpers for the review screen: a sample rate in words, each rule's switching state and
// why it moved, and the passages a settled claim rests on.
import type { RuleRecord, RuleState } from "@/screens/overview/reads";

/** 0.1 -> "1 in 10"; 1 -> "every item". */
export function rateWords(rate: number | undefined | null): string {
  if (rate == null || !Number.isFinite(rate) || rate <= 0) return "not sampled";
  if (rate >= 1) return "every item";
  const n = Math.round(1 / rate);
  return Math.abs(1 / n - rate) < 0.005 ? `1 in ${n}` : `${Math.round(rate * 100)} percent`;
}

export const MODE_WORDS: Record<string, string> = {
  normal: "Normal",
  tightened: "Tightened",
  reduced: "Relaxed",
  suspended: "Suspended",
};

const MOVE_WHY: Record<string, string> = {
  "normal>tightened": "Tightened after two of the last five audits disagreed.",
  "tightened>normal": "Back to normal after five agreements in a row.",
  "normal>reduced": "Relaxed after ten agreements in a row.",
  "reduced>normal": "Back to normal after an audit disagreed.",
  "tightened>suspended": "Suspended after five disagreements while tightened: what it would settle goes to people until a new version is adopted.",
};

/** One line on why a rule samples at the rate it does. */
export function whyRate(state: RuleState | undefined, record: RuleRecord | undefined): string {
  const last = state?.switches?.at(-1);
  if (last) return MOVE_WHY[`${last.from}>${last.to}`] ?? `Moved from ${last.from} to ${last.to} after ${last.after} audits.`;
  const audited = record?.audited ?? state?.results?.length ?? 0;
  if (!audited) return "The starting rate: no audit has moved it yet.";
  const results = state?.results ?? [];
  let run = 0;
  for (let i = results.length - 1; i >= 0 && results[i] === "agree"; i--) run++;
  if ((state?.mode ?? "normal") === "normal") {
    if (run) return `${run} agreement${run === 1 ? "" : "s"} in a row; ten in a row relax it.`;
    return `${audited} audit${audited === 1 ? "" : "s"} so far; two disagreements in five tighten it.`;
  }
  if (state?.mode === "tightened") return `${run} agreement${run === 1 ? "" : "s"} in a row; five return it to normal.`;
  return `${audited} audit${audited === 1 ? "" : "s"} so far.`;
}

export type Passage = { claim: string; source: string; text: string; by?: string; at?: string; withdrawn?: unknown };

/** The recorded passages of one claim, from `story/passages.json`'s text; withdrawn ones left out. */
export function passagesOf(json: string | null | undefined, claim: string): Passage[] {
  if (!json) return [];
  try {
    const data = JSON.parse(json) as { passages?: Passage[] };
    return (data.passages ?? []).filter((p) => p && p.claim === claim && !p.withdrawn && typeof p.text === "string");
  } catch {
    return [];
  }
}

/** A claim id as typed: "c3", " C3 " -> "C3"; anything else -> null. */
export function claimId(typed: string): string | null {
  const m = /^\s*c?(\d+)\s*$/i.exec(typed);
  return m ? `C${m[1]}` : null;
}

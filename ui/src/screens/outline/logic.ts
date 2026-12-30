// What the Outline screen makes of a projection: where it stands on its track and what moving
// on needs, each beat's readiness in words, the piece read whole with the agent's proposals in
// place, the review split into what blocks, what needs a ruling and what only warns, and the
// sign-off's conditions. Pure, so it is tested. Field names are the backend's
// (`features/outline.py`, `logic/outline.py`).
import type { Assessment } from "@/logic/types";

export const OUTLINE_STATES = ["planned", "outlined", "drafting", "drafted", "verification", "accepted"] as const;
export type OutlineState = (typeof OUTLINE_STATES)[number];

export const STATE_LABEL: Record<string, string> = {
  planned: "Planned",
  outlined: "Outlined",
  drafting: "Drafting",
  drafted: "Drafted",
  verification: "In verification",
  accepted: "Signed off",
  released: "Released",
  correcting: "Being corrected",
  superseded: "Superseded",
};

/** What reaching each state means, said once on the track. */
export const STATE_MEANS: Record<string, string> = {
  planned: "The piece exists: one audience, one form.",
  outlined: "Every beat says what it does for the reader and the one thing it tells them.",
  drafting: "Beats are being written.",
  drafted: "Every beat has its text.",
  verification: "The truth check passes and the beats are saved as a manuscript.",
  accepted: "An editor has signed it off.",
};

export const FORMS: { id: string; label: string; order: string[] }[] = [
  { id: "answer", label: "Answer", order: ["answer", "basis", "limits", "next"] },
  { id: "alert", label: "Alert", order: ["what happened", "who is affected", "what to do", "what is not known"] },
  { id: "update", label: "Update", order: ["what changed", "what it means", "what stands", "what is next"] },
  { id: "explainer", label: "Explainer", order: ["question", "short answer", "how it works", "what people get wrong", "what to watch"] },
  { id: "comparison", label: "Comparison", order: ["what is compared", "basis", "findings", "caveats"] },
  { id: "review", label: "Review", order: ["what was reviewed", "standard", "findings", "verdict"] },
  { id: "dispatch", label: "Dispatch", order: ["scene", "what was seen", "context", "what it leaves open"] },
  { id: "investigation", label: "Investigation", order: ["finding", "proof", "how it happened", "response", "stakes", "method"] },
  { id: "correction", label: "Correction", order: ["what was wrong", "what is right", "how it happened"] },
  { id: "data", label: "Data release", order: ["what the data is", "how to read it", "known issues", "how it was made"] },
];

export type Readiness = { state: "ready" | "connective" | "empty" | "waiting"; ready: boolean; held: { id: string; why: string }[]; note: string };
export type Proposal = { text: string; lacks?: string; at?: string };

export type Beat = {
  id: string;
  function: string;
  says: string;
  reader_questions: string[];
  claims: string[];
  connective?: boolean;
  corrects?: string[];
  figure?: string;
  draft?: string;
  drafted_from?: string;
  readiness?: Readiness;
  gate?: { pass: boolean; count: number };
  proposal?: Proposal;
};

export type Projection = {
  id: string;
  audience: string | null;
  form: string;
  title: string;
  state: string;
  beats: Beat[];
  definitions: { term: string; meaning: string }[];
  unknowns: string[];
  findings: { key: string; layer: string; ruling: string; by: string; at: string; note?: string }[];
  manuscript?: { version: string; text_sha?: string; sha256?: string; at?: string; by?: string };
  signoff?: { by: string; at: string; version: string; sha256?: string; acknowledged_lede?: string[] };
  gate?: { pass: boolean; count: number; sentences: number; unread_passages: number };
  manuscriptCurrent?: boolean;
  track?: { state: string; needs: string[] }[];
};

export type OutlinePicture = {
  audiences: { id: string; name: string; believes_wrongly?: string[] }[];
  readerQuestions: { id: string; audience: string; text: string; question?: string }[];
  figures: { id: string; title: string }[];
  projections: Projection[];
};

export type Finding = { layer: string; kind: string; beat?: string; quote?: string | null; message: string; key: string; ids?: string[]; warning?: boolean; ruling?: { ruling: string; by?: string; at?: string; note?: string } };
export type Layer = { id: string; label: string; ruling: boolean; held?: string; findings: Finding[] };
export type Critique = { layers: Layer[]; counts?: { rulings_open: number; warnings: number; dismissed: number }; text?: string };

export type PacketClaim = { id: string; text: string; value?: string; unit?: string; sources: { id: string; title?: string; grade?: string; values?: Record<string, string> }[]; beats: string[]; standing?: string | null; settled?: { way?: string | null; rule?: string | null; reason?: string } };
export type Packet = {
  claims: PacketClaim[];
  quotations: { ref: string; kind: string; text: string; attribution: string; question?: string; holder?: string }[];
  definitions: { term: string; meaning: string }[];
  unknowns: string[];
  withheld: { id: string; why: string; beats: string[] }[];
  unread_passages: string[];
};

export const stateIndex = (state: string) => OUTLINE_STATES.indexOf(state as OutlineState);

/** The next state the outline can move a piece to, and exactly what it still needs. Signing off is
 * not a move: it is the editor's act, shown on its own. */
export function nextMove(p: Projection): { to: OutlineState; needs: string[] } | null {
  const at = stateIndex(p.state);
  if (at < 0 || at >= OUTLINE_STATES.indexOf("verification")) return null;
  const to = OUTLINE_STATES[at + 1];
  const needs = p.track?.find((t) => t.state === to)?.needs ?? [];
  return { to, needs };
}

/** A beat's readiness in words: "Ready", or what holds it back and why. */
export function readinessWords(beat: Beat): { ready: boolean; text: string } {
  const r = beat.readiness;
  if (!r) return { ready: false, text: "Readiness not known" };
  if (r.state === "ready") return { ready: true, text: "Ready: every claim it rests on is established" };
  if (r.state === "connective") return { ready: true, text: "Connective: carries no facts" };
  if (r.state === "empty") return { ready: false, text: "Rests on no claim yet" };
  if (r.held.length) return { ready: false, text: `Held back by ${r.held.map((h) => `${h.id} (${h.why})`).join(", ")}` };
  return { ready: false, text: r.note };
}

/** The piece read whole: each beat's kept text, or the agent's proposal in its place. */
export function pieceWhole(beats: Beat[]): { beat: Beat; text: string; from: "kept" | "proposed" | "none" }[] {
  return beats.map((beat) => {
    if (beat.proposal?.text?.trim()) return { beat, text: beat.proposal.text, from: "proposed" as const };
    if (beat.draft?.trim()) return { beat, text: beat.draft, from: "kept" as const };
    return { beat, text: "", from: "none" as const };
  });
}

/** Beats the agent may draft now: ready, not connective-and-empty, with no text and no proposal waiting. */
export function draftable(beats: Beat[]): Beat[] {
  return beats.filter((b) => b.readiness?.state === "ready" && !b.draft?.trim() && !b.proposal);
}

/** The review, split: the truth check (blocks), findings that need a ruling, warnings (never block). */
export function splitReview(c: Critique | null | undefined) {
  const layers = c?.layers ?? [];
  const truth = layers.find((l) => l.id === "truth");
  const rulingLayers = layers.filter((l) => l.ruling && l.id !== "truth");
  const rulings = rulingLayers.flatMap((l) => l.findings);
  const held = rulingLayers.find((l) => l.held)?.held ?? "";
  const warningLayers = layers.filter((l) => !l.ruling).map((l) => ({ ...l, findings: l.findings.filter((f) => f.ruling?.ruling !== "dismissed") }));
  const warnings = warningLayers.reduce((n, l) => n + l.findings.length, 0);
  return { truth: truth?.findings ?? [], rulings, open: rulings.filter((f) => !f.ruling), held, warningLayers, warnings };
}

/** Established by a person's recorded ruling: then the lede needs no acknowledgement. */
export function ruledByPerson(a: Assessment | undefined | null): boolean {
  return Boolean(a && a.way === "person" && !a.awaiting && a.standing === "established");
}

export type Condition = { id: string; label: string; met: boolean; detail?: string };

/** The sign-off's conditions, with which are met. `acknowledged` is what this person has ticked. */
export function signoffConditions(p: Projection, review: ReturnType<typeof splitReview> | null, assessments: Map<string, Assessment> | null, acknowledged: Set<string>): { conditions: Condition[]; lede: string[] } {
  const lede = [...new Set(p.beats[0]?.claims ?? [])];
  const needAck = lede.filter((c) => !ruledByPerson(assessments?.get(c)));
  const gate = p.gate;
  const conditions: Condition[] = [
    { id: "state", label: "The piece is in verification", met: p.state === "verification" || p.state === "accepted", detail: p.state === "verification" || p.state === "accepted" ? undefined : `It is ${STATE_LABEL[p.state]?.toLowerCase() ?? p.state}.` },
    { id: "truth", label: "The truth check passes", met: Boolean(gate?.pass && gate.sentences > 0), detail: gate && !gate.pass ? `${gate.count} problem${gate.count === 1 ? "" : "s"} to fix.` : !gate?.sentences ? "No text to check yet." : undefined },
    { id: "manuscript", label: "The saved manuscript matches the beats", met: Boolean(p.manuscriptCurrent), detail: p.manuscript ? (p.manuscriptCurrent ? `Version ${p.manuscript.version}.` : `Version ${p.manuscript.version} no longer matches; assemble again.`) : "Not assembled yet." },
    {
      id: "rulings",
      label: "Every publishability finding has a ruling",
      met: Boolean(review) && !review!.held && review!.open.length === 0,
      detail: !review ? "The review has not loaded." : review.held ? "Waits for the truth check." : review.open.length ? `${review.open.length} open.` : undefined,
    },
    {
      id: "lede",
      label: lede.length ? `The lede's claims are read (${lede.join(", ")})` : "The lede rests on claims",
      met: lede.length > 0 && needAck.every((c) => acknowledged.has(c)),
      detail: !lede.length ? "The first beat cites no claim." : needAck.length ? `${needAck.filter((c) => !acknowledged.has(c)).length} of ${needAck.length} still to acknowledge below.` : "Each was ruled established by a person.",
    },
  ];
  return { conditions, lede: needAck };
}

/** A beat moved from the keyboard: the index it lands on, or null when it cannot move. */
export function moveTarget(index: number, length: number, by: -1 | 1): number | null {
  const to = index + by;
  return to < 0 || to >= length ? null : to;
}

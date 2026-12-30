// A browser review holds identifiers, judgments and revision coordinates. Notebook prose stays in flip.
import { citedProse } from "@/logic/prose-refs";

/* eslint-disable @typescript-eslint/no-explicit-any */
export type ReviewRow = { kind: "question" | "assignment" | "claim" | "source" | "draft"; id: string; question?: string; state?: string; [key: string]: any };
export type DeskChange = { kind: ReviewRow["kind"]; id: string; question?: string; text: string; removed?: boolean; from?: string; to?: string; note?: string; notes?: string[] };

export function deskReview(snapshot: any): ReviewRow[] {
  const rows: ReviewRow[] = [];
  const claims = new Map<string, any>(snapshot.claims.map((claim: any) => [claim.id, claim]));
  const knownSources = new Set(snapshot.sources.map((source: any) => source.id));
  const baseId = (id: string) => id.split("§")[0];
  for (const q of snapshot.questions) {
    const version = q.answer_revisions?.at(-1);
    const refs = new Set<string>((q.evidence ?? []).flatMap((note: any) => (note.sources ?? []).map(baseId)));
    for (const task of q.reporting ?? []) {
      for (const step of task.steps) if (step.source) refs.add(baseId(step.source));
    }
    const answer = (q.answer === undefined ? snapshot.answers?.[q.id] : q.answer) ?? "";
    for (const match of citedProse(answer).matchAll(/\b([A-Z]{1,2}\d+)\b/g)) {
      const id = match[1];
      const claim = claims.get(id);
      if (!claim && !knownSources.has(id)) continue;
      refs.add(id);
      for (const source of [...(claim?.sources ?? []), ...(claim?.about ?? [])]) refs.add(baseId(source));
    }
    rows.push({
      kind: "question",
      refs: [...refs],
      wording: textFingerprint(q.text ?? ""),
      surfaces: textFingerprint(q.resolves_via ?? []),
      triggers: textFingerprint(q.reopen_when ?? []),
      reviewBy: q.review_by ?? "",
      statusNote: textFingerprint(q.status_note ?? ""),
      id: q.id,
      state: q.status,
      version: version?.version ?? "",
      digest: version?.sha256 ?? "",
      notes: (q.evidence ?? []).flatMap((note: any) => (note.anchor ? [note.anchor] : [])),
    });
    for (const a of q.reporting ?? []) rows.push({ kind: "assignment", id: a.id, question: q.id, state: a.steps.at(-1)?.kind ?? "planned", count: a.steps.length });
  }
  for (const c of snapshot.claims)
    rows.push({ kind: "claim", id: c.id, state: c.status, exposure: c.exposure ?? "", count: c.corroboration, evidence: [...new Set(c.sources ?? [])].sort(), subjects: [...new Set(c.about ?? [])].sort() });
  for (const s of snapshot.sources) rows.push({ kind: "source", id: s.id, state: s.grade, digest: s.assessment_key ?? "", independence: s.independence ?? "", held: s.custody?.sha256 ?? "" });
  const current = snapshot.notebook.draft_versions?.find((v: any) => v.version === snapshot.draft?.version);
  if (current) rows.push({ kind: "draft", id: "Manuscript", version: current.version, digest: current.sha256 ?? current.fingerprint, fingerprint: current.fingerprint });
  return rows;
}

export const reviewKey = (r: { kind: string; question?: string; id: string }) => [r.kind, r.question, r.id].join("/");
const stepName: Record<string, string> = { asked: "question asked", reply: "reply received", declined: "declined", finding: "check recorded", "no-reply": "no reply recorded", planned: "planned" };

export function deskChanges(before: ReviewRow[], current: ReviewRow[]): DeskChange[] {
  const old = new Map(before.map((r) => [reviewKey(r), r]));
  const changes: DeskChange[] = [];
  for (const row of current) {
    const earlier = old.get(reviewKey(row));
    old.delete(reviewKey(row));
    const change = (text: string, extra: Partial<DeskChange> = {}) => changes.push({ kind: row.kind, id: row.id, question: row.question, text, ...extra });
    if (!earlier) {
      change(row.kind === "assignment" ? "New assignment · " + stepName[row.state!] : row.kind === "draft" ? "Manuscript " + row.version : "New " + row.kind);
      continue;
    }
    if (row.kind === "question") {
      if (earlier.wording !== undefined && row.wording !== earlier.wording) change("Question wording revised");
      if (earlier.surfaces !== undefined && row.surfaces !== earlier.surfaces) change("Where to look for an answer changed");
      if (earlier.triggers !== undefined && row.triggers !== earlier.triggers) change("Conditions for reopening changed");
      if (earlier.reviewBy !== undefined && row.reviewBy !== earlier.reviewBy) change("Review date · " + (earlier.reviewBy || "unscheduled") + " → " + (row.reviewBy || "unscheduled"));
      if (row.state !== earlier.state) change(earlier.state + " → " + row.state);
      else if (earlier.statusNote !== undefined && row.statusNote !== earlier.statusNote) change("Reason for current status revised");
      if (row.version !== earlier.version) change("Answer " + (earlier.version || "unsaved") + " → " + (row.version || "unavailable"), { from: earlier.version, to: row.version });
      else if (row.digest !== earlier.digest) change("Answer text changed at " + (row.version || "the current version"));
      const prev = new Set(earlier.notes),
        now = new Set(row.notes);
      const added = row.notes.filter((id: string) => !prev.has(id)),
        removed = earlier.notes.filter((id: string) => !now.has(id));
      if (added.length || removed.length)
        change(
          [added.length && added.length + " new or revised " + (added.length === 1 ? "note" : "notes"), removed.length && removed.length + " earlier " + (removed.length === 1 ? "note" : "notes") + " removed"]
            .filter(Boolean)
            .join(" · "),
          { note: added[0], notes: added },
        );
    } else if (row.kind === "assignment" && (row.count !== earlier.count || row.state !== earlier.state)) change((stepName[row.state!] || row.state) + " · step " + row.count);
    else if (row.kind === "claim") {
      if (row.state !== earlier.state) change(earlier.state + " → " + row.state);
      if (row.exposure !== earlier.exposure) change("Evidence check · " + (earlier.exposure || "unassessed") + " → " + (row.exposure || "unassessed"));
      for (const [field, label] of [
        ["evidence", "Evidence citations"],
        ["subjects", "Subject citations"],
      ] as const) {
        if (!Array.isArray(earlier[field])) continue;
        const added = row[field].filter((id: string) => !earlier[field].includes(id));
        const removed = earlier[field].filter((id: string) => !row[field].includes(id));
        if (added.length || removed.length) change(label + " · " + [added.length && "added " + added.join(", "), removed.length && "removed " + removed.join(", ")].filter(Boolean).join(" · "));
      }
      if (row.count !== earlier.count) change("Independent corroboration · " + (earlier.count ?? "inapplicable") + " → " + (row.count ?? "inapplicable"));
    } else if (row.kind === "source") {
      if (earlier.held !== undefined && row.held !== earlier.held) change(row.held ? "Held copy changed" : "Held copy no longer recorded");
      if (row.state !== earlier.state) change("Grade " + earlier.state + " → " + row.state);
      else if (row.digest !== earlier.digest || row.independence !== earlier.independence) change("Source assessment revised · grade " + row.state);
    } else if (row.kind === "draft" && (row.version !== earlier.version || row.digest !== earlier.digest))
      change(row.version === earlier.version ? "Manuscript text changed at " + row.version : earlier.version + " → " + row.version, { from: earlier.version, to: row.version });
    else if (row.kind === "draft" && earlier.fingerprint && row.fingerprint !== earlier.fingerprint) change("Working manuscript file updated at " + row.version);
  }
  for (const r of old.values()) changes.push({ kind: r.kind, id: r.id, question: r.question, text: "Removed from the current notebook", removed: true });
  const priority: Record<string, number> = { claim: 0, draft: 1, question: 2, assignment: 3, source: 4 };
  return changes.sort((a, b) => priority[a.kind] - priority[b.kind]);
}

/** Questions with an explicit link to the changed record at either review point. */
export function questionIndex(before: ReviewRow[], current: ReviewRow[]): Map<string, Set<string>> {
  const index = new Map<string, Set<string>>();
  for (const row of [...before, ...current]) {
    if (row.kind !== "question") continue;
    for (const ref of row.refs ?? []) {
      if (!index.has(ref)) index.set(ref, new Set());
      index.get(ref)!.add(row.id);
    }
  }
  return index;
}

export function relatedQuestions(change: DeskChange, index: Map<string, Set<string>>): string[] {
  if (change.kind === "question") return [change.id];
  if (change.kind === "assignment") return [change.question!];
  if (change.kind === "draft") return [];
  return [...(index.get(change.id) ?? [])];
}

/** Acknowledging a record advances only that record in the browser receipt. */
export function reviewRecord(before: ReviewRow[], current: ReviewRow[], change: DeskChange): ReviewRow[] {
  const identity = reviewKey(change);
  return [...before.filter((row) => reviewKey(row) !== identity), ...current.filter((row) => reviewKey(row) === identity)];
}

// Flip timestamps have one-second precision. Position in the append-only ledger
// distinguishes two edits to the same record by the same reporter in that second.
type TrailLike = { at?: string; op?: string; ref?: string | null; by?: string; verb?: string; text?: string; reason?: string; url?: string };
const eventKey = (event: TrailLike) => JSON.stringify([event.at, event.op, event.ref, event.by]);
// Check for rewritten wording at the same timestamp without storing notebook text.
function textFingerprint(value: unknown): string {
  let hash = 2166136261;
  const content = JSON.stringify(value);
  for (let i = 0; i < content.length; i++) hash = Math.imul(hash ^ content.charCodeAt(i), 16777619);
  return (hash >>> 0).toString(16);
}
function descriptionHash(event: TrailLike): string {
  return textFingerprint([event.verb, event.text, event.reason, event.url]);
}

export type ActivityCursor = { length: number; last: string; digest: string };

export function activityCursor(trail: TrailLike[]): ActivityCursor {
  const last = trail.at(-1);
  return { length: trail.length, last: last ? eventKey(last) : "", digest: last ? descriptionHash(last) : "" };
}

export function activityAfter<T extends TrailLike>(trail: T[], cursor: ActivityCursor | null | undefined): T[] | null {
  if (!cursor || !Number.isSafeInteger(cursor.length) || cursor.length < 0 || cursor.length > trail.length) return null;
  if (cursor.length && eventKey(trail[cursor.length - 1]) !== cursor.last) return null;
  if (cursor.length && cursor.digest && descriptionHash(trail[cursor.length - 1]) !== cursor.digest) return null;
  return trail.slice(cursor.length).filter((e) => e.op !== "source.read" && /^(source|question|claim|draft|decision|pass)\./.test(e.op ?? ""));
}

// Begin tracking newly introduced fields at their first observation. Keep all
// earlier comparison values, including records which have since disappeared.
export function extendReceipt(before: ReviewRow[], current: ReviewRow[]): ReviewRow[] {
  const latest = new Map(current.map((row) => [reviewKey(row), row]));
  let changed = false;
  const merged = before.map((row) => {
    const now = latest.get(reviewKey(row));
    if (!now || !Object.keys(now).some((k) => now[k] !== undefined && !(k in row))) return row;
    changed = true;
    return { ...now, ...row };
  });
  return changed ? merged : before;
}

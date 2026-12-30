// The data feature as the Datasets screen reads it (`GET /api/nb/{slug}/data`, and the
// notebook picture's `story.data`), and the plain words it says things in. Pure, so it is tested.

export type Issue = { id: string; title: string; severity: string | null; effect: string; misuse: string; instead: string; fields: string[] };
export type Field = { name: string; type: string; unit: string | null; description: string | null; missing: Record<string, string[]> | null; states: Record<string, number> | null };
export type Dataset = {
  id: string;
  title: string;
  publisher: string | null;
  release_id: string;
  current_release: string | null;
  pinned_at: string | null;
  pinned_by: string | null;
  pin_sha?: string;
  rows: number | null;
  redistribution: string | null;
  redistribute_to: string[];
  license: string | null;
  attribution: string | null;
  prohibited_uses: string[];
  issues: Issue[];
  fields: Field[];
  read: string;
};
export type Stated = { value: number; digits: number; text: string; recorded: boolean };
export type Spec = {
  from: string;
  op: string;
  metric?: string;
  x?: string;
  y?: string;
  control?: string;
  p?: number;
  where?: Record<string, string | string[]>;
  number?: string;
  recomputed?: number;
  rows?: number;
  used?: number;
  excluded?: Record<string, number>;
  pin?: { release_id?: string; manifest_sha256?: string };
  by?: string;
  at?: string;
};
export type NumberRow = { id: string; status: string; text: string; value: string | null; unit: string | null; numbers: Stated[]; derivations: Spec[] };
export type FigureSummary = { id: string; title: string; regionLabel: string; metrics: { id: string; label: string; unit: string | null; digits?: number }[] };
export type Held = { id: string; title: string; file: string; zip: boolean; bytes: number | null };
export type Inferred = { field: string; value: unknown; by: string; how: string };
export type DraftForm = {
  id: string;
  title?: string;
  description?: string;
  publisher?: string;
  cadence?: string;
  source?: { format?: string; delimiter?: string; editions?: { url?: string; label?: string }[] };
  shape?: { key?: string[]; fields?: { name: string; type?: string; unit?: string; description?: string; tokens?: Record<string, string> }[]; missing?: Record<string, string[]> };
  rights?: { redistribution?: string; license?: string };
  held?: { source?: string; entry?: string };
  [key: string]: unknown;
};
export type DataPicture = {
  role: { ready: boolean; detail: string; fix: string };
  datasets: Dataset[];
  drafts: string[];
  described: string[];
  numbers: NumberRow[];
  figures: FigureSummary[];
  held: Held[];
  ops: { op: string; args: string[] }[];
  settings?: { record_recomputation_in_flip?: boolean; auto_keep_reproducing_drafts?: boolean; accept_inferred_spec?: boolean };
  /** Derivations tried for a claim that did not reproduce its number, kept in the notebook's journal. */
  exceptions?: DerivationException[];
  /** The last time the agent was asked to draft derivations, and what came of it. */
  last_draft?: { ts: string; by: string; proposed: number; kept: number; refused: number; message?: string | null } | null;
  /** The agent's file-drop for derivations, and how much of it waits to be taken. */
  drop?: { file: string; pending: number };
  draftForms?: Record<string, DraftForm>;
  draftInferred?: Record<string, { inferred: Inferred[]; needs: string[] }>;
};
export type Tried = {
  claim: string;
  spec: Spec;
  result: { value: number | null; rows: number; used: number; excluded: Record<string, number>; error: string | null };
  stated: Stated | null;
  matches: string[];
  ok: boolean;
  reason: string | null;
};
export type DerivationException = {
  claim: string;
  number: string | null;
  stated?: string | null;
  result: number | null;
  reason: string;
  spec?: Partial<Spec> | null;
  via?: string | null;
  line?: number | null;
  by?: string | null;
  at?: string | null;
};
export type DraftAnswer = {
  by: "agent" | "none";
  proposals: (Partial<Tried> & { why?: string; kept?: boolean; note?: string; body?: Record<string, unknown> })[];
  kept: { claim: string; number: string; recomputed: number; by: string; check?: { recorded: boolean; why?: string } }[];
  exceptions: { claim: string; number: string | null; reason: string; result: number | null }[];
  message?: string;
  auto_keep?: boolean;
};

export const REDISTRIBUTION = ["allowed", "restricted", "prohibited", "unknown"] as const;
export type Redistribution = (typeof REDISTRIBUTION)[number];

/** Each choice for a dataset's rights, as a person would say it. */
export const REDISTRIBUTION_CHOICE: Record<Redistribution, { label: string; hint: string }> = {
  allowed: { label: "It may be republished", hint: "Its rows can go out with the story, under the licence below." },
  restricted: { label: "Only to some", hint: "It may be shared only with named people or bodies." },
  prohibited: { label: "It may not be republished", hint: "The story can use it, but only a pointer to it goes out." },
  unknown: { label: "Not known yet", hint: "Treated as not republishable until someone finds out." },
};

export const MISSING_WORDS: Record<string, string> = {
  suppressed: "withheld by the publisher (not a zero)",
  not_collected: "not collected",
  not_applicable: "cannot exist for this row",
  unknown: "meaning unknown",
};

/** Redistribution in plain words. */
export function redistributionWords(r: string | null | undefined, to: string[] = []): string {
  if (r === "allowed") return "may be republished";
  if (r === "restricted") return to?.length ? `may be shared only with ${to.join(", ")}` : "may be shared only with some";
  if (r === "prohibited") return "may not be republished";
  return "not known whether it may be republished";
}

export type Caveat = {
  id: string;
  known: boolean;
  title: string;
  release?: string;
  words: string;
  prohibited: string[];
  issues: Issue[];
};

/**
 * What must be said wherever these datasets are used: for each id ("<id>" or "dataset:<id>") the
 * notebook has pinned, its prohibited uses and known issues. Ids that are not pinned come back
 * with `known: false`, so a view says it could not find them rather than saying nothing.
 */
export function caveatsFor(ids: string[], data: Pick<DataPicture, "datasets"> | null | undefined): Caveat[] {
  const byId = new Map((data?.datasets ?? []).map((d) => [d.id, d]));
  const out: Caveat[] = [];
  for (const raw of [...new Set(ids.map((x) => String(x).replace(/^dataset:/, "")))]) {
    const d = byId.get(raw);
    if (!d) {
      out.push({ id: raw, known: false, title: raw, prohibited: [], issues: [], words: "not a dataset pinned in this notebook" });
      continue;
    }
    out.push({ id: d.id, known: true, title: d.title, release: d.release_id, words: redistributionWords(d.redistribution, d.redistribute_to), prohibited: d.prohibited_uses ?? [], issues: d.issues ?? [] });
  }
  return out;
}

/** "Do not …" without doubling the verb. */
export function prohibition(use: string): string {
  return "Do not " + use.trim().replace(/^do not\s+/i, "");
}

const ARG_WORD: Record<string, string> = { metric: "Field", x: "First field", y: "Second field", control: "Accounting for", p: "Quantile" };
export const argWord = (name: string) => ARG_WORD[name] ?? name;

/** The arguments an operation takes, with whether each is optional (`metric?`). */
export function argsFor(op: string, ops: DataPicture["ops"]): { name: string; optional: boolean }[] {
  return (ops.find((o) => o.op === op)?.args ?? []).map((a) => ({ name: a.replace(/\?$/, ""), optional: a.endsWith("?") }));
}

const OP_WORD: Record<string, string> = { count: "count", count_pairs: "count of pairs", sum: "sum", mean: "mean", median: "median", quantile: "quantile", min: "minimum", max: "maximum", spearman: "Spearman ρ", partial: "partial Spearman ρ" };
export const opWord = (op: string) => OP_WORD[op] ?? op.replace(/_/g, " ");

/** A derivation in one line: "median of income over figure town-air where county = Dunmore". */
export function describeSpec(s: Spec): string {
  const args = [s.metric, s.x, s.y].filter(Boolean).join(" and ");
  const control = s.control ? `, accounting for ${s.control}` : "";
  const p = s.p !== undefined ? ` (p ${s.p})` : "";
  const where = s.where && Object.keys(s.where).length ? ` where ${Object.entries(s.where).map(([k, v]) => `${k} = ${Array.isArray(v) ? v.join(" or ") : v}`).join(", ")}` : "";
  const from = s.from.replace(/^figure:/, "figure ").replace(/^dataset:/, "dataset ");
  return `${opWord(s.op)}${p}${args ? ` of ${args}` : s.op === "count" ? " of rows" : ""}${control} over ${from}${where}`;
}

/** What was left out of a computation for having no value, or "". */
export function excludedWords(ex?: Record<string, number>): string {
  const parts = Object.entries(ex ?? {}).filter(([, n]) => n > 0);
  return parts.length ? `Left out for having no value: ${parts.map(([k, n]) => `${n} ${k.replace(/_/g, " ")}`).join(", ")}.` : "";
}

/** A computed value as it is shown beside the stated one: up to eight significant digits. */
export function shown(v: number | null | undefined): string {
  return typeof v === "number" && Number.isFinite(v) ? String(Number(v.toPrecision(8))) : "—";
}

/** The pinned dataset a derivation reads, if it reads one. */
export function datasetOf(spec: Pick<Spec, "from">): string | null {
  return spec.from.startsWith("dataset:") ? spec.from.slice(8) : null;
}

export type Hand = "agent" | "person" | "standard" | "unknown";

/** Whose a recorded derivation is: the agent's (kept by the number standard) or a person's. */
export function handOfDerivation(d: Spec): Hand {
  const by = d.by ?? "";
  if (by.startsWith("agent:")) return "agent";
  if (by.startsWith("human:")) return "person";
  if (by.startsWith("tool:")) return "standard";
  return "unknown";
}

export type NumberTally = { claims: number; recorded: number; byAgent: number; byPerson: number; missing: number };

/** How the notebook's numbers stand: how many claims state one, and whose derivations reproduce them. */
export function tallyNumbers(rows: NumberRow[]): NumberTally {
  let recorded = 0;
  let byAgent = 0;
  let byPerson = 0;
  for (const r of rows) {
    if (!r.derivations.length) continue;
    recorded += 1;
    if (r.derivations.some((d) => handOfDerivation(d) === "agent")) byAgent += 1;
    if (r.derivations.some((d) => handOfDerivation(d) === "person")) byPerson += 1;
  }
  return { claims: rows.length, recorded, byAgent, byPerson, missing: rows.length - recorded };
}

/** The numbers a claim states that no derivation reproduces yet. */
export function unrecorded(r: NumberRow): Stated[] {
  if (r.value) return r.derivations.length ? [] : r.numbers;
  return r.numbers.filter((n) => !r.derivations.some((d) => d.number === n.text));
}

// --- bringing a dataset in -------------------------------------------------------------------

export type InferredSummary = {
  /** The description in sentences: title, publisher, what it is, the edition. */
  about: { label: string; value: string; how: string; by: string }[];
  /** Field types by type: "number" → ["traffic", "visits"]. */
  types: [string, string[]][];
  /** Markers read as missing values, and the state each was read as. */
  markers: { field: string; token: string; state: string }[];
  /** What pallet could not decide, kept as values. */
  review: string[];
  key: string | null;
  licence: string | null;
};

const ABOUT: [string, string][] = [
  ["title", "Title"],
  ["publisher", "Publisher"],
  ["description", "What it is"],
  ["source.editions.label", "Edition"],
  ["cadence", "How often it is published"],
  ["source.format", "Format"],
];

/** What the tool inferred, as a readable summary rather than a form. */
export function summarizeInferred(inferred: Inferred[]): InferredSummary {
  const about: InferredSummary["about"] = [];
  for (const [field, label] of ABOUT) {
    const x = inferred.find((i) => i.field === field);
    if (x && x.value !== null && x.value !== undefined && String(x.value) !== "") about.push({ label, value: String(x.value), how: x.how, by: x.by });
  }
  const types = new Map<string, string[]>();
  const markers: InferredSummary["markers"] = [];
  for (const x of inferred) {
    const m = /^shape\.fields\.(.+)\.type$/.exec(x.field);
    if (m) {
      const t = String(x.value ?? "unknown");
      types.set(t, [...(types.get(t) ?? []), m[1]]);
      continue;
    }
    const t = /^shape\.fields\.(.+)\.tokens\.(.+)$/.exec(x.field);
    if (t) markers.push({ field: t[1], token: t[2], state: String(x.value) });
  }
  const order = ["integer", "number", "date", "boolean", "string"];
  const rank = (t: string) => (order.includes(t) ? order.indexOf(t) : order.length);
  const sorted = [...types.entries()].sort((a, b) => rank(a[0]) - rank(b[0]) || a[0].localeCompare(b[0]));
  const key = inferred.find((i) => i.field === "shape.key")?.value;
  const licence = inferred.find((i) => i.field === "rights.license")?.value;
  return {
    about,
    types: sorted,
    markers,
    review: inferred.filter((i) => i.field === "shape.review_tokens").map((i) => String(i.value)),
    key: Array.isArray(key) ? key.join(", ") : key ? String(key) : null,
    licence: licence ? String(licence) : null,
  };
}

const NEED_WORDS: Record<string, string> = {
  "rights.redistribution": "Whether it may be republished",
  publisher: "Who publishes it: neither the file nor the notebook's record says",
};

/** What a person must still give, in words, without the rights (asked for on its own). */
export function needsWords(needs: string[]): string[] {
  return needs.filter((n) => n !== "rights.redistribution").map((n) => NEED_WORDS[n] ?? n);
}

const TYPE_WORD: Record<string, string> = { integer: "whole numbers", number: "numbers", date: "dates", boolean: "yes or no", string: "text" };
export const typeWord = (t: string) => TYPE_WORD[t] ?? t;

/** The steps of bringing a dataset in, in order, with what each does. */
export const ACQUIRE_STEPS: { step: string; label: string }[] = [
  { step: "capture", label: "Capture the bytes" },
  { step: "shape", label: "Shape the rows" },
  { step: "release", label: "Make a release" },
  { step: "pin", label: "Pin it to this notebook" },
];

export type StepState = "done" | "failed" | "running" | "waiting";

/** Where each acquire step stands, from the job's progress and result. */
export function acquireSteps(
  progress: string,
  result: { ok?: boolean; steps?: { step: string; ok: boolean; message?: string }[] } | null,
  failed: boolean,
): { step: string; label: string; state: StepState; message?: string }[] {
  const reported = new Map((result?.steps ?? []).map((s) => [s.step, s]));
  const at = ACQUIRE_STEPS.findIndex((s) => s.step === progress);
  return ACQUIRE_STEPS.map((s, i) => {
    const r = reported.get(s.step);
    if (r) return { ...s, state: r.ok ? "done" : "failed", message: r.message };
    if (result) return { ...s, state: result.ok ? "done" : "waiting" };
    if (failed) return { ...s, state: i < at ? "done" : i === at ? "failed" : "waiting" };
    if (at < 0) return { ...s, state: i === 0 ? "running" : "waiting" };
    return { ...s, state: i < at ? "done" : i === at ? "running" : "waiting" };
  });
}

/** A dataset id from a file name, as the server would choose it (lowercase, dots and dashes). */
export function idFrom(name: string): string {
  const base = name.replace(/\.[a-z0-9]+$/i, "").toLowerCase().replace(/[^a-z0-9._-]+/g, "-").replace(/^[^a-z0-9]+/, "").replace(/-+$/, "");
  return base.slice(0, 64) || "dataset";
}

/** Where an exception came from, in plain words. */
export function viaWords(via: string | null | undefined): string {
  if (via === "derivation-draft") return "asked for a draft";
  if (via && via.endsWith("derivations.jsonl")) return "from the agent's work";
  return "";
}

/** The exceptions still worth showing: those whose claim still has a number with no derivation. */
export function openExceptions(pic: DataPicture): DerivationException[] {
  return (pic.exceptions ?? []).filter((x) => pic.numbers.some((r) => r.id === x.claim && unrecorded(r).length > 0));
}

/** What the last draft came to, in a sentence. */
export function lastDraftWords(d: NonNullable<DataPicture["last_draft"]>): string {
  if (d.message) return d.message;
  const n = d.proposed;
  if (n === 0) return "The agent proposed nothing.";
  const kept = d.kept ? `${d.kept} reproduced ${d.kept === 1 ? "its number and was" : "their numbers and were"} kept as the agent's` : "none reproduced its number, so nothing was kept";
  return `The agent proposed ${n} derivation${n === 1 ? "" : "s"}; each was run against the data: ${kept}${d.refused ? `, and ${d.refused} did not reproduce` : ""}.`;
}

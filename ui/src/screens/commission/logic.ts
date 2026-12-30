// A commission as a form and back. Lists are one item per line; the standards a pursuit
// tightened are rows of a parameter and a value, nested again on the way out.

export type Commission = {
  signal?: string;
  question: string;
  reader_change: string;
  smallest_answer: string;
  answer_standard: string;
  rivals?: string[];
  stop_when?: string[];
  reopen_when?: string[];
  scope?: string;
  budget?: { sources?: number; runs?: number };
  standards?: Record<string, unknown>;
  commissioned_by?: string;
  commissioned_at?: string;
};

export type Form = {
  question: string;
  reader_change: string;
  smallest_answer: string;
  answer_standard: string;
  rivals: string;
  stop_when: string;
  reopen_when: string;
  scope: string;
  budget_sources: string;
  budget_runs: string;
  standards: { param: string; value: string }[];
};

export const FIELDS: {
  id: keyof Form & ("question" | "reader_change" | "smallest_answer" | "answer_standard" | "rivals" | "stop_when" | "reopen_when");
  label: string;
  hint: string;
  list?: boolean;
  optional?: boolean;
  short?: boolean;
}[] = [
  { id: "question", label: "The exact question", hint: "One question the pursuit will answer. It becomes the notebook title and its first question.", short: true },
  { id: "reader_change", label: "What changes for the reader", hint: "What a reader will know or be able to do once it is answered." },
  { id: "smallest_answer", label: "The smallest useful answer", hint: "The least that would still be worth publishing." },
  { id: "answer_standard", label: "The answer standard", hint: "What evidence an answer must rest on before it counts." },
  { id: "rivals", label: "Rival explanations", hint: "Other things that would explain the same signal. One per line.", list: true, optional: true },
  { id: "stop_when", label: "Stop when", hint: "Conditions under which the pursuit ends, answered or not. One per line.", list: true, optional: true },
  { id: "reopen_when", label: "Reopen when", hint: "What would make it worth picking up again. One per line.", list: true, optional: true },
];

export const splitLines = (text: string): string[] =>
  text
    .split(/\r?\n/)
    .map((l) => l.replace(/\s+/g, " ").trim())
    .filter(Boolean);

/** Dotted parameters back into the nested shape the backend takes. */
export function nest(rows: { param: string; value: unknown }[]): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const { param, value } of rows) {
    const parts = param.split(".").filter(Boolean);
    if (!parts.length) continue;
    let node = out;
    for (const p of parts.slice(0, -1)) node = (node[p] ??= {}) as Record<string, unknown>;
    node[parts.at(-1)!] = value;
  }
  return out;
}

export function flatten(value: unknown, prefix = ""): { param: string; value: unknown }[] {
  if (!value || typeof value !== "object" || Array.isArray(value)) return prefix ? [{ param: prefix, value }] : [];
  return Object.entries(value as Record<string, unknown>).flatMap(([k, v]) => flatten(v, prefix ? `${prefix}.${k}` : k));
}

/** A value typed into a field: JSON when it parses (4, true, ["A","B"], "exception"), otherwise the words as written. */
export function parseValue(text: string): unknown {
  const t = text.trim();
  if (!t) return "";
  try {
    return JSON.parse(t);
  } catch {
    return t;
  }
}

export const showValue = (v: unknown): string => (typeof v === "string" ? v : JSON.stringify(v));

export function toForm(c: Partial<Commission> | null | undefined): Form {
  return {
    question: c?.question ?? "",
    reader_change: c?.reader_change ?? "",
    smallest_answer: c?.smallest_answer ?? "",
    answer_standard: c?.answer_standard ?? "",
    rivals: (c?.rivals ?? []).join("\n"),
    stop_when: (c?.stop_when ?? []).join("\n"),
    reopen_when: (c?.reopen_when ?? []).join("\n"),
    scope: c?.scope ?? "",
    budget_sources: c?.budget?.sources != null ? String(c.budget.sources) : "",
    budget_runs: c?.budget?.runs != null ? String(c.budget.runs) : "",
    standards: flatten(c?.standards).map((r) => ({ param: r.param, value: showValue(r.value) })),
  };
}

/** The request body for a form: lists split, the budget as whole numbers, the standards nested. */
export function toBody(f: Form): Record<string, unknown> {
  const budget: Record<string, number> = {};
  if (f.budget_sources.trim()) budget.sources = Number(f.budget_sources);
  if (f.budget_runs.trim()) budget.runs = Number(f.budget_runs);
  return {
    question: f.question,
    reader_change: f.reader_change,
    smallest_answer: f.smallest_answer,
    answer_standard: f.answer_standard,
    rivals: splitLines(f.rivals),
    stop_when: splitLines(f.stop_when),
    reopen_when: splitLines(f.reopen_when),
    scope: f.scope,
    budget,
    standards: nest(f.standards.filter((r) => r.param.trim()).map((r) => ({ param: r.param.trim(), value: parseValue(r.value) }))),
  };
}

/** The first required field left empty, in the words the backend would use. */
export function missingField(f: Form): string | null {
  const miss = FIELDS.find((x) => !x.optional && !f[x.id].trim());
  return miss ? `The commission needs ${miss.label.toLowerCase()}.` : null;
}

/** A budget field is a whole number from 0 up; says what is wrong, or null. */
export function budgetProblem(text: string, what: string): string | null {
  if (!text.trim()) return null;
  const n = Number(text);
  return Number.isInteger(n) && n >= 0 && n <= 10000 ? null : `The budget for ${what} is a whole number from 0 to 10,000.`;
}

/** The backend refuses a loosening with this message; the form shows it beside the standards. */
export const isLoosening = (message: string): boolean => /only tighten/i.test(message);

const PARAM_WORDS: Record<string, string> = {
  "rules.background.min_independent_origins": "Independent origins a background claim needs",
  "rules.background.origin_min_grade": "Lowest grade for those independent sources",
  "rules.background.passage_min_grade": "Lowest grade for a single quoted passage",
  "rules.background.passage_min_coverage": "Share of the claim's words a quoted passage must carry",
  "rules.background.figures_must_appear": "Every figure must appear in a held copy",
  "rules.background.allow_passage_path": "One quoted passage may establish a background claim",
  "rules.document.min_passage_words": "Shortest passage that can establish a claim about a document",
  "rules.document.min_coverage": "Share of the claim's words a document passage must carry",
  "rules.document.figures_in_passage": "Every figure must be in the passage",
  "rules.document.require_subject_citation": "The claim must cite the document it is about",
  "rules.number.require_pin": "A computed number needs pinned data",
  "rules.number.accept_figure_sources": "A figure from its source can stand for a derivation",
  "rules.quotation.min_words": "Shortest quotation settled by exact match",
  "load_bearing.answer_cites": "Claims the recorded answer cites are a person's",
  "load_bearing.first_beat": "Claims in a piece's first beat are a person's",
  "load_bearing.flip_flag": "Claims flip marks load-bearing are a person's",
  thin_evidence: "Claims on thin evidence go to",
  "sample.rate": "Share of settled items a person checks",
  "sample.floor": "Lowest share a person checks",
  "sample.minimum": "Fewest items a person checks",
};

/** A standards parameter in plain words. */
export function paramWords(param: string): string {
  if (PARAM_WORDS[param]) return PARAM_WORDS[param];
  if (/^always_person\./.test(param)) return `${param.split(".")[1].replace(/_/g, " ")}: always a person's`;
  const last = param.split(".").at(-1) ?? param;
  return last.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
}

/** A value for people: true as "required", ratios as percentages when the parameter is one. */
export function valueWords(param: string, v: unknown): string {
  if (typeof v === "boolean") return v ? "yes" : "no";
  if (typeof v === "number" && /coverage|rate|floor|tightened|reduced/.test(param) && v > 0 && v <= 1) return `${Math.round(v * 100)} percent`;
  if (Array.isArray(v)) return v.join(", ");
  return String(v);
}

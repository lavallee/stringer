// "Look at the data": the shapes the figures feature answers with (`features/figures.py`), and
// the pure parts of exploring: the history of what was looked at, the contact sheet's groups,
// a view's statistic in words, and the quiet line about how much has been compared.

export type Column = { name: string; title?: string; unit?: string | null };
export type Table = { id: string; kind: "figure" | "source" | "pin"; title: string; rows: number; columns: Column[]; sources: string[]; note?: string; caveats?: number };
export type Role = { ready: boolean; detail: string; fix: string; title?: string; without?: string; command?: string };
export type KeptSummary = { id: string; title: string; form: string | null; claims: string[]; error?: string };
export type Tables = { role: Role; explore: boolean; tables: Table[]; skipped: { id: string; what: string; why: string }[]; charts: KeptSummary[]; datawrapper: { token: boolean } };

export type ChartNote = { check: string; severity: string; misread: string; fix: string; applied: boolean; detail: string };
export type ChartWords = { title: string; subtitle: string; x_label: string; y_label: string; source: string; notes: string[]; annotations: Record<string, string> };
export type Option = {
  rank: number;
  form: string;
  variant: string | null;
  title: string;
  reason: string;
  roles: Record<string, unknown>;
  shows: string;
  hides: string;
  mistakes: string[];
  drawable: boolean;
  needs: string | null;
  is_chart: boolean;
  words: ChartWords | null;
  notes: ChartNote[];
  datawrapper: { type: string | null; why: string } | null;
  text: string | null;
  files: { svg?: string; csv?: string; text?: string };
  rendered: boolean;
  urls: { svg?: string; csv?: string; text?: string };
};
export type ShowRun = {
  key: string;
  at: string;
  table: { id: string; title: string; rows: number; dataset?: { id: string; release_id?: string } | null };
  input: { for: string; x: string; y: string; series: string; top: number | null };
  spec: { claim: string | null; chosen: number; options: Option[]; caveats: unknown[]; vizier_version: string | null };
};

export type Field = {
  name: string;
  label: string;
  role: string;
  type: string;
  unit: string | null;
  description: string | null;
  n: number | null;
  missing: number;
  states: number;
  distinct: number | null;
  summary: { min: number | null; max: number | null; median: number | null; q1: number | null; q3: number | null; mean: number | null } | null;
  top: { value: string; n: number | null }[];
  oddities: string[];
};
export type Stat = { name: string; value: number | null; n: number | null; without_top_rows: { dropped: number | null; value: number | null } | null };
export type View = { id: string; kind: string; title: string; what: string; fields: string[]; form: string; file: string | null; url: string | null; n: number | null; stat: Stat | null; caution: string | null; show_args: { x?: string; y?: string; series?: string } };
export type Where = { column: string; value: string };
export type ExploreInput = { focus: string; by: string; where: Where[]; x: string; y: string; series: string; maxViews: number };
export type Exploration = {
  mode: "explore" | "reduced";
  vizier_version: string | null;
  source: { name: string; rows: number | null };
  subset: { focus: string | null; by: string | null; where: string[] };
  fields: Field[];
  views: View[];
  comparisons_examined: { pairs: number | null; breakdowns: number | null };
  notes: string[];
};
export type ExploreRun = { key: string; at?: string; table: { id: string; title: string; rows: number; dataset?: { id: string } | null; caveats?: number }; input: ExploreInput; explore: Exploration };
export type ExploreAnswer = ExploreRun & { pair: ExploreRun | null };
export type Explorations = { rows: unknown[]; counts: { rows: number; views: number; tables: number; noted: number; questions: number } };

/** What carries over from exploring to showing for the story. */
export type Seed = { table: string; x?: string; y?: string; series?: string; view?: string };

export const EMPTY: ExploreInput = { focus: "", by: "", where: [], x: "", y: "", series: "", maxViews: 0 };

/** A stable key for one exploration's arguments (the cache of what was already drawn). */
export function inputKey(table: string, input: ExploreInput): string {
  return JSON.stringify([table, input.focus, input.by, input.where.map((w) => [w.column, w.value]), input.x, input.y, input.series, input.maxViews]);
}

/** Back and forward through what was looked at. Every re-cut is a new step; at most 40 are kept. */
export type History = { steps: ExploreInput[]; at: number };

export function startHistory(): History {
  return { steps: [EMPTY], at: 0 };
}

export function step(h: History, change: Partial<ExploreInput>, max = 40): History {
  const next = { ...h.steps[h.at], ...change };
  if (inputKey("", next) === inputKey("", h.steps[h.at])) return h;
  const steps = [...h.steps.slice(0, h.at + 1), next].slice(-max);
  return { steps, at: steps.length - 1 };
}

export function back(h: History): History {
  return h.at > 0 ? { ...h, at: h.at - 1 } : h;
}

export function forward(h: History): History {
  return h.at < h.steps.length - 1 ? { ...h, at: h.at + 1 } : h;
}

/** A re-cut in words, for the history's labels: "centred on income, split by county". */
export function describeInput(i: ExploreInput, label: (name: string) => string = (n) => n): string {
  const parts = [
    i.focus && `centred on ${label(i.focus)}`,
    i.by && `split by ${label(i.by)}`,
    i.x && `across ${label(i.x)}`,
    i.y && `up ${label(i.y)}`,
    i.series && `coloured by ${label(i.series)}`,
    ...i.where.map((w) => `only ${label(w.column)} = ${w.value}`),
    i.maxViews ? "every view drawn" : "",
  ].filter(Boolean);
  return parts.length ? parts.join(", ") : "the whole table";
}

/** The contact sheet's groups, in the order a person reads them: relationships before distributions. */
export const GROUPS: [string, string, string][] = [
  ["relationship", "Relationships", "Two measures against each other, strongest first."],
  ["conditioned", "Conditioned on a third field", "The same pair, holding a third measure in bands."],
  ["breakdown", "Breakdowns", "A measure across the groups of a category."],
  ["trend", "Trends", "A measure over time."],
  ["outliers", "Outliers", "Rows furthest from the pattern."],
  ["distribution", "Distributions", "One field at a time."],
  ["missingness", "Missing values", "Where values are missing, and whether together."],
];

export function groupViews(views: View[]): { kind: string; title: string; what: string; views: View[] }[] {
  return GROUPS.map(([kind, title, what]) => ({ kind, title, what, views: views.filter((v) => v.kind === kind && v.url) })).filter((g) => g.views.length);
}

export const fmt = (n: number | null | undefined, d = 3) =>
  n === null || n === undefined || !Number.isFinite(n) ? "—" : Math.abs(n) >= 1000 ? Math.round(n).toLocaleString("en-US") : Number(n.toPrecision(d)).toLocaleString("en-US");

const STAT_NAMES: Record<string, string> = {
  spearman_rho: "Spearman ρ",
  spearman: "Spearman ρ",
  pearson_r: "Pearson r",
  partial_spearman_rho: "partial Spearman ρ",
  epsilon_squared: "ε² (share of spread between groups)",
};
export const statName = (s: string) => STAT_NAMES[s] ?? s.replace(/_/g, " ");

/** A view's n and statistic in one line, with what its most extreme rows do to it. */
export function statLine(v: Pick<View, "n" | "stat">): string {
  return [
    v.n !== null ? `n = ${v.n.toLocaleString("en-US")}` : "",
    v.stat ? `${statName(v.stat.name)} ${fmt(v.stat.value)}${v.stat.n !== null && v.stat.n !== v.n ? ` (n = ${v.stat.n.toLocaleString("en-US")})` : ""}` : "",
    v.stat?.without_top_rows?.dropped ? `without the ${v.stat.without_top_rows.dropped} most extreme rows: ${fmt(v.stat.without_top_rows.value)}` : "",
  ]
    .filter(Boolean)
    .join(" · ");
}

/**
 * The quiet line: how many comparisons this exploration examined, how many views have been
 * opened on this notebook, and that a pattern found by looking is a lead to test.
 */
export function honestyLine(ex: Pick<Exploration, "comparisons_examined" | "mode">, opened: number | null): string {
  const c = ex.comparisons_examined;
  const counted = c.pairs !== null || c.breakdowns !== null;
  const examined = counted
    ? `This look examined ${c.pairs ?? 0} pair${c.pairs === 1 ? "" : "s"} of measures and ${c.breakdowns ?? 0} breakdown${c.breakdowns === 1 ? "" : "s"} to choose these views`
    : "Only the views drawn for the columns chosen were compared";
  const seen = opened ? `; ${opened} view${opened === 1 ? "" : "s"} opened in this notebook so far` : "";
  return `${examined}${seen}. A pattern found by looking is a lead to test, not a finding.`;
}

/** The chart tool's notes, without the sentence the quiet line already says. */
export function toolNotes(notes: string[]): string[] {
  return notes.map((n) => n.replace(/\s*A pattern found by looking at many is a lead to test, not a finding\.?/, "").trim()).filter(Boolean);
}

/** What the agent is asked about a view: the view, its numbers, and to treat it as a lead. */
export function viewPrompt(table: Pick<Table, "id" | "title">, view: View, input: ExploreInput): string {
  const subset = describeInput(input);
  return (
    `In the notebook table ${table.id} ("${table.title}"), I am looking at the exploratory view "${view.title}" (${view.id}, a ${view.form}) of ${view.fields.join(", ")}` +
    `${subset !== "the whole table" ? `, ${subset}` : ""}. ${view.what} ${statLine(view)}.${view.caution ? ` Caution: ${view.caution}` : ""} ` +
    "This is a pattern seen while looking at many views, so treat it as a lead: what could explain it other than the obvious reading, what in the held sources would test it, and what is the one check you would run first? Do not record a claim."
  );
}

/** The table's kind as a person says it. */
export const KIND_WORD: Record<Table["kind"], string> = { figure: "Notebook figures", source: "Tables the notebook holds", pin: "Pinned datasets" };

/** The pinned dataset id a table is, if it is one ("pin:<dataset>@<release>" or the like). */
export function datasetOfTable(t: Pick<Table, "kind" | "note">): string | null {
  if (t.kind !== "pin") return null;
  const m = /^pinned dataset (\S+)/.exec(t.note ?? "");
  return m ? m[1] : null;
}

/** The best option first, the rest in rank order. */
export function orderOptions(run: Pick<ShowRun, "spec">): { best: Option | null; rest: Option[] } {
  const options = run.spec.options;
  const best = options.find((o) => o.rank === run.spec.chosen) ?? options[0] ?? null;
  return { best, rest: options.filter((o) => o !== best) };
}

const slug = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
const VIEW_PART = /^by-(.+?)-(?:dist|rel|cond|brk|missing|outliers|trend|show)(?:-|$)/;

/**
 * With "split by", the chart tool re-runs the sheet for each of the largest groups and names each
 * view `by-<group>-…`; its title does not say which group. This finds the group's own words
 * among the split field's values, or makes them readable from the id.
 */
export function splitGroup(id: string, values: string[] = []): string | null {
  const m = VIEW_PART.exec(id);
  if (!m) return null;
  const hit = values.find((v) => slug(v) === m[1]);
  return hit ?? m[1].split("-").map((w) => (w ? w[0].toUpperCase() + w.slice(1) : w)).join(" ");
}

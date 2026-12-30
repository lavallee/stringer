// The shapes the workbench reads: the flip snapshot as the server normalises it into a
// notebook's picture, the desk, the trail, and an assessment from the desk's standards.
// Fields the server may omit are optional.

/* eslint-disable @typescript-eslint/no-explicit-any */

export type Custody = { ts: string; sha256?: string; bytes?: number; tool?: string; strategy?: string; status?: string; mime?: string };

export type Source = {
  id: string;
  title: string;
  description?: string;
  kind?: string;
  url?: string;
  grade: string;
  assessment_key?: string;
  grade_reason?: string;
  capture_fidelity?: string;
  status?: string;
  independence?: string;
  freshness?: string | null;
  support?: Record<string, any>;
  notes?: string | null;
  path: string;
  local?: string;
  text?: string;
  by?: string;
  at?: string;
  custody: Custody | null;
  cited_by: string[];
  read_by?: { actor: string; ts: string }[];
};

export type Citation = { ref: string; role: string };
export type Verification = { method?: string; by?: string; at?: string; against?: string[]; note?: string };
export type ClaimTest = { result?: string; probe?: string; error?: string; would_detect?: string; if_absent?: string; note?: string; against?: string[]; by?: string; at?: string };

export type Claim = {
  id: string;
  text: string;
  summary?: string;
  status: string;
  load_bearing: boolean;
  sources: string[];
  about: string[];
  derives_from?: string[];
  citations?: Citation[];
  corroboration: number | null;
  exposure?: string | null;
  value?: string | null;
  unit?: string | null;
  notes?: string | null;
  stances: any[];
  rivals: any[];
  tests: ClaimTest[];
  verified: Verification[];
  path?: string;
  by?: string;
  at?: string;
};

export type QuestionEvidence = { anchor?: string; date: string; text: string; answers: string | null; zero_yield: string | null; sources: string[] };

export type Question = {
  id: string;
  text: string;
  status: string;
  path: string;
  by?: string;
  at?: string;
  answer?: string | null;
  answered_at?: string | null;
  status_note?: string | null;
  closed_reason?: string | null;
  resolves_via?: string[];
  reopen_when: string[];
  review_by?: string;
  formulations?: { text: string; date?: string; note?: string }[];
  evidence?: QuestionEvidence[];
  reporting?: any[];
  answer_revisions?: { version: string; sha256?: string; at?: string }[];
};

export type Decision = { id: string; question: string; text: string; path?: string };

export type DraftVersion = { version: string; sha256?: string; fingerprint?: string; at?: string; path?: string; saved_path?: string };

export type NotebookFacts = {
  slug: string;
  uid?: string;
  title: string;
  kind: string;
  status: string;
  created?: string;
  updated?: string;
  visibility?: string;
  idle_days?: number;
  question_plan?: string;
  draft_versions?: DraftVersion[];
};

export type Snapshot = {
  at: string;
  notebook: NotebookFacts;
  sources: Source[];
  claims: Claim[];
  questions: Question[];
  decisions: Decision[];
  sessions: any[];
  passed: { at: string; text: string; reason: string; url?: string; by?: string }[];
  log: { at: string; text: string; by?: string }[];
  answers: Record<string, string>;
  draft: { truncated?: boolean; path: string; version: string | null; at: string; text: string } | null;
};

export type TrailEvent = { assignment?: string; at: string; verb: string; op?: string; by?: string; ref?: string | null; text: string; url?: string; reason?: string; struck?: boolean };
export type Lead = { url: string; title?: string; snippet?: string; query?: string; by?: string; at?: string };
export type Guidance = { id: string; text: string; at: string; by?: string };

/** `GET /api/nb/{slug}/picture`: what every viewer of the notebook shares. */
export type Picture = {
  snapshot: Snapshot;
  trail: { total: number; recent: TrailEvent[] };
  leads: Lead[];
  guidance: Guidance[];
  basis?: string;
  /** Each feature's picture, by feature name. */
  story: Record<string, any>;
};

/** `GET /api/nb/{slug}/mine`: one person's part. */
export type Mine = { opened: Record<string, { at?: string; ts?: string } | string>; needsYou: { text: string; refs: string[]; go: string }[] };

export type Page<T> = { items: T[]; total: number; limit: number; offset: number };

export type NotebookRow = { slug: string; title: string; kind?: string; status?: string; created?: string; updated?: string; visibility?: string; path?: string; counts?: Record<string, number> };

export type Desk = {
  person?: { id: string; name: string; roles: string[]; owner: boolean };
  roles?: string[];
  features?: Record<string, any>;
  practice?: boolean;
  actions?: string[];
  desk: string;
  actor: string;
  flip: string;
  notebooks: NotebookRow[];
  kinds: { id: string; summary?: string }[];
  vocab: Record<string, string[]>;
};

// --- the desk's standards (backend `logic/standards.py`) ------------------------------------

export const WAYS = ["standard", "default", "sample", "exception", "person"] as const;
export type Way = (typeof WAYS)[number];
export const STANDINGS = ["established", "probable", "contested", "not established"] as const;
export type StandingWord = (typeof STANDINGS)[number];

/** One deterministic check. `passed` is null when the check could not be run. */
export type Check = { name: string; passed: boolean | null; detail: string; ids?: string[]; param?: string | null };

export type Assessment = {
  item: string;
  item_type: "claim" | "source";
  way: Way;
  standing: StandingWord | null;
  rule: string | null;
  reasons: string[];
  checks: Check[];
  standards?: { id?: string; version?: number | string; digest?: string };
  why?: string | null;
  why_code?: string | null;
  rank?: number[];
  kinds?: string[];
  load_bearing?: string[];
  adverse?: "adverse" | "cannot-tell" | "not-adverse";
  evidence?: Record<string, any>;
  assumes?: string[];
  reach?: Record<string, number>;
  next?: string | null;
  grade?: string | null;
  flip_status?: string | null;
  set_aside?: boolean;
  awaiting?: boolean;
};

// What the Runs screen makes of the board: which cards need a person, which are working,
// what each finished piece of work produced, and the words for each. Pure, so it is tested.
//
// The board is the notebook's `story.board` picture (backend `features/board.py`); the digest is
// `GET /api/nb/{slug}/board/digest?since=`. Field names are the backend's.
import type { TrailEvent } from "@/logic/types";

export type Step = { kind?: string; text?: string; source?: string; at?: string; by?: string };

export type Run = {
  state: "running" | "reported" | "stopped" | "failed" | "lost";
  started_by?: string;
  started_at?: string;
  mode?: string;
  ended_at?: string | null;
  report?: string | null;
  error?: string | null;
  stopped_by?: string;
};

export type Card = {
  id: string | null;
  origin?: "notebook";
  column: "proposed" | "approved" | "running" | "reported" | "done" | "declined";
  question: string;
  question_text?: string | null;
  question_status?: string | null;
  route: string;
  holder?: string;
  ask?: string;
  test?: string;
  terms?: string | null;
  why?: string | null;
  closes?: string | null;
  proposed_by?: string;
  proposed_at?: string;
  requested_by?: string | null;
  assignment?: string | null;
  approved_by?: string | null;
  approved_at?: string | null;
  declined?: { by?: string; at?: string; why?: string | null } | null;
  closed?: { by?: string; at?: string; note?: string | null } | null;
  run?: Run | null;
  runs?: number;
  steps?: Step[];
  notes?: string[];
  waiting?: boolean;
  waits?: string | null;
  held?: string[];
  reopened?: { by?: string; at?: string; why?: string | null }[];
};

export type Policy = {
  auto_approve_routes?: string[];
  auto_start?: boolean;
  auto_close_reported?: boolean;
  approve_by?: string;
  close_by?: string;
  budget?: { runs: number; used: number };
  scope?: string[] | null;
};

export type Board = {
  columns: Record<Card["column"], Card[]>;
  declined: Card[];
  working: number;
  waiting: number;
  max_runs: number;
  policy?: Policy;
};

export type ReportQuestion = { text: string; default: string | null };

export type DigestItem = {
  id: string;
  question?: string;
  assignment?: string | null;
  route?: string;
  ask?: string;
  by?: string;
  at?: string;
  by_policy?: boolean;
  first_paragraph?: string;
  questions?: ReportQuestion[];
  budget_spent?: boolean;
  stopped?: boolean;
  failed?: boolean;
  reason?: string | null;
  note?: string | null;
};

export type Digest = {
  since: string | null;
  assigned: DigestItem[];
  started: DigestItem[];
  reported: DigestItem[];
  stopped: DigestItem[];
  closed: DigestItem[];
  reopened: DigestItem[];
  declined: DigestItem[];
  counts: Record<string, number>;
  policy?: Policy;
};

export const PERSON_ROUTES = ["interview", "response"];

/** What a route is for, in plain words, as a gerund that reads after "the agent was …". */
export const ROUTE_DOING: Record<string, string> = {
  records: "tracing a record",
  interview: "preparing an interview",
  response: "preparing a request for a response",
  replicate: "reproducing a result",
  rival: "testing a rival explanation",
};

/** The route as a short label, for a select or a column. */
export const ROUTE_LABEL: Record<string, string> = {
  records: "Trace a record",
  interview: "Prepare an interview",
  response: "Prepare a request for a response",
  replicate: "Reproduce a result",
  rival: "Test a rival explanation",
};

export const routeDoing = (route: string | undefined) => (route ? (ROUTE_DOING[route] ?? route.replace(/-/g, " ")) : "work not described");

/** Every card on the board, once. Cards made in the notebook directly have no id. */
export function allCards(board: Board | null | undefined): Card[] {
  if (!board?.columns) return [];
  const seen = new Set<Card>();
  for (const list of Object.values(board.columns)) for (const card of list ?? []) seen.add(card);
  for (const card of board.declined ?? []) seen.add(card);
  return [...seen];
}

export type Need = {
  card: Card;
  /** contact: an interview or a request for response, waiting for an editor. scope: a proposal outside
   * the commission's scope or budget. held: a report the policy could not close. broken: a run
   * that failed, was cut off or stopped by itself. */
  kind: "contact" | "scope" | "held" | "broken";
  why: string[];
};

export type Sorted = {
  needs: Need[];
  working: Card[];
  /** Done, declined, stopped by a person, and assignments made in the notebook directly. */
  rest: Card[];
};

const stoppedByPerson = (run: Run | null | undefined) => run?.state === "stopped" && Boolean(run.stopped_by?.startsWith("human:"));

/** Sort the board into what needs a person, what is working, and everything else. */
export function sortBoard(board: Board | null | undefined): Sorted {
  const needs: Need[] = [];
  const working: Card[] = [];
  const rest: Card[] = [];
  for (const card of allCards(board)) {
    const run = card.run;
    switch (card.column) {
      case "proposed":
        if (card.waits) needs.push({ card, kind: PERSON_ROUTES.includes(card.route) ? "contact" : "scope", why: [card.waits] });
        else rest.push(card); // the policy is about to approve it; it shows here for a moment
        break;
      case "running":
        working.push(card);
        break;
      case "reported":
        needs.push({ card, kind: "held", why: card.held?.length ? card.held : ["The report waits to be read."] });
        break;
      case "approved":
        if (card.id && run && (run.state === "failed" || run.state === "lost" || (run.state === "stopped" && !stoppedByPerson(run))))
          needs.push({ card, kind: "broken", why: card.notes?.length ? card.notes : [`The last run ${run.state === "lost" ? "was cut off" : run.state}.`] });
        else rest.push(card);
        break;
      default:
        rest.push(card);
    }
  }
  const rank: Record<Need["kind"], number> = { contact: 0, held: 1, broken: 2, scope: 3 };
  needs.sort((a, b) => rank[a.kind] - rank[b.kind] || idNumber(a.card.id) - idNumber(b.card.id));
  working.sort((a, b) => Number(Boolean(a.waiting)) - Number(Boolean(b.waiting)) || idNumber(a.id) - idNumber(b.id));
  rest.sort((a, b) => restRank(a) - restRank(b) || idNumber(b.id) - idNumber(a.id));
  return { needs, working, rest };
}

function restRank(card: Card): number {
  if (card.column === "approved") return 0;
  if (card.column === "proposed") return 1;
  if (card.column === "done") return 2;
  return 3;
}

export function idNumber(id: string | null | undefined): number {
  return Number(String(id ?? "").replace(/\D+/g, "")) || 0;
}

/** Where a card stands, in words, for the "everything else" list and the detail. */
export function cardState(card: Card): string {
  const run = card.run;
  switch (card.column) {
    case "proposed":
      return card.waits ? "Waiting for an editor" : "Being approved by the desk's policy";
    case "running":
      return card.waiting ? "Waiting for a free slot" : "Working";
    case "reported":
      return "Reported, held for you";
    case "done":
      return card.closed?.by?.startsWith("policy:") || card.closed?.by === "tool:stringer-policy" ? "Done · closed by the desk's policy" : "Done";
    case "declined":
      return "Declined";
    case "approved":
      if (card.origin === "notebook") return "Assigned in the notebook, not on the board";
      if (!run) return "Approved, not started";
      if (run.state === "stopped") return stoppedByPerson(run) ? "Stopped by a person" : "Stopped";
      if (run.state === "failed") return "Failed";
      if (run.state === "lost") return "Cut off by a restart";
      return "Approved";
  }
  return card.column;
}

/** What a piece of work produced, read from the notebook: its assignment's recorded steps and the
 * trail entries made while it ran (by an agent, on that assignment or inside the run's time). */
export type Produced = { claims: string[]; sources: string[]; findings: Step[] };

export function producedBy(card: Card, trail: TrailEvent[]): Produced {
  const claims = new Set<string>();
  const sources = new Set<string>();
  const findings = (card.steps ?? []).filter((s) => s.kind === "finding");
  for (const s of findings) if (s.source) sources.add(s.source.split("§")[0]);
  const run = card.run;
  const from = run?.started_at ? Date.parse(run.started_at) - 1000 : NaN;
  const to = run?.ended_at ? Date.parse(run.ended_at) + 1000 : Infinity;
  for (const e of trail) {
    const mine = card.assignment && e.assignment === card.assignment;
    const during = Number.isFinite(from) && e.by?.startsWith("agent:") && !e.assignment && Date.parse(e.at) >= from && Date.parse(e.at) <= to;
    if (!mine && !during) continue;
    if (!e.ref) continue;
    if (e.op === "claim.add") claims.add(e.ref);
    else if (e.op === "source.add") sources.add(e.ref);
  }
  return { claims: [...claims], sources: [...sources], findings };
}

/** The digest's finished pieces of work, newest first: what reported and what stopped. */
export function finishedWork(digest: Digest | null | undefined): DigestItem[] {
  if (!digest) return [];
  const rows = [...(digest.reported ?? []), ...(digest.stopped ?? [])];
  return rows.sort((a, b) => String(b.at ?? "").localeCompare(String(a.at ?? "")));
}

/** The message that answers one of the agent's questions, sent to that run. */
export function answerMessage(question: ReportQuestion, answer: string): string {
  const said = question.default ? ` You went ahead on: ${question.default}.` : "";
  return `Your question: “${question.text}”${said}\nMy answer: ${answer.trim()}\nCarry on with that, and report what changes.`;
}

/** The cap and the budget, as one line. */
export function capacityLine(board: Board | null | undefined): string {
  if (!board) return "";
  const bits = [`${board.working} of ${board.max_runs} running at once`];
  if (board.waiting) bits.push(`${board.waiting} waiting for a slot`);
  const budget = board.policy?.budget;
  if (budget) {
    const left = Math.max(0, budget.runs - budget.used);
    bits.push(`${left} of ${budget.runs} run${budget.runs === 1 ? "" : "s"} left in the budget`);
  }
  return bits.join(" · ");
}

/** The time to read the digest from: the last visit, unless the address asks for everything. */
export function digestSince(stored: string | null, param: string | null): string | null {
  if (param === "all") return null;
  if (param && !Number.isNaN(Date.parse(param))) return new Date(param).toISOString();
  return stored && !Number.isNaN(Date.parse(stored)) ? stored : null;
}

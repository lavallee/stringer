// The standards' reads the Overview, Review and Sources screens use, and their shapes. Every
// field the server may add later is optional, and the screens show reason text as given.
//
// These reads are not named in the notebook's `rev` events (only the picture, the trail, `mine`,
// the synopsis and the features' story pictures are), so `useNotebookRead` refetches when the
// picture changes as well as on the 15-second poll: anything that moves the standards moves the
// picture first.
import { useEffect, useRef } from "react";
import { useLive } from "@/logic/live";
import type { Resource } from "@/lib/transport";
import type { Live } from "@/logic/notebook";
import type { Assessment, Check } from "@/logic/types";

/** A read of this notebook (`path` after `/api/nb/<slug>`), refetched whenever the picture moves. */
export function useNotebookRead<T>(live: Live, path: string | null): Resource<T> {
  const read = useLive<T>(path === null ? null : `${live.base}${path}`);
  const { refetch } = read;
  const picture = live.picture;
  const first = useRef(true);
  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    refetch();
  }, [picture, refetch]);
  return read;
}

export type Diagnosis = { cause: string; count: number; items?: string[]; remedy?: string; part?: string; detail?: string };

/** `GET /queue`: what waits on a person, ranked and capped. */
export type QueueRead = { items: Assessment[]; open: number; cap: number; overflow: number; diagnosis?: Diagnosis[]; held_back?: string[] };

export type KnowItem = { item: string; how: string; reasons?: string[] };
export type UnknownItem = { item: string; standing: string | null; why: string } | { gap: string; refs: string[]; item?: undefined };
export type NextItem = { who: string; text: string; refs: string[] };

/** `GET /overview`: what we know, what we do not, what is next. */
export type OverviewRead = { know: KnowItem[]; unknown: UnknownItem[]; next: NextItem[]; note?: string; gaps_note?: string; queue?: { open: number; cap: number } };

/** One row of `story/settlements.jsonl`. */
export type SettlementRow = {
  id: string;
  act: "settle" | "reopen" | "person" | "sampled" | "audit" | "escape" | "refused" | string;
  item: string;
  item_type?: "claim" | "source" | null;
  way?: string;
  standing?: string | null;
  grade?: string | null;
  rule?: string | null;
  standards?: { id?: string; version?: number | string; digest?: string } | null;
  by?: string;
  at?: string;
  reasons?: string[];
  checks?: Check[];
  evidence?: Record<string, unknown>;
  undo?: string[][];
  why?: string;
  reason?: string;
  result?: "agree" | "disagree";
  note?: string | null;
  error?: string;
  settlement?: string;
  seed?: string;
  u?: number;
  rate?: number;
  [key: string]: unknown;
};

export type Page<T> = { items: T[]; total: number; limit?: number; offset?: number };
export type SettlementsRead = Page<SettlementRow> & { apply?: boolean };

/** One item of `GET /settlements?pending=1`: what applying would write now. */
export type PlanEntry = { item: string; item_type: "claim" | "source" | null; act: string; rule: string | null; commands?: string[][]; notes?: string[]; why?: string; journal?: SettlementRow };
export type PendingRead = { blocked: string[]; actions: PlanEntry[]; held: PlanEntry[]; apply: boolean };

/** `GET /digest?since=`: counts by way and rule, reopened items, audits, a handful worth a glance. */
export type DigestRead = { since: string; total: number; by_way: Record<string, Record<string, number>>; reopened: string[]; audits: { agree: number; disagree: number }; glance: { item: string; why: string }[] };

type BoardEntry = { id: string; question?: string; assignment?: string; route?: string; ask?: string; by?: string; at?: string; by_policy?: boolean; first_paragraph?: string; note?: string; why?: string | string[]; questions?: unknown[]; stopped?: boolean; failed?: boolean; reason?: string };

/** `GET /board/digest?since=`: what the agent's runs did. */
export type BoardDigestRead = {
  since: string | null;
  assigned: BoardEntry[];
  started: BoardEntry[];
  reported: BoardEntry[];
  stopped: BoardEntry[];
  closed: BoardEntry[];
  reopened: BoardEntry[];
  declined: BoardEntry[];
  counts: Record<string, number>;
  exceptions: BoardEntry[];
};

export type RuleState = { mode?: string; rate?: number; results?: string[]; switches?: { from: string; to: string; after: number }[] };
export type RuleRecord = { settled: number; audited: number; agreed: number; disagreed: number; escapes: number; error_rate: number | null; mode?: string };

/** `GET /sample`: the drawn items not yet audited, each rule's switching state and record. */
export type SampleRead = {
  waiting: SettlementRow[];
  rules: Record<string, RuleState>;
  record: Record<string, RuleRecord>;
  draws?: number;
  seed?: string | null;
  drawn_at?: string | null;
  drawn_by?: string | null;
  standard?: { rate?: number; tightened?: number; reduced?: number; floor?: number; minimum?: number };
};

export type StandardsChange = { param: string; value: unknown; desk?: unknown; why?: string; [key: string]: unknown };

/** `GET /standards`: the set in force, in its own words. */
export type StandardsRead = {
  id?: string;
  version?: number | string;
  digest?: string;
  desk?: { id?: string; version?: number | string; digest?: string; from?: string };
  rules: { name: string; rule: string; says?: string; enabled?: boolean; suspended?: boolean }[];
  load_bearing?: string;
  always_person?: string;
  queue_cap?: number;
  sample?: { rate?: number; tightened?: number; reduced?: number; floor?: number; minimum?: number };
  thin_evidence?: string;
  tightened?: StandardsChange[];
  refused?: StandardsChange[];
  commission?: { commission?: string; by?: string; at?: string; answer_standard?: string } | null;
  parties?: string[];
  valid?: boolean;
  problems?: string[];
  apply?: boolean;
  switch?: { apply?: boolean; by?: string; at?: string };
};

/** `GET /escape?claim=`: how a fact was settled. */
export type EscapeRead = { item: string; way: string; rule?: string | null; by?: string | null; sampled?: boolean; audit?: SettlementRow | null; settled?: SettlementRow | null; summary: string };

/** `GET /standing`: the synopsis, when one has been written. */
export type SynopsisRead = { standing: { headline?: string; at?: string; next?: string } | null; writing?: boolean; error?: string | null };

/** The standards' small picture, under `story.standards`. */
export type StandardsPicture = { apply?: boolean; switch?: { apply?: boolean; by?: string; at?: string }; settled?: number; sources_settled?: number; refused?: number; audits?: number };

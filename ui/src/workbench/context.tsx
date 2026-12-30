// What every part inside a notebook can reach: the live notebook, a way to open a source,
// claim, question or passage in the reader, and what any id currently is (so a chip can show
// its standing wherever it appears). The notebook route provides it; outside a notebook the
// parts render plain ids that open nothing.
import { createContext, useContext } from "react";
import type { Live } from "@/logic/notebook";
import type { Target } from "@/logic/reading";
import type { StandingView } from "@/logic/standing";
import type { Assessment, Claim, Question, Source } from "@/logic/types";

export type RefKind =
  | "claim" | "source" | "question" | "decision" | "passage" | "extract"
  | "reader question" | "audience" | "beat" | "projection" | "card" | "signal"
  | "event" | "person" | "organisation" | "relationship" | "unknown";

/** What an id is now: enough for a chip to show and say its standing. */
export type RefStatus =
  | { kind: "claim"; claim: Claim; standing: StandingView }
  | { kind: "source"; source: Source; opened: boolean; assessment?: Assessment }
  | { kind: "question"; question: Question }
  | { kind: "decision"; text: string };

export type Workbench = {
  slug: string;
  live: Live;
  open: (target: Target) => void;
  statusOf: (id: string) => RefStatus | null;
  /** Whether the notebook holds this id (claims, sources, questions, decisions). */
  known: (id: string) => boolean;
};

export const WorkbenchContext = createContext<Workbench | null>(null);

export function useWorkbench(): Workbench | null {
  return useContext(WorkbenchContext);
}

/**
 * What kind of thing an id names, from its prefix. flip's: A F T K R (sources), C, Q, D;
 * stringer's: S AU RQ P B AS, E (event), PE (person), OG (organisation), RL (relationship).
 * Anything else is "unknown", never a source by default.
 */
export function kindOf(id: string): RefKind {
  // A pinned transcript passage opens in the reader; a labelled passage of another source
  // (`A3§minutes`) is read as that source.
  if (/^T\d+§[a-z0-9][a-z0-9-]*$/.test(id)) return "passage";
  if (/^[A-Z]+\d+§[a-z0-9][a-z0-9-]*$/.test(id)) return kindOf(id.split("§")[0]);
  if (/^[A-Z]+\d+@\d+-\d+\.[0-9a-f]{64}$/.test(id)) return "extract";
  const prefix = /^([A-Z]+)\d+$/.exec(id)?.[1];
  return (prefix && PREFIX_KIND[prefix]) || "unknown";
}

const PREFIX_KIND: Record<string, RefKind> = {
  A: "source", F: "source", T: "source", K: "source", R: "source",
  C: "claim", Q: "question", D: "decision",
  RQ: "reader question", AU: "audience", AS: "card", B: "beat", P: "projection", S: "signal",
  E: "event", PE: "person", OG: "organisation", RL: "relationship",
};

/** The reader can open these; the rest link to the screen that holds them. */
export const READABLE: RefKind[] = ["claim", "source", "question", "decision", "passage", "extract"];

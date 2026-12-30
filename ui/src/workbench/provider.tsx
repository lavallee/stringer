// Builds the workbench context for one live notebook: an index of what each id is now, and
// the reader's open function. Recomputed only when the notebook's data changes, so the parts
// that read it do not re-render as the agent's text streams in.
import { useMemo } from "react";
import type { Live } from "@/logic/notebook";
import { standingOf } from "@/logic/standing";
import type { Claim, Question, Source } from "@/logic/types";
import { openTarget } from "@/workbench/address";
import type { RefStatus, Workbench } from "@/workbench/context";

export function useWorkbenchValue(live: Live | null): Workbench | null {
  return useMemo(() => {
    if (!live) return null;
    const snap = live.picture?.snapshot;
    const claims = new Map<string, Claim>((snap?.claims ?? []).map((c) => [c.id, c]));
    const sources = new Map<string, Source>((snap?.sources ?? []).map((s) => [s.id, s]));
    const questions = new Map<string, Question>((snap?.questions ?? []).map((q) => [q.id, q]));
    const decisions = new Map<string, string>((snap?.decisions ?? []).map((d) => [d.id, d.question || d.text]));
    const opened = live.mine?.opened ?? {};
    const cache = new Map<string, RefStatus | null>();
    const statusOf = (id: string): RefStatus | null => {
      if (cache.has(id)) return cache.get(id)!;
      let status: RefStatus | null = null;
      const claim = claims.get(id);
      const source = sources.get(id);
      const question = questions.get(id);
      if (claim) status = { kind: "claim", claim, standing: standingOf(claim, live.assessments) };
      else if (source) status = { kind: "source", source, opened: Boolean(opened[id]), assessment: live.assessments?.get(id) };
      else if (question) status = { kind: "question", question };
      else if (decisions.has(id)) status = { kind: "decision", text: decisions.get(id)! };
      cache.set(id, status);
      return status;
    };
    return {
      slug: live.slug,
      live,
      open: openTarget,
      statusOf,
      known: (id: string) => claims.has(id) || sources.has(id) || questions.has(id) || decisions.has(id),
    };
  }, [live]);
}

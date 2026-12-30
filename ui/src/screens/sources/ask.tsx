// Instant grounded Q&A over the notebook's held sources: ask a question, inspect quotes
// deterministically verified against the held copies, and save the finding as a claim in one click.
import React, { useState } from "react";
import { CheckCircle2, MessageSquareText, Plus, Sparkles, XCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { Workbench } from "@/workbench/context";
import { Ref } from "@/workbench/evidence";
import { ActStatus, useAct } from "@/screens/overview/parts";

type Citation = { source: string; quote: string; verified: boolean };
type AskResult = {
  question: string;
  answer: string;
  suggested_claim?: string;
  citations: Citation[];
  sources_read: string[];
};

type CandidateClaim = { text: string; source: string; quote: string; verified: boolean };

export function AskSourcesPanel({ wb }: { wb: Workbench }) {
  const [open, setOpen] = useState(false);
  const [question, setQuestion] = useState("");
  const [result, setResult] = useState<AskResult | null>(null);
  const [candidates, setCandidates] = useState<CandidateClaim[]>([]);
  const [savedIdx, setSavedIdx] = useState<Set<number>>(() => new Set());
  const act = useAct();
  const saveAct = useAct();

  if (!open) {
    return (
      <Button size="sm" variant="outline" onClick={() => setOpen(true)}>
        <MessageSquareText className="mr-1.5 size-3.5" aria-hidden="true" />
        Ask your sources
      </Button>
    );
  }

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    if (!question.trim()) return;
    act.run(
      "ask",
      async () => {
        const res = (await wb.live.run("sources-ask", { question: question.trim() })) as AskResult;
        setResult(res);
      },
      "",
    );
  };

  const saveClaim = () => {
    if (!result) return;
    const claimText = (result.suggested_claim || result.answer).trim();
    const verifiedSources = [...new Set(result.citations.filter((c) => c.verified).map((c) => c.source))];
    const citeSources = verifiedSources.length ? verifiedSources : [...new Set(result.citations.map((c) => c.source))];
    saveAct.run(
      "save",
      async () => {
        await wb.live.act("claim.add", { text: claimText, sources: citeSources });
      },
      "Saved as a claim in this notebook.",
    );
  };

  const extractClaims = () => {
    act.run(
      "extract-claims",
      async () => {
        const res = (await wb.live.run("sources-extract-claims", { limit: 8 })) as { candidates?: CandidateClaim[] };
        setCandidates(res.candidates ?? []);
        setSavedIdx(new Set());
      },
      "",
    );
  };

  const saveCandidate = (idx: number, cand: CandidateClaim) => {
    saveAct.run(
      `cand-${idx}`,
      async () => {
        await wb.live.act("claim.add", { text: cand.text, sources: [cand.source] });
        setSavedIdx((cur) => new Set(cur).add(idx));
      },
      `Saved claim from ${cand.source}.`,
    );
  };

  return (
    <div className="rounded-md border p-3.5 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs font-medium">Ask your held sources</span>
        <div className="flex items-center gap-2">
          <Button type="button" size="xs" variant="outline" disabled={Boolean(act.busy)} onClick={extractClaims}>
            <Sparkles className="mr-1 size-3" aria-hidden="true" />
            {act.busy === "extract-claims" ? "Extracting…" : "Extract candidate claims"}
          </Button>
          <button type="button" className="text-xs text-muted-foreground underline underline-offset-2" onClick={() => setOpen(false)}>
            Close
          </button>
        </div>
      </div>
      <form onSubmit={submit} className="flex flex-wrap gap-2">
        <label className="sr-only" htmlFor="stringer-ask-sources-q">
          Question about your held sources
        </label>
        <Input
          id="stringer-ask-sources-q"
          className="flex-1 min-w-[16rem]"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="e.g. What do these documents say about total cost and timeline?"
          required
        />
        <Button type="submit" size="sm" disabled={!question.trim() || Boolean(act.busy)}>
          {act.busy === "ask" ? "Reading sources…" : "Ask"}
        </Button>
      </form>
      <ActStatus error={act.error} done={act.done} />

      {result && (
        <div className="space-y-3 border-t pt-3">
          <p className="text-sm leading-relaxed whitespace-pre-wrap">{result.answer}</p>
          {result.citations.length > 0 && (
            <ul className="space-y-1.5 text-xs">
              {result.citations.map((c, idx) => (
                <li key={`${c.source}-${idx}`} className="flex items-start gap-2 rounded bg-muted/40 px-2.5 py-1.5">
                  <Ref id={c.source} />
                  <span className="flex-1 italic text-muted-foreground">“{c.quote}”</span>
                  {c.verified ? (
                    <span className="inline-flex items-center gap-1 whitespace-nowrap text-emerald-700">
                      <CheckCircle2 className="size-3.5" aria-hidden="true" /> Verified quote
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 whitespace-nowrap text-destructive">
                      <XCircle className="size-3.5" aria-hidden="true" /> Not matched verbatim
                    </span>
                  )}
                </li>
              ))}
            </ul>
          )}
          <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
            <span className="text-[11px] text-muted-foreground">
              Checked {result.sources_read.length} held source{result.sources_read.length === 1 ? "" : "s"}.
            </span>
            <Button type="button" size="xs" variant="outline" disabled={Boolean(saveAct.busy)} onClick={saveClaim}>
              <Plus className="mr-1 size-3" aria-hidden="true" />
              {saveAct.busy === "save" ? "Saving…" : "Save as claim"}
            </Button>
          </div>
          <ActStatus error={saveAct.error} done={saveAct.done} />
        </div>
      )}

      {candidates.length > 0 && (
        <div className="space-y-2 border-t pt-3">
          <p className="text-xs font-medium">Candidate claims from held sources</p>
          <ul className="space-y-2 text-xs">
            {candidates.map((cand, idx) => (
              <li key={idx} className="rounded border p-2 space-y-1">
                <div className="flex items-start justify-between gap-2">
                  <p className="text-sm text-foreground">{cand.text}</p>
                  <Button
                    type="button"
                    size="xs"
                    variant="outline"
                    disabled={savedIdx.has(idx) || Boolean(saveAct.busy)}
                    onClick={() => saveCandidate(idx, cand)}
                  >
                    {savedIdx.has(idx) ? "Saved" : "Save"}
                  </Button>
                </div>
                <div className="flex flex-wrap items-center gap-2 text-muted-foreground">
                  <Ref id={cand.source} />
                  {cand.quote && <span className="italic">“{cand.quote}”</span>}
                  {cand.verified ? (
                    <span className="inline-flex items-center gap-1 text-emerald-700">
                      <CheckCircle2 className="size-3" aria-hidden="true" /> Verified quote
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 text-destructive">
                      <XCircle className="size-3" aria-hidden="true" /> Not matched verbatim
                    </span>
                  )}
                </div>
              </li>
            ))}
          </ul>
          <ActStatus error={saveAct.error} done={saveAct.done} />
        </div>
      )}
    </div>
  );
}

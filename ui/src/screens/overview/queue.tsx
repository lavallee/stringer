// The queue: at most the desk's cap of items that need a person, ranked by consequence. Each row
// says why it needs a person and what the options are; the evidence opens in the reader. Ruling
// on a claim is one act, with a reason only when it goes against what the rules derive. Past the
// cap, the backend's diagnosis says which rule or which part of the commission is producing the
// overflow, instead of more rows.
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Empty, Small } from "@/components/shell";
import { cn } from "@/lib/utils";
import type { Assessment } from "@/logic/types";
import { useWorkbench } from "@/workbench/context";
import { Prose, Refs } from "@/workbench/evidence";
import { rulings, type Ruling } from "@/screens/overview/logic";
import type { QueueRead } from "@/screens/overview/reads";
import { ActStatus, ReasonForm, useAct, standardsReads } from "@/screens/overview/parts";

export function QueueList({ queue }: { queue: QueueRead }) {
  if (!queue.items.length) return <Empty>Nothing needs a person. The standards and the agent are handling what is on the record; anything that does need you will appear here.</Empty>;
  const over = queue.overflow > 0;
  return (
    <div className="space-y-3">
      <ol className="divide-y" aria-label="Items that need a person, most consequential first">
        {queue.items.map((a) => (
          <QueueRow key={a.item} a={a} />
        ))}
      </ol>
      {over && <Overflow queue={queue} />}
    </div>
  );
}

function QueueRow({ a }: { a: Assessment }) {
  const wb = useWorkbench()!;
  const snap = wb.live.picture!.snapshot;
  const claim = a.item_type === "claim" ? snap.claims.find((c) => c.id === a.item) : undefined;
  const source = a.item_type === "source" ? snap.sources.find((s) => s.id === a.item) : undefined;
  const words = claim?.text ?? source?.title ?? "Not in the notebook any more.";
  return (
    <li className="space-y-1.5 py-2.5">
      <button type="button" className="group block text-left text-sm focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none" onClick={() => wb.open({ kind: a.item_type, id: a.item })} aria-label={`Open ${a.item} in the reader: ${words}`}>
        <span className="mr-1.5 font-mono text-[11px] text-muted-foreground">{a.item}</span>
        <span className={cn("line-clamp-3 inline group-hover:underline", claim && "font-serif text-[15px] leading-snug")}>{words}</span>
      </button>
      {a.why && (
        <div className="text-xs text-muted-foreground">
          <span className="font-medium text-foreground">Why you: </span>
          <Prose text={a.why} inline />
        </div>
      )}
      {claim ? <ClaimRuling a={a} /> : <SourceCheck a={a} />}
    </li>
  );
}

/** A claim's options: the four standings, the derived one marked; ruling against it asks why. */
function ClaimRuling({ a }: { a: Assessment }) {
  const wb = useWorkbench()!;
  const act = useAct();
  const [against, setAgainst] = useState<Ruling | null>(null);
  const choices = rulings(a.standing, a.reasons);
  const rule = (choice: Ruling, reason?: string) =>
    act.run(choice.standing, () => wb.live.run("claim-rule", { claim: a.item, standing: choice.standing, ...(reason ? { reason } : {}) }, standardsReads(wb.live.base)), `Ruled ${a.item} ${choice.standing}.`);
  return (
    <div className="space-y-1.5">
      <div role="group" aria-label={`Rule on ${a.item}`} className="flex flex-wrap items-center gap-1.5">
        <span className="text-xs text-muted-foreground">Rule it</span>
        {choices.map((choice) => (
          <Button
            key={choice.standing}
            size="xs"
            variant={choice.derived || choice.given ? "outline" : "ghost"}
            aria-pressed={against?.standing === choice.standing ? true : undefined}
            disabled={Boolean(act.busy)}
            title={choice.derived ? "What the rules derive; ruling so needs no reason." : choice.given ? "It meets a rule; your reading settles it." : "Goes against what the rules derive; asks why."}
            onClick={() => {
              if (choice.derived) rule(choice);
              else if (choice.given) rule(choice, choice.given);
              else setAgainst(choice);
            }}
          >
            {act.busy === choice.standing ? "Working…" : choice.label}
            {choice.derived && <span className="font-normal text-muted-foreground">· as derived</span>}
          </Button>
        ))}
      </div>
      {against && (
        <ReasonForm
          label={`Why ${against.label.toLowerCase()}? The rules derive ${a.standing ?? "not established"}.`}
          confirm={`Rule ${against.label.toLowerCase()}`}
          placeholder="What you read that the rule did not"
          busy={Boolean(act.busy)}
          onCancel={() => setAgainst(null)}
          onSubmit={async (reason) => {
            if (await rule(against, reason)) setAgainst(null);
          }}
        />
      )}
      <ActStatus error={act.error} done={act.done} />
    </div>
  );
}

/** A source in the queue is checked with the claim it decides; regrading lives in the reader. */
function SourceCheck({ a }: { a: Assessment }) {
  const wb = useWorkbench()!;
  const decides = a.why?.match(/\bC\d+\b/g) ?? [];
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
      <Button size="xs" variant="outline" onClick={() => wb.open({ kind: "source", id: a.item })}>
        Check the grade of {a.item}
      </Button>
      {decides.length > 0 && (
        <span className="inline-flex flex-wrap items-center gap-1 text-muted-foreground">
          It decides <Refs ids={[...new Set(decides)]} />
        </span>
      )}
      {a.next && <span className="text-muted-foreground">{a.next}</span>}
    </div>
  );
}

const CAUSE_WORDS: Record<string, string> = {
  adverse: "Adverse claims",
  "adverse-cannot-tell": "Claims the record cannot show are not adverse",
  absence: "Claims that something does not exist",
  "load-bearing": "Load-bearing claims",
  "verified-without-basis": "Verified in flip with no rule or person behind it",
  "sole-support-load-bearing": "Sources a load-bearing claim rests on alone",
  "sole-support-ungraded": "Ungraded sources a load-bearing claim rests on",
  "decides-adverse": "Sources that decide a possibly adverse claim",
  "rubric-check-failed": "Grades that do not follow from the record",
  "contrary-evidence": "Claims with contrary evidence on record",
  "audit-disagreed": "Settlements a person's audit disagreed with",
  "thin-evidence": "Claims with thin evidence",
  routed: "Items a machine check routed",
  "interview-quotation": "Quotations from interviews",
  "contrary-since-ruling": "Tests that failed after a person's ruling",
  commission: "The commission's tightening",
};

/** Past the cap: the backend's diagnosis of what produces the overflow, largest cause first. */
function Overflow({ queue }: { queue: QueueRead }) {
  const summary = queue.diagnosis?.find((d) => d.cause === "summary");
  const causes = (queue.diagnosis ?? []).filter((d) => d.cause !== "summary");
  return (
    <div className="space-y-2 rounded-md border border-dashed px-3 py-2.5" role="note" aria-label="Why the queue is over its cap">
      <p className="text-sm">
        <span className="font-medium">{queue.overflow} more held back.</span> {summary?.detail ?? `${queue.open} items wait on a person against a cap of ${queue.cap}.`}
      </p>
      {causes.length > 0 && (
        <ul className="space-y-2 text-xs">
          {causes.map((d, i) => (
            <li key={`${d.cause}-${i}`} className="space-y-0.5">
              <p>
                <span className="font-medium">{CAUSE_WORDS[d.cause] ?? d.cause}</span> <span className="text-muted-foreground tabular-nums">· {d.count}</span>
                {d.part && <span className="text-muted-foreground"> · produced by <code className="font-mono">{d.part}</code></span>}
              </p>
              {d.detail && <p className="text-muted-foreground">{d.detail}</p>}
              {d.remedy && <p>{d.remedy}</p>}
              {d.items && d.items.length > 0 && <Refs ids={d.items.slice(0, 12)} />}
            </li>
          ))}
        </ul>
      )}
      <Small>Clearing these one by one would not fix it: change the rule or the commission named above.</Small>
    </div>
  );
}


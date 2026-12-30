// The current audit sample: a few items drawn at random from what the standards settled. Each
// shows the claim (or source), what the rule relied on and what it decided, with two acts:
// agree, or disagree with a note, which reopens the item and counts against the rule. Small on
// purpose: a person should clear it in a minute.
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Small, stamp } from "@/components/shell";
import { useWorkbench } from "@/workbench/context";
import { Check, Grade, Prose, Quote, Ref } from "@/workbench/evidence";
import { ruleWords } from "@/screens/overview/logic";
import type { SettlementRow } from "@/screens/overview/reads";
import { ActStatus, ReasonForm, useAct, standardsReads } from "@/screens/overview/parts";
import { passagesOf, rateWords } from "@/screens/review/logic";

export function SampleItem({ drawn, settled, passages }: { drawn: SettlementRow; settled: SettlementRow | undefined; passages: string | null }) {
  const wb = useWorkbench()!;
  const snap = wb.live.picture!.snapshot;
  const act = useAct();
  const [disagreeing, setDisagreeing] = useState(false);
  const claim = snap.claims.find((c) => c.id === drawn.item);
  const source = claim ? undefined : snap.sources.find((s) => s.id === drawn.item);
  const quoted = claim ? passagesOf(passages, claim.id) : [];
  const relied = (settled?.checks ?? []).filter((c) => c.passed === true);
  const audit = (agree: boolean, note?: string) => act.run(agree ? "agree" : "disagree", () => wb.live.run("audit-record", { item: drawn.item, agree, ...(note ? { note } : {}) }, standardsReads(wb.live.base)));
  return (
    <li className="space-y-2 py-3">
      <div className="flex items-start gap-2">
        <Ref id={drawn.item} />
        <p className={claim ? "font-serif text-[15px] leading-snug" : "text-sm"}>{claim?.text ?? source?.title ?? "Not in the notebook any more."}</p>
      </div>
      <p className="text-xs text-muted-foreground">
        <span className="font-medium text-foreground">The rule decided: </span>
        {claim ? (
          <>{settled?.standing ?? "established"}</>
        ) : (
          <span className="inline-flex items-center gap-1 align-middle">
            grade <Grade grade={settled?.grade ?? source?.grade} /> stands
          </span>
        )}
        , under {ruleWords(drawn.rule)} (<code className="font-mono">{drawn.rule}</code>){settled?.at && `, ${stamp(settled.at)}`}.
        {drawn.why && ` Drawn ${drawn.why === "to reach the minimum per pursuit" ? "to reach the minimum per pursuit" : `at ${rateWords(drawn.rate)}`}.`}
      </p>
      {quoted.length > 0 ? (
        <div className="max-h-72 space-y-2 overflow-y-auto">
          <p className="text-xs font-medium">What it relied on</p>
          {quoted.map((q, i) => (
            <Quote key={i} text={q.text} source={q.source} match="matches" reference={q.by ? `Recorded ${stamp(q.at)}` : undefined} />
          ))}
        </div>
      ) : settled?.reasons?.length ? (
        <div className="space-y-1">
          <p className="text-xs font-medium">What it relied on</p>
          <ul className="list-disc space-y-0.5 pl-4 text-sm">
            {settled.reasons.map((r, i) => (
              <li key={i}>
                <Prose text={r} inline />
              </li>
            ))}
          </ul>
        </div>
      ) : (
        <Small>The settlement records no reasons. Open {drawn.item} to read its evidence.</Small>
      )}
      {relied.length > 0 && (
        <details className="text-xs">
          <summary className="w-fit cursor-pointer text-muted-foreground hover:text-foreground">The checks it passed ({relied.length})</summary>
          <ul className="mt-1 space-y-1">
            {relied.map((c, i) => (
              <li key={i}>
                <Check check={c} />
              </li>
            ))}
          </ul>
        </details>
      )}
      {!disagreeing ? (
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant="outline" disabled={Boolean(act.busy)} onClick={() => audit(true)}>
            {act.busy === "agree" ? "Recording…" : "Agree"}
          </Button>
          <Button size="sm" variant="ghost" disabled={Boolean(act.busy)} onClick={() => setDisagreeing(true)}>
            Disagree
          </Button>
          <Button size="sm" variant="ghost" onClick={() => wb.open({ kind: claim ? "claim" : "source", id: drawn.item })}>
            Read {drawn.item}
          </Button>
        </div>
      ) : (
        <ReasonForm
          label="What is wrong with it? It is reopened, and the disagreement counts against the rule."
          confirm="Disagree and reopen"
          placeholder="What the rule got wrong"
          busy={Boolean(act.busy)}
          onCancel={() => setDisagreeing(false)}
          onSubmit={async (note) => {
            if (await audit(false, note)) setDisagreeing(false);
          }}
        />
      )}
      <ActStatus error={act.error} />
    </li>
  );
}

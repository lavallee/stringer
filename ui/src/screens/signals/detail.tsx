// One signal in the template's detail sheet: what it is, where it came from, the agent's draft
// of the triage and its recommendation (labelled as the agent's, never a mark until a person
// accepts it), the person's own marks, and the outcomes.
import { Bot, ExternalLink, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { ErrorBanner, Small, day, stamp } from "@/components/shell";
import { command } from "@/lib/transport";
import { By } from "@/workbench/evidence";
import { useAct } from "@/screens/forms/parts";
import { markDrafting } from "./drafting";
import { Outcomes } from "./outcomes";
import { TriageTable } from "./triage";
import { ACTION_WORDS, DIMENSIONS, STATE_TITLE, acceptable, historyLines, hostOf, lookAgain, type Signal } from "./logic";
import { href } from "@/lib/route";

export function SignalSheet({
  signal,
  today,
  editor,
  agentReady,
  drafting,
  close,
}: {
  signal: Signal | null;
  today: string;
  editor: boolean;
  agentReady: boolean | null;
  drafting: boolean;
  close: () => void;
}) {
  return (
    <Sheet open={Boolean(signal)} onOpenChange={(open) => !open && close()}>
      <SheetContent
        className="w-full gap-0 overflow-x-hidden overflow-y-auto data-[side=right]:w-full data-[side=right]:sm:max-w-xl data-[side=right]:lg:max-w-2xl"
        aria-describedby={undefined}
        onCloseAutoFocus={(event) => {
          // Back to the row that was opened, so the keyboard keeps its place.
          const row = signal && document.querySelector<HTMLElement>(`[data-signal="${signal.id}"]`);
          if (row) {
            event.preventDefault();
            row.focus();
          }
        }}
      >
        {signal && <Body signal={signal} today={today} editor={editor} agentReady={agentReady} drafting={drafting} />}
      </SheetContent>
    </Sheet>
  );
}

function Body({ signal: s, today, editor, agentReady, drafting }: { signal: Signal; today: string; editor: boolean; agentReady: boolean | null; drafting: boolean }) {
  const triageOpen = s.state !== "commissioned";
  const take = acceptable(s);
  return (
    <>
      <SheetHeader className="gap-2 border-b pr-12">
        <SheetTitle className="flex items-center gap-2 text-sm font-normal">
          <span className="font-mono text-xs text-muted-foreground">{s.id}</span>
          <Badge variant="outline" className="font-normal">
            {STATE_TITLE[s.state]}
          </Badge>
        </SheetTitle>
        <SheetDescription className="font-serif text-[17px] leading-snug text-foreground">{s.text}</SheetDescription>
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
          <span className="inline-flex items-center gap-1">
            Added by <By by={s.added_by} /> {s.added_at ? `on ${day(s.added_at)}` : ""}
          </span>
          {s.source?.url && (
            <a className="inline-flex items-center gap-1 underline underline-offset-2" href={s.source.url} target="_blank" rel="noreferrer noopener">
              {hostOf(s.source.url) || s.source.url} <ExternalLink className="size-3" aria-hidden="true" />
            </a>
          )}
          {s.source?.note && <span>Source: {s.source.note}</span>}
        </p>
        <Where s={s} today={today} />
      </SheetHeader>
      <div className="space-y-6 px-4 py-4">
        {triageOpen && (
          <section aria-labelledby={`tri-${s.id}`} className="space-y-3">
            <h3 id={`tri-${s.id}`} className="text-sm font-medium">
              Triage
            </h3>
            <Small className="max-w-prose">
              Eight separate questions, each marked strong, some, weak or unknown. They are never added up: a weak mark on one does not cancel a strong one on another.
            </Small>
            {s.draft ? <Draft s={s} take={take} /> : Object.keys(s.triage ?? {}).length < DIMENSIONS.length ? <NoDraft s={s} agentReady={agentReady} drafting={drafting} /> : null}
            <TriageTable signal={s} />
          </section>
        )}
        <section aria-labelledby={`out-${s.id}`} className="space-y-3">
          <h3 id={`out-${s.id}`} className="text-sm font-medium">
            What to do with it
          </h3>
          <Outcomes key={s.id + s.state} signal={s} today={today} editor={editor} suggested={s.draft?.recommendation} />
        </section>
        {s.history && s.history.length > 0 && (
          <section aria-labelledby={`his-${s.id}`}>
            <h3 id={`his-${s.id}`} className="mb-1.5 text-sm font-medium">
              History
            </h3>
            <ul className="space-y-1 text-xs">
              {historyLines(s.history).map((h, i) => (
                <li key={i} className="flex flex-wrap gap-x-2 text-muted-foreground">
                  <span className="tabular-nums">{stamp(h.at)}</span>
                  <By by={h.by} />
                  <span className="text-foreground">{h.text}</span>
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </>
  );
}

function Where({ s, today }: { s: Signal; today: string }) {
  if (s.state === "watching" && s.watch) {
    const l = lookAgain(s, today);
    return (
      <p className="text-sm">
        <span className={l.overdue ? "font-medium text-destructive" : "font-medium"}>
          {l.text}
          {s.watch.until ? `, ${day(s.watch.until)}` : ""}.
        </span>{" "}
        {s.watch.note}
      </p>
    );
  }
  if (s.state === "routed" && s.routed)
    return (
      <p className="text-sm">
        Routed to <span className="font-medium">{s.routed.to}</span>. {s.routed.note}
      </p>
    );
  if (s.state === "closed" && s.closed) return <p className="text-sm">Closed: {s.closed.reason}</p>;
  if (s.state === "commissioned" && s.notebook)
    return (
      <p className="text-sm">
        Became a notebook:{" "}
        <a className="underline underline-offset-2" href={href("nb", [s.notebook, "commission"])}>
          read its commission
        </a>
        .
      </p>
    );
  return null;
}

function Draft({ s, take }: { s: Signal; take: { take: string[]; keep: string[] } }) {
  const { busy, error, run } = useAct();
  const d = s.draft!;
  const r = d.recommendation;
  return (
    <div className="space-y-2.5 rounded-md border border-dashed p-3" role="group" aria-label="The agent's draft">
      <p className="flex flex-wrap items-center gap-x-2 text-xs font-medium">
        <Bot className="size-3.5" aria-hidden="true" /> The agent's draft
        <span className="font-normal text-muted-foreground">
          by <By by={d.by} /> {d.at ? `on ${day(d.at)}` : ""}. A draft is not your mark until you accept it.
        </span>
      </p>
      {r && (
        <div className="space-y-0.5">
          <p className="text-sm font-medium">The agent suggests: {ACTION_WORDS[r.action].toLowerCase()}.</p>
          <p className="max-w-prose font-serif text-[15px] leading-relaxed">{r.reason}</p>
          <p className="text-xs text-muted-foreground">Advice only. You decide, below.</p>
        </div>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" disabled={Boolean(busy) || take.take.length === 0} onClick={() => run("accept", () => command("signal-triage", { id: s.id, accept_draft: true }))}>
          {busy === "accept" ? "Accepting…" : "Accept the draft as mine"}
        </Button>
        <Button size="sm" variant="outline" disabled={Boolean(busy)} onClick={() => run("dismiss", () => command("signal-triage", { id: s.id, dismiss_draft: true }))}>
          {busy === "dismiss" ? "Dismissing…" : "Dismiss the draft"}
        </Button>
      </div>
      <Small>
        {take.take.length === 0
          ? "Every dimension the agent marked already has your mark, so there is nothing left to accept."
          : `Accepting writes the draft's marks as yours for ${take.take.length} dimension${take.take.length === 1 ? "" : "s"}${take.keep.length ? `, and keeps your own mark on ${take.keep.length}` : ""}. You can still edit any of them.`}
      </Small>
      <ErrorBanner message={error} />
    </div>
  );
}

function NoDraft({ s, agentReady, drafting }: { s: Signal; agentReady: boolean | null; drafting: boolean }) {
  const { busy, error, run } = useAct();
  if (drafting)
    return (
      <p role="status" className="flex items-center gap-1.5 rounded-md border border-dashed px-3 py-2 text-xs text-muted-foreground">
        <Sparkles className="size-3.5" aria-hidden="true" /> The agent is drafting a triage. It will appear here, side by side with your own marks, in a minute or so.
      </p>
    );
  if (agentReady === false)
    return (
      <p role="status" className="rounded-md border border-dashed px-3 py-2 text-xs text-muted-foreground">
        There is no agent to draft with on this desk right now, so mark each dimension yourself below.{" "}
        <a className="underline underline-offset-2" href="#settings">
          Settings shows what is missing and how to fix it.
        </a>
      </p>
    );
  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap items-center gap-2">
        <Button
          size="sm"
          variant="outline"
          disabled={Boolean(busy)}
          onClick={() =>
            run("draft", async () => {
              await command("signal-draft", { id: s.id, what: "triage", save: true }, { invalidate: false });
              markDrafting(s.id);
            })
          }
        >
          <Bot aria-hidden="true" /> {busy ? "Asking…" : "Ask the agent for a draft"}
        </Button>
        <Small>No draft yet. Or mark the dimensions yourself below.</Small>
      </div>
      <ErrorBanner message={error} />
    </div>
  );
}

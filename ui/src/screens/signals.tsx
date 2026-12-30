// Signals: leads that are not yet stories, as a filtered list with a detail sheet. Add one in a
// field; the agent drafts its triage in the background; a person accepts or edits the draft and
// then decides what to do: watch it, route it, close it, or (an editor) commission it. Most
// signals should end at watch or close, and the words say that is fine.
//
// Reads: `GET /api/signals`, `GET /api/desk` (the person's roles; whether an agent is available).
// Commands: signal-add, signal-triage, signal-watch, signal-route, signal-close, signal-reopen,
// signal-draft, signal-commission.
import { useEffect, useMemo, useState } from "react";
import { ChevronRight, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Empty, ErrorBanner, Loading, Section, Small, day } from "@/components/shell";
import { href, type Route } from "@/lib/route";
import { command, useResource } from "@/lib/transport";
import { useIsMobile } from "@/hooks/use-mobile";
import { cn } from "@/lib/utils";
import { By } from "@/workbench/evidence";
import { nbHref } from "@/workbench/routes";
import { useDesk } from "@/screens/forms/desk";
import { Field, TextArea, useAct } from "@/screens/forms/parts";
import { SignalSheet } from "@/screens/signals/detail";
import { markDrafting, useDrafting } from "@/screens/signals/drafting";
import { ACTION_WORDS, DIMENSIONS, STATE_HELP, STATE_ORDER, STATE_TITLE, filterSignals, groupSignals, hostOf, lookAgain, type Signal, type State } from "@/screens/signals/logic";

type Read = { signals: Signal[]; today: string };

export function SignalsScreen({ route }: { route: Route }) {
  const { editor, agentReady } = useDesk();
  const [fast, setFast] = useState(false);
  const read = useResource<Read>("/api/signals", true, fast ? 4000 : 15000);
  const signals = read.data?.signals ?? [];
  const today = read.data?.today ?? new Date().toISOString().slice(0, 10);
  const waiting = useDrafting((id) => Boolean(signals.find((s) => s.id === id)?.draft));
  // With the agent known to be down, nothing is being drafted, whatever was asked of it.
  const drafting = useMemo(() => (agentReady === false ? new Set<string>() : waiting), [waiting, agentReady]);
  useEffect(() => setFast(drafting.size > 0), [drafting.size]);

  const q = route.params.get("q") ?? "";
  const only = (route.params.get("state") as State | null) ?? "";
  const openId = route.params.get("open");
  const go = (change: Record<string, string | undefined>) => {
    location.hash = href("signals", [], { q, state: only, open: openId ?? undefined, ...change });
  };
  const [draftQ, setDraftQ] = useState(q);
  useEffect(() => setDraftQ(q), [q]);
  useEffect(() => {
    if (draftQ === q) return;
    const timer = window.setTimeout(() => go({ q: draftQ || undefined }), 250);
    return () => window.clearTimeout(timer);
  });

  const shownSignals = useMemo(() => filterSignals(signals, q), [signals, q]);
  const groups = useMemo(() => groupSignals(shownSignals), [shownSignals]);
  const counts = useMemo(() => Object.fromEntries(STATE_ORDER.map((s) => [s, groupSignals(signals)[s].length])) as Record<State, number>, [signals]);
  const opened = openId ? (signals.find((s) => s.id === openId) ?? null) : null;

  if (!read.data) return read.loading ? <Loading what="signals" /> : <ErrorBanner message={read.error} onRetry={read.refetch} />;
  const overdue = groups.watching.filter((s) => lookAgain(s, today).overdue).length;

  return (
    <div className="space-y-4">
      <ErrorBanner message={read.error} onRetry={read.refetch} />
      <AddSignal onAdded={(id, drafted) => (drafted && markDrafting(id), go({ open: id }))} />
      {signals.length === 0 ? (
        <Empty>No signals yet. A signal is a lead that is not a story yet: a tip, a document, an odd number, a reader's question. Add the first above, in a sentence.</Empty>
      ) : (
        <>
          <nav aria-label="Signals by state" className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs">
            <a
              href={href("signals", [], { q })}
              aria-current={!only ? "true" : undefined}
              className={cn("tabular-nums hover:underline", !only ? "font-medium text-foreground" : "text-muted-foreground")}
            >
              {signals.length} in all
            </a>
            {STATE_ORDER.map((s) => (
              <a
                key={s}
                href={href("signals", [], { q, state: only === s ? undefined : s })}
                aria-current={only === s ? "true" : undefined}
                className={cn("tabular-nums hover:underline", only === s ? "font-medium text-foreground" : "text-muted-foreground")}
              >
                {counts[s]} {STATE_TITLE[s].toLowerCase()}
              </a>
            ))}
            {overdue > 0 && <span className="font-medium text-destructive tabular-nums">{overdue} to look at again now</span>}
          </nav>
          <div className="flex flex-wrap items-end gap-2">
            <label className="grid gap-1 text-xs text-muted-foreground">
              Search
              <Input className="h-8 w-64" type="search" value={draftQ} onChange={(event) => setDraftQ(event.target.value)} placeholder="Words in a signal or a note" />
            </label>
            {(q || only) && (
              <a className="inline-flex h-8 items-center text-xs underline underline-offset-2" href={href("signals")}>
                Clear filters
              </a>
            )}
          </div>
          {shownSignals.length === 0 && (
            <Empty>
              No signal matches.{" "}
              <a className="underline" href={href("signals")}>
                Show every signal
              </a>
              .
            </Empty>
          )}
          {STATE_ORDER.filter((s) => !only || only === s).map((state) => (
            <Group key={state} state={state} list={groups[state]} today={today} drafting={drafting} forceOpen={Boolean(only) || (state === "closed" && (Boolean(q) || opened?.state === "closed"))} />
          ))}
        </>
      )}
      <SignalSheet signal={opened} today={today} editor={editor} agentReady={agentReady} drafting={opened ? drafting.has(opened.id) : false} close={() => go({ open: undefined })} />
      {openId && !opened && <ErrorBanner message={`There is no signal ${openId} on this desk.`} />}
    </div>
  );
}

function AddSignal({ onAdded }: { onAdded: (id: string, drafted: boolean) => void }) {
  const [text, setText] = useState("");
  const [source, setSource] = useState("");
  const { busy, error, run } = useAct();
  const { agentReady } = useDesk();
  const submit = async () => {
    if (!text.trim()) return;
    const out = await run("add", () => command("signal-add", { text, ...(source.trim() ? { source: source.trim() } : {}) }));
    if (!out) return;
    setText("");
    setSource("");
    onAdded(String(out.id), Boolean(out.draft_job));
  };
  return (
    <Section title="Add a signal" description="Say what you saw or heard, in a sentence. The agent drafts a triage for you to read; nothing else happens until you decide.">
      <form
        className="space-y-2"
        onSubmit={(event) => {
          event.preventDefault();
          submit();
        }}
      >
        <Field label={<span className="sr-only">What the signal is</span>}>
          {(p) => (
            <TextArea
              {...p}
              serif
              rows={2}
              value={text}
              placeholder="e.g. A utility filing says public fast chargers in two counties will be reclassified next year."
              onChange={(event) => setText(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
                  event.preventDefault();
                  submit();
                }
              }}
            />
          )}
        </Field>
        <div className="flex flex-wrap items-end gap-2">
          <Field label="Where it came from (a link or a note, optional)" className="min-w-0 flex-1 basis-64">
            {(p) => <Input {...p} value={source} onChange={(event) => setSource(event.target.value)} placeholder="https://… or “a source who asked not to be named”" />}
          </Field>
          <Button type="submit" size="sm" disabled={!text.trim() || Boolean(busy)}>
            <Plus aria-hidden="true" /> {busy ? "Adding…" : "Add the signal"}
          </Button>
        </div>
        {agentReady === false && <Small>No agent is available on this desk right now, so no triage will be drafted; you can mark it yourself.</Small>}
        <ErrorBanner message={error} />
      </form>
    </Section>
  );
}

/** What a row says about where the signal stands, beyond its state. */
function Status({ s, today, drafting }: { s: Signal; today: string; drafting: boolean }) {
  if (s.state === "watching" && s.watch) {
    const l = lookAgain(s, today);
    return (
      <div className="space-y-0.5">
        <p className={cn("text-xs", l.overdue ? "font-medium text-destructive" : "text-muted-foreground")}>
          {l.overdue && <span aria-hidden="true">◆ </span>}
          {l.text}
          {s.watch.until ? ` · ${day(s.watch.until)}` : ""}
        </p>
        <p className="line-clamp-2 text-xs">{s.watch.note}</p>
      </div>
    );
  }
  if (s.state === "routed" && s.routed)
    return (
      <p className="line-clamp-2 text-xs">
        To <span className="font-medium">{s.routed.to}</span>
        {s.routed.note ? `: ${s.routed.note}` : ""}
      </p>
    );
  if (s.state === "closed" && s.closed) return <p className="line-clamp-2 text-xs text-muted-foreground">{s.closed.reason}</p>;
  if (s.state === "commissioned" && s.notebook)
    return (
      <a className="text-xs underline underline-offset-2" href={nbHref(s.notebook, "commission")} onClick={(event) => event.stopPropagation()}>
        Became a notebook: read its commission
      </a>
    );
  if (s.draft) return <p className="text-xs">Agent's draft ready{s.draft.recommendation ? `, suggests: ${ACTION_WORDS[s.draft.recommendation.action].toLowerCase()}` : ""}</p>;
  if (drafting) return <p className="text-xs text-muted-foreground">The agent is drafting a triage…</p>;
  const marked = Object.keys(s.triage ?? {}).length;
  if (marked >= DIMENSIONS.length) return <p className="text-xs">Triaged by you; nothing decided yet</p>;
  return <p className="text-xs text-muted-foreground">{marked ? "Partly triaged" : "Not triaged yet"}</p>;
}

function SignalText({ s }: { s: Signal }) {
  return (
    <a
      data-signal={s.id}
      href={href("signals", [], { open: s.id })}
      className="group block rounded-sm focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
      onClick={(event) => {
        if (event.metaKey || event.ctrlKey || event.shiftKey) return;
        event.preventDefault();
        const here = new URLSearchParams(location.hash.split("?")[1] ?? "");
        location.hash = href("signals", [], { q: here.get("q") ?? undefined, state: here.get("state") ?? undefined, open: s.id });
      }}
    >
      <span className="mr-1.5 font-mono text-[11px] text-muted-foreground">{s.id}</span>
      <span className="font-serif text-[15px] leading-snug group-hover:underline">{s.text}</span>
      {(s.source?.url || s.source?.note) && <span className="ml-1.5 text-xs text-muted-foreground">· {s.source?.url ? hostOf(s.source.url) || "link" : s.source?.note}</span>}
    </a>
  );
}

function Group({ state, list, today, drafting, forceOpen }: { state: State; list: Signal[]; today: string; drafting: Set<string>; forceOpen: boolean }) {
  const collapsible = state === "closed";
  const [shown, setShown] = useState(false);
  const open = !collapsible || shown || forceOpen;
  const id = `signals-${state}`;
  const mobile = useIsMobile();
  if (!list.length && state !== "observed") return null;
  return (
    <section aria-labelledby={`${id}-h`} className="space-y-1.5">
      <div className="flex items-baseline gap-2">
        {collapsible ? (
          <button
            type="button"
            aria-expanded={open}
            aria-controls={id}
            onClick={() => setShown(!shown)}
            className="inline-flex items-center gap-1 rounded-sm text-sm font-medium focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
          >
            <ChevronRight className={cn("size-3.5 transition-transform", open && "rotate-90")} aria-hidden="true" />
            <span id={`${id}-h`}>{STATE_TITLE[state]}</span>
          </button>
        ) : (
          <h2 id={`${id}-h`} className="text-sm font-medium">
            {STATE_TITLE[state]}
          </h2>
        )}
        <span className="text-xs text-muted-foreground tabular-nums">{list.length}</span>
        <span className="hidden text-xs text-muted-foreground sm:inline">{STATE_HELP[state]}</span>
      </div>
      {open && (
        <div id={id}>
          {list.length === 0 ? (
            <Empty>Nothing waiting. New signals appear here until someone decides what to do with them.</Empty>
          ) : (
            <>
              {!mobile && (
                <div>
                  <Table className="table-fixed">
                    <caption className="sr-only">{STATE_TITLE[state]} signals</caption>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Signal</TableHead>
                        <TableHead className="w-[38%]">
                          {state === "observed" ? "Triage" : state === "watching" ? "Look again" : state === "routed" ? "Where it went" : state === "closed" ? "Why it was closed" : "Notebook"}
                        </TableHead>
                        <TableHead className="w-36">Added</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {list.map((s) => (
                        <TableRow key={s.id} className="align-top">
                          <TableCell className="py-2 whitespace-normal">
                            <SignalText s={s} />
                          </TableCell>
                          <TableCell className="py-2 whitespace-normal">
                            <Status s={s} today={today} drafting={drafting.has(s.id)} />
                          </TableCell>
                          <TableCell className="py-2 text-xs whitespace-normal text-muted-foreground">
                            <By by={s.added_by} />
                            <div className="tabular-nums">{day(s.added_at)}</div>
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              )}
              {mobile && (
                <ul className="divide-y" aria-label={`${STATE_TITLE[state]} signals`}>
                  {list.map((s) => (
                    <li key={s.id} className="space-y-1 py-2.5">
                      <SignalText s={s} />
                      <Status s={s} today={today} drafting={drafting.has(s.id)} />
                    </li>
                  ))}
                </ul>
              )}
            </>
          )}
        </div>
      )}
    </section>
  );
}

// Runs (`#runs?nb=<slug>`, one notebook; `#runs/<card>?nb=<slug>`, one piece of work; `#runs`,
// the desk). Research inside the commission goes ahead by default (the board's policy approves
// and starts it), so this is a digest and a short list of exceptions, not an approval board:
//
//   1. What the agents did since you last looked: each finished piece of work, what it was for,
//      what it produced (claims, sources, findings, as chips that open them), the first paragraph
//      of its report, and its questions with the default it went ahead on (answer one in place).
//   2. Needs you: interviews and requests for response waiting for an editor; reports the policy
//      could not close; runs that failed or were cut off; proposals outside the commission's
//      scope or budget. Nothing else.
//   3. Working now: live runs with what each is doing, opening to its own page (ledger, report,
//      steer and stop, then the transcript as a log).
//   4. Everything else, folded: done, declined, stopped by a person, assignments made in the
//      notebook directly.
//
// Reads: the notebook's picture (`story.board`), `GET /api/nb/{slug}/board/digest?since=`, the
// trail (what a run produced), the stream (each run's transcript). Commands: board-propose,
// board-suggest, board-approve, board-decline, board-start, board-stop, board-say, board-close,
// board-reopen, board-adopt.
import React, { useEffect, useId, useMemo, useState } from "react";
import { ArrowLeft, ChevronRight, Play, Plus, Sparkles, Square } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useTitle } from "@/components/frame";
import { Empty, ErrorBanner, Kv, Loading, Section, Small, stamp } from "@/components/shell";
import { href, type Route } from "@/lib/route";
import { useResource } from "@/lib/transport";
import { cn } from "@/lib/utils";
import { useLive } from "@/logic/live";
import { useAgent, useNotebook, type Live } from "@/logic/notebook";
import type { RunView } from "@/logic/events";
import { standingOf } from "@/logic/standing";
import type { Desk, Page, TrailEvent } from "@/logic/types";
import { WorkbenchContext } from "@/workbench/context";
import { By, Prose, Ref, Refs, StandingLabel } from "@/workbench/evidence";
import { useWorkbenchValue } from "@/workbench/provider";
import { Reader } from "@/workbench/reader";
import { nbHref } from "@/workbench/routes";
import { shortTitle } from "@/screens/notebook";
import { useAct } from "@/screens/runs/act";
import {
  ROUTE_LABEL,
  answerMessage,
  capacityLine,
  cardState,
  digestSince,
  finishedWork,
  producedBy,
  routeDoing,
  sortBoard,
  type Board,
  type Card,
  type Digest,
  type DigestItem,
  type Need,
  type Produced,
  type ReportQuestion,
} from "@/screens/runs/logic";
import { Transcript, doingNow, reportOf } from "@/screens/runs/transcript";

const TEXTAREA =
  "text-foreground w-full resize-y rounded-md border border-input bg-transparent px-2.5 py-1.5 text-sm shadow-xs outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50";

const runsHref = (slug: string, card?: string, params?: Record<string, string | undefined>) => href("runs", card ? [card] : [], { nb: slug, ...params });

export function RunsScreen({ route }: { route: Route }) {
  const slug = route.params.get("nb");
  if (!slug) return <DeskRuns />;
  return <NotebookRuns slug={slug} route={route} />;
}

// --- the desk -------------------------------------------------------------------------------------

/** Without a notebook: the desk read does not say what runs where, so list the notebooks to open. */
function DeskRuns() {
  const { data, error, loading, refetch } = useResource<Desk>("/api/desk");
  if (!data) return loading ? <Loading what="the desk" /> : <ErrorBanner message={error} onRetry={refetch} />;
  return (
    <Section title="Runs, by notebook" description="Agents work inside one notebook at a time. This desk does not yet report what is running across notebooks, so open a notebook to see its runs, what they produced and what waits for you.">
      {data.notebooks.length === 0 ? (
        <Empty>There are no notebooks on this desk yet. Open one on the <a className="underline" href={href("desk")}>desk</a>, then commission work in it.</Empty>
      ) : (
        <ul className="divide-y" aria-label="Notebooks">
          {data.notebooks.map((n) => (
            <li key={n.slug}>
              <a href={runsHref(n.slug)} className="flex items-baseline justify-between gap-3 py-2.5 hover:underline">
                <span className="line-clamp-2 font-serif text-[15px] leading-snug">{n.title}</span>
                <span className="shrink-0 text-xs text-muted-foreground">Runs</span>
              </a>
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}

// --- one notebook ----------------------------------------------------------------------------------

function NotebookRuns({ slug, route }: { slug: string; route: Route }) {
  // The app reads a notebook only on its own routes, so this screen opens the notebook itself.
  const live = useNotebook(slug)!;
  const wb = useWorkbenchValue(live);
  const title = live.picture?.snapshot.notebook.title;
  const card = route.parts[0];
  useTitle(card ? `${shortTitle(title ?? slug, 40)} / Runs / ${card}` : `${shortTitle(title ?? slug, 56)} / Runs`, { label: "Desk", href: href("desk") });
  let body: React.ReactNode;
  if (live.missing) body = <Empty>There is no notebook “{slug}” on this desk. Go back to the <a className="underline" href={href("runs")}>list of notebooks</a>.</Empty>;
  else if (!live.picture) body = live.loading ? <Loading what="the notebook" /> : <ErrorBanner message={live.error || "The notebook could not be read."} onRetry={live.refetch} />;
  else body = card ? <CardPage live={live} id={card} /> : <Overview live={live} route={route} />;
  return (
    <WorkbenchContext.Provider value={wb}>
      <ErrorBanner message={live.notice} />
      {body}
      <Reader route={route} />
    </WorkbenchContext.Provider>
  );
}

function useBoard(live: Live): Board | null {
  return (live.picture?.story?.board as Board | undefined) ?? null;
}

/** The recent trail, for what each run produced (the picture carries only its last few entries). */
function useTrail(live: Live): TrailEvent[] {
  const total = live.picture?.trail.total ?? 0;
  const from = Math.floor(Math.max(0, total - 400) / 100) * 100;
  const tail = useLive<Page<TrailEvent>>(total ? `${live.base}/trail?limit=500&offset=${from}` : null);
  return tail.data?.items ?? live.picture?.trail.recent ?? [];
}

/** The digest since the last visit. The visit's start is remembered per notebook on this device. */
function useDigest(live: Live, param: string | null, board: Board | null) {
  const key = `runs-seen:${live.slug}`;
  const [stored] = useState(() => {
    try {
      return localStorage.getItem(key);
    } catch {
      return null;
    }
  });
  useEffect(() => {
    try {
      localStorage.setItem(key, new Date().toISOString());
    } catch {
      /* private mode: every visit reads everything */
    }
  }, [key]);
  const since = digestSince(stored, param);
  const read = useLive<Digest>(`${live.base}/board/digest${since ? `?since=${encodeURIComponent(since)}` : ""}`);
  // The board changed (a run reported, a card moved): read the digest again, conditionally.
  const stamp = JSON.stringify(board?.columns ? Object.values(board.columns).map((c) => c.length) : null) + (board?.policy?.budget?.used ?? "");
  const { refetch } = read;
  useEffect(() => {
    refetch();
  }, [stamp, refetch]);
  return { digest: read.data, error: read.error, loading: read.loading, since, stored };
}

function Overview({ live, route }: { live: Live; route: Route }) {
  const board = useBoard(live);
  const sorted = useMemo(() => sortBoard(board), [board]);
  const trail = useTrail(live);
  const { digest, error, loading, since, stored } = useDigest(live, route.params.get("since"), board);
  const agent = useAgent(live);
  const cards = useMemo(() => new Map([...sorted.needs.map((n) => n.card), ...sorted.working, ...sorted.rest].filter((c) => c.id).map((c) => [c.id!, c])), [sorted]);
  if (!board) return <Empty>This server does not keep an assignment board for this notebook.</Empty>;
  return (
    <div className="space-y-4">
      <Controls live={live} board={board} />
      <DigestSection live={live} digest={digest} error={error} loading={loading} since={since} stored={stored} all={route.params.get("since") === "all"} cards={cards} trail={trail} />
      <NeedsSection live={live} needs={sorted.needs} />
      <WorkingSection live={live} working={sorted.working} runs={agent.runs} />
      <RestSection live={live} rest={sorted.rest} />
    </div>
  );
}

// --- controls: capacity, proposing --------------------------------------------------------------

function Controls({ live, board }: { live: Live; board: Board }) {
  const [adding, setAdding] = useState(false);
  const act = useAct();
  const [job, setJob] = useState<string>("");
  const [said, setSaid] = useState("");
  const running = live.jobs.find((j) => j.id === job);
  useEffect(() => {
    if (!running || running.state === "running") return;
    if (running.state === "failed") setSaid(String(running.error ?? "The editor could not propose anything."));
    else {
      const result = (running.result ?? {}) as { proposed?: string[]; dropped?: string[] };
      const n = result.proposed?.length ?? 0;
      setSaid(n ? `The editor proposed ${n} assignment${n === 1 ? "" : "s"}: ${result.proposed!.join(", ")}. Research inside the commission starts on its own; anything else waits under “Needs you”.` : `The editor proposed nothing new${result.dropped?.length ? ` (${result.dropped.length} dropped: ${result.dropped[0]})` : ""}.`);
    }
    setJob("");
  }, [running]);
  const suggest = () =>
    act.run("suggest", async () => {
      setSaid("");
      const out = await live.run("board-suggest");
      if (typeof out.id === "string" && out.state === "running") setJob(out.id);
      else setSaid(String(out.note ?? "The editor proposed nothing."));
    });
  const thinking = Boolean(job) || act.busy === "suggest";
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <p className="text-xs text-muted-foreground tabular-nums" aria-live="polite">
          {capacityLine(board)}
        </p>
        <span className="flex-1" />
        <Button size="sm" variant="outline" onClick={suggest} disabled={thinking} title="The editor agent reads what the notebook is missing and proposes assignments">
          <Sparkles aria-hidden="true" /> {thinking ? "Looking for what is missing…" : "Propose what to pursue next"}
        </Button>
        <Button size="sm" variant={adding ? "secondary" : "outline"} onClick={() => setAdding(!adding)} aria-expanded={adding}>
          <Plus aria-hidden="true" /> Add an assignment
        </Button>
      </div>
      {said && <Small role="status">{said}</Small>}
      <ErrorBanner message={act.error} />
      {adding && <ProposeForm live={live} onDone={() => setAdding(false)} />}
    </div>
  );
}

function ProposeForm({ live, onDone }: { live: Live; onDone: () => void }) {
  const id = useId();
  const open = (live.picture?.snapshot.questions ?? []).filter((q) => q.status === "open");
  const [question, setQuestion] = useState(open[0]?.id ?? "");
  const [route, setRoute] = useState("records");
  const [holder, setHolder] = useState("");
  const [ask, setAsk] = useState("");
  const [test, setTest] = useState("");
  const [result, setResult] = useState("");
  const act = useAct();
  if (!open.length) return <Empty>There is no open question to assign work on. Reopen one or ask a new question in the notebook first.</Empty>;
  const ready = question && holder.trim() && ask.trim() && test.trim();
  return (
    <form
      className="space-y-2 rounded-md border p-3"
      aria-label="Add an assignment"
      onSubmit={(event) => {
        event.preventDefault();
        if (!ready) return;
        act.run("propose", async () => {
          const out = await live.run("board-propose", { question, route, holder: holder.trim(), ask: ask.trim(), test: test.trim() });
          setResult(out.run ? `${out.id} was approved by the desk's policy and is starting.` : out.waits ? `${out.id} waits for an editor: ${out.waits}` : `${out.id} is on the board.`);
          setHolder("");
          setAsk("");
          setTest("");
        });
      }}
    >
      <div className="grid gap-2 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <label className="grid gap-1 text-xs text-muted-foreground">
          On question
          <NativeSelect size="sm" value={question} onChange={(event) => setQuestion(event.target.value)}>
            {open.map((q) => (
              <NativeSelectOption key={q.id} value={q.id}>
                {q.id} · {q.text.length > 70 ? q.text.slice(0, 70) + "…" : q.text}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </label>
        <label className="grid gap-1 text-xs text-muted-foreground">
          Kind of work
          <NativeSelect size="sm" value={route} onChange={(event) => setRoute(event.target.value)}>
            {Object.entries(ROUTE_LABEL).map(([key, label]) => (
              <NativeSelectOption key={key} value={key}>
                {label}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </label>
      </div>
      <label className="grid gap-1 text-xs text-muted-foreground" htmlFor={`${id}-holder`}>
        Who holds the evidence
        <Input id={`${id}-holder`} className="text-foreground h-8" value={holder} onChange={(event) => setHolder(event.target.value)} placeholder="e.g. the district's business office; the state aid tables" />
      </label>
      <label className="grid gap-1 text-xs text-muted-foreground" htmlFor={`${id}-ask`}>
        What to settle
        <Input id={`${id}-ask`} className="text-foreground h-8" value={ask} onChange={(event) => setAsk(event.target.value)} placeholder="The one question this work answers" />
      </label>
      <label className="grid gap-1 text-xs text-muted-foreground" htmlFor={`${id}-test`}>
        What would test the answer
        <Input id={`${id}-test`} className="text-foreground h-8" value={test} onChange={(event) => setTest(event.target.value)} placeholder="The record or result that would show it one way or the other" />
      </label>
      <Small>
        {route === "interview" || route === "response"
          ? "This prepares contact with a person, so it waits for an editor. Approved, the agent prepares the approach and contacts nobody."
          : "Inside the commission's scope and budget, this starts at once. Outside it, it waits for an editor."}
      </Small>
      <ErrorBanner message={act.error} />
      {result && <Small role="status">{result}</Small>}
      <div className="flex gap-1.5">
        <Button type="submit" size="sm" disabled={!ready || Boolean(act.busy)}>
          {act.busy ? "Adding…" : "Add the assignment"}
        </Button>
        <Button type="button" size="sm" variant="ghost" onClick={onDone}>
          Close
        </Button>
      </div>
    </form>
  );
}

// --- the digest ------------------------------------------------------------------------------------

function DigestSection({ live, digest, error, loading, since, stored, all, cards, trail }: { live: Live; digest: Digest | undefined; error: string; loading: boolean; since: string | null; stored: string | null; all: boolean; cards: Map<string, Card>; trail: TrailEvent[] }) {
  const rows = finishedWork(digest);
  const c = digest?.counts ?? {};
  const summary = [
    c.assigned ? `${c.assigned} assigned${c.assigned_by_policy ? ` (${c.assigned_by_policy === c.assigned ? "all" : c.assigned_by_policy} by the desk's policy)` : ""}` : "",
    c.reported ? `${c.reported} reported` : "",
    c.closed ? `${c.closed} closed${c.closed_by_policy ? ` (${c.closed_by_policy === c.closed ? "all" : c.closed_by_policy} by policy)` : ""}` : "",
    c.stopped ? `${c.stopped} stopped` : "",
    c.declined ? `${c.declined} declined` : "",
  ].filter(Boolean);
  const title = since ? `What the agents did since ${stamp(since)}` : "What the agents did";
  const toggle = since ? (
    <a className="text-xs underline underline-offset-2" href={runsHref(live.slug, undefined, { since: "all" })}>
      Show everything
    </a>
  ) : all && stored ? (
    <a className="text-xs underline underline-offset-2" href={runsHref(live.slug)}>
      Only since your last visit
    </a>
  ) : null;
  return (
    <Section title={title} description={summary.length ? summary.join(" · ") + "." : since ? "Your last visit on this device." : "Everything on the board."} action={toggle}>
      <ErrorBanner message={error} />
      {!digest ? (
        loading ? <Loading what="the digest" /> : null
      ) : rows.length === 0 ? (
        <Empty>
          {since ? (
            <>Nothing finished since your last visit. <a className="underline" href={runsHref(live.slug, undefined, { since: "all" })}>Show everything</a>.</>
          ) : (
            "No piece of work has finished yet. Research the editor proposes inside the commission starts on its own, and lands here when it reports."
          )}
        </Empty>
      ) : (
        <ul className="divide-y" aria-label="Finished work">
          {rows.map((item, i) => (
            <DigestRow key={`${item.id}-${item.at}-${i}`} live={live} item={item} card={cards.get(item.id)} trail={trail} />
          ))}
        </ul>
      )}
    </Section>
  );
}

function Produced({ produced }: { produced: Produced }) {
  const none = !produced.claims.length && !produced.sources.length && !produced.findings.length;
  if (none) return <span className="text-xs text-muted-foreground">Nothing recorded in the notebook</span>;
  return (
    <span className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs">
      {produced.claims.length > 0 && (
        <span className="inline-flex flex-wrap items-center gap-1">
          <span className="text-muted-foreground tabular-nums">{produced.claims.length} claim{produced.claims.length === 1 ? "" : "s"}</span>
          <Refs ids={produced.claims} />
        </span>
      )}
      {produced.sources.length > 0 && (
        <span className="inline-flex flex-wrap items-center gap-1">
          <span className="text-muted-foreground tabular-nums">{produced.sources.length} source{produced.sources.length === 1 ? "" : "s"}</span>
          <Refs ids={produced.sources} />
        </span>
      )}
      {produced.findings.length > 0 && <span className="text-muted-foreground tabular-nums">{produced.findings.length} finding{produced.findings.length === 1 ? "" : "s"} recorded</span>}
    </span>
  );
}

/** "Work AS3 · tracing a record on Q1" with the ask under it. */
function WhatFor({ card, item, slug }: { card?: Card; item?: DigestItem; slug: string }) {
  const id = card?.id ?? item?.id;
  const question = card?.question ?? item?.question;
  const route = card?.route ?? item?.route;
  const ask = card?.ask ?? item?.ask;
  return (
    <div className="min-w-0 space-y-0.5">
      <p className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-sm">
        {id ? (
          <a href={runsHref(slug, id)} className="font-mono text-[11px] text-muted-foreground underline-offset-2 hover:underline">
            {id}
          </a>
        ) : (
          <span className="font-mono text-[11px] text-muted-foreground">{card?.assignment}</span>
        )}
        <span className="first-letter:uppercase">{routeDoing(route)}</span>
        {question && (
          <>
            <span className="text-muted-foreground">on</span> <Ref id={question} />
          </>
        )}
      </p>
      {ask && <p className="line-clamp-2 text-xs text-muted-foreground">{ask}</p>}
    </div>
  );
}

function DigestRow({ live, item, card, trail }: { live: Live; item: DigestItem; card?: Card; trail: TrailEvent[] }) {
  const produced = useMemo(() => (card ? producedBy(card, trail) : { claims: [], sources: [], findings: [] }), [card, trail]);
  const ended = item.stopped ? (item.failed ? "Failed" : "Stopped") : "Reported";
  return (
    <li className="grid gap-x-4 gap-y-1.5 py-3 md:grid-cols-[minmax(0,15rem)_minmax(0,1fr)]">
      <div className="space-y-1">
        <WhatFor card={card} item={item} slug={live.slug} />
        <p className="text-xs text-muted-foreground">
          {ended} {stamp(item.at)}
          {card?.closed && (card.closed.by ? <> · closed by <By by={card.closed.by} /></> : " · closed")}
        </p>
      </div>
      <div className="min-w-0 space-y-1.5">
        <Produced produced={produced} />
        {item.stopped ? (
          <p className="text-sm text-muted-foreground">{item.reason || (item.failed ? "The run failed before it reported." : "The run was stopped before it reported.")}</p>
        ) : item.first_paragraph ? (
          <Prose text={item.first_paragraph} className="line-clamp-4 text-sm" />
        ) : (
          <p className="text-sm text-muted-foreground">The report says nothing.</p>
        )}
        {item.budget_spent && <p className="text-xs font-medium">The run says its budget ran out before the work was done.</p>}
        {(item.questions ?? []).length > 0 && (
          <ul className="space-y-1.5" aria-label="The agent's questions">
            {item.questions!.map((q, i) => (
              <AgentQuestion key={i} live={live} card={card} question={q} />
            ))}
          </ul>
        )}
      </div>
    </li>
  );
}

/** One of the agent's questions, with the default it went ahead on, answered in place. */
function AgentQuestion({ live, card, question }: { live: Live; card?: Card; question: ReportQuestion }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [sent, setSent] = useState(false);
  const act = useAct();
  const id = useId();
  const send = () =>
    act.run("answer", async () => {
      if (!card?.id) throw new Error("This piece of work is no longer on the board.");
      // A closed card is reopened first, so the run can take the answer and carry on.
      if (card.column === "done") await live.run("board-reopen", { id: card.id, why: "To answer the agent's question" });
      await live.run("board-say", { id: card.id, text: answerMessage(question, text), mode: "quick" });
      setSent(true);
      setOpen(false);
      setText("");
    });
  return (
    <li className="rounded-md bg-muted/40 px-2.5 py-2 text-sm">
      <p>
        <span className="font-medium">Asks: </span>
        {question.text}
      </p>
      <p className="text-xs text-muted-foreground">{question.default ? <>Went ahead on: {question.default}</> : <span className="font-medium text-foreground">No default given; it waits for your answer.</span>}</p>
      {sent ? (
        <Small role="status" className="mt-1">Sent. The run carries on with your answer.</Small>
      ) : open ? (
        <form
          className="mt-1.5 space-y-1.5"
          onSubmit={(event) => {
            event.preventDefault();
            if (text.trim()) send();
          }}
        >
          <label htmlFor={id} className="sr-only">
            Your answer
          </label>
          <textarea id={id} rows={2} className={TEXTAREA} value={text} onChange={(event) => setText(event.target.value)} placeholder="Your answer; the agent picks it up in this run" />
          <ErrorBanner message={act.error} />
          <div className="flex gap-1.5">
            <Button size="xs" type="submit" disabled={!text.trim() || Boolean(act.busy)}>
              {act.busy ? "Sending…" : "Send the answer"}
            </Button>
            <Button size="xs" type="button" variant="ghost" onClick={() => setOpen(false)}>
              Cancel
            </Button>
          </div>
        </form>
      ) : (
        <Button size="xs" variant="outline" className="mt-1.5" onClick={() => setOpen(true)} disabled={!card?.id}>
          Answer
        </Button>
      )}
    </li>
  );
}

// --- needs you ---------------------------------------------------------------------------------------

const NEED_WORDS: Record<Need["kind"], string> = {
  contact: "Contact with a person",
  scope: "Outside the commission",
  held: "Report held for you",
  broken: "Run did not finish",
};

function NeedsSection({ live, needs }: { live: Live; needs: Need[] }) {
  return (
    <Section title={needs.length ? `Needs you (${needs.length})` : "Needs you"} description="Only what the desk's policy leaves to a person: contacting anyone, work outside the commission, and runs that did not finish cleanly.">
      {needs.length === 0 ? (
        <Empty>Nothing needs you. Research inside the commission goes ahead on its own; interviews, requests for response and anything outside the commission's scope or budget wait here.</Empty>
      ) : (
        <ul className="divide-y" aria-label="Needs you">
          {needs.map((need) => (
            <NeedRow key={need.card.id ?? need.card.assignment} live={live} need={need} />
          ))}
        </ul>
      )}
    </Section>
  );
}

function NeedRow({ live, need }: { live: Live; need: Need }) {
  const { card } = need;
  const act = useAct();
  const [declining, setDeclining] = useState(false);
  const [why, setWhy] = useState("");
  const id = useId();
  const approve = () =>
    act.run("approve", async () => {
      await live.run("board-approve", { id: card.id });
      // Approval makes the assignment; the agent then prepares the work at once.
      await live.run("board-start", { id: card.id });
    });
  const report = card.run?.report ?? "";
  const lead = report ? report.split(/\n\s*\n/).find((b) => b.trim() && !/^\s{0,3}#/.test(b)) : "";
  return (
    <li className="grid gap-x-4 gap-y-2 py-3 md:grid-cols-[minmax(0,15rem)_minmax(0,1fr)]">
      <div className="space-y-1">
        <p className="text-xs font-medium">{NEED_WORDS[need.kind]}</p>
        <WhatFor card={card} slug={live.slug} />
      </div>
      <div className="min-w-0 space-y-2">
        <ul className="space-y-0.5 text-sm">
          {need.why.map((w, i) => (
            <li key={i}>
              <Prose text={w} inline />
            </li>
          ))}
        </ul>
        {need.kind === "held" && lead && <Prose text={lead} className="line-clamp-3 text-sm text-muted-foreground" />}
        {(need.kind === "contact" || need.kind === "scope") && (
          <Small>
            {need.kind === "contact"
              ? `Approving makes the assignment and the agent prepares ${card.route === "interview" ? "the interview: the questions, in order, each grounded in the notebook" : "the request: the finding, the exact wording and a fair deadline"}. It contacts nobody; you make the approach.`
              : "Approving makes the assignment and starts the agent on it, outside the commission's limits."}
          </Small>
        )}
        <ErrorBanner message={act.error} />
        {declining ? (
          <form
            className="flex flex-wrap items-end gap-1.5"
            onSubmit={(event) => {
              event.preventDefault();
              if (why.trim()) act.run("decline", () => live.run("board-decline", { id: card.id, why: why.trim() }));
            }}
          >
            <label htmlFor={id} className="grid min-w-56 flex-1 gap-1 text-xs text-muted-foreground">
              Why it is declined
              <Input id={id} className="text-foreground h-7" value={why} onChange={(event) => setWhy(event.target.value)} autoFocus />
            </label>
            <Button size="sm" type="submit" disabled={!why.trim() || Boolean(act.busy)}>
              Decline
            </Button>
            <Button size="sm" type="button" variant="ghost" onClick={() => setDeclining(false)}>
              Cancel
            </Button>
          </form>
        ) : (
          <div className="flex flex-wrap gap-1.5">
            {(need.kind === "contact" || need.kind === "scope") && (
              <>
                <Button size="sm" onClick={approve} disabled={Boolean(act.busy)}>
                  {act.busy === "approve" ? "Approving…" : need.kind === "contact" ? "Approve the preparation" : "Approve"}
                </Button>
                <Button size="sm" variant="outline" onClick={() => setDeclining(true)} disabled={Boolean(act.busy)}>
                  Decline
                </Button>
              </>
            )}
            {need.kind === "held" && (
              <>
                <Button size="sm" variant="outline" asChild>
                  <a href={runsHref(live.slug, card.id!)}>Read the report</a>
                </Button>
                <Button size="sm" variant="outline" onClick={() => act.run("close", () => live.run("board-close", { id: card.id }))} disabled={Boolean(act.busy)}>
                  Close it
                </Button>
              </>
            )}
            {need.kind === "broken" && (
              <>
                <Button size="sm" onClick={() => act.run("start", () => live.run("board-start", { id: card.id }))} disabled={Boolean(act.busy)}>
                  <Play aria-hidden="true" /> Start again
                </Button>
                <Button size="sm" variant="outline" onClick={() => act.run("close", () => live.run("board-close", { id: card.id }))} disabled={Boolean(act.busy)}>
                  Close it
                </Button>
              </>
            )}
          </div>
        )}
      </div>
    </li>
  );
}

// --- working now -------------------------------------------------------------------------------------

function WorkingSection({ live, working, runs }: { live: Live; working: Card[]; runs: RunView[] }) {
  const byId = new Map(runs.map((r) => [r.id, r]));
  return (
    <Section title={working.length ? `Working now (${working.length})` : "Working now"}>
      {working.length === 0 ? (
        <Empty>No agent is working an assignment. Propose what to pursue next, or add an assignment by hand.</Empty>
      ) : (
        <ul className="divide-y" aria-label="Working now">
          {working.map((card) => (
            <WorkingRow key={card.id} live={live} card={card} run={byId.get(card.id!)} />
          ))}
        </ul>
      )}
    </Section>
  );
}

function WorkingRow({ live, card, run }: { live: Live; card: Card; run?: RunView }) {
  const act = useAct();
  const now = card.waiting ? "Waiting for a free slot" : doingNow(run) || "Working";
  return (
    <li className="grid gap-x-4 gap-y-1.5 py-2.5 md:grid-cols-[minmax(0,15rem)_minmax(0,1fr)_auto] md:items-start">
      <WhatFor card={card} slug={live.slug} />
      <div className="min-w-0">
        <p className="line-clamp-1 text-sm [overflow-wrap:anywhere]" title={now} aria-live="off">
          <span aria-hidden="true" className={cn("mr-1.5 inline-block size-2 rounded-full align-middle", card.waiting ? "border border-muted-foreground" : "animate-pulse bg-foreground")} />
          {now}
        </p>
        <p className="text-xs text-muted-foreground">
          Started {stamp(card.run?.started_at)} by <By by={card.run?.started_by} />
          {card.run?.mode === "quick" && " · quick"}
        </p>
      </div>
      <div className="flex gap-1.5">
        <Button size="xs" variant="outline" asChild>
          <a href={runsHref(live.slug, card.id!)}>Open</a>
        </Button>
        <Button size="xs" variant="outline" onClick={() => act.run("stop", () => live.run("board-stop", { id: card.id }))} disabled={Boolean(act.busy)}>
          <Square aria-hidden="true" /> {act.busy ? "Stopping…" : "Stop"}
        </Button>
      </div>
      {act.error && (
        <div className="md:col-span-3">
          <ErrorBanner message={act.error} />
        </div>
      )}
    </li>
  );
}

// --- everything else ---------------------------------------------------------------------------------

function RestSection({ live, rest }: { live: Live; rest: Card[] }) {
  const [open, setOpen] = useState(false);
  if (!rest.length) return null;
  const counts = new Map<string, number>();
  for (const c of rest) counts.set(cardState(c).split(" · ")[0], (counts.get(cardState(c).split(" · ")[0]) ?? 0) + 1);
  return (
    <section aria-labelledby="runs-rest" className="space-y-2">
      <h2 id="runs-rest">
        <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex items-baseline gap-1.5 text-sm font-medium focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
          <ChevronRight className={cn("size-3.5 self-center transition-transform", open && "rotate-90")} aria-hidden="true" />
          Everything else ({rest.length})
          <span className="text-xs font-normal text-muted-foreground">{[...counts].map(([k, n]) => `${n} ${k.toLowerCase()}`).join(" · ")}</span>
        </button>
      </h2>
      {open && (
        <>
          <div className="hidden md:block">
            <Table className="table-fixed">
              <TableHeader>
                <TableRow>
                  <TableHead>Work</TableHead>
                  <TableHead className="w-56">Where it stands</TableHead>
                  <TableHead className="w-36">Since</TableHead>
                  <TableHead className="w-40">
                    <span className="sr-only">Actions</span>
                  </TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {rest.map((card) => (
                  <RestRow key={card.id ?? `${card.question}/${card.assignment}`} live={live} card={card} />
                ))}
              </TableBody>
            </Table>
          </div>
          <ul className="divide-y md:hidden" aria-label="Everything else">
            {rest.map((card) => (
              <li key={card.id ?? `${card.question}/${card.assignment}`} className="space-y-1 py-2.5">
                <WhatFor card={card} slug={live.slug} />
                <p className="text-xs text-muted-foreground">
                  {cardState(card)} · {stamp(when(card))}
                </p>
                <RestActions live={live} card={card} />
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

const when = (card: Card) => card.closed?.at ?? card.declined?.at ?? card.run?.ended_at ?? card.approved_at ?? card.proposed_at;

function RestRow({ live, card }: { live: Live; card: Card }) {
  return (
    <TableRow className="align-top">
      <TableCell className="py-2 whitespace-normal">
        <WhatFor card={card} slug={live.slug} />
      </TableCell>
      <TableCell className="py-2 text-sm whitespace-normal">
        {cardState(card)}
        {card.declined?.why && <span className="block text-xs text-muted-foreground">{card.declined.why}</span>}
      </TableCell>
      <TableCell className="py-2 text-xs text-muted-foreground tabular-nums">{stamp(when(card))}</TableCell>
      <TableCell className="py-2">
        <RestActions live={live} card={card} />
      </TableCell>
    </TableRow>
  );
}

function RestActions({ live, card }: { live: Live; card: Card }) {
  const act = useAct();
  const busy = Boolean(act.busy);
  let buttons: React.ReactNode = null;
  if (card.origin === "notebook")
    buttons = (
      <Button size="xs" variant="outline" disabled={busy} onClick={() => act.run("adopt", async () => {
        const out = await live.run("board-adopt", { question: card.question, assignment: card.assignment });
        await live.run("board-start", { id: out.id });
      })}>
        <Play aria-hidden="true" /> Work it
      </Button>
    );
  else if (card.column === "done" || card.column === "declined")
    buttons = (
      <Button size="xs" variant="outline" disabled={busy} onClick={() => act.run("reopen", () => live.run("board-reopen", { id: card.id }))}>
        Reopen
      </Button>
    );
  else if (card.column === "approved")
    buttons = (
      <Button size="xs" variant="outline" disabled={busy} onClick={() => act.run("start", () => live.run("board-start", { id: card.id }))}>
        <Play aria-hidden="true" /> Start
      </Button>
    );
  return (
    <div className="space-y-1">
      <div className="flex flex-wrap gap-1.5">
        {card.id && (
          <Button size="xs" variant="ghost" asChild>
            <a href={runsHref(live.slug, card.id)}>Open</a>
          </Button>
        )}
        {buttons}
      </div>
      <ErrorBanner message={act.error} />
    </div>
  );
}

// --- one piece of work -------------------------------------------------------------------------------

function CardPage({ live, id }: { live: Live; id: string }) {
  const board = useBoard(live);
  const card = useMemo(() => sortBoard(board), [board]);
  const found = [...card.needs.map((n) => n.card), ...card.working, ...card.rest].find((c) => c.id === id);
  const trail = useTrail(live);
  const agent = useAgent(live);
  const run = agent.runs.find((r) => r.id === id);
  const back = (
    <a href={runsHref(live.slug)} className="inline-flex items-center gap-1 text-xs underline-offset-2 hover:underline">
      <ArrowLeft className="size-3" aria-hidden="true" /> All runs in this notebook
    </a>
  );
  if (!board) return <Loading what="the board" />;
  if (!found) return <div className="space-y-3">{back}<Empty>There is no {id} on this notebook's board.</Empty></div>;
  const produced = producedBy(found, trail);
  const report = found.run?.report || (run && !run.busy ? reportOf(run.messages) : "");
  return (
    <div className="space-y-4">
      {back}
      <Section title={<WhatFor card={found} slug={live.slug} />} description={cardState(found)}>
        <Kv
          stack
          rows={[
            ["Question", found.question_text ? <Prose text={found.question_text} inline /> : found.question],
            ["What to settle", found.ask],
            ["Who holds the evidence", found.holder],
            ["What would test it", found.test],
            ["Proposed", <span className="inline-flex flex-wrap gap-x-1">{stamp(found.proposed_at)} by <By by={found.proposed_by} /></span>],
            ["Approved", found.approved_by ? <span className="inline-flex flex-wrap gap-x-1">{stamp(found.approved_at)} by <By by={found.approved_by} /></span> : null],
            ["Assignment", found.assignment ? `${found.assignment} in the notebook · ${found.runs ?? 0} run${found.runs === 1 ? "" : "s"}` : null],
          ]}
        />
        {(found.notes ?? []).length > 0 && (
          <ul className="mt-2 space-y-0.5 text-sm">
            {found.notes!.map((n, i) => (
              <li key={i}>{n}</li>
            ))}
          </ul>
        )}
      </Section>
      <Section title="What it produced" description="Read from the notebook, not from the agent's say-so.">
        <Ledger live={live} produced={produced} />
      </Section>
      {report && (
        <Section title="Its report">
          <Prose text={report} />
        </Section>
      )}
      <Steer live={live} card={found} />
      <Section title="Steps" description={run?.busy ? "Live, as the agent works." : "As the agent worked, oldest first."}>
        <Transcript run={run} />
      </Section>
    </div>
  );
}

function Ledger({ live, produced }: { live: Live; produced: Produced }) {
  const claims = live.picture?.snapshot.claims ?? [];
  if (!produced.claims.length && !produced.sources.length && !produced.findings.length) return <Small>Nothing is recorded in the notebook from this work yet.</Small>;
  return (
    <div className="space-y-3 text-sm">
      {produced.claims.length > 0 && (
        <div>
          <h3 className="text-xs text-muted-foreground">Claims ({produced.claims.length})</h3>
          <ul className="mt-1 space-y-1">
            {produced.claims.map((id) => {
              const claim = claims.find((c) => c.id === id);
              const view = claim ? standingOf(claim, live.assessments) : null;
              return (
                <li key={id} className="flex flex-wrap items-start gap-x-2 gap-y-0.5">
                  <Ref id={id} />
                  {view && <StandingLabel view={view} className="text-xs" />}
                  {claim && <span className="basis-full text-muted-foreground md:basis-auto md:flex-1">{claim.text}</span>}
                </li>
              );
            })}
          </ul>
        </div>
      )}
      {produced.sources.length > 0 && (
        <div>
          <h3 className="text-xs text-muted-foreground">Sources it captured or relied on ({produced.sources.length})</h3>
          <p className="mt-1">
            <Refs ids={produced.sources} />
          </p>
        </div>
      )}
      {produced.findings.length > 0 && (
        <div>
          <h3 className="text-xs text-muted-foreground">Findings recorded on the assignment ({produced.findings.length})</h3>
          <ul className="mt-1 space-y-1">
            {produced.findings.map((f, i) => (
              <li key={i}>
                <Prose text={f.text} inline /> {f.source && <Ref id={f.source} />}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

/** Steer a live run, follow up on a report, stop, close or reopen. */
function Steer({ live, card }: { live: Live; card: Card }) {
  const id = useId();
  const [text, setText] = useState("");
  const act = useAct();
  const running = card.column === "running";
  const canSay = running || card.column === "reported";
  return (
    <Section title={running ? "Steer it" : "Follow up"}>
      {canSay ? (
        <form
          className="space-y-1.5"
          onSubmit={(event) => {
            event.preventDefault();
            if (!text.trim()) return;
            act.run("say", async () => {
              await live.run("board-say", { id: card.id, text: text.trim(), mode: "quick" });
              setText("");
            });
          }}
        >
          <label htmlFor={id} className="sr-only">
            Message to this run
          </label>
          <textarea id={id} rows={2} className={TEXTAREA} value={text} onChange={(event) => setText(event.target.value)} placeholder={running ? "Redirect the work in progress" : "Ask a follow-up; the run picks up where it left off"} />
          <ErrorBanner message={act.error} />
          <div className="flex flex-wrap gap-1.5">
            <Button size="sm" type="submit" disabled={!text.trim() || Boolean(act.busy)}>
              {running ? "Steer now" : "Send the follow-up"}
            </Button>
            {running && (
              <Button size="sm" type="button" variant="outline" disabled={Boolean(act.busy)} onClick={() => act.run("stop", () => live.run("board-stop", { id: card.id }))}>
                <Square aria-hidden="true" /> Stop
              </Button>
            )}
            {card.column === "reported" && (
              <Button size="sm" type="button" variant="outline" disabled={Boolean(act.busy)} onClick={() => act.run("close", () => live.run("board-close", { id: card.id }))}>
                Close it
              </Button>
            )}
          </div>
        </form>
      ) : (
        <div className="space-y-1.5">
          <Small>{card.column === "done" ? "This work is closed. Reopen it to follow up." : card.column === "declined" ? "This proposal was declined. Reopen it to reconsider." : card.column === "proposed" ? "This proposal waits for an editor under “Needs you”." : "No run is working this assignment."}</Small>
          <ErrorBanner message={act.error} />
          <div className="flex flex-wrap gap-1.5">
            {(card.column === "done" || card.column === "declined") && (
              <Button size="sm" variant="outline" disabled={Boolean(act.busy)} onClick={() => act.run("reopen", () => live.run("board-reopen", { id: card.id }))}>
                Reopen
              </Button>
            )}
            {card.column === "approved" && (
              <>
                <Button size="sm" disabled={Boolean(act.busy)} onClick={() => act.run("start", () => live.run("board-start", { id: card.id }))}>
                  <Play aria-hidden="true" /> Start
                </Button>
                <Button size="sm" variant="outline" disabled={Boolean(act.busy)} onClick={() => act.run("close", () => live.run("board-close", { id: card.id }))}>
                  Close it
                </Button>
              </>
            )}
          </div>
        </div>
      )}
    </Section>
  );
}

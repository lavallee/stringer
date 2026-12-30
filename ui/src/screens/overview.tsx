// The notebook's home: what we know, what we do not, and what is next, generated from the
// record and never a form. Above it, one line of standing for the whole inquiry and the
// synopsis when one is written. Beside it, the queue (at most the desk's cap of items that need
// a person, each with its options) and the digest (what was settled, assigned and done since
// this person last looked, each settled claim with an undo). When the standards are not
// applying here, it says so, says what they would do, and gives an editor the switch.
//
// Reads: /overview, /queue, /standing (the synopsis), /digest, /settlements (and ?pending=1),
// /board/digest. Commands: claim-rule, settlement-undo, standards-apply, standards-prepare,
// standing-rewrite, and the agent's send for an action that is the agent's move.
import { useEffect, useMemo, useState } from "react";
import { Button } from "@/components/ui/button";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Empty, ErrorBanner, Loading, Move, Small, stamp } from "@/components/shell";
import type { Route } from "@/lib/route";
import { useLive } from "@/logic/live";
import type { Live } from "@/logic/notebook";
import { standingOf } from "@/logic/standing";
import { useWorkbench } from "@/workbench/context";
import { By, Prose, Ref, Refs, StandingLabel, Way } from "@/workbench/evidence";
import { nbHref } from "@/workbench/routes";
import { advanceLooked, byQuestion, doesNotFit, inquiryLine, lookedKey, move, standingCounts, type Looked } from "@/screens/overview/logic";
import { DigestBody } from "@/screens/overview/digest";
import { QueueList } from "@/screens/overview/queue";
import { ActStatus, Part, useAct, usePerson, standardsReads } from "@/screens/overview/parts";
import type { BoardDigestRead, DigestRead, NextItem, OverviewRead, PendingRead, QueueRead, SettlementsRead, StandardsPicture, SynopsisRead } from "@/screens/overview/reads";
import { useNotebookRead } from "@/screens/overview/reads";

/** Where `?at=` points: `#nb/<slug>/overview?at=queue` opens the overview at the queue. */
export const OVERVIEW_PLACES = ["queue"] as const;

export function OverviewScreen({ route }: { route: Route }) {
  const wb = useWorkbench()!;
  const live = wb.live;
  const snap = live.picture!.snapshot;
  const overview = useNotebookRead<OverviewRead>(live, "/overview");
  const queue = useNotebookRead<QueueRead>(live, "/queue");
  const synopsis = useLive<SynopsisRead>(`${live.base}/standing`);
  const switchState: StandardsPicture | undefined = live.picture?.story?.standards;

  const views = useMemo(() => snap.claims.map((c) => standingOf(c, live.assessments)), [snap.claims, live.assessments]);
  const counts = useMemo(() => standingCounts(views), [views]);
  const waiting = queue.data?.open ?? views.filter((v) => v.settled === "waiting").length;

  // `?at=queue`: bring the queue into view and give it focus once it has loaded, so a
  // keyboard user lands on it (the section is focusable for this; tabIndex -1).
  const at = route.params.get("at");
  const ready = !!queue.data;
  useEffect(() => {
    if (!at || !ready || !(OVERVIEW_PLACES as readonly string[]).includes(at)) return;
    const place = document.getElementById(at);
    place?.scrollIntoView({ block: "start" });
    place?.focus({ preventScroll: true });
  }, [at, ready]);

  if (overview.missing) return <Unavailable />;
  return (
    <div className="space-y-6">
      <header className="max-w-prose space-y-2">
        <Synopsis read={synopsis.data} />
        <p className="text-sm">{inquiryLine(counts, waiting, snap.questions)}</p>
        <ErrorBanner message={overview.error || queue.error} onRetry={() => (overview.refetch(), queue.refetch())} />
      </header>

      {switchState && switchState.apply === false && <NotApplying live={live} />}

      <div className="flex max-w-4xl flex-col gap-8 min-[1680px]:grid min-[1680px]:max-w-none min-[1680px]:grid-cols-[minmax(0,1fr)_minmax(22rem,30rem)] min-[1680px]:items-start min-[1680px]:gap-x-10">
        <div className="contents min-[1680px]:block min-[1680px]:space-y-8">
          <Part title="What is next" className="order-1" description="Three to five moves, from the record. The agent's go ahead when you send them; yours are the queue's.">
            {!overview.data ? overview.loading ? <Loading what="the next moves" /> : null : <NextList items={overview.data.next} note={overview.data.note} />}
          </Part>
          <Part title="What we know" count={counts.established ? `${counts.established} established` : undefined} className="order-4" description="Claims established by a written standard or by a person's ruling, under the question whose answer cites them.">
            {!overview.data ? overview.loading ? <Loading what="what is established" /> : null : <Known ids={overview.data.know.map((k) => k.item)} />}
          </Part>
          <Part title="What we do not know" className="order-5" description="Claims not established yet, each with what stands in the way; then what does not fit the picture.">
            {!overview.data ? overview.loading ? <Loading what="what is open" /> : null : <Unknown data={overview.data} />}
          </Part>
        </div>
        <div className="contents min-[1680px]:block min-[1680px]:space-y-8">
          <Part
            id="queue"
            title="Needs a person"
            count={queue.data ? `${queue.data.items.length} of at most ${queue.data.cap}` : undefined}
            className="order-2"
            description="What no rule can settle, most consequential first. Open an item to read its evidence."
          >
            {!queue.data ? queue.loading ? <Loading what="the queue" /> : null : <QueueList queue={queue.data} />}
          </Part>
          <Digest live={live} className="order-3" applying={switchState?.apply} switched={switchState?.switch} />
        </div>
      </div>
    </div>
  );
}

function Unavailable() {
  return (
    <Empty>
      This server does not assess notebooks against the desk's standards, so there is no overview to generate. The <a className="underline" href={location.hash.replace(/\/overview.*/, "/claims")}>claims</a> show each claim's standing read from flip.
    </Empty>
  );
}

/** The synopsis: one paragraph on where the inquiry stands, when one has been written. */
function Synopsis({ read }: { read: SynopsisRead | null }) {
  const wb = useWorkbench()!;
  const act = useAct();
  const headline = read?.standing?.headline;
  const writing = read?.writing || act.busy === "rewrite";
  const rewrite = () => act.run("rewrite", () => wb.live.run("standing-rewrite"));
  if (!read) return null;
  return (
    <div className="space-y-1">
      {headline ? (
        <div className="font-serif text-[19px] leading-snug">
          <Prose text={headline} inline className="font-serif" />
        </div>
      ) : (
        <p className="text-xs text-muted-foreground">{writing ? "The synopsis is being written from the notebook…" : "No synopsis has been written for this notebook."}</p>
      )}
      <p className="flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
        {headline && read.standing?.at && <span>Written {stamp(read.standing.at)} from what the notebook held.</span>}
        <button type="button" className="underline underline-offset-2 hover:no-underline disabled:no-underline disabled:opacity-60" disabled={writing} onClick={rewrite}>
          {writing ? "Writing…" : headline ? "Rewrite it" : "Write it now"}
        </button>
        {!headline && !writing && <span>This sends what the notebook holds to the model Stringer is set up to use.</span>}
      </p>
      <ActStatus error={act.error || read.error || undefined} />
    </div>
  );
}

/** Three to five moves, each saying whose it is. The agent's are sent with one control. */
function NextList({ items, note }: { items: NextItem[]; note?: string }) {
  if (!items.length) return <Empty>{note ?? "Nothing to do on the record as it stands."} Ask the agent to work an open question, or add a source.</Empty>;
  return (
    <>
      <ol className="divide-y">
        {items.map((n, i) => (
          <NextRow key={i} item={n} />
        ))}
      </ol>
      {note && <Small>{note}</Small>}
    </>
  );
}

function NextRow({ item }: { item: NextItem }) {
  const wb = useWorkbench()!;
  const act = useAct();
  const m = move(item.who, item.text);
  const go = () =>
    act.run(
      "go",
      async () => {
        const agent = wb.live.agentStore.get();
        const send = agent.busy ? wb.live.agentCommands.queue : wb.live.agentCommands.send;
        await send(m.text, "quick", "From the overview");
      },
      wb.live.agentStore.get().busy ? "Queued for the agent: it starts when the current work finishes." : "Sent to the agent. Its progress shows in the agent panel.",
    );
  const show = () => {
    const queue = document.getElementById("queue");
    if (queue) {
      queue.scrollIntoView({ block: "start", behavior: "smooth" });
      queue.focus({ preventScroll: true });
    } else if (item.refs[0]) wb.open({ kind: /^C/.test(item.refs[0]) ? "claim" : /^Q/.test(item.refs[0]) ? "question" : "source", id: item.refs[0] });
  };
  return (
    <li className="flex flex-col gap-1.5 py-2.5 sm:flex-row sm:items-start sm:gap-3">
      <span className="w-24 shrink-0 pt-px">
        <Move who={m.who} />
      </span>
      <span className="min-w-0 flex-1 text-sm">
        <Prose text={m.text} inline />
        <ActStatus error={act.error} done={act.done} />
      </span>
      {m.who === "agent" ? (
        <Button size="xs" variant="outline" className="self-start" disabled={Boolean(act.busy) || Boolean(act.done)} onClick={go} aria-label={`Send the agent: ${m.text}`}>
          {act.busy ? "Sending…" : act.done ? "Sent" : "Go"}
        </Button>
      ) : (
        <Button size="xs" variant="outline" className="self-start" onClick={show}>
          Show me
        </Button>
      )}
    </li>
  );
}

/** Established claims, in plain sentences, grouped by the question whose answer cites them. */
function Known({ ids }: { ids: string[] }) {
  const wb = useWorkbench()!;
  const snap = wb.live.picture!.snapshot;
  const groups = byQuestion(ids, snap.questions, snap.answers);
  if (!ids.length) return <Empty>Nothing is established yet. A claim is established when it meets the desk's written standard, or when a person rules on it; until then it is listed below with what it waits on.</Empty>;
  return (
    <div className="space-y-4">
      {groups.map((g) => (
        <div key={g.question?.id ?? "none"} className="space-y-1.5">
          <h3 className="flex items-baseline gap-1.5 text-xs font-medium text-muted-foreground">
            {g.question ? (
              <>
                <Ref id={g.question.id} /> <span className="line-clamp-2">{g.question.text}</span>
              </>
            ) : (
              "Not cited by any recorded answer"
            )}
          </h3>
          <ul className="space-y-2.5">
            {g.ids.map((id) => (
              <KnownClaim key={id} id={id} />
            ))}
          </ul>
        </div>
      ))}
    </div>
  );
}

function KnownClaim({ id }: { id: string }) {
  const wb = useWorkbench()!;
  const claim = wb.live.picture!.snapshot.claims.find((c) => c.id === id);
  if (!claim) return null;
  const view = standingOf(claim, wb.live.assessments);
  return (
    <li className="space-y-0.5">
      <p className="font-serif text-[15px] leading-snug">
        <Ref id={id} className="mr-1.5 align-[1px]" />
        {claim.text}
      </p>
      <div className="flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
        <Way settled={view.settled} />
        {view.rule && <code className="font-mono">{view.rule}</code>}
        {view.reasons[0] && (
          <span className="min-w-0">
            <Prose text={view.reasons[0]} inline />
          </span>
        )}
      </div>
    </li>
  );
}

/** Claims not established, with the one line that says why; then what does not fit. */
function Unknown({ data }: { data: OverviewRead }) {
  const wb = useWorkbench()!;
  const snap = wb.live.picture!.snapshot;
  const claims = data.unknown.filter((u): u is { item: string; standing: string | null; why: string } => typeof u.item === "string");
  const gaps = data.unknown.filter((u): u is { gap: string; refs: string[] } => "gap" in u && typeof u.gap === "string");
  const fit = doesNotFit(snap);
  const [allUncited, setAllUncited] = useState(false);
  const uncited = allUncited ? fit.uncited : fit.uncited.slice(0, 16);
  return (
    <div className="space-y-4">
      {claims.length === 0 ? (
        <Small>Every claim on the record is established.</Small>
      ) : (
        <ul className="divide-y">
          {claims.map((u) => {
            const claim = snap.claims.find((c) => c.id === u.item);
            const view = claim ? standingOf(claim, wb.live.assessments) : null;
            const m = move(undefined, u.why || "");
            return (
              <li key={u.item} className="grid gap-x-3 gap-y-0.5 py-2 text-sm sm:grid-cols-[minmax(0,1fr)_9.5rem]">
                <button type="button" className="group min-w-0 text-left focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none" onClick={() => wb.open({ kind: "claim", id: u.item })}>
                  <span className="mr-1.5 font-mono text-[11px] text-muted-foreground">{u.item}</span>
                  <span className="line-clamp-2 inline group-hover:underline">{claim?.text ?? "Not in the notebook any more."}</span>
                </button>
                <span className="row-span-2 text-xs sm:pt-0.5">{view ? <StandingLabel view={view} bare /> : u.standing}</span>
                {u.why && (
                  <span className="text-xs text-muted-foreground">
                    {m.who === "agent" ? "The agent's move: " : ""}
                    <Prose text={m.text} inline />
                  </span>
                )}
              </li>
            );
          })}
        </ul>
      )}
      <div className="space-y-2">
        <h3 className="text-xs font-medium">What does not fit</h3>
        {!gaps.length && !fit.unsourced.length && !fit.uncited.length ? (
          <Small>Nothing: every claim cites a source, every source is cited, and the story map finds no gap.</Small>
        ) : (
          <ul className="space-y-2 text-sm">
            {gaps.map((g, i) => (
              <li key={i}>
                <Prose text={g.gap} inline />
              </li>
            ))}
            {fit.unsourced.length > 0 && (
              <li className="space-y-1">
                <span>
                  {fit.unsourced.length} claim{fit.unsourced.length === 1 ? " cites" : "s cite"} no source at all.
                </span>{" "}
                <Refs ids={fit.unsourced} />
              </li>
            )}
            {fit.uncited.length > 0 && (
              <li className="space-y-1">
                <p>
                  {fit.uncited.length} source{fit.uncited.length === 1 ? "" : "s"} no claim cites. Each is either evidence not yet used or a capture to set aside.{" "}
                  <a className="text-xs underline underline-offset-2" href={nbHref(wb.slug, "sources", [], { cited: "no" })}>
                    See them in Sources
                  </a>
                </p>
                <Refs ids={uncited} />
                {fit.uncited.length > uncited.length && (
                  <button type="button" className="text-xs underline underline-offset-2" onClick={() => setAllUncited(true)}>
                    Show all {fit.uncited.length}
                  </button>
                )}
              </li>
            )}
          </ul>
        )}
        {data.gaps_note && <Small>{data.gaps_note}</Small>}
      </div>
    </div>
  );
}

type Window = "last" | "day" | "week" | "ever";

/** "Since you last looked": kept per person in this browser. */
function useLooked(slug: string, person: string): Looked | null {
  const [looked, setLooked] = useState<Looked | null>(null);
  useEffect(() => {
    if (!person) return;
    const key = lookedKey(slug, person);
    let stored: Looked | null = null;
    try {
      stored = JSON.parse(localStorage.getItem(key) ?? "null");
    } catch {
      stored = null;
    }
    const next = advanceLooked(stored, new Date().toISOString());
    try {
      localStorage.setItem(key, JSON.stringify(next));
    } catch {
      /* private mode: the window is "ever" each time */
    }
    setLooked(next);
  }, [slug, person]);
  return looked;
}

function windowStart(choice: Window, looked: Looked | null): string {
  if (choice === "ever") return "";
  if (choice === "day") return new Date(Date.now() - 86400000).toISOString();
  if (choice === "week") return new Date(Date.now() - 7 * 86400000).toISOString();
  return looked?.previous ?? "";
}

function Digest({ live, className, applying, switched }: { live: Live; className?: string; applying?: boolean; switched?: { by?: string; at?: string } }) {
  const person = usePerson();
  const looked = useLooked(live.slug, person.id);
  const [choice, setChoice] = useState<Window>("last");
  const since = windowStart(choice, looked);
  // Rounded to the minute so the reads keep one address for a sitting.
  const sinceKey = since ? since.slice(0, 16) + ":00Z" : "";
  const rows = useNotebookRead<SettlementsRead>(live, "/settlements?limit=1000");
  const digest = useNotebookRead<DigestRead>(live, `/digest${sinceKey ? `?since=${encodeURIComponent(sinceKey)}` : ""}`);
  const board = useNotebookRead<BoardDigestRead>(live, `/board/digest${sinceKey ? `?since=${encodeURIComponent(sinceKey)}` : ""}`);
  const title = choice === "last" ? (since ? `Since you last looked` : "Everything so far") : choice === "day" ? "In the last day" : choice === "week" ? "In the last week" : "Everything so far";
  return (
    <Part
      title={title}
      className={className}
      description={choice === "last" && since ? `What was settled, ruled on and run after ${stamp(since)}, by way and rule. Open a group for its items; each settled claim can be undone.` : "What was settled, ruled on and run, by way and rule. Open a group for its items; each settled claim can be undone."}
      action={
        <label className="flex items-center gap-1.5 text-xs text-muted-foreground">
          <span className="sr-only sm:not-sr-only">Show</span>
          <NativeSelect size="sm" value={choice} onChange={(event) => setChoice(event.target.value as Window)} aria-label="Which period the digest covers">
            <NativeSelectOption value="last">Since I last looked</NativeSelectOption>
            <NativeSelectOption value="day">The last day</NativeSelectOption>
            <NativeSelectOption value="week">The last week</NativeSelectOption>
            <NativeSelectOption value="ever">Everything</NativeSelectOption>
          </NativeSelect>
        </label>
      }
    >
      <ErrorBanner message={rows.error} onRetry={rows.refetch} />
      {!rows.data ? rows.loading ? <Loading what="the digest" /> : null : <DigestBody rows={rows.data.items} since={sinceKey} digest={digest.data} board={board.data} />}
      {applying && <ApplyingLine live={live} switched={switched} editor={person.editor} />}
    </Part>
  );
}

/** When the standards apply: who switched them on, and the editor's switch to turn them off. */
function ApplyingLine({ live, switched, editor }: { live: Live; switched?: { by?: string; at?: string }; editor: boolean | null }) {
  const act = useAct();
  return (
    <div className="space-y-1 pt-1 text-xs text-muted-foreground">
      <p>
        The desk's standards settle items in this notebook as they are recorded
        {switched?.by && (
          <>
            {" "}
            (switched on by <By by={switched.by} />{switched.at ? `, ${stamp(switched.at)}` : ""})
          </>
        )}
        .{" "}
        {editor && (
          <button type="button" className="underline underline-offset-2 hover:no-underline" disabled={Boolean(act.busy)} onClick={() => act.run("off", () => live.run("standards-apply", { apply: false }, standardsReads(live.base)), "Switched off. Nothing settled so far is undone.")}>
            {act.busy === "off" ? "Switching off…" : "Switch off"}
          </button>
        )}
        {" · "}
        <button type="button" className="underline underline-offset-2 hover:no-underline" disabled={Boolean(act.busy)} onClick={() => act.run("prepare", () => live.run("standards-prepare", {}), "An agent run is preparing the records. It shows in the agent panel.")}>
          {act.busy === "prepare" ? "Starting…" : "Prepare the records"}
        </button>
      </p>
      <ActStatus error={act.error} done={act.done} />
    </div>
  );
}

/** The standards are not applying here: what they would do now, and the editor's switch. */
function NotApplying({ live }: { live: Live }) {
  const person = usePerson();
  const pending = useNotebookRead<PendingRead>(live, "/settlements?pending=1");
  const act = useAct();
  const plan = pending.data;
  const claims = plan?.actions.filter((a) => a.item_type === "claim") ?? [];
  const sources = plan?.actions.filter((a) => a.item_type === "source") ?? [];
  return (
    <section aria-label="The standards are not applying" className="max-w-prose space-y-2 rounded-md border border-dashed px-3 py-2.5 text-sm">
      <p>
        <span className="font-medium">The desk's standards are not applying in this notebook.</span>{" "}
        {!plan
          ? pending.loading
            ? "Reading what they would do…"
            : ""
          : plan.blocked.length
            ? `They cannot apply as set: ${plan.blocked.join("; ")}`
            : claims.length || sources.length
              ? `Switched on now, they would settle ${claims.length ? `${claims.length} claim${claims.length === 1 ? "" : "s"}` : ""}${claims.length && sources.length ? " and " : ""}${sources.length ? `${sources.length} source grade${sources.length === 1 ? "" : "s"}` : ""}, each with an undo${plan.held.length ? `, and hold back ${plan.held.length} for a person` : ""}.`
              : "Switched on now, they would settle nothing: what is on the record does not meet a rule yet."}
      </p>
      {claims.length > 0 && (
        <p className="flex flex-wrap items-center gap-1 text-xs text-muted-foreground">
          Claims they would establish: <Refs ids={claims.map((a) => a.item)} />
        </p>
      )}
      {person.editor ? (
        <div className="grid gap-2 sm:grid-cols-2">
          <div className="space-y-1">
            <Button size="sm" disabled={Boolean(act.busy) || Boolean(plan?.blocked.length)} onClick={() => act.run("apply", () => live.run("standards-apply", { apply: true }, standardsReads(live.base)), "Switched on. Settlements appear in the digest as they are written.")}>
              {act.busy === "apply" ? "Switching on…" : "Apply the standards here"}
            </Button>
            <Small>Settles what meets a written rule, in flip, as the standards' own hand; each settlement can be undone, and you can switch this off.</Small>
          </div>
          <div className="space-y-1">
            <Button size="sm" variant="outline" disabled={Boolean(act.busy)} onClick={() => act.run("prepare", () => live.run("standards-prepare", {}), "An agent run is preparing the records. It shows in the agent panel.")}>
              {act.busy === "prepare" ? "Starting…" : "Prepare the records"}
            </Button>
            <Small>Starts one agent run that re-cites claims about documents, copies out the exact passages they rest on and extracts unreadable copies. It settles nothing.</Small>
          </div>
        </div>
      ) : person.editor === false ? (
        <Small>An editor can switch them on for this notebook.</Small>
      ) : null}
      <ActStatus error={act.error || pending.error} done={act.done} />
    </section>
  );
}

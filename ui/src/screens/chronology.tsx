// The chronology: the dated events the agent found in the sources as it read, in order, each
// with who is in it and the exact passage that places it. Nobody types this in. The agent's
// events that check against the held copy are kept by default; what needs a person (two
// sources disagreeing, a date not in the source's words, no date at all, someone protected) is
// a short list at the top, with the acts that settle each. Everything else is one click from
// being set aside, corrected, merged or kept apart.
//
// Reads `GET /api/nb/{slug}/chronology` with the filters in the address (cast, source, from,
// to, q, order). Commands: chronology-build, event-add, event-edit, event-set-aside,
// event-merge, event-split, event-conflict-rule.
import React, { useEffect, useMemo, useRef, useState } from "react";
import { ChevronRight, Plus, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Empty, ErrorBanner, Loading, Small } from "@/components/shell";
import type { Route } from "@/lib/route";
import { cn } from "@/lib/utils";
import { useLive } from "@/logic/live";
import { useWorkbench } from "@/workbench/context";
import { By, Refs } from "@/workbench/evidence";
import { nbHref } from "@/workbench/routes";
import { builtLine, datesIn, EXCEPTION_WORD, headings, monthHeading, query, type Chronology, type Conflict, type EventRow, type ExceptionItem } from "@/screens/chronology/model";
import { ActButton, BuiltLine, CastChip, LooseName, PassagePicker, PassageQuote, ReasonButton, SourcePassageLink } from "@/screens/chronology/parts";

// With a passage open in the reader, add it as an event or a cast entry (found by the notebook route).
export { chronologyReaderActions } from "@/screens/chronology/reader-actions";

type Filters = { cast: string; source: string; from: string; to: string; q: string; order: string };

export function ChronologyScreen({ route }: { route: Route }) {
  const wb = useWorkbench()!;
  const live = wb.live;
  const p = route.params;
  const focus = route.parts[2] ?? "";
  const filters: Filters = { cast: p.get("cast") ?? "", source: p.get("source") ?? "", from: p.get("from") ?? "", to: p.get("to") ?? "", q: p.get("q") ?? "", order: p.get("order") ?? "" };
  const link = (change: Partial<Filters>) => nbHref(wb.slug, "chronology", [], { ...filters, ...change });
  const go = (change: Partial<Filters>) => {
    location.hash = link(change);
  };
  const path = `${live.base}/chronology${query(filters)}`;
  const read = useLive<Chronology>(path);
  const data = read.data;
  // The picture carries a fingerprint of the records: when it moves, read again at once.
  const rev = live.picture?.story?.chronology?.rev;
  useEffect(() => {
    if (rev) read.refetch();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rev]);

  const [draft, setDraft] = useState(filters.q);
  useEffect(() => setDraft(filters.q), [filters.q]);
  useEffect(() => {
    if (draft === filters.q) return;
    const timer = window.setTimeout(() => go({ q: draft }), 300);
    return () => window.clearTimeout(timer);
  });
  const [range, setRange] = useState({ from: filters.from, to: filters.to });
  useEffect(() => setRange({ from: filters.from, to: filters.to }), [filters.from, filters.to]);

  const run = async (name: string, body: Record<string, unknown>) => {
    const out = await live.run(name, body, { invalidate: [`${live.base}/chronology`, `${live.base}/cast`] });
    read.refetch();
    return out;
  };
  const [building, setBuilding] = useState(false);
  const [buildError, setBuildError] = useState("");
  const build = async () => {
    setBuilding(true);
    setBuildError("");
    try {
      await run("chronology-build", {});
    } catch (reason) {
      setBuildError(reason instanceof Error ? reason.message : "The agent could not be started.");
    } finally {
      setBuilding(false);
    }
  };
  const [adding, setAdding] = useState(false);
  const anyFilter = Object.entries(filters).some(([k, v]) => v && k !== "order");
  const groups = useMemo(() => headings(data?.events ?? []), [data?.events]);

  if (!data) return read.error ? <ErrorBanner message={read.error} onRetry={read.refetch} /> : <Loading what="the chronology" />;
  const empty = data.total.events === 0 && data.set_aside.length === 0;
  return (
    <div className="space-y-5">
      <BuiltLine
        line={builtLine(data.built, "events")}
        last={data.built.last_build}
        busy={building}
        onBuild={build}
        buildLabel={empty ? "Read the sources for dates" : "Read the sources again"}
        empty={
          empty ? (
            <p className="max-w-prose text-sm text-muted-foreground">
              The agent has not read the sources for dates yet. It reads every held source, records each dated event with the exact passage that places it, and keeps what checks against the held copy; what needs you comes back as a short list.
            </p>
          ) : undefined
        }
      />
      <ErrorBanner message={buildError} />
      <ErrorBanner message={read.error} onRetry={read.refetch} />

      {data.exceptions.items.length > 0 && <NeedsYou data={data} run={run} filtersLink={link} />}

      {!empty && (
        <div className="flex flex-wrap items-end gap-2">
          <label className="grid gap-1 text-xs text-muted-foreground">
            Search
            <Input className="h-8 w-48" type="search" value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="Words, an id, a passage" />
          </label>
          <label className="grid gap-1 text-xs text-muted-foreground">
            Person or organisation
            <NativeSelect size="sm" className="w-48 [&_select]:w-full" value={filters.cast} onChange={(e) => go({ cast: e.target.value })}>
              <NativeSelectOption value="">Anyone</NativeSelectOption>
              {Object.entries(data.cast)
                .sort((a, b) => a[1].name.localeCompare(b[1].name))
                .map(([id, c]) => (
                  <NativeSelectOption key={id} value={id}>
                    {c.name}
                  </NativeSelectOption>
                ))}
            </NativeSelect>
          </label>
          <label className="grid gap-1 text-xs text-muted-foreground">
            Source
            <NativeSelect size="sm" className="w-48 [&_select]:w-full" value={filters.source} onChange={(e) => go({ source: e.target.value })}>
              <NativeSelectOption value="">Any source</NativeSelectOption>
              {data.sources.map((s) => (
                <NativeSelectOption key={s} value={s}>
                  {s} · {(data.titles[s] ?? "").slice(0, 48)}
                </NativeSelectOption>
              ))}
            </NativeSelect>
          </label>
          <form
            className="flex items-end gap-1"
            onSubmit={(e) => {
              e.preventDefault();
              go({ from: range.from.trim(), to: range.to.trim() });
            }}
          >
            <label className="grid gap-1 text-xs text-muted-foreground">
              From
              <Input className="h-8 w-24" value={range.from} onChange={(e) => setRange({ ...range, from: e.target.value })} placeholder="YYYY" inputMode="numeric" />
            </label>
            <label className="grid gap-1 text-xs text-muted-foreground">
              To
              <Input className="h-8 w-24" value={range.to} onChange={(e) => setRange({ ...range, to: e.target.value })} placeholder="YYYY-MM" inputMode="numeric" />
            </label>
            <Button size="sm" variant="outline" type="submit" className="h-8">
              Show
            </Button>
          </form>
          <nav aria-label="Order" className="inline-flex h-8 items-center rounded-lg border p-0.5 text-xs">
            {[
              ["", "Oldest first"],
              ["newest", "Newest first"],
            ].map(([key, label]) => (
              <a key={key} href={link({ order: key })} aria-current={filters.order === key ? "true" : undefined} className={cn("rounded-md px-2 py-1 text-muted-foreground hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none", filters.order === key && "bg-muted font-medium text-foreground")}>
                {label}
              </a>
            ))}
          </nav>
          {anyFilter && (
            <a className="inline-flex h-8 items-center gap-1 text-xs underline underline-offset-2" href={nbHref(wb.slug, "chronology", [], { order: filters.order })}>
              <X className="size-3" aria-hidden="true" /> Clear filters
            </a>
          )}
          <Button size="sm" variant="outline" className="ml-auto h-8" onClick={() => setAdding((v) => !v)} aria-expanded={adding}>
            <Plus className="size-3.5" aria-hidden="true" /> Add an event
          </Button>
        </div>
      )}
      {(adding || (empty && adding)) && <AddEvent onDone={() => setAdding(false)} run={run} />}
      {empty && !adding && (
        <Small>
          Or <button type="button" className="underline underline-offset-2" onClick={() => setAdding(true)}>add one event yourself</button>: one line, and the passage that places it.
        </Small>
      )}

      {!empty &&
        (groups.length === 0 ? (
          <Empty>
            No dated event matches these filters. <a className="underline" href={nbHref(wb.slug, "chronology")}>Show every event</a>.
          </Empty>
        ) : (
          <div className="space-y-4" aria-label="Events in order">
            {groups.map((y) => (
              <section key={y.year} aria-labelledby={`year-${y.year}`}>
                <h2 id={`year-${y.year}`} className="sticky top-12 z-[1] flex items-baseline gap-2 border-b bg-background py-1.5 text-base font-semibold tabular-nums">
                  {y.year}
                  <span className="text-xs font-normal text-muted-foreground">
                    {y.count} event{y.count === 1 ? "" : "s"}
                  </span>
                </h2>
                {y.months.map((m) => (
                  <div key={String(m.month)} className="mt-2">
                    <h3 className="py-1 text-xs font-medium text-muted-foreground">{monthHeading(y.year, m.month)}</h3>
                    <ol className="divide-y">
                      {m.rows.map((row) => (
                        <EventLine key={row.id} row={row} data={data} run={run} focus={focus} />
                      ))}
                    </ol>
                  </div>
                ))}
              </section>
            ))}
            {anyFilter && <Small className="tabular-nums">Showing {data.total.shown} of {data.total.rows} dated events.</Small>}
          </div>
        ))}

      {data.undated.length > 0 && (
        <section aria-labelledby="undated" className="space-y-1">
          <h2 id="undated" className="text-sm font-medium">
            Not dated by any source <span className="font-normal text-muted-foreground tabular-nums">({data.undated.length})</span>
          </h2>
          <Small>These happened, the sources say, but none says when. They stay off the timeline until a source dates them.</Small>
          <ol className="divide-y">
            {data.undated.map((row) => (
              <EventLine key={row.id} row={row} data={data} run={run} focus={focus} />
            ))}
          </ol>
        </section>
      )}

      {data.gaps.length > 0 && (
        <section aria-labelledby="gaps" className="space-y-1">
          <h2 id="gaps" className="text-sm font-medium">
            Gaps the questions point to
          </h2>
          <ul className="space-y-1 text-sm">
            {data.gaps.map((g, i) => (
              <li key={i} className="flex flex-wrap items-baseline gap-x-2">
                <span className="tabular-nums text-muted-foreground">
                  {g.from} to {g.to}
                </span>
                <span className="min-w-0">{g.says}</span>
                <Refs ids={[g.question]} />
              </li>
            ))}
          </ul>
        </section>
      )}

      <Residue data={data} />

      {data.set_aside.length > 0 && (
        <details className="text-sm">
          <summary className="cursor-pointer text-muted-foreground">Set aside ({data.set_aside.length})</summary>
          <ul className="mt-2 space-y-1.5">
            {data.set_aside.map((e) => (
              <li key={e.id} className="flex flex-wrap items-baseline gap-x-2">
                <span className="font-mono text-[11px] text-muted-foreground line-through">{e.id}</span>
                <span className="text-muted-foreground tabular-nums">{e.label}</span>
                <span className="min-w-0">{e.what}</span>
                {e.ruled && (
                  <span className="text-xs text-muted-foreground">
                    by <By by={e.ruled.by} />: {e.ruled.reason}
                  </span>
                )}
                <ActButton label="Put it back" variant="ghost" onDo={() => run("event-edit", { id: e.id, keep: true })} />
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

// --- one event --------------------------------------------------------------------------------

function WhoIn({ row, data }: { row: EventRow; data: Chronology }) {
  if (!row.cast.length && !row.names.length) return null;
  return (
    <span className="mt-1 flex flex-wrap gap-1">
      {row.cast.map((id) => (
        <CastChip key={id} id={id} name={data.cast[id]?.name} kind={data.cast[id]?.kind} />
      ))}
      {row.names.map((n) => (
        <LooseName key={n} name={n} />
      ))}
    </span>
  );
}

/** How many sources tell a row's event, or that it was recorded twice from one passage. */
function toldBy(row: EventRow): string {
  const sources = new Set(row.sources.map((s) => s.source));
  if (sources.size > 1) return `Told by ${sources.size} sources.`;
  return row.sources.length > 1 ? `Told by ${row.sources.length} passages of ${[...sources][0]}.` : `Recorded ${row.members.length + 1} times from one passage of ${[...sources][0]}.`;
}

const EventLine = React.memo(function EventLine({ row, data, run, focus }: { row: EventRow; data: Chronology; run: (n: string, b: Record<string, unknown>) => Promise<unknown>; focus?: string }) {
  // `#nb/<slug>/chronology/E3` opens this event (or the row it was merged into) and brings it into view.
  const focused = !!focus && (row.id === focus || row.members.some((m) => m.id === focus));
  const [open, setOpen] = useState(focused);
  const line = useRef<HTMLLIElement>(null);
  useEffect(() => {
    if (!focused) return;
    setOpen(true);
    line.current?.scrollIntoView({ block: "center" });
    line.current?.querySelector<HTMLButtonElement>("button")?.focus({ preventScroll: true });
  }, [focused]);
  const id = `event-${row.id}`;
  const waiting = row.status === "proposed";
  const conflict = row.conflicts.find((c) => !c.ruled);
  return (
    <li ref={line} className={cn("py-2", focused && "rounded-md bg-accent/40")}>
      <div className="grid grid-cols-[minmax(0,1fr)] gap-x-3 gap-y-1 md:grid-cols-[8.5rem_minmax(0,1fr)_minmax(0,14rem)]">
        <span className="text-xs text-muted-foreground tabular-nums md:pt-0.5 md:text-sm md:text-foreground">
          {row.label}
          {row.support.level !== "stated" && row.support.level !== "undated" && <span className="block text-[11px] text-muted-foreground">date to confirm</span>}
        </span>
        <div className="min-w-0 text-sm">
          <button type="button" onClick={() => setOpen((v) => !v)} aria-expanded={open} aria-controls={id} className="group inline-flex items-start gap-1 text-left focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
            <ChevronRight className={cn("mt-1 size-3.5 shrink-0 text-muted-foreground transition-transform", open && "rotate-90")} aria-hidden="true" />
            <span>
              <span className="mr-1.5 font-mono text-[11px] text-muted-foreground">{row.id}</span>
              <span className="group-hover:underline">{row.what}</span>
            </span>
          </button>
          <div className="ml-[1.125rem]">
            <WhoIn row={row} data={data} />
            {(waiting || conflict || row.members.length > 0) && (
              <p className="mt-1 text-xs text-muted-foreground">
                {waiting && <span className="font-medium text-foreground">Waiting on you. </span>}
                {conflict && <span className="text-destructive">{conflict.says} </span>}
                {row.members.length > 0 && <span>{toldBy(row)}</span>}
              </p>
            )}
          </div>
        </div>
        <div className="ml-[1.125rem] flex flex-wrap content-start gap-x-2 gap-y-1 md:ml-0">
          {row.sources.map((s, i) => (
            <SourcePassageLink key={i} sp={s} compact={row.sources.length > 2} />
          ))}
        </div>
      </div>
      {open && (
        <div id={id} className="mt-2 ml-[1.125rem] space-y-3 rounded-md bg-muted/30 px-3 py-2 md:ml-[9.625rem]">
          <EventDetails row={row} run={run} />
        </div>
      )}
    </li>
  );
});

function EventDetails({ row, run }: { row: EventRow; run: (n: string, b: Record<string, unknown>) => Promise<unknown> }) {
  const [editing, setEditing] = useState(false);
  const [dating, setDating] = useState(false);
  const [what, setWhat] = useState(row.what);
  const [error, setError] = useState("");
  const support =
    row.support.level === "stated"
      ? `The date is the source's own words: “${row.when.as_stated}”.`
      : row.support.level === "undated"
        ? "No source dates it."
        : `The source says “${row.when.as_stated}”; ${row.support.why}. A person confirms the date.`;
  return (
    <>
      <p className="text-xs text-muted-foreground">{support}</p>
      <div className="space-y-2">
        {row.sources.map((s, i) => (
          <PassageQuote key={i} sp={s} />
        ))}
      </div>
      <dl className="grid gap-1 text-sm sm:grid-cols-[8rem_1fr]">
        <dt className="text-muted-foreground">Recorded</dt>
        <dd>
          by <By by={row.by} />
          {row.status === "kept" && !row.ruled ? <span className="text-muted-foreground">, kept by default</span> : row.ruled ? <span className="text-muted-foreground">, {row.ruled.status} by <By by={row.ruled.by} /></span> : null}
        </dd>
        {row.claims.length > 0 && (
          <>
            <dt className="text-muted-foreground">Bears on</dt>
            <dd>
              <Refs ids={row.claims} />
            </dd>
          </>
        )}
        {row.members.length > 0 && (
          <>
            <dt className="text-muted-foreground">Also told as</dt>
            <dd className="space-y-1">
              {row.members.map((m) => (
                <div key={m.id} className="flex flex-wrap items-center gap-x-2">
                  <span className="font-mono text-[11px] text-muted-foreground">{m.id}</span>
                  <span className="min-w-0">{m.what}</span>
                  <Refs ids={m.sources} />
                  <ReasonButton label="Not the same event" confirm="Keep apart" placeholder="Why these are two events" onDo={(reason) => run("event-split", { id: row.id, from: m.id, reason })} variant="ghost" />
                </div>
              ))}
            </dd>
          </>
        )}
        {row.merged_from.length > 0 && (
          <>
            <dt className="text-muted-foreground">Merged from</dt>
            <dd className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-xs">{row.merged_from.join(", ")}</span>
              <ActButton label="Undo the merge" variant="ghost" onDo={() => run("event-split", { id: row.id })} />
            </dd>
          </>
        )}
      </dl>
      {dating && <CorrectDate row={row} run={run} onDone={() => setDating(false)} />}
      {editing ? (
        <form
          className="flex flex-wrap items-center gap-1.5"
          onSubmit={async (e) => {
            e.preventDefault();
            setError("");
            try {
              await run("event-edit", { id: row.id, what });
              setEditing(false);
            } catch (reason) {
              setError(reason instanceof Error ? reason.message : "That did not work.");
            }
          }}
        >
          <label className="sr-only" htmlFor={`what-${row.id}`}>
            What happened, in one sentence
          </label>
          <Input id={`what-${row.id}`} autoFocus className="h-7 min-w-64 flex-1 text-sm" value={what} onChange={(e) => setWhat(e.target.value)} />
          <Button size="xs" type="submit">
            Save
          </Button>
          <Button size="xs" type="button" variant="ghost" onClick={() => setEditing(false)}>
            Cancel
          </Button>
          {error && <span role="status" className="w-full text-xs text-destructive">{error}</span>}
        </form>
      ) : (
        <div className="flex flex-wrap items-center gap-1.5">
          {row.status === "proposed" && <ActButton label="Keep it" variant="default" onDo={() => run("event-edit", { id: row.id, keep: true })} />}
          <Button size="xs" variant="outline" onClick={() => setEditing(true)}>
            Correct the wording
          </Button>
          <Button size="xs" variant="outline" onClick={() => setDating(true)} aria-expanded={dating}>
            Correct the date
          </Button>
          <ReasonButton label="Set aside" placeholder="Why it is set aside" onDo={(reason) => run("event-set-aside", { id: row.id, reason })} />
        </div>
      )}
    </>
  );
}

// --- what needs a person ------------------------------------------------------------------------

function NeedsYou({ data, run, filtersLink }: { data: Chronology; run: (n: string, b: Record<string, unknown>) => Promise<unknown>; filtersLink: (c: Partial<Filters>) => string }) {
  const byId = new Map([...data.events, ...data.undated].flatMap((r) => [[r.id, r] as const, ...r.members.map((m) => [m.id, r] as const)]));
  const { items, overflow } = data.exceptions;
  // Undated events are listed apart below; here they are one line and one act, not a card each.
  const undated = data.undated.filter((r) => r.status === "proposed");
  const shown = items.filter((i) => i.code !== "undated");
  return (
    <section aria-labelledby="needs-you" className="space-y-2 rounded-md border px-3 py-2.5">
      <h2 id="needs-you" className="text-sm font-medium">
        Needs you <span className="font-normal text-muted-foreground tabular-nums">({data.built.need_you})</span>
      </h2>
      <ol className="divide-y">
        {undated.length > 0 && (
          <li className="flex flex-wrap items-center gap-x-3 gap-y-1.5 py-2">
            <p className="text-sm">
              <span className="font-medium">{undated.length} event{undated.length === 1 ? "" : "s"} no source dates.</span>{" "}
              <a className="text-muted-foreground underline underline-offset-2" href="#undated" onClick={(e) => { e.preventDefault(); document.getElementById("undated")?.scrollIntoView({ block: "start" }); }}>
                They are listed under “Not dated by any source”
              </a>
              <span className="text-muted-foreground">; keep them there, or set one aside.</span>
            </p>
            <ActButton label={`Keep ${undated.length === 1 ? "it" : "all " + undated.length} undated`} onDo={async () => { for (const r of undated) await run("event-edit", { id: r.id, keep: true }); }} />
          </li>
        )}
        {shown.map((item, i) => (
          <li key={i} className="space-y-1.5 py-2">
            {item.code === "conflict" && item.ids.length === 2 ? <ConflictItem item={item} data={data} byId={byId} run={run} /> : <HeldItem item={item} row={byId.get(item.ids[0])} run={run} />}
          </li>
        ))}
      </ol>
      {overflow > 0 && data.built.need_you > undated.length + shown.length && (
        <Small>
          And {data.built.need_you - undated.length - shown.length} more. <a className="underline" href={filtersLink({ q: "" })}>They wait in the timeline</a>, marked “Waiting on you”.
        </Small>
      )}
    </section>
  );
}

function HeldItem({ item, row, run }: { item: ExceptionItem; row?: EventRow; run: (n: string, b: Record<string, unknown>) => Promise<unknown> }) {
  return (
    <>
      <p className="text-xs font-medium">{EXCEPTION_WORD[item.code] ?? item.code}</p>
      {row && (
        <p className="text-sm">
          <span className="mr-1.5 font-mono text-[11px] text-muted-foreground">{row.id}</span>
          <span className="tabular-nums text-muted-foreground">{row.label}</span> · {row.what}
        </p>
      )}
      <p className="text-xs text-muted-foreground">{item.says}</p>
      {row?.sources[0] && (
        <div className="flex flex-wrap gap-2">
          {row.sources.map((s, i) => (
            <SourcePassageLink key={i} sp={s} />
          ))}
        </div>
      )}
      <div className="flex flex-wrap items-center gap-1.5">
        <ActButton label={item.code === "undated" ? "Keep it undated" : "Keep it"} variant="default" onDo={() => run("event-edit", { id: item.ids[0], keep: true })} />
        <ReasonButton label="Set aside" placeholder="Why it is set aside" onDo={(reason) => run("event-set-aside", { id: item.ids[0], reason })} />
      </div>
    </>
  );
}

function ConflictItem({ item, data, byId, run }: { item: ExceptionItem; data: Chronology; byId: Map<string, EventRow>; run: (n: string, b: Record<string, unknown>) => Promise<unknown> }) {
  const [a, b] = item.ids;
  const conflict = data.conflicts.find((c) => c.ids[0] === a && c.ids[1] === b) as Conflict | undefined;
  const side = (eid: string) => {
    const row = byId.get(eid);
    const own = row?.id === eid ? row : undefined;
    return (
      <div className="min-w-0 space-y-1 rounded-md bg-muted/40 px-2.5 py-2">
        <p className="text-sm">
          <span className="mr-1.5 font-mono text-[11px] text-muted-foreground">{eid}</span>
          <span className="font-medium tabular-nums">{own?.label ?? row?.label}</span>
        </p>
        <p className="text-sm">{own?.what ?? row?.members.find((m) => m.id === eid)?.what}</p>
        <div className="flex flex-wrap gap-2">
          {(row?.sources ?? []).filter((s) => !s.event || s.event === eid).map((s, i) => (
            <SourcePassageLink key={i} sp={s} />
          ))}
        </div>
        <ReasonButton label="This one is right" confirm={`${eid} is right`} placeholder="Why, from the sources" onDo={(reason) => run("event-conflict-rule", { ids: [a, b], ruling: eid, reason })} />
      </div>
    );
  };
  return (
    <>
      <p className="text-xs font-medium text-destructive">{EXCEPTION_WORD.conflict}: {conflict?.kind === "figures" ? "different figures" : conflict?.kind === "near-date" ? "possibly one event, dated differently" : "different dates"}</p>
      <p className="text-xs text-muted-foreground">{item.says}</p>
      <div className="grid gap-2 sm:grid-cols-2">
        {side(a)}
        {side(b)}
      </div>
      <ReasonButton label="Keep both as reported" placeholder="Why both stand (for example, two separate votes)" onDo={(reason) => run("event-conflict-rule", { ids: [a, b], ruling: "both", reason })} />
    </>
  );
}

// --- residue --------------------------------------------------------------------------------------

function Residue({ data }: { data: Chronology }) {
  const { claims, sources, names } = data.residue;
  if (!claims.length && !sources.length && !names.length) return null;
  return (
    <section aria-labelledby="residue" className="space-y-1.5">
      <h2 id="residue" className="text-sm font-medium">
        What does not fit yet
      </h2>
      <ul className="space-y-1.5 text-sm">
        {claims.length > 0 && (
          <li>
            <span className="text-muted-foreground">Claims that name a date no event places: </span>
            <span className="inline-flex flex-wrap gap-x-2 gap-y-1">
              {claims.map((c) => (
                <span key={c.claim} className="inline-flex items-center gap-1">
                  <Refs ids={[c.claim]} />
                  <span className="text-xs text-muted-foreground tabular-nums">{c.dates.join(", ")}</span>
                </span>
              ))}
            </span>
          </li>
        )}
        {names.length > 0 && (
          <li>
            <span className="text-muted-foreground">Names events give that are not in the cast: </span>
            <span className="inline-flex flex-wrap gap-1">
              {names.slice(0, 20).map((n) => (
                <LooseName key={n.name} name={n.name} />
              ))}
              {names.length > 20 && <span className="text-xs text-muted-foreground">and {names.length - 20} more</span>}
            </span>
          </li>
        )}
        {sources.length > 0 && (
          <li>
            <span className="text-muted-foreground">Held sources no event rests on: </span>
            <Refs ids={sources} />
          </li>
        )}
      </ul>
    </section>
  );
}

// --- adding one by hand ---------------------------------------------------------------------------

function AddEvent({ onDone, run }: { onDone: () => void; run: (n: string, b: Record<string, unknown>) => Promise<unknown> }) {
  const [what, setWhat] = useState("");
  const [picked, setPicked] = useState<{ source: string; passage: string } | null>(null);
  const dates = useMemo(() => (picked ? datesIn(picked.passage) : []), [picked]);
  const [dateIndex, setDateIndex] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => setDateIndex(0), [picked?.passage]);
  const chosen = dates[dateIndex];
  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!what.trim()) return setError("Say what happened, in one sentence.");
    if (!picked) return setError("Pick the passage that places it.");
    setBusy(true);
    setError("");
    try {
      const when = chosen ? { date: chosen.date, precision: chosen.precision, as_stated: chosen.as_stated, ...(chosen.end ? { end: chosen.end } : {}) } : { date: null, precision: "undated", as_stated: "" };
      await run("event-add", { what: what.trim(), when, source: picked.source, passage: picked.passage });
      onDone();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "That did not work.");
    } finally {
      setBusy(false);
    }
  };
  return (
    <form onSubmit={submit} className="space-y-3 rounded-md border px-3 py-3" aria-label="Add an event">
      <label className="grid gap-1 text-xs text-muted-foreground">
        What happened, in one sentence
        <Input autoFocus className="h-8 text-sm" value={what} onChange={(e) => setWhat(e.target.value)} placeholder="The Board of Education adopted the 2026-27 budget." />
      </label>
      <div className="space-y-1">
        <p className="text-xs text-muted-foreground">The passage that places it, from a held source (or select it in a source in the reader, and add it from there)</p>
        <PassagePicker value={picked} onChange={setPicked} />
      </div>
      {picked && (
        <p className="text-xs">
          {dates.length === 0 ? (
            <span className="text-muted-foreground">This passage states no date: the event is recorded as undated. Widen the passage if the date is nearby.</span>
          ) : (
            <label className="inline-flex flex-wrap items-center gap-1.5 text-muted-foreground">
              Its date, in the source's words:
              <NativeSelect size="sm" value={String(dateIndex)} onChange={(e) => setDateIndex(Number(e.target.value))}>
                {dates.map((d, i) => (
                  <NativeSelectOption key={i} value={String(i)}>
                    “{d.as_stated}” ({d.precision === "range" ? `${d.date} to ${d.end}` : d.date})
                  </NativeSelectOption>
                ))}
              </NativeSelect>
            </label>
          )}
        </p>
      )}
      <ErrorBanner message={error} />
      <div className="flex gap-2">
        <Button size="sm" type="submit" disabled={busy}>
          {busy ? "Adding…" : "Add the event"}
        </Button>
        <Button size="sm" type="button" variant="ghost" onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

/** A date comes from the source's words: chosen from the event's passages, or from a passage added for it. */
function CorrectDate({ row, run, onDone }: { row: EventRow; run: (n: string, b: Record<string, unknown>) => Promise<unknown>; onDone: () => void }) {
  const own = row.sources.filter((s) => !s.event || s.event === row.id);
  const [extra, setExtra] = useState<{ source: string; passage: string } | null>(null);
  const options = useMemo(() => [...own.flatMap((s) => datesIn(s.passage)), ...(extra ? datesIn(extra.passage) : [])], [own, extra]);
  const [pick, setPick] = useState(0);
  const [error, setError] = useState("");
  const chosen = options[pick];
  return (
    <form
      className="space-y-2 rounded-md border bg-background px-3 py-2.5"
      aria-label={`Correct the date of ${row.id}`}
      onSubmit={async (e) => {
        e.preventDefault();
        setError("");
        if (!chosen) return setError("Choose the words that date it; add a passage that carries them if the event's own passage does not.");
        try {
          const when = { date: chosen.date, precision: chosen.precision, as_stated: chosen.as_stated, ...(chosen.end ? { end: chosen.end } : {}) };
          await run("event-edit", { id: row.id, when, sources: [...own.map((s) => ({ source: s.source, passage: s.passage })), ...(extra ? [extra] : [])] });
          onDone();
        } catch (reason) {
          setError(reason instanceof Error ? reason.message : "That did not work.");
        }
      }}
    >
      {options.length > 0 ? (
        <label className="inline-flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
          The date, in the source's words
          <NativeSelect size="sm" value={String(pick)} onChange={(e) => setPick(Number(e.target.value))}>
            {options.map((d, i) => (
              <NativeSelectOption key={i} value={String(i)}>
                “{d.as_stated}”
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </label>
      ) : (
        <p className="text-xs text-muted-foreground">The event's passage states no other date. Add the passage that does.</p>
      )}
      <details className="text-xs">
        <summary className="cursor-pointer text-muted-foreground">Add a passage that carries the date</summary>
        <div className="mt-2">
          <PassagePicker value={extra} onChange={setExtra} sources={own.map((s) => s.source)} />
        </div>
      </details>
      <ErrorBanner message={error} />
      <div className="flex gap-1.5">
        <Button size="xs" type="submit">
          Save the date
        </Button>
        <Button size="xs" type="button" variant="ghost" onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

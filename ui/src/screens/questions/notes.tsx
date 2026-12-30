// The evidence notes on a question, in the order they were recorded: each with its scope (as
// worded, narrower, adjacent, or an empty probe and why), its date, who wrote it when the
// record says, and its sources. Filter by scope and by source ("where is A9 used"), and search.
// Every filter lives in the address; `note=` scrolls to one note and focuses it.
import { useEffect, useMemo, useRef, useState } from "react";
import { X } from "lucide-react";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Empty, Small, day } from "@/components/shell";
import { cn } from "@/lib/utils";
import { noteCitations } from "@/logic/note-search";
import type { Question, QuestionEvidence } from "@/logic/types";
import { useWorkbench } from "@/workbench/context";
import { By, Prose, Ref, Refs } from "@/workbench/evidence";
import type { Address } from "@/screens/questions/address";
import { SCOPES, filterNotes, noteAuthors, noteKey, scopeCounts, scopeLabel, scopeOf, type ScopeKey } from "@/screens/questions/logic";

const PAGE = 25;

/** A small shape per scope, so it never rests on words alone in a dense list. */
const SCOPE_MARK: Record<ScopeKey, string> = {
  "as-worded": "size-2 rounded-full bg-foreground",
  narrower: "size-2 rounded-full border border-foreground bg-[linear-gradient(90deg,var(--foreground)_50%,transparent_50%)]",
  adjacent: "size-2 rounded-full border border-foreground",
  empty: "h-[1.5px] w-2 bg-muted-foreground",
  unspecified: "size-2 rounded-full border border-dashed border-muted-foreground",
};

export function ScopeMark({ note }: { note: Pick<QuestionEvidence, "answers" | "zero_yield"> }) {
  return <span aria-hidden="true" className={cn("inline-block shrink-0", SCOPE_MARK[scopeOf(note)])} />;
}

export function NotesSection({ question, address, compact }: { question: Question; address: Address; compact?: boolean }) {
  const wb = useWorkbench()!;
  const snap = wb.live.picture!.snapshot;
  const notes = question.evidence;
  const sources = useMemo(() => new Map(snap.sources.map((s) => [s.id, s])), [snap.sources]);
  const authors = useMemo(() => noteAuthors(question.id, notes ?? [], wb.live.picture!.trail.recent ?? []), [question.id, notes, wb.live.picture]);
  const p = address.params;
  const scope = SCOPES.some((s) => s.key === p.scope) ? p.scope : undefined;
  const cites = p.cites || undefined;

  // The search box types locally and settles into the address after a pause.
  const [draft, setDraft] = useState(p.nq ?? "");
  useEffect(() => setDraft(p.nq ?? ""), [p.nq]);
  useEffect(() => {
    if (draft === (p.nq ?? "")) return;
    const timer = window.setTimeout(() => address.replace({ nq: draft || undefined, note: undefined }), 300);
    return () => window.clearTimeout(timer);
  });

  const counts = useMemo(() => scopeCounts(notes ?? []), [notes]);
  const citations = useMemo(() => noteCitations(notes ?? []), [notes]);
  const shown = useMemo(() => filterNotes(notes ?? [], { scope, cites, term: p.nq }, sources), [notes, scope, cites, p.nq, sources]);

  // A linked note is shown even when it falls on a later page.
  const focusIndex = p.note ? shown.findIndex(({ note, index }) => noteKey(note, index) === p.note) : -1;
  const [page, setPage] = useState(0);
  const current = focusIndex >= 0 ? Math.floor(focusIndex / PAGE) : page;
  const pages = Math.max(1, Math.ceil(shown.length / PAGE));
  const slice = shown.slice(current * PAGE, current * PAGE + PAGE);

  const target = useRef<HTMLElement | null>(null);
  useEffect(() => {
    if (!p.note || !target.current) return;
    target.current.scrollIntoView({ block: "start" });
    target.current.focus({ preventScroll: true });
  }, [p.note, question.id]);

  if (!notes) return <Small>This version of flip leaves evidence notes out of its snapshot. Open the question's page in the reader to read them.</Small>;
  const missingNote = p.note && !notes.some((n, i) => noteKey(n, i) === p.note);
  const distinct = new Set(notes.flatMap((n) => n.sources)).size;
  const anyFilter = scope || cites || p.nq;

  return (
    <section aria-labelledby={`notes-head-${compact ? "w" : "r"}`} className="space-y-3">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 border-b pb-1.5">
        <h3 id={`notes-head-${compact ? "w" : "r"}`} className="text-sm font-medium">Evidence notes</h3>
        <span className="text-xs text-muted-foreground tabular-nums">
          {notes.length} note{notes.length === 1 ? "" : "s"} · {distinct} source{distinct === 1 ? "" : "s"} cited
        </span>
      </div>
      {!notes.length ? (
        <Empty>No evidence notes on {question.id} yet. A note records what was learned and how it bears on the question; add one from the Workbench, or send the agent after the question.</Empty>
      ) : (
        <>
          <div className="flex flex-wrap items-end gap-x-3 gap-y-2">
            <nav aria-label="Notes by scope" className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
              <a href={address.link({ scope: undefined, note: undefined })} aria-current={!scope ? "true" : undefined} className={cn("tabular-nums hover:underline", !scope ? "font-medium text-foreground" : "text-muted-foreground")}>
                All {notes.length}
              </a>
              {SCOPES.filter((s) => counts.get(s.key)).map((s) => (
                <a
                  key={s.key}
                  href={address.link({ scope: scope === s.key ? undefined : s.key, note: undefined })}
                  aria-current={scope === s.key ? "true" : undefined}
                  title={s.meaning}
                  className={cn("inline-flex items-center gap-1.5 tabular-nums hover:underline", scope === s.key ? "font-medium text-foreground" : "text-muted-foreground")}
                >
                  <ScopeMark note={{ answers: s.key === "empty" || s.key === "unspecified" ? null : s.key, zero_yield: s.key === "empty" ? "x" : null }} />
                  {s.label} {counts.get(s.key)}
                </a>
              ))}
            </nav>
          </div>
          <div className="flex flex-wrap items-end gap-2">
            {citations.length > 1 && (
              <label className="grid min-w-0 gap-1 text-xs text-muted-foreground [&_select]:text-foreground">
                Where a source is used
                <NativeSelect size="sm" className="max-w-[22rem]" value={cites ?? ""} onChange={(event) => address.go({ cites: event.target.value || undefined, note: undefined })}>
                  <NativeSelectOption value="">Every source</NativeSelectOption>
                  {citations.map(([id, n]) => (
                    <NativeSelectOption key={id} value={id}>
                      {id} · {n} note{n === 1 ? "" : "s"} · {sources.get(id)?.title?.slice(0, 48) ?? "not in this notebook"}
                    </NativeSelectOption>
                  ))}
                  {cites && !citations.some(([id]) => id === cites) && <NativeSelectOption value={cites}>{cites} · cited by no note</NativeSelectOption>}
                </NativeSelect>
              </label>
            )}
            <label className="grid gap-1 text-xs text-muted-foreground [&_input]:text-foreground">
              Search the notes
              <Input type="search" className="h-7 w-52" value={draft} onChange={(event) => setDraft(event.target.value)} placeholder="Words, a title or a source id" />
            </label>
            {anyFilter && (
              <a className="inline-flex h-7 items-center gap-1 text-xs underline underline-offset-2" href={address.link({ scope: undefined, cites: undefined, nq: undefined, note: undefined })}>
                <X className="size-3" aria-hidden="true" /> Clear
              </a>
            )}
          </div>
          {cites && (
            <p role="status" className="flex flex-wrap items-baseline gap-x-1.5 text-sm">
              {shown.length} of {notes.length} note{notes.length === 1 ? "" : "s"} cite <Ref id={cites} />
              <span className="text-muted-foreground">{sources.get(cites)?.title}</span>
            </p>
          )}
          {missingNote && (
            <p role="status" className="rounded-md border border-dashed px-3 py-2 text-xs text-muted-foreground">
              The note this link points to is not on {question.id} any more, or not in this snapshot. <a className="underline" href={address.link({ note: undefined })}>Show the notes as they are</a>.
            </p>
          )}
          {p.note && !missingNote && focusIndex < 0 && (
            <p role="status" className="rounded-md border border-dashed px-3 py-2 text-xs text-muted-foreground">
              The linked note is hidden by these filters{cites ? ` (it does not cite ${cites})` : ""}. <a className="underline" href={address.link({ scope: undefined, cites: undefined, nq: undefined })}>Show it</a>.
            </p>
          )}
          {!shown.length ? (
            <Empty>
              No note matches. <a className="underline" href={address.link({ scope: undefined, cites: undefined, nq: undefined, note: undefined })}>Show every note</a>.
            </Empty>
          ) : (
            <ol className="divide-y" aria-label={`Evidence notes on ${question.id}${anyFilter ? `, ${shown.length} shown` : ""}`}>
              {slice.map(({ note, index }) => {
                const key = noteKey(note, index);
                const focused = p.note === key;
                return (
                  <li key={key}>
                    <article
                      id={`note-${key}`}
                      ref={focused ? (el) => void (target.current = el) : undefined}
                      tabIndex={focused ? -1 : undefined}
                      aria-label={`Note ${index + 1}, ${scopeLabel(note)}, ${note.date}`}
                      className={cn("scroll-mt-20 space-y-1.5 py-3 focus:outline-none", focused && "-mx-2 rounded-md bg-muted/50 px-2 ring-1 ring-border")}
                    >
                      <p className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs">
                        <span className="inline-flex items-center gap-1.5 font-medium">
                          <ScopeMark note={note} />
                          {scopeLabel(note)}
                        </span>
                        <span className="text-muted-foreground tabular-nums">{day(note.date)}</span>
                        {authors.get(index) && (
                          <span className="text-muted-foreground">
                            by <By by={authors.get(index)} />
                          </span>
                        )}
                        <a className="ml-auto font-mono text-[11px] text-muted-foreground hover:underline" href={address.link({ note: key })} aria-label={`Link to note ${index + 1}`}>
                          #{index + 1}
                        </a>
                      </p>
                      <div className={cn(compact && !focused && "line-clamp-4")}>
                        <Prose text={note.text} className={cn("max-w-[42rem]", compact && "text-sm")} />
                      </div>
                      {note.sources.length ? (
                        <p className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
                          <span>Sources</span>
                          <Refs ids={[...new Set(note.sources)]} />
                          {note.sources.length === 1 && sources.get(note.sources[0]) && <span className="min-w-0 truncate">{sources.get(note.sources[0])!.title}</span>}
                        </p>
                      ) : (
                        <p className="text-xs text-muted-foreground">No source cited.</p>
                      )}
                    </article>
                  </li>
                );
              })}
            </ol>
          )}
          {pages > 1 && (
            <nav aria-label="Pages of notes" className="flex items-center justify-between text-xs text-muted-foreground">
              <span className="tabular-nums">
                Notes {current * PAGE + 1}–{current * PAGE + slice.length} of {shown.length}
              </span>
              <span className="flex gap-1">
                <button type="button" className="rounded-md border px-2 py-1 disabled:opacity-40" disabled={current === 0} onClick={() => { setPage(current - 1); if (p.note) address.go({ note: undefined }); }}>
                  Previous
                </button>
                <button type="button" className="rounded-md border px-2 py-1 disabled:opacity-40" disabled={current >= pages - 1} onClick={() => { setPage(current + 1); if (p.note) address.go({ note: undefined }); }}>
                  Next
                </button>
              </span>
            </nav>
          )}
          {!authors.size && <Small>flip does not record who wrote each note; the author is shown where the notebook's trail says.</Small>}
        </>
      )}
    </section>
  );
}

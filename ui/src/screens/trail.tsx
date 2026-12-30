// The trail: everything the notebook records as having happened, newest first, grouped by
// day, from the notebook's own record. Filter by whose hand (a person's or an agent's), by
// what kind of record changed, and by words; every filter and the page are in the address.
//
// The trail read pages oldest first and has no filters of its own, so this screen reads the
// newest 1,000 entries (one conditional read, refreshed when the stream says the trail
// changed), filters them here and pages them 50 at a time. A longer trail says so.
import { useEffect, useMemo, useState } from "react";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Empty, ErrorBanner, Loading, Pager, Small } from "@/components/shell";
import type { Route } from "@/lib/route";
import { cn } from "@/lib/utils";
import { useLive } from "@/logic/live";
import type { Page, TrailEvent } from "@/logic/types";
import { useWorkbench } from "@/workbench/context";
import { By, Prose, Ref, handOf } from "@/workbench/evidence";
import { nbHref } from "@/workbench/routes";

const WINDOW = 1000;
const PER_PAGE = 50;

const KINDS: { id: string; label: string; test: (op: string) => boolean }[] = [
  { id: "sources", label: "Sources", test: (op) => op.startsWith("source.") },
  { id: "claims", label: "Claims", test: (op) => op.startsWith("claim.") },
  { id: "questions", label: "Questions", test: (op) => op.startsWith("question.") },
  { id: "drafts", label: "Drafts and decisions", test: (op) => op.startsWith("draft.") || op.startsWith("decision.") },
  { id: "leads", label: "Leads ruled out", test: (op) => op.startsWith("pass.") },
  { id: "other", label: "Notes and everything else", test: (op) => !/^(source|claim|question|draft|decision|pass)\./.test(op) },
];

const domain = (url?: string) => {
  try {
    return new URL(url!).hostname.replace(/^www\./, "");
  } catch {
    return "";
  }
};
const clock = (iso: string) => new Date(iso).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
const dayLabel = (day: string) => new Date(day + "T12:00:00").toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long", year: "numeric" });

export function TrailScreen({ route }: { route: Route }) {
  const wb = useWorkbench()!;
  const live = wb.live;
  const total = live.picture?.trail.total ?? 0;
  const p = route.params;
  const filters = { by: p.get("by") ?? "", kind: p.get("kind") ?? "", q: p.get("q") ?? "" };
  const page = Math.max(1, Number(p.get("page")) || 1);
  const link = (change: Record<string, string | number | undefined>) => nbHref(wb.slug, "trail", [], { ...filters, page: page > 1 ? page : undefined, ...change });
  const go = (change: Record<string, string | undefined>) => {
    location.hash = link({ page: undefined, ...change });
  };

  const [draft, setDraft] = useState(filters.q);
  useEffect(() => setDraft(filters.q), [filters.q]);
  useEffect(() => {
    if (draft === filters.q) return;
    const timer = window.setTimeout(() => go({ q: draft }), 300);
    return () => window.clearTimeout(timer);
  });

  const offset = Math.max(0, total - WINDOW);
  const read = useLive<Page<TrailEvent>>(`${live.base}/trail?limit=${WINDOW}&offset=${offset}`);
  const events = read.data?.items;

  const shown = useMemo(() => {
    const term = filters.q.trim().toLowerCase();
    const kind = KINDS.find((k) => k.id === filters.kind);
    return (events ?? [])
      .filter((e) => {
        const hand = handOf(e.by).kind;
        if (filters.by === "people" && hand !== "person") return false;
        if (filters.by === "agents" && hand !== "agent") return false;
        if (kind && !kind.test(e.op ?? "")) return false;
        if (term && ![e.text, e.verb, e.ref, e.reason, e.by].some((v) => v?.toLowerCase().includes(term))) return false;
        return true;
      })
      .reverse();
  }, [events, filters.by, filters.kind, filters.q]);

  const pages = Math.max(1, Math.ceil(shown.length / PER_PAGE));
  const slice = shown.slice((page - 1) * PER_PAGE, page * PER_PAGE);
  const days = useMemo(() => {
    const out: [string, TrailEvent[]][] = [];
    for (const e of slice) {
      const d = e.at.slice(0, 10);
      if (out.at(-1)?.[0] === d) out.at(-1)![1].push(e);
      else out.push([d, [e]]);
    }
    return out;
  }, [slice]);
  const anyFilter = filters.by || filters.kind || filters.q;

  return (
    <div className="space-y-4">
      <Small className="max-w-prose">What was done in this notebook, newest first, from its own record. Each entry names whose hand it was: a person's, an agent's, or a standard's.</Small>
      <div className="flex flex-wrap items-end gap-2">
        <label className="grid gap-1 text-xs text-muted-foreground">
          Search
          <Input className="h-8 w-56" type="search" value={draft} onChange={(event) => setDraft(event.target.value)} placeholder="Words, an id or a name" />
        </label>
        <label className="grid gap-1 text-xs text-muted-foreground">
          By
          <NativeSelect size="sm" value={filters.by} onChange={(event) => go({ by: event.target.value || undefined })}>
            <NativeSelectOption value="">Anyone</NativeSelectOption>
            <NativeSelectOption value="people">People</NativeSelectOption>
            <NativeSelectOption value="agents">Agents</NativeSelectOption>
          </NativeSelect>
        </label>
        <label className="grid gap-1 text-xs text-muted-foreground">
          What changed
          <NativeSelect size="sm" value={filters.kind} onChange={(event) => go({ kind: event.target.value || undefined })}>
            <NativeSelectOption value="">Everything</NativeSelectOption>
            {KINDS.map((k) => (
              <NativeSelectOption key={k.id} value={k.id}>
                {k.label}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </label>
        {anyFilter && (
          <a className="inline-flex h-8 items-center text-xs underline underline-offset-2" href={nbHref(wb.slug, "trail")}>
            Clear filters
          </a>
        )}
      </div>
      <ErrorBanner message={read.error} onRetry={read.refetch} />
      {!events ? (
        read.loading ? <Loading what="the trail" /> : read.missing ? <Empty>This notebook has no trail to read.</Empty> : null
      ) : events.length === 0 ? (
        <Empty>Nothing has happened in this notebook yet. Its trail starts when a question is asked or a source is captured.</Empty>
      ) : shown.length === 0 ? (
        <Empty>
          Nothing in the trail matches these filters. <a className="underline" href={nbHref(wb.slug, "trail")}>Show everything</a>.
        </Empty>
      ) : (
        <div className="space-y-4">
          {days.map(([d, list]) => (
            <section key={d} aria-labelledby={`trail-${d}`}>
              <h2 id={`trail-${d}`} className="sticky top-12 z-[1] flex items-baseline gap-2 border-b bg-background py-1.5 text-sm font-medium">
                {dayLabel(d)}
                <span className="text-xs font-normal text-muted-foreground tabular-nums">{list.length} shown</span>
              </h2>
              <ol className="divide-y">
                {list.map((e, i) => (
                  <li key={`${e.at}-${i}`} className="grid grid-cols-[3.5rem_minmax(0,1fr)] gap-x-3 py-1.5 text-sm md:grid-cols-[3.5rem_9rem_minmax(0,1fr)]">
                    <time dateTime={e.at} className="text-xs text-muted-foreground tabular-nums">
                      {clock(e.at)}
                    </time>
                    <span className="text-xs md:pt-px">
                      <By by={e.by} />
                    </span>
                    <span className={cn("col-span-2 min-w-0 md:col-span-1", e.struck && "text-muted-foreground")}>
                      <span className="font-medium">{e.verb}</span> {e.ref && <Ref id={e.ref} />} <span className={cn(e.struck && "line-through")}>
                        <Prose text={e.text} inline />
                      </span>
                      {e.url && <span className="text-muted-foreground"> ({domain(e.url)})</span>}
                      {e.reason && <span className="block text-xs text-muted-foreground">Because: {e.reason}</span>}
                    </span>
                  </li>
                ))}
              </ol>
            </section>
          ))}
          <Pager page={page} pages={pages} total={shown.length} to={(n) => link({ page: n > 1 ? n : undefined })} />
          {offset > 0 && <Small>The trail has {total.toLocaleString()} entries; the newest {WINDOW.toLocaleString()} are searched and shown here.</Small>}
        </div>
      )}
    </div>
  );
}

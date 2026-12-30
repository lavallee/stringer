// Every source in the notebook: its grade and how the grade was settled, independence and the
// sources the standards count as the same origin, custody (held copy, hash, when retrieved), who
// has read it, and what cites it. Grades are settled by the desk's rubric and checked by sample,
// so there are no grading buttons here: a source opens in the reader, where a person can
// overrule its grade. Sources the standards flag as exceptions (the only support for a
// load-bearing claim, or a grade that decides a possibly adverse one) are marked and can be
// filtered. Below, the leads tray: candidates not yet captured.
//
// Reads: the picture (sources, claims, leads), /assessments (through the live notebook), `mine`.
// Commands: `act` source.add (capture a lead), lead.dismiss; source.grade from the reader.
import React, { useEffect, useMemo, useState } from "react";
import { X } from "lucide-react";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Table, TableBody, TableCell, TableHeader, TableRow } from "@/components/ui/table";
import { Empty, SortHead, day } from "@/components/shell";
import { compareCells, type SortState } from "@/hooks/use-sortable";
import type { Route } from "@/lib/route";
import { cn } from "@/lib/utils";
import { fromAssessment } from "@/logic/standing";
import { useWorkbench } from "@/workbench/context";
import { Grade, Refs, Way } from "@/workbench/evidence";
import { nbHref } from "@/workbench/routes";
import { Part } from "@/screens/overview/parts";
import { AddSourcePanel } from "@/screens/sources/add";
import { AskSourcesPanel } from "@/screens/sources/ask";
import { LeadsTray } from "@/screens/sources/leads";
import { GRADES, SORTERS, domain, filterRows, kindOfSource, sourceRows, type SourceFilters, type SourceRow } from "@/screens/sources/logic";

export { sourceReaderActions } from "@/screens/sources/grade";

const words = (v?: string | null) => (v ? v.replace(/-/g, " ") : "");
const size = (n?: number) => (n == null ? "" : n > 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1e3))} kB`);

export function SourcesScreen({ route }: { route: Route }) {
  const wb = useWorkbench()!;
  const live = wb.live;
  const snap = live.picture!.snapshot;
  const p = route.params;
  // A first-version link (`filter=ungraded`) opens the same list.
  const legacy = p.get("filter") === "ungraded" ? "?" : "";
  const filters: SourceFilters & { sort: string } = {
    grade: p.get("grade") ?? legacy,
    cited: p.get("cited") ?? "",
    read: p.get("read") ?? "",
    kind: p.get("kind") ?? "",
    q: p.get("q") ?? "",
    flag: p.get("flag") ?? "",
    sort: p.get("sort") ?? "",
  };
  const link = (change: Record<string, string | undefined>) => nbHref(wb.slug, "sources", [], { ...filters, filter: undefined, ...change });
  const go = (change: Record<string, string | undefined>) => {
    location.hash = link(change);
  };
  const [draft, setDraft] = useState(filters.q);
  useEffect(() => setDraft(filters.q), [filters.q]);
  useEffect(() => {
    if (draft === filters.q) return;
    const timer = window.setTimeout(() => go({ q: draft }), 300);
    return () => window.clearTimeout(timer);
  });

  const rows = useMemo(() => sourceRows(snap.sources, snap.claims, live.assessments), [snap.sources, snap.claims, live.assessments]);
  const kinds = useMemo(() => [...new Set(rows.map((r) => kindOfSource(r.source)))].sort(), [rows]);
  const exceptions = rows.filter((r) => r.exception).length;
  const sort: SortState = filters.sort ? { key: filters.sort.replace(/^-/, ""), dir: filters.sort.startsWith("-") ? "desc" : "asc" } : null;
  const onSort = (key: string) => go({ sort: sort?.key !== key ? key : sort.dir === "asc" ? `-${key}` : undefined });
  const shown = useMemo(() => {
    const list = filterRows(rows, filters);
    const by = sort ? SORTERS[sort.key] : null;
    const sign = sort?.dir === "desc" ? -1 : 1;
    // Default: exceptions first, then by id.
    return [...list].sort((a, b) => (by ? sign * compareCells(by(a), by(b)) : Number(Boolean(b.exception)) - Number(Boolean(a.exception))) || a.n - b.n);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rows, filters.grade, filters.cited, filters.read, filters.kind, filters.q, filters.flag, sort?.key, sort?.dir]);
  const anyFilter = filters.grade || filters.cited || filters.read || filters.kind || filters.q || filters.flag;
  const graded = rows.filter((r) => r.source.grade && r.source.grade !== "?").length;
  const byStandard = rows.filter((r) => r.assessment?.way === "standard" || r.assessment?.way === "sample").length;

  return (
    <div className="space-y-6">
      <div className="space-y-4">
        <p className="max-w-prose text-sm">
          {rows.length} source{rows.length === 1 ? "" : "s"}. {graded} graded{live.assessments ? `, ${byStandard} of them settled by the desk's rubric` : ""}.{" "}
          {exceptions > 0 ? (
            <a className="font-medium underline underline-offset-2" href={link({ flag: filters.flag ? undefined : "1" })}>
              {exceptions} need{exceptions === 1 ? "s" : ""} a person
            </a>
          ) : (
            "None needs a person"
          )}
          .{" "}
          <span className="text-muted-foreground">Open a source to read it, see why it is graded as it is, or overrule the grade.</span>
        </p>
        {!live.assessments && (
          <p role="note" className="max-w-prose rounded-md border border-dashed px-3 py-2 text-xs text-muted-foreground">
            <span className="font-medium text-foreground">Standards not available.</span> How each grade was settled cannot be shown; the letters are flip's.
          </p>
        )}

        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <AddSourcePanel wb={wb} initialUrl={p.get("clip") ?? ""} initialNote={p.get("title") ?? ""} />
            {rows.length > 0 && <AskSourcesPanel wb={wb} />}
          </div>
        </div>

        <div className="flex flex-wrap items-end gap-2">
          <label className="grid gap-1 text-xs text-muted-foreground">
            Search
            <Input className="h-8 w-56" type="search" value={draft} onChange={(event) => setDraft(event.target.value)} placeholder="Title, address, or a claim id" />
          </label>
          <Select label="Grade" value={filters.grade} onChange={(v) => go({ grade: v })} options={GRADES.map((g) => [g, g === "?" ? "Not graded" : `Grade ${g}`])} />
          <Select label="Cited" value={filters.cited} onChange={(v) => go({ cited: v })} options={[["yes", "Cited by a claim"], ["no", "Nothing cites it"]]} />
          <Select label="Read" value={filters.read} onChange={(v) => go({ read: v })} options={[["person", "Read by a person"], ["none", "No person has read it"]]} />
          {kinds.length > 1 && <Select label="Kind" value={filters.kind} onChange={(v) => go({ kind: v })} options={kinds.map((k) => [k, words(k)])} />}
          <label className="flex h-8 items-center gap-1.5 text-xs">
            <input type="checkbox" className="size-3.5 accent-foreground" checked={Boolean(filters.flag)} onChange={(event) => go({ flag: event.target.checked ? "1" : undefined })} />
            Needs a person only
          </label>
          {anyFilter && (
            <a className="inline-flex h-8 items-center gap-1 text-xs underline underline-offset-2" href={nbHref(wb.slug, "sources", [], { sort: filters.sort || undefined })}>
              <X className="size-3" aria-hidden="true" /> Clear filters
            </a>
          )}
        </div>

        {rows.length === 0 ? (
          <Empty>No sources yet. Capture a lead below, or ask the agent to look for sources on an open question; each arrives with a held copy and a grade.</Empty>
        ) : shown.length === 0 ? (
          <Empty>
            No source matches these filters. <a className="underline" href={nbHref(wb.slug, "sources")}>Show every source</a>.
          </Empty>
        ) : (
          <>
            <div className="hidden md:block">
              <Table className="table-fixed">
                <caption className="sr-only">Sources, with their grade and how it was settled, the held copy, who has read each, and the claims that cite it.</caption>
                <TableHeader>
                  <TableRow>
                    <SortHead label="Source" sortKey="id" sort={sort} onSort={onSort} />
                    <SortHead label="Grade" sortKey="grade" sort={sort} onSort={onSort} className="w-36" />
                    <SortHead label="Held copy" sortKey="held" sort={sort} onSort={onSort} className="w-28 xl:w-32" />
                    <SortHead label="Read by" sortKey="read" sort={sort} onSort={onSort} className="w-24" />
                    <SortHead label="Cited by" sortKey="cited" sort={sort} onSort={onSort} className="w-32 xl:w-40" />
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {shown.map((row) => (
                    <SourceTableRow key={row.source.id} row={row} />
                  ))}
                </TableBody>
              </Table>
            </div>
            <ul className="divide-y md:hidden" aria-label="Sources">
              {shown.map((row) => (
                <SourceItem key={row.source.id} row={row} />
              ))}
            </ul>
            {anyFilter && (
              <p className="text-xs text-muted-foreground tabular-nums">
                Showing {shown.length} of {rows.length} sources.
              </p>
            )}
          </>
        )}
      </div>

      <Part title="Leads" count={live.picture!.leads.length || undefined} description="Addresses noted and not yet captured. Capture one to hold a copy and grade it, or pass over several at once.">
        <LeadsTray leads={live.picture!.leads} wb={wb} />
      </Part>
    </div>
  );
}

function Select({ label, value, onChange, options }: { label: string; value: string; onChange: (value: string | undefined) => void; options: [string, string][] }) {
  return (
    <label className="grid gap-1 text-xs text-muted-foreground">
      {label}
      <NativeSelect size="sm" value={value} onChange={(event) => onChange(event.target.value || undefined)}>
        <NativeSelectOption value="">All</NativeSelectOption>
        {options.map(([v, l]) => (
          <NativeSelectOption key={v} value={v}>
            {l}
          </NativeSelectOption>
        ))}
      </NativeSelect>
    </label>
  );
}

/** The source's title, opening it in the reader, with its address, kind, independence and origin beneath. */
function Title({ row }: { row: SourceRow }) {
  const wb = useWorkbench()!;
  const s = row.source;
  const facts = [domain(s.url), s.kind && words(s.kind), words(s.independence), words(typeof s.support?.basis === "string" ? s.support.basis : "")].filter(Boolean);
  return (
    <div className="min-w-0 space-y-0.5">
      <button type="button" className="group text-left focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none" onClick={() => wb.open({ kind: "source", id: s.id })}>
        <span className="mr-1.5 font-mono text-[11px] text-muted-foreground">{s.id}</span>
        <span className="group-hover:underline [overflow-wrap:anywhere]">{s.title}</span>
      </button>
      {facts.length > 0 && <p className="text-xs text-muted-foreground">{facts.join(" · ")}</p>}
      {row.sameOrigin.length > 0 && (
        <p className="flex flex-wrap items-center gap-1 text-xs text-muted-foreground">
          One origin with <Refs ids={row.sameOrigin.slice(0, 3)} />
          {row.sameOrigin.length > 3 && ` and ${row.sameOrigin.length - 3} more`}, counted once
        </p>
      )}
      {row.exception && (
        <p className="text-xs text-muted-foreground">{row.exception}</p>
      )}
    </div>
  );
}

function GradeCell({ row }: { row: SourceRow }) {
  const a = row.assessment;
  return (
    <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs">
      <Grade grade={row.source.grade} />
      {a ? <Way settled={fromAssessment(a).settled} /> : <span className="text-muted-foreground">flip's letter</span>}
    </span>
  );
}

function Held({ row }: { row: SourceRow }) {
  const c = row.source.custody;
  if (!c?.sha256) return <span className="text-xs text-destructive">No copy held</span>;
  return (
    <span className="block text-xs">
      <span className="font-mono" title={`sha256 ${c.sha256}`}>
        {c.sha256.slice(0, 8)}
      </span>{" "}
      <span className="text-muted-foreground">{size(c.bytes)}</span>
      <span className="block text-muted-foreground">{day(c.ts)}</span>
    </span>
  );
}

function Readers({ row }: { row: SourceRow }) {
  if (!row.readers.length) return <span className="text-xs text-muted-foreground">No person</span>;
  return <span className="text-xs [overflow-wrap:anywhere]">{row.readers.join(", ")}</span>;
}

const SourceTableRow = React.memo(function SourceTableRow({ row }: { row: SourceRow }) {
  return (
    <TableRow className={cn("align-top", row.exception && "bg-muted/30")}>
      <TableCell className="py-2 align-top text-sm whitespace-normal">
        <Title row={row} />
      </TableCell>
      <TableCell className="py-2 align-top whitespace-normal">
        <GradeCell row={row} />
      </TableCell>
      <TableCell className="py-2 align-top whitespace-normal">
        <Held row={row} />
      </TableCell>
      <TableCell className="py-2 align-top whitespace-normal">
        <Readers row={row} />
      </TableCell>
      <TableCell className="py-2 align-top whitespace-normal">
        <Refs ids={row.citedBy} none="Nothing cites it" />
      </TableCell>
    </TableRow>
  );
});

const SourceItem = React.memo(function SourceItem({ row }: { row: SourceRow }) {
  return (
    <li className="space-y-1.5 py-3 text-sm">
      <Title row={row} />
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
        <GradeCell row={row} />
        <Held row={row} />
      </div>
      <p className="flex flex-wrap items-center gap-x-1.5 gap-y-1 text-xs text-muted-foreground">
        Read by <Readers row={row} /> · Cited by <Refs ids={row.citedBy} none="nothing" />
      </p>
    </li>
  );
});

// The claims table, the centre of the workbench: every claim with where it stands
// (established, probable, contested, not established), how that was settled and why, and the
// sources it rests on with their grades. Filter by standing and by how it was settled, sort
// any column, open a row for its reasons and checks, open a claim or source in the reader.
//
// The standing comes from the desk's standards (`GET /api/nb/{slug}/assessments`). Where the
// server does not have them yet, it is read from flip's status, and the screen says so.
//
// Every filter and the sort live in the address. The table shows on wide screens; under 768 px
// each claim is a two-line row with the same parts.
import React, { useEffect, useMemo, useState } from "react";
import { ChevronRight, X } from "lucide-react";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Button } from "@/components/ui/button";
import { Empty, SortHead, day } from "@/components/shell";
import { compareCells, type SortState } from "@/hooks/use-sortable";
import type { Route } from "@/lib/route";
import { cn } from "@/lib/utils";
import { SETTLED_LABEL, STANDING_LABEL, standingOf, type Settled, type StandingView } from "@/logic/standing";
import type { Claim } from "@/logic/types";
import { useWorkbench } from "@/workbench/context";
import { By, Mark, Prose, Refs, StandingDetails, StandingLabel, StandingTip, Way, standingSentence } from "@/workbench/evidence";
import { nbHref } from "@/workbench/routes";
import { AddClaimPanel } from "@/screens/claims/add";

type Row = { claim: Claim; view: StandingView; n: number };

const STANDING_ORDER: Record<StandingView["standing"], number> = { contested: 0, "not established": 1, probable: 2, established: 3, "set aside": 4 };
const WAY_ORDER: Record<Settled, number> = { waiting: 0, default: 1, unknown: 2, sample: 3, standard: 4, person: 5 };
const STANDINGS = Object.keys(STANDING_ORDER) as StandingView["standing"][];
const SETTLEDS = Object.keys(WAY_ORDER) as Settled[];

const idNumber = (id: string) => Number(id.replace(/\D+/g, "")) || 0;

const SORTERS: Record<string, (row: Row) => unknown> = {
  id: (row) => idNumber(row.claim.id),
  claim: (row) => row.claim.text,
  standing: (row) => STANDING_ORDER[row.view.standing],
  way: (row) => WAY_ORDER[row.view.settled],
  sources: (row) => row.claim.sources.length,
  at: (row) => row.claim.at ?? "",
};

export function ClaimsScreen({ route }: { route: Route }) {
  const wb = useWorkbench()!;
  const live = wb.live;
  const snap = live.picture!.snapshot;
  const p = route.params;
  const filters = { standing: p.get("standing") ?? "", way: p.get("way") ?? "", q: p.get("q") ?? "", sort: p.get("sort") ?? "", lb: p.get("lb") ?? "" };
  const link = (change: Record<string, string | undefined>) => nbHref(wb.slug, "claims", [], { ...filters, ...change });
  const go = (change: Record<string, string | undefined>) => {
    location.hash = link(change);
  };

  // The search box types locally and commits to the address after a pause.
  const [draft, setDraft] = useState(filters.q);
  useEffect(() => setDraft(filters.q), [filters.q]);
  useEffect(() => {
    if (draft === filters.q) return;
    const timer = window.setTimeout(() => go({ q: draft }), 300);
    return () => window.clearTimeout(timer);
  });

  const rows = useMemo<Row[]>(() => snap.claims.map((claim) => ({ claim, view: standingOf(claim, live.assessments), n: idNumber(claim.id) })), [snap.claims, live.assessments]);
  const counts = useMemo(() => {
    const standing = new Map<string, number>();
    const way = new Map<string, number>();
    for (const row of rows) {
      standing.set(row.view.standing, (standing.get(row.view.standing) ?? 0) + 1);
      way.set(row.view.settled, (way.get(row.view.settled) ?? 0) + 1);
    }
    return { standing, way };
  }, [rows]);

  const sort: SortState = filters.sort ? { key: filters.sort.replace(/^-/, ""), dir: filters.sort.startsWith("-") ? "desc" : "asc" } : null;
  const onSort = (key: string) => go({ sort: sort?.key !== key ? key : sort.dir === "asc" ? `-${key}` : undefined });

  const shown = useMemo(() => {
    const term = filters.q.trim().toLowerCase();
    const list = rows.filter(
      (row) =>
        (!filters.standing || row.view.standing === filters.standing) &&
        (!filters.way || row.view.settled === filters.way) &&
        (!filters.lb || row.claim.load_bearing || row.view.loadBearing?.length) &&
        (!term || row.claim.id.toLowerCase() === term || row.claim.text.toLowerCase().includes(term) || row.claim.sources.some((s) => s.toLowerCase() === term)),
    );
    const by = sort ? SORTERS[sort.key] : null;
    const sign = sort?.dir === "desc" ? -1 : 1;
    return [...list].sort((a, b) => (by ? sign * compareCells(by(a), by(b)) : 0) || a.n - b.n);
  }, [rows, filters.standing, filters.way, filters.lb, filters.q, sort?.key, sort?.dir]);

  const [expanded, setExpanded] = useState<Set<string>>(() => new Set());
  const toggle = (id: string) =>
    setExpanded((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  const anyFilter = filters.standing || filters.way || filters.q || filters.lb;
  const provisional = !live.assessments;

  return (
    <div className="space-y-4">
      {provisional && (
        <p role="note" className="max-w-prose rounded-md border border-dashed px-3 py-2 text-xs text-muted-foreground">
          <span className="font-medium text-foreground">Standards not available.</span>{" "}
          {live.standardsMissing ? "This server does not assess claims against the desk's standards yet." : "The standards' assessments have not loaded."} Each standing below is provisional, read from flip's status; how a claim was settled shows as “Not recorded” unless a person's verification is on record.
        </p>
      )}

      <nav aria-label="Claims by standing" className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
        <a href={link({ standing: undefined })} aria-current={!filters.standing ? "true" : undefined} className={cn("tabular-nums hover:underline", !filters.standing && "font-medium")}>
          {rows.length} claim{rows.length === 1 ? "" : "s"}
        </a>
        {STANDINGS.filter((s) => s !== "set aside" || counts.standing.get(s)).map((s) => (
          <a
            key={s}
            href={link({ standing: filters.standing === s ? undefined : s })}
            aria-current={filters.standing === s ? "true" : undefined}
            className={cn("inline-flex items-center gap-1.5 tabular-nums hover:underline", filters.standing === s ? "font-medium text-foreground" : "text-muted-foreground")}
          >
            <Mark standing={s} />
            {counts.standing.get(s) ?? 0} {STANDING_LABEL[s].toLowerCase()}
          </a>
        ))}
      </nav>

      <AddClaimPanel wb={wb} />

      <div className="flex flex-wrap items-end gap-2">
        <label className="grid gap-1 text-xs text-muted-foreground">
          Search
          <Input className="h-8 w-56" type="search" value={draft} onChange={(event) => setDraft(event.target.value)} placeholder="Words, a claim or source id" />
        </label>
        <label className="grid gap-1 text-xs text-muted-foreground">
          Standing
          <NativeSelect size="sm" value={filters.standing} onChange={(event) => go({ standing: event.target.value || undefined })}>
            <NativeSelectOption value="">All</NativeSelectOption>
            {STANDINGS.map((s) => (
              <NativeSelectOption key={s} value={s}>
                {STANDING_LABEL[s]} ({counts.standing.get(s) ?? 0})
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </label>
        <label className="grid gap-1 text-xs text-muted-foreground">
          How settled
          <NativeSelect size="sm" value={filters.way} onChange={(event) => go({ way: event.target.value || undefined })}>
            <NativeSelectOption value="">All</NativeSelectOption>
            {SETTLEDS.map((w) => (
              <NativeSelectOption key={w} value={w}>
                {SETTLED_LABEL[w]} ({counts.way.get(w) ?? 0})
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </label>
        <label className="flex h-8 items-center gap-1.5 text-xs">
          <input type="checkbox" className="size-3.5 accent-foreground" checked={Boolean(filters.lb)} onChange={(event) => go({ lb: event.target.checked ? "1" : undefined })} />
          Load-bearing only
        </label>
        {anyFilter && (
          <a className="inline-flex h-8 items-center gap-1 text-xs underline underline-offset-2" href={nbHref(wb.slug, "claims", [], { sort: filters.sort })}>
            <X className="size-3" aria-hidden="true" /> Clear filters
          </a>
        )}
      </div>

      {rows.length === 0 ? (
        <Empty>No claims yet. A claim is added when a source supports a statement; ask the agent to work an open question, and its claims will appear here with their standing.</Empty>
      ) : shown.length === 0 ? (
        <Empty>No claim matches these filters. <a className="underline" href={nbHref(wb.slug, "claims")}>Show every claim</a>.</Empty>
      ) : (
        <>
          <div className="hidden md:block">
            <Table className="table-fixed">
              <caption className="sr-only">Claims, with their standing, how each was settled and the sources each rests on. Open a standing to read its reasons.</caption>
              <TableHeader>
                <TableRow>
                  <SortHead label="Claim" sortKey="id" sort={sort} onSort={onSort} />
                  <TableHead className="w-44" aria-sort={sort?.key === "standing" || sort?.key === "way" ? (sort.dir === "asc" ? "ascending" : "descending") : undefined}>
                    <span className="inline-flex gap-1.5">
                      <SortButton label="Standing" sortKey="standing" sort={sort} onSort={onSort} />
                      <span aria-hidden="true" className="text-muted-foreground">·</span>
                      <SortButton label="how settled" sortKey="way" sort={sort} onSort={onSort} />
                    </span>
                  </TableHead>
                  <SortHead label="Rests on" sortKey="sources" sort={sort} onSort={onSort} className="w-36 xl:w-48" />
                </TableRow>
              </TableHeader>
              <TableBody>
                {shown.map((row) => (
                  <ClaimRow key={row.claim.id} row={row} open={expanded.has(row.claim.id)} toggle={() => toggle(row.claim.id)} />
                ))}
              </TableBody>
            </Table>
          </div>
          <ul className="divide-y md:hidden" aria-label="Claims">
            {shown.map((row) => (
              <ClaimItem key={row.claim.id} row={row} open={expanded.has(row.claim.id)} toggle={() => toggle(row.claim.id)} />
            ))}
          </ul>
          {anyFilter && (
            <p className="text-xs text-muted-foreground tabular-nums">
              Showing {shown.length} of {rows.length} claims.
            </p>
          )}
        </>
      )}
    </div>
  );
}

/** A header sort button for a column that sorts two ways (the template's SortHead is one per cell). */
function SortButton({ label, sortKey, sort, onSort }: { label: string; sortKey: string; sort: SortState; onSort: (key: string) => void }) {
  const active = sort?.key === sortKey;
  return (
    <button type="button" onClick={() => onSort(sortKey)} className={cn("inline-flex items-center gap-1 rounded-sm font-medium whitespace-nowrap underline-offset-2 hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none", active ? "text-foreground" : "hover:text-foreground")}>
      {label}
      {active && <span aria-hidden="true" className="text-[9px] leading-none">{sort!.dir === "asc" ? "▲" : "▼"}</span>}
      {active && <span className="sr-only">, sorted {sort!.dir === "asc" ? "ascending" : "descending"}</span>}
    </button>
  );
}

/** The claim's id and words; opens it in the reader. */
function ClaimText({ claim }: { claim: Claim }) {
  const wb = useWorkbench()!;
  return (
    <button type="button" className="group text-left focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none" onClick={() => wb.open({ kind: "claim", id: claim.id })}>
      <span className="mr-1.5 font-mono text-[11px] text-muted-foreground">{claim.id}</span>
      <span className="group-hover:underline">{claim.text}</span>
      {claim.load_bearing && <span className="ml-1.5 text-[11px] whitespace-nowrap text-muted-foreground">· load-bearing</span>}
    </button>
  );
}

/** The standing, as the button that opens the row's reasons. */
function StandingToggle({ row, open, toggle, controls }: { row: Row; open: boolean; toggle: () => void; controls: string }) {
  return (
    <StandingTip view={row.view}>
      <button
        type="button"
        onClick={toggle}
        aria-expanded={open}
        aria-controls={controls}
        aria-label={`${standingSentence(row.view)} ${open ? "Hide" : "Show"} the reasons for ${row.claim.id}.`}
        className="inline-flex items-start gap-1 rounded-sm text-left text-xs focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
      >
        <ChevronRight className={cn("mt-0.5 size-3.5 shrink-0 text-muted-foreground transition-transform", open && "rotate-90")} aria-hidden="true" />
        <StandingLabel view={row.view} bare />
      </button>
    </StandingTip>
  );
}

function Details({ row }: { row: Row }) {
  const wb = useWorkbench()!;
  const c = row.claim;
  return (
    <div className="space-y-3 py-1">
      <StandingDetails view={row.view} />
      {
        <dl className="grid gap-1 text-sm sm:grid-cols-[8rem_1fr]">
          <dt className="text-muted-foreground">Added</dt>
          <dd className="inline-flex flex-wrap gap-x-1">
            {day(c.at)} by <By by={c.by} />
          </dd>
          {c.value && (
            <>
              <dt className="text-muted-foreground">Value</dt>
              <dd className="tabular-nums">
                {c.value} {c.unit}
              </dd>
            </>
          )}
          {c.notes && (
            <>
              <dt className="text-muted-foreground">Caveats</dt>
              <dd>
                <Prose text={c.notes} inline />
              </dd>
            </>
          )}
        </dl>
      }
      <Button size="xs" variant="outline" onClick={() => wb.open({ kind: "claim", id: c.id })}>
        Read {c.id} in full
      </Button>
    </div>
  );
}

const ClaimRow = React.memo(function ClaimRow({ row, open, toggle }: { row: Row; open: boolean; toggle: () => void }) {
  const id = `claim-details-${row.claim.id}`;
  return (
    <>
      <TableRow data-state={open ? "selected" : undefined} className="align-top">
        <TableCell className="py-2 align-top text-sm whitespace-normal">
          <ClaimText claim={row.claim} />
        </TableCell>
        <TableCell className="py-2 align-top whitespace-normal">
          <StandingToggle row={row} open={open} toggle={toggle} controls={id} />
          <Way settled={row.view.settled} className="mt-1 ml-[1.125rem] flex w-fit text-xs" />
        </TableCell>
        <TableCell className="py-2 align-top whitespace-normal">
          <Refs ids={row.claim.sources} none="No source cited" />
        </TableCell>
      </TableRow>
      {open && (
        <TableRow id={id} className="bg-muted/30 hover:bg-muted/30">
          <TableCell colSpan={3} className="px-4 py-2 whitespace-normal">
            <Details row={row} />
          </TableCell>
        </TableRow>
      )}
    </>
  );
});

const ClaimItem = React.memo(function ClaimItem({ row, open, toggle }: { row: Row; open: boolean; toggle: () => void }) {
  const id = `claim-item-details-${row.claim.id}`;
  return (
    <li className="space-y-1.5 py-3">
      <div className="text-sm">
        <ClaimText claim={row.claim} />
      </div>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
        <StandingToggle row={row} open={open} toggle={toggle} controls={id} />
        <Way settled={row.view.settled} />
      </div>
      <Refs ids={row.claim.sources} none="No source cited" />
      {open && (
        <div id={id} className="rounded-md bg-muted/30 px-3 py-2">
          <Details row={row} />
        </div>
      )}
    </li>
  );
});

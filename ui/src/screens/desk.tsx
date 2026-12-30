// The desk: every notebook on it as a filterable list (kind, status, last change, and the
// counts when the desk read carries them), and opening a new notebook from the question it
// will pursue. What needs a person across the desk comes later, with the standards' queue.
import { useEffect, useId, useMemo, useState } from "react";
import { Table, TableBody, TableCell, TableHeader, TableRow } from "@/components/ui/table";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Empty, ErrorBanner, Loading, Section, Small, SortHead, day } from "@/components/shell";
import { compareCells, type SortState } from "@/hooks/use-sortable";
import { href, type Route } from "@/lib/route";
import { command, useResource } from "@/lib/transport";
import type { Desk, NotebookRow } from "@/logic/types";
import { nbHref } from "@/workbench/routes";
import { DeskSearch } from "@/screens/desk/search";

const words = (value?: string) => (value ? value.replace(/-/g, " ") : "—");

/** "today", "3 days ago", or the date. */
function since(value?: string): string {
  if (!value) return "—";
  const then = new Date(/^\d{4}-\d{2}-\d{2}$/.test(value) ? `${value}T00:00:00` : value);
  if (Number.isNaN(then.getTime())) return value;
  const days = Math.floor((Date.now() - then.getTime()) / 86400000);
  if (days <= 0) return "today";
  if (days === 1) return "yesterday";
  if (days < 14) return `${days} days ago`;
  return day(value);
}

const COUNTS: [string, string][] = [
  ["claims", "claims"],
  ["sources", "sources"],
  ["questions", "questions"],
];

export function DeskScreen({ route }: { route: Route }) {
  const { data, error, loading, refetch } = useResource<Desk>("/api/desk");
  const p = route.params;
  const filters = { q: p.get("q") ?? "", kind: p.get("kind") ?? "", status: p.get("status") ?? "", sort: p.get("sort") ?? "" };
  const go = (change: Record<string, string | undefined>) => {
    location.hash = href("desk", [], { ...filters, ...change });
  };
  const [draft, setDraft] = useState(filters.q);
  useEffect(() => setDraft(filters.q), [filters.q]);
  useEffect(() => {
    if (draft === filters.q) return;
    const timer = window.setTimeout(() => go({ q: draft }), 250);
    return () => window.clearTimeout(timer);
  });

  const notebooks = data?.notebooks ?? [];
  const kinds = useMemo(() => [...new Set(notebooks.map((n) => n.kind).filter(Boolean))].sort() as string[], [notebooks]);
  const statuses = useMemo(() => [...new Set(notebooks.map((n) => n.status).filter(Boolean))].sort() as string[], [notebooks]);
  const withCounts = notebooks.some((n) => n.counts);
  const sort: SortState = filters.sort ? { key: filters.sort.replace(/^-/, ""), dir: filters.sort.startsWith("-") ? "desc" : "asc" } : null;
  const onSort = (key: string) => go({ sort: sort?.key !== key ? key : sort.dir === "asc" ? `-${key}` : undefined });
  const shown = useMemo(() => {
    const term = filters.q.trim().toLowerCase();
    const list = notebooks.filter(
      (n) => (!filters.kind || n.kind === filters.kind) && (!filters.status || n.status === filters.status) && (!term || n.title.toLowerCase().includes(term) || n.slug.includes(term)),
    );
    // Default: most recently changed first.
    const key = sort?.key ?? "updated";
    const sign = sort ? (sort.dir === "asc" ? 1 : -1) : -1;
    const value = (n: NotebookRow) => (key in (n.counts ?? {}) ? n.counts![key] : (n as Record<string, unknown>)[key]);
    return [...list].sort((a, b) => sign * compareCells(value(a), value(b)) || a.title.localeCompare(b.title));
  }, [notebooks, filters.q, filters.kind, filters.status, sort?.key, sort?.dir]);

  const [sampleBusy, setSampleBusy] = useState(false);
  const [sampleError, setSampleError] = useState("");
  const openSample = async () => {
    if (sampleBusy) return;
    setSampleBusy(true);
    setSampleError("");
    try {
      const created = await command("sample-notebook", {}, { invalidate: "/api/desk" });
      location.hash = nbHref(String(created.slug), "overview");
    } catch (reason) {
      setSampleError(reason instanceof Error ? reason.message : "Could not create the sample notebook.");
    } finally {
      setSampleBusy(false);
    }
  };

  if (!data) return loading ? <Loading what="the desk" /> : <ErrorBanner message={error} onRetry={refetch} />;
  const canOpen = (data.roles ?? data.person?.roles ?? []).length > 0;
  const anyFilter = filters.q || filters.kind || filters.status;

  return (
    <>
      <ErrorBanner message={error} onRetry={refetch} />
      <ErrorBanner message={sampleError} />
      <DeskSearch />
      {canOpen ? <OpenNotebook desk={data} /> : <Small>You can read the notebooks on this desk. To open one or change anything, ask an editor for a role.</Small>}
      <Section
        title="Notebooks"
        description={`${notebooks.length} on this desk. A notebook holds one inquiry: its questions, every source with a held copy, the claims those sources support, and what was ruled out.`}
        action={
          canOpen ? (
            <Button size="sm" variant="outline" disabled={sampleBusy} onClick={openSample}>
              {sampleBusy ? "Creating sample…" : "Try a sample notebook"}
            </Button>
          ) : undefined
        }
      >
        {notebooks.length === 0 ? (
          <Empty>
            There are no notebooks on this desk yet. Open one above with the question it will pursue, or{" "}
            {canOpen ? (
              <button type="button" className="underline" onClick={openSample} disabled={sampleBusy}>
                load a sample notebook
              </button>
            ) : (
              "ask an editor to open one"
            )}
            .
          </Empty>
        ) : (
          <div className="space-y-3">
            <div className="flex flex-wrap items-end gap-2">
              <label className="grid gap-1 text-xs text-muted-foreground">
                Search
                <Input className="h-8 w-56" type="search" value={draft} onChange={(event) => setDraft(event.target.value)} placeholder="Words in the title" />
              </label>
              <label className="grid gap-1 text-xs text-muted-foreground">
                Kind
                <NativeSelect size="sm" value={filters.kind} onChange={(event) => go({ kind: event.target.value || undefined })}>
                  <NativeSelectOption value="">All</NativeSelectOption>
                  {kinds.map((k) => (
                    <NativeSelectOption key={k} value={k}>
                      {words(k)}
                    </NativeSelectOption>
                  ))}
                </NativeSelect>
              </label>
              <label className="grid gap-1 text-xs text-muted-foreground">
                Status
                <NativeSelect size="sm" value={filters.status} onChange={(event) => go({ status: event.target.value || undefined })}>
                  <NativeSelectOption value="">All</NativeSelectOption>
                  {statuses.map((s) => (
                    <NativeSelectOption key={s} value={s}>
                      {s}
                    </NativeSelectOption>
                  ))}
                </NativeSelect>
              </label>
              {anyFilter && (
                <a className="inline-flex h-8 items-center text-xs underline underline-offset-2" href={href("desk")}>
                  Clear filters
                </a>
              )}
            </div>
            {shown.length === 0 ? (
              <Empty>No notebook matches these filters.</Empty>
            ) : (
              <>
                <div className="hidden md:block">
                  <Table className="table-fixed">
                    <TableHeader>
                      <TableRow>
                        <SortHead label="Notebook" sortKey="title" sort={sort} onSort={onSort} />
                        <SortHead label="Kind" sortKey="kind" sort={sort} onSort={onSort} className="w-40" />
                        <SortHead label="Status" sortKey="status" sort={sort} onSort={onSort} className="w-24" />
                        {withCounts && COUNTS.map(([key, label]) => <SortHead key={key} label={label} sortKey={key} sort={sort} onSort={onSort} className="w-20 text-right [&>button]:flex-row-reverse" />)}
                        <SortHead label="Last change" sortKey="updated" sort={sort} onSort={onSort} className="w-32" />
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {shown.map((n) => (
                        <TableRow key={n.slug}>
                          <TableCell className="py-2 whitespace-normal">
                            <a className="line-clamp-2 font-serif text-[15px] leading-snug hover:underline" href={nbHref(n.slug, "claims")} title={n.title}>
                              {n.title}
                            </a>
                          </TableCell>
                          <TableCell className="py-2 text-muted-foreground">{words(n.kind)}</TableCell>
                          <TableCell className="py-2">{n.status ?? "—"}</TableCell>
                          {withCounts && COUNTS.map(([key]) => <TableCell key={key} className="py-2 text-right tabular-nums">{n.counts?.[key] ?? "—"}</TableCell>)}
                          <TableCell className="py-2 text-muted-foreground tabular-nums" title={n.updated}>
                            {since(n.updated)}
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
                <ul className="divide-y md:hidden" aria-label="Notebooks">
                  {shown.map((n) => (
                    <li key={n.slug}>
                      <a href={nbHref(n.slug, "claims")} className="block py-2.5">
                        <span className="line-clamp-3 font-serif text-[15px] leading-snug">{n.title}</span>
                        <span className="mt-0.5 block text-xs text-muted-foreground">
                          {[words(n.kind), n.status, `changed ${since(n.updated)}`, ...(n.counts ? COUNTS.map(([key, label]) => `${n.counts![key] ?? "—"} ${label}`) : [])].filter(Boolean).join(" · ")}
                        </span>
                      </a>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </div>
        )}
      </Section>
      <Small>
        {data.flip || "flip version unknown"} · signed in as {data.person?.name ?? data.actor.replace(/^human:/, "")}
        {data.person && `, ${data.person.owner ? "the desk owner" : data.person.roles.length ? data.person.roles.join(" and ") : "reading only"}`}
      </Small>
    </>
  );
}

const TEMPLATES: { id: string; label: string; hint: string; placeholder: string; preferKinds: string[] }[] = [
  {
    id: "inquiry",
    label: "Quick inquiry",
    hint: "Answer one focused question from sources and claims.",
    placeholder: "e.g. How much did municipal water rates rise over the last five years, and why?",
    preferKinds: ["inquiry", "pursuit"],
  },
  {
    id: "memo",
    label: "Research memo",
    hint: "Synthesise documents and data into an evidence-backed brief.",
    placeholder: "e.g. What does the peer-reviewed evidence say about heat-pump performance below -15°C?",
    preferKinds: ["research", "synthesis", "pursuit"],
  },
  {
    id: "factcheck",
    label: "Fact-check",
    hint: "Test a specific public claim against primary records.",
    placeholder: "e.g. Did the new transit line cut average downtown commute times by 30%?",
    preferKinds: ["fact-check", "verification", "pursuit"],
  },
  {
    id: "investigation",
    label: "Investigative story",
    hint: "Full desk workflow from question through claims, outline and publication.",
    placeholder: "e.g. Did the city's lead-pipe replacement programme reach the neighbourhoods it promised?",
    preferKinds: ["pursuit", "investigation"],
  },
];

/** Open a notebook from the question it will pursue. The kind of work follows from the question unless chosen. */
function OpenNotebook({ desk }: { desk: Desk }) {
  const id = useId();
  const [title, setTitle] = useState("");
  const [kind, setKind] = useState("");
  const [templateId, setTemplateId] = useState<string>("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [why, setWhy] = useState("");
  const chosen = desk.kinds.find((k) => k.id === kind);
  const template = TEMPLATES.find((t) => t.id === templateId);
  const pickTemplate = (t: (typeof TEMPLATES)[number]) => {
    setTemplateId(t.id);
    const match = t.preferKinds.find((k) => desk.kinds.some((dk) => dk.id === k));
    if (match) setKind(match);
  };
  return (
    <Section title="Start an inquiry" description="Ask a question you want to answer with evidence. Pick a starting shape or let Stringer choose the kind of work from your question.">
      <div className="mb-3 flex flex-wrap gap-1.5" role="group" aria-label="Starting templates">
        {TEMPLATES.map((t) => {
          const active = templateId === t.id;
          return (
            <button
              key={t.id}
              type="button"
              onClick={() => pickTemplate(t)}
              className={`rounded-md border px-2.5 py-1 text-xs transition-colors ${active ? "border-foreground bg-foreground text-background" : "border-input bg-transparent text-foreground hover:bg-muted"}`}
              aria-pressed={active}
            >
              {t.label}
            </button>
          );
        })}
      </div>
      {template && <Small className="mb-2 block max-w-prose">{template.hint}</Small>}
      <form
        className="space-y-2"
        onSubmit={async (event) => {
          event.preventDefault();
          if (!title.trim() || busy) return;
          setBusy(true);
          setError("");
          setWhy("");
          try {
            const opened = await command("notebook-open", { title: title.trim(), question: title.trim(), ...(kind ? { kind } : {}) }, { invalidate: "/api/desk" });
            setWhy(String(opened.why ?? ""));
            location.hash = nbHref(String(opened.slug), "overview");
          } catch (reason) {
            setError(reason instanceof Error ? reason.message : "The notebook could not be opened.");
          } finally {
            setBusy(false);
          }
        }}
      >
        <label htmlFor={`${id}-q`} className="sr-only">
          The question this notebook pursues
        </label>
        <textarea
          id={`${id}-q`}
          rows={2}
          value={title}
          onChange={(event) => setTitle(event.target.value)}
          placeholder={template?.placeholder ?? "e.g. Did the city's lead-pipe replacement programme reach the neighbourhoods it promised?"}
          className="w-full resize-y rounded-md border border-input bg-transparent px-2.5 py-2 font-serif text-[15px] shadow-xs outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50"
        />
        <div className="flex flex-wrap items-end gap-2">
          <label className="grid gap-1 text-xs text-muted-foreground">
            Kind of work
            <NativeSelect size="sm" value={kind} onChange={(event) => setKind(event.target.value)}>
              <NativeSelectOption value="">Chosen from the question</NativeSelectOption>
              {desk.kinds.map((k) => (
                <NativeSelectOption key={k.id} value={k.id}>
                  {words(k.id)}
                </NativeSelectOption>
              ))}
            </NativeSelect>
          </label>
          <span className="flex-1" />
          <Button type="submit" size="sm" disabled={!title.trim() || busy}>
            {busy ? (kind ? "Opening…" : "Reading the question…") : "Open notebook"}
          </Button>
        </div>
        {chosen?.summary && <Small className="max-w-prose">{chosen.summary.replace(/\s+/g, " ")}</Small>}
        {why && <Small role="status">{why}</Small>}
        <ErrorBanner message={error} />
      </form>
    </Section>
  );
}

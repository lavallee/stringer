// People and organisations: who the sources name, built by the agent as it reads. Each entry
// rests on a passage that names them; entries that check are kept by default. A person's
// attention goes to what is theirs: two entries that may be one (merge or keep apart), a name
// recorded as both a person and an organisation, and anyone the sources show to be a private
// individual, a minor or a victim (first when they appear in something unfavourable).
//
// `#nb/<slug>/cast/<id>` opens one entry in a sheet: their own chronology, relationships with
// their sources, every passage that names them, the claims about them (an unfavourable one is
// flagged as a person's to rule on) and who they appear with. No network graph.
//
// Reads `GET /api/nb/{slug}/cast` and `/cast/{id}`. Commands: cast-build, cast-add, cast-edit,
// cast-set-aside, cast-merge, cast-split, relationship-add, relationship-remove.
import React, { useEffect, useMemo, useState } from "react";
import { Building2, Plus, User } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Empty, ErrorBanner, Kv, Loading, Small } from "@/components/shell";
import type { Route } from "@/lib/route";
import { cn } from "@/lib/utils";
import { useLive } from "@/logic/live";
import { useWorkbench } from "@/workbench/context";
import { By, Ref, Refs } from "@/workbench/evidence";
import { nbHref } from "@/workbench/routes";
import { builtLine, EXCEPTION_WORD, query, type Cast, type CastDetail, type CastEntryRow, type ExceptionItem } from "@/screens/chronology/model";
import { ActButton, BuiltLine, CastChip, LooseName, PassagePicker, PassageQuote, ReasonButton, SourcePassageLink } from "@/screens/chronology/parts";

type Run = (name: string, body: Record<string, unknown>) => Promise<unknown>;
const KIND_WORD = { person: "Person", organisation: "Organisation" } as const;
const SENSITIVITIES = ["public figure", "official", "private individual", "minor", "victim"];
const PROTECTED = new Set(["private individual", "minor", "victim"]);

export function CastScreen({ route }: { route: Route }) {
  const wb = useWorkbench()!;
  const live = wb.live;
  const p = route.params;
  const filters = { kind: p.get("kind") ?? "", q: p.get("q") ?? "" };
  const open = route.parts[2] ?? "";
  const link = (change: Partial<typeof filters>, id = "") => nbHref(wb.slug, "cast", id ? [id] : [], { ...filters, ...change });
  const go = (change: Partial<typeof filters>) => {
    location.hash = link(change);
  };
  const read = useLive<Cast>(`${live.base}/cast${query(filters)}`);
  const data = read.data;
  const rev = live.picture?.story?.cast?.rev;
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
  const run: Run = async (name, body) => {
    const out = await live.run(name, body, { invalidate: [`${live.base}/cast`, `${live.base}/chronology`] });
    read.refetch();
    return out;
  };
  const [building, setBuilding] = useState(false);
  const [buildError, setBuildError] = useState("");
  const [adding, setAdding] = useState<string | null>(null);

  if (!data) return read.error ? <ErrorBanner message={read.error} onRetry={read.refetch} /> : <Loading what="the people and organisations" />;
  const empty = data.built.entries === 0 && data.set_aside.length === 0;
  return (
    <div className="space-y-5">
      <BuiltLine
        line={builtLine(data.built, "cast")}
        last={data.built.last_build}
        busy={building}
        buildLabel={empty ? "Read the sources for people and organisations" : "Read the sources again"}
        onBuild={async () => {
          setBuilding(true);
          setBuildError("");
          try {
            await run("cast-build", {});
          } catch (reason) {
            setBuildError(reason instanceof Error ? reason.message : "The agent could not be started.");
          } finally {
            setBuilding(false);
          }
        }}
        empty={
          empty ? (
            <p className="max-w-prose text-sm text-muted-foreground">
              The agent has not read the sources for people and organisations yet. It records each one the sources name, with the passage that names them and their role in this story; you see only what needs you.
            </p>
          ) : undefined
        }
      />
      <ErrorBanner message={buildError} />
      <ErrorBanner message={read.error} onRetry={read.refetch} />

      {data.exceptions.items.length > 0 && <NeedsYou data={data} run={run} />}

      {!empty && (
        <div className="flex flex-wrap items-end gap-2">
          <label className="grid gap-1 text-xs text-muted-foreground">
            Search
            <Input className="h-8 w-52" type="search" value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="A name, an alias, a role" />
          </label>
          <nav aria-label="Kind" className="inline-flex h-8 items-center rounded-lg border p-0.5 text-xs">
            {[
              ["", `Everyone (${data.built.entries})`],
              ["person", `People (${data.built.people})`],
              ["organisation", `Organisations (${data.built.organisations})`],
            ].map(([key, label]) => (
              <a key={key} href={link({ kind: key })} aria-current={filters.kind === key ? "true" : undefined} className={cn("rounded-md px-2 py-1 text-muted-foreground hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none", filters.kind === key && "bg-muted font-medium text-foreground")}>
                {label}
              </a>
            ))}
          </nav>
          <Button size="sm" variant="outline" className="ml-auto h-8" onClick={() => setAdding((v) => (v === null ? "" : null))} aria-expanded={adding !== null}>
            <Plus className="size-3.5" aria-hidden="true" /> Add a person or organisation
          </Button>
        </div>
      )}
      {adding !== null && <AddEntry seed={adding} onDone={() => setAdding(null)} run={run} />}
      {empty && adding === null && (
        <Small>
          Or <button type="button" className="underline underline-offset-2" onClick={() => setAdding("")}>add one yourself</button>: a name, a line on their role, and a passage that names them.
        </Small>
      )}

      {!empty &&
        (data.entries.length === 0 ? (
          <Empty>
            Nobody matches. <a className="underline" href={nbHref(wb.slug, "cast")}>Show everyone</a>.
          </Empty>
        ) : (
          <>
            <div className="hidden md:block">
              <Table className="table-fixed">
                <caption className="sr-only">People and organisations the sources name, with their role in this story, how many events and claims they are in, and who they appear with. Open a name for the full sheet.</caption>
                <TableHeader>
                  <TableRow>
                    <TableHead className="w-[30%]">Name</TableHead>
                    <TableHead>Role in this story</TableHead>
                    <TableHead className="w-20 text-right">Events</TableHead>
                    <TableHead className="w-20 text-right">Claims</TableHead>
                    <TableHead className="w-[22%]">Appears with</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {data.entries.map((e) => (
                    <TableRow key={e.id} data-state={open === e.id ? "selected" : undefined} className="align-top">
                      <TableCell className="py-2 whitespace-normal">
                        <EntryName e={e} to={link({}, e.id)} />
                      </TableCell>
                      <TableCell className="py-2 text-sm whitespace-normal">{e.role || <span className="text-muted-foreground">Role not recorded</span>}</TableCell>
                      <TableCell className="py-2 text-right tabular-nums">{e.events}</TableCell>
                      <TableCell className="py-2 text-right tabular-nums">{e.claims}</TableCell>
                      <TableCell className="py-2 whitespace-normal">
                        <span className="flex flex-wrap gap-1">
                          {e.appears_with.map((id) => (
                            <CastChip key={id} id={id} name={data.lookup[id]?.name} kind={data.lookup[id]?.kind} />
                          ))}
                        </span>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
            <ul className="divide-y md:hidden" aria-label="People and organisations">
              {data.entries.map((e) => (
                <li key={e.id} className="space-y-1 py-2.5">
                  <EntryName e={e} to={link({}, e.id)} />
                  {e.role && <p className="text-sm">{e.role}</p>}
                  <p className="text-xs text-muted-foreground tabular-nums">
                    {e.events} event{e.events === 1 ? "" : "s"} · {e.claims} claim{e.claims === 1 ? "" : "s"}
                  </p>
                </li>
              ))}
            </ul>
          </>
        ))}

      {data.residue.names.length > 0 && (
        <section aria-labelledby="cast-residue" className="space-y-1.5">
          <h2 id="cast-residue" className="text-sm font-medium">
            Named in claims or events, not in the cast
          </h2>
          <ul className="space-y-1 text-sm">
            {data.residue.names.slice(0, 15).map((n) => (
              <li key={n.name} className="flex flex-wrap items-center gap-x-2 gap-y-1">
                <LooseName name={n.name} />
                <Refs ids={n.claims} none="" />
                {n.events.length > 0 && <span className="font-mono text-[11px] text-muted-foreground">{n.events.join(", ")}</span>}
                <button type="button" className="text-xs underline underline-offset-2" onClick={() => setAdding(n.name)}>
                  Add to the cast
                </button>
              </li>
            ))}
          </ul>
          {data.residue.names.length > 15 && <Small>And {data.residue.names.length - 15} more.</Small>}
        </section>
      )}

      {data.set_aside.length > 0 && (
        <details className="text-sm">
          <summary className="cursor-pointer text-muted-foreground">Set aside ({data.set_aside.length})</summary>
          <ul className="mt-2 space-y-1">
            {data.set_aside.map((e) => (
              <li key={e.id} className="flex flex-wrap items-baseline gap-x-2">
                <span className="font-mono text-[11px] text-muted-foreground line-through">{e.id}</span>
                {e.name}
                {e.ruled?.reason && <span className="text-xs text-muted-foreground">{e.ruled.reason}</span>}
                <ActButton label="Put it back" variant="ghost" onDo={() => run("cast-edit", { id: e.id, keep: true })} />
              </li>
            ))}
          </ul>
        </details>
      )}

      <EntrySheet id={open} close={link({})} run={run} />
    </div>
  );
}

function EntryName({ e, to }: { e: CastEntryRow; to: string }) {
  const Icon = e.kind === "organisation" ? Building2 : User;
  return (
    <span className="block min-w-0">
      <a href={to} className="inline-flex items-start gap-1.5 text-sm font-medium underline-offset-2 hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
        <Icon className="mt-0.5 size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
        <span className="sr-only">{KIND_WORD[e.kind]}: </span>
        {e.name}
      </a>
      <span className="ml-5 block text-xs text-muted-foreground">
        <span className="font-mono text-[11px]">{e.id}</span>
        {e.also_known_as.length > 0 && <> · also {e.also_known_as.join(", ")}</>}
        {e.sensitivity && <> · {PROTECTED.has(e.sensitivity) ? <span className="font-medium text-foreground">{e.sensitivity}</span> : e.sensitivity}</>}
        {e.status === "proposed" && <span className="font-medium text-foreground"> · waiting on you</span>}
      </span>
    </span>
  );
}

// --- what needs a person ------------------------------------------------------------------------

const GROUP_SAYS: Record<string, string> = {
  "adverse-private": "Someone the sources show to be a private individual, a minor or a victim appears in something unfavourable. Whether and how they are named is a person's call.",
  sensitive: "The sources show these to be private individuals, minors or victims. Whether and how each is named is a person's call; the agent's entries wait for it.",
  "kind-clash": "One name is recorded both as a person and as an organisation. Set aside the one that is the wrong kind.",
  merge: "These may be the same. Merging keeps every name and passage, and can be undone.",
};

function NeedsYou({ data, run }: { data: Cast; run: Run }) {
  const wb = useWorkbench()!;
  const { items, overflow } = data.exceptions;
  const name = (id: string) => data.lookup[id]?.name ?? id;
  const role = (id: string) => data.entries.find((e) => e.id === id)?.role;
  const groups = ["adverse-private", "sensitive", "kind-clash", "merge"].map((code) => [code, items.filter((i) => i.code === code)] as const).filter(([, list]) => list.length);
  return (
    <section aria-labelledby="cast-needs-you" className="space-y-3 rounded-md border px-3 py-2.5">
      <h2 id="cast-needs-you" className="text-sm font-medium">
        Needs you <span className="font-normal text-muted-foreground tabular-nums">({data.built.need_you})</span>
      </h2>
      {groups.map(([code, list]) => (
        <div key={code} className="space-y-1">
          <h3 className={cn("text-xs font-medium", code === "adverse-private" && "text-destructive")}>
            {EXCEPTION_WORD[code]} <span className="font-normal text-muted-foreground tabular-nums">({list.length})</span>
          </h3>
          <p className="max-w-prose text-xs text-muted-foreground">{GROUP_SAYS[code]}</p>
          <ul className="divide-y">
            {list.map((item: ExceptionItem) => (
              <li key={item.ids.join("-")} className="flex flex-wrap items-center gap-x-2 gap-y-1 py-1.5 text-sm">
                {item.code === "merge" ? (
                  <>
                    <CastChip id={item.ids[0]} name={name(item.ids[0])} kind={data.lookup[item.ids[0]]?.kind} />
                    <span className="text-xs text-muted-foreground">and</span>
                    <CastChip id={item.ids[1]} name={name(item.ids[1])} kind={data.lookup[item.ids[1]]?.kind} />
                    <span className="min-w-0 text-xs text-muted-foreground">{data.merges.find((m) => m.ids.join() === item.ids.join())?.why}</span>
                    <span className="ml-auto inline-flex flex-wrap gap-1.5">
                      <ActButton label="Merge" onDo={() => run("cast-merge", { ids: item.ids })} />
                      <ReasonButton label="Keep apart" placeholder="Why these are two" onDo={(reason) => run("cast-split", { id: item.ids[0], from: item.ids[1], reason })} variant="ghost" />
                    </span>
                  </>
                ) : item.code === "kind-clash" ? (
                  <>
                    {item.ids.map((id) => (
                      <CastChip key={id} id={id} name={`${name(id)} (${data.lookup[id]?.kind})`} kind={data.lookup[id]?.kind} />
                    ))}
                    <span className="ml-auto inline-flex flex-wrap gap-1.5">
                      {item.ids.map((id) => (
                        <ReasonButton key={id} label={`Set aside ${id}`} placeholder="Why this one is the wrong kind" onDo={(reason) => run("cast-set-aside", { id, reason })} variant="ghost" />
                      ))}
                    </span>
                  </>
                ) : (
                  <>
                    <CastChip id={item.ids[0]} name={name(item.ids[0])} kind={data.lookup[item.ids[0]]?.kind} />
                    <span className="min-w-0 flex-1 text-xs text-muted-foreground">{role(item.ids[0]) || "No role recorded"}</span>
                    <span className="inline-flex flex-wrap items-center gap-1.5">
                      <a className="text-xs underline underline-offset-2" href={nbHref(wb.slug, "cast", [item.ids[0]])}>
                        Read what the sources say
                      </a>
                      <ReasonButton label="Keep, named as recorded" confirm="Keep" placeholder="Why naming them is right here" onDo={(reason) => run("cast-edit", { id: item.ids[0], keep: true, reason })} />
                      <ReasonButton label="Set aside" placeholder="Why they stay out of the cast" onDo={(reason) => run("cast-set-aside", { id: item.ids[0], reason })} variant="ghost" />
                    </span>
                  </>
                )}
              </li>
            ))}
          </ul>
        </div>
      ))}
      {overflow > 0 && <Small>And {overflow} more, shown as each is settled.</Small>}
    </section>
  );
}

// --- one entry ------------------------------------------------------------------------------------

function EntrySheet({ id, close, run }: { id: string; close: string; run: Run }) {
  const wb = useWorkbench()!;
  const read = useLive<CastDetail>(id ? `${wb.live.base}/cast/${encodeURIComponent(id)}` : null, false);
  const d = read.data && read.data.entry.id ? read.data : null;
  const onClose = () => {
    location.hash = close;
  };
  return (
    <Sheet open={Boolean(id)} onOpenChange={(o) => !o && onClose()}>
      <SheetContent className="w-full gap-0 overflow-y-auto data-[side=right]:w-full data-[side=right]:sm:max-w-xl data-[side=right]:lg:max-w-2xl" aria-describedby={undefined}>
        {read.missing ? (
          <SheetHeader>
            <SheetTitle>Not in the cast</SheetTitle>
            <SheetDescription>{id.startsWith("RL") ? `Relationship ${id} could not be found in this notebook's cast.` : `${id} is not in this notebook's cast, or no longer is.`}</SheetDescription>
          </SheetHeader>
        ) : !d ? (
          <SheetHeader>
            <SheetTitle className="text-base">{id}</SheetTitle>
            <SheetDescription asChild>
              <div>
                <Loading what="the entry" />
              </div>
            </SheetDescription>
          </SheetHeader>
        ) : (
          <EntryBody d={d} relationship={id.startsWith("RL") ? id : undefined} run={async (n, b) => {
            const out = await run(n, b);
            read.refetch();
            return out;
          }} />
        )}
      </SheetContent>
    </Sheet>
  );
}

function EntryBody({ d, run, relationship }: { d: CastDetail; run: Run; relationship?: string }) {
  const e = d.entry;
  const [editing, setEditing] = useState(false);
  const [role, setRole] = useState(e.role);
  const [aka, setAka] = useState(e.also_known_as.join(", "));
  const [error, setError] = useState("");
  const name = (id: string) => d.lookup[id]?.name ?? id;
  const adverseClaims = d.claims.filter((c) => c.adverse !== "not-adverse" && !c.set_aside);
  const otherClaims = d.claims.filter((c) => c.adverse === "not-adverse" || c.set_aside);
  return (
    <>
      <SheetHeader className="gap-2 border-b pr-12">
        <SheetTitle className="text-lg leading-snug font-normal [overflow-wrap:anywhere]">
          <span className="mr-2 inline-block align-[2px] font-mono text-xs text-muted-foreground">{e.id}</span>
          {e.name}
        </SheetTitle>
        <SheetDescription asChild>
          <div className="space-y-1 text-xs text-muted-foreground">
            <p>
              {KIND_WORD[e.kind]}
              {e.also_known_as.length > 0 && <> · also {e.also_known_as.join(", ")}</>}
              {e.sensitivity && <> · the sources show: {e.sensitivity}</>}
            </p>
            <p>
              Recorded by <By by={e.by} />
              {e.status === "kept" && !e.ruled ? ", kept by default" : e.ruled ? <>, {e.ruled.status} by <By by={e.ruled.by} /></> : ", waiting on you"}
            </p>
          </div>
        </SheetDescription>
      </SheetHeader>
      <div className="space-y-5 px-4 py-4">
        {d.protected && (
          <p role="note" className="rounded-md border px-3 py-2 text-sm">
            <span className="font-medium">A {e.sensitivity}.</span> Whether and how they are named is a person's call, never the agent's.
            {d.adverse.some((a) => !a.seen) && <span className="text-destructive"> They appear in something unfavourable ({d.adverse.filter((a) => !a.seen).map((a) => a.event ?? a.claim).join(", ")}).</span>}
          </p>
        )}
        {editing ? (
          <form
            className="space-y-2"
            onSubmit={async (event) => {
              event.preventDefault();
              setError("");
              try {
                await run("cast-edit", { id: e.id, role, also_known_as: aka.split(",").map((s) => s.trim()).filter(Boolean) });
                setEditing(false);
              } catch (reason) {
                setError(reason instanceof Error ? reason.message : "That did not work.");
              }
            }}
          >
            <label className="grid gap-1 text-xs text-muted-foreground">
              Role in this story, one line
              <Input value={role} onChange={(ev) => setRole(ev.target.value)} className="h-8 text-sm" />
            </label>
            <label className="grid gap-1 text-xs text-muted-foreground">
              Also known as (commas between)
              <Input value={aka} onChange={(ev) => setAka(ev.target.value)} className="h-8 text-sm" />
            </label>
            <ErrorBanner message={error} />
            <div className="flex gap-1.5">
              <Button size="xs" type="submit">
                Save
              </Button>
              <Button size="xs" variant="ghost" type="button" onClick={() => setEditing(false)}>
                Cancel
              </Button>
            </div>
          </form>
        ) : (
          <section className="space-y-2">
            <p className="font-serif text-[15px]">{e.role || <span className="text-muted-foreground">No role recorded.</span>}</p>
            <div className="flex flex-wrap items-center gap-1.5">
              {e.status === "proposed" && (PROTECTED.has(e.sensitivity ?? "") ? <ReasonButton label="Keep, named as recorded" confirm="Keep" placeholder="Why naming them is right here" onDo={(reason) => run("cast-edit", { id: e.id, keep: true, reason })} /> : <ActButton label="Keep" variant="default" onDo={() => run("cast-edit", { id: e.id, keep: true })} />)}
              <Button size="xs" variant="outline" onClick={() => setEditing(true)}>
                Correct the role or names
              </Button>
              <label className="inline-flex items-center gap-1 text-xs text-muted-foreground">
                The sources show
                <NativeSelect size="sm" value={e.sensitivity ?? ""} onChange={(ev) => run("cast-edit", { id: e.id, sensitivity: ev.target.value || null }).catch((reason) => setError(reason instanceof Error ? reason.message : "That did not work."))}>
                  <NativeSelectOption value="">nothing to note</NativeSelectOption>
                  {SENSITIVITIES.map((s) => (
                    <NativeSelectOption key={s} value={s}>
                      {/^[aeiou]/.test(s) ? "an" : "a"} {s}
                    </NativeSelectOption>
                  ))}
                </NativeSelect>
              </label>
              <ReasonButton label="Set aside" placeholder="Why they leave the cast" onDo={(reason) => run("cast-set-aside", { id: e.id, reason })} />
              {e.merged_from && e.merged_from.length > 0 && <ActButton label={`Undo the merge of ${e.merged_from.join(", ")}`} variant="ghost" onDo={() => run("cast-split", { id: e.id })} />}
            </div>
            <ErrorBanner message={error} />
          </section>
        )}

        {d.merges.length > 0 && (
          <section className="space-y-1">
            <h3 className="text-sm font-medium">May be the same</h3>
            {d.merges.map((m) => {
              const other = m.ids.find((x) => x !== e.id)!;
              return (
                <div key={other} className="flex flex-wrap items-center gap-1.5 text-sm">
                  <CastChip id={other} name={name(other)} kind={d.lookup[other]?.kind} />
                  <span className="text-xs text-muted-foreground">{m.why}</span>
                  <ActButton label="Merge" onDo={() => run("cast-merge", { ids: [e.id, other] })} />
                  <ReasonButton label="Keep apart" placeholder="Why these are two" onDo={(reason) => run("cast-split", { id: e.id, from: other, reason })} variant="ghost" />
                </div>
              );
            })}
          </section>
        )}

        {adverseClaims.length > 0 && (
          <section className="space-y-1.5">
            <h3 className="text-sm font-medium">Claims that may be unfavourable to them</h3>
            <Small>An unfavourable claim about an identifiable person or organisation is always a person's to rule on, and they are put the finding before publication.</Small>
            <ul className="space-y-1 text-sm">
              {adverseClaims.map((c) => (
                <li key={c.claim} className="flex flex-wrap items-baseline gap-x-2">
                  <Ref id={c.claim} />
                  <span className="text-xs text-muted-foreground">{c.adverse === "adverse" ? "Reads as adverse" : "May be adverse"}: {c.why}</span>
                </li>
              ))}
            </ul>
          </section>
        )}

        <section className="space-y-1.5">
          <h3 className="text-sm font-medium">Their chronology</h3>
          {d.events.length === 0 ? (
            <Small>No event names them yet.</Small>
          ) : (
            <ol className="divide-y">
              {d.events.map((ev) => (
                <li key={ev.id} className="grid grid-cols-[7.5rem_minmax(0,1fr)] gap-x-2 py-1.5 text-sm">
                  <span className="text-muted-foreground tabular-nums">{ev.label}</span>
                  <span className="min-w-0">
                    {ev.what}{" "}
                    <span className="inline-flex flex-wrap gap-1 align-middle">
                      {ev.sources.map((s, i) => (
                        <SourcePassageLink key={i} sp={s} compact />
                      ))}
                    </span>
                    {ev.status === "proposed" && <span className="ml-1 text-xs font-medium">waiting on you</span>}
                  </span>
                </li>
              ))}
            </ol>
          )}
        </section>

        <section className="space-y-1.5">
          <h3 className="text-sm font-medium">Relationships</h3>
          {d.relationships.length === 0 ? (
            <Small>None recorded. The list of who they appear with below is where one starts.</Small>
          ) : (
            <ul className="space-y-1.5 text-sm">
              {d.relationships.map((r) => (
                <li key={r.id} className={cn("flex flex-wrap items-center gap-x-2 gap-y-1", r.id === relationship && "rounded-sm bg-accent/50 px-1")} aria-current={r.id === relationship || undefined}>
                  <CastChip id={r.from} name={name(r.from)} kind={d.lookup[r.from]?.kind} />
                  <span>{r.how}</span>
                  <CastChip id={r.to} name={name(r.to)} kind={d.lookup[r.to]?.kind} />
                  {r.sources.map((s, i) => (
                    <SourcePassageLink key={i} sp={s} />
                  ))}
                  <ReasonButton label="Remove" placeholder="Why it does not hold" onDo={(reason) => run("relationship-remove", { id: r.from, relationship: r.id, reason })} variant="ghost" />
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="space-y-1.5">
          <h3 className="text-sm font-medium">Appears with</h3>
          {d.appears_with.length === 0 ? (
            <Small>Nobody else is in their events or their passages yet.</Small>
          ) : (
            <ul className="space-y-1 text-sm">
              {d.appears_with.slice(0, 12).map((a) => (
                <li key={a.id} className="flex flex-wrap items-center gap-x-2">
                  <CastChip id={a.id} name={name(a.id)} kind={d.lookup[a.id]?.kind} />
                  <span className="text-xs text-muted-foreground">
                    {a.events.length > 0 && `in ${a.events.length} event${a.events.length === 1 ? "" : "s"} (${a.events.slice(0, 4).join(", ")})`}
                    {a.events.length > 0 && a.sources.length > 0 && "; "}
                    {a.sources.length > 0 && `named in the same passage of ${a.sources.join(", ")}`}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="space-y-1.5">
          <h3 className="text-sm font-medium">What the sources say of them</h3>
          <div className="space-y-2">
            {e.sources.map((s, i) => (
              <PassageQuote key={i} sp={s} />
            ))}
          </div>
          {d.mentions.length > 0 && (
            <details className="text-sm">
              <summary className="cursor-pointer text-muted-foreground">Every place the held copies name them ({d.mentions.length}{d.mentions.length >= 60 ? "+" : ""})</summary>
              <ul className="mt-2 space-y-1.5">
                {d.mentions.map((m, i) => (
                  <li key={i} className="flex items-start gap-2">
                    <SourcePassageLink sp={{ source: m.source, passage: `${m.before} ${m.name} ${m.after}`, extract: m.extract }} compact />
                    <span className="min-w-0 font-serif text-[13px] [overflow-wrap:anywhere]">
                      <span className="text-muted-foreground">…{m.before} </span>
                      <mark className="bg-muted text-foreground">{m.name}</mark>
                      <span className="text-muted-foreground"> {m.after}…</span>
                    </span>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </section>

        {otherClaims.length > 0 && (
          <section className="space-y-1">
            <h3 className="text-sm font-medium">Other claims about them</h3>
            <Refs ids={otherClaims.map((c) => c.claim)} />
          </section>
        )}

        <AddRelationship d={d} run={run} />
        <Kv rows={[["Recorded", e.at?.slice(0, 10)], ["Sources", <Refs ids={[...new Set(e.sources.map((s) => s.source))]} />]]} />
      </div>
    </>
  );
}

function AddRelationship({ d, run }: { d: CastDetail; run: Run }) {
  const [open, setOpen] = useState(false);
  const [to, setTo] = useState("");
  const [how, setHow] = useState("");
  const [picked, setPicked] = useState<{ source: string; passage: string } | null>(null);
  const [error, setError] = useState("");
  const others = useMemo(() => Object.entries(d.lookup).filter(([id]) => id !== d.entry.id).sort((a, b) => a[1].name.localeCompare(b[1].name)), [d]);
  if (!open)
    return (
      <Button size="xs" variant="outline" onClick={() => setOpen(true)}>
        <Plus className="size-3" aria-hidden="true" /> Add a relationship
      </Button>
    );
  return (
    <form
      className="space-y-2 rounded-md border px-3 py-2.5"
      aria-label="Add a relationship"
      onSubmit={async (event) => {
        event.preventDefault();
        setError("");
        if (!to || !how.trim() || !picked) return setError("Name who, how, and the passage that says so.");
        try {
          await run("relationship-add", { from: d.entry.id, to, how: how.trim(), source: picked.source, passage: picked.passage });
          setOpen(false);
        } catch (reason) {
          setError(reason instanceof Error ? reason.message : "That did not work.");
        }
      }}
    >
      <div className="flex flex-wrap items-end gap-2">
        <label className="grid min-w-40 flex-1 gap-1 text-xs text-muted-foreground">
          {d.entry.name} is…
          <Input value={how} onChange={(e) => setHow(e.target.value)} className="h-8 text-sm" placeholder="superintendent of" />
        </label>
        <label className="grid gap-1 text-xs text-muted-foreground">
          …of whom
          <NativeSelect size="sm" value={to} onChange={(e) => setTo(e.target.value)}>
            <NativeSelectOption value="">Choose</NativeSelectOption>
            {others.map(([id, o]) => (
              <NativeSelectOption key={id} value={id}>
                {o.name}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </label>
      </div>
      <PassagePicker value={picked} onChange={setPicked} seed={d.entry.name} sources={[...new Set(d.entry.sources.map((s) => s.source))]} />
      <ErrorBanner message={error} />
      <div className="flex gap-1.5">
        <Button size="xs" type="submit">
          Add
        </Button>
        <Button size="xs" type="button" variant="ghost" onClick={() => setOpen(false)}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

function AddEntry({ seed, onDone, run }: { seed: string; onDone: () => void; run: Run }) {
  const wb = useWorkbench()!;
  const [name, setName] = useState(seed);
  const [kind, setKind] = useState<"person" | "organisation">("organisation");
  const [role, setRole] = useState("");
  const [picked, setPicked] = useState<{ source: string; passage: string } | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <form
      className="space-y-3 rounded-md border px-3 py-3"
      aria-label="Add a person or organisation"
      onSubmit={async (event) => {
        event.preventDefault();
        setError("");
        if (!name.trim() || !picked) return setError("Give the name and pick a passage that names them.");
        setBusy(true);
        try {
          const out = (await run("cast-add", { kind, name: name.trim(), role: role.trim() || undefined, source: picked.source, passage: picked.passage })) as { entry?: { id: string } };
          onDone();
          if (out.entry?.id) location.hash = nbHref(wb.slug, "cast", [out.entry.id]);
        } catch (reason) {
          setError(reason instanceof Error ? reason.message : "That did not work.");
        } finally {
          setBusy(false);
        }
      }}
    >
      <div className="flex flex-wrap items-end gap-2">
        <label className="grid min-w-48 flex-1 gap-1 text-xs text-muted-foreground">
          Name, as the source writes it
          <Input autoFocus value={name} onChange={(e) => setName(e.target.value)} className="h-8 text-sm" />
        </label>
        <label className="grid gap-1 text-xs text-muted-foreground">
          Kind
          <NativeSelect size="sm" value={kind} onChange={(e) => setKind(e.target.value as "person" | "organisation")}>
            <NativeSelectOption value="organisation">Organisation</NativeSelectOption>
            <NativeSelectOption value="person">Person</NativeSelectOption>
          </NativeSelect>
        </label>
        <label className="grid min-w-64 flex-[2] gap-1 text-xs text-muted-foreground">
          Role in this story, one line
          <Input value={role} onChange={(e) => setRole(e.target.value)} className="h-8 text-sm" />
        </label>
      </div>
      <div className="space-y-1">
        <p className="text-xs text-muted-foreground">A passage that names them</p>
        <PassagePicker value={picked} onChange={setPicked} seed={name} />
      </div>
      <ErrorBanner message={error} />
      <div className="flex gap-2">
        <Button size="sm" type="submit" disabled={busy}>
          {busy ? "Adding…" : "Add"}
        </Button>
        <Button size="sm" type="button" variant="ghost" onClick={onDone}>
          Cancel
        </Button>
      </div>
      <Small>Adding by hand is for what the agent missed; to have it read the sources again, use the button at the top.</Small>
    </form>
  );
}

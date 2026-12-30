// The story map, no longer a whole-graph home. It opens on what is missing (ranked gaps, each
// with the reporting that would close it and a control to send the agent) and what can be built
// on (established claims and what uses them; established claims nothing uses yet; sources nothing
// cites), with a picker: choose a claim, question, reader question or beat to see the map around
// it (`#nb/<slug>/map/<id>`, the backend's two-step view). The whole map stays behind a control
// (`?whole=1`), capped per lane with "show all". Export as graph JSON or Mermaid.
//
// Reads: GET /api/nb/{slug}/map, /map?focus=<id>, /map/export?format=tg|mermaid.
import { useMemo, useState } from "react";
import { Bot, Download } from "lucide-react";
import { Button } from "@/components/ui/button";
import { NativeSelect, NativeSelectOptGroup, NativeSelectOption } from "@/components/ui/native-select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Empty, ErrorBanner, Loading, Small } from "@/components/shell";
import type { Route } from "@/lib/route";
import { STANDING_LABEL, standingOf } from "@/logic/standing";
import type { Claim } from "@/logic/types";
import { useWorkbench } from "@/workbench/context";
import { Mark, Prose, Ref } from "@/workbench/evidence";
import { nbHref } from "@/workbench/routes";
import { Part } from "@/screens/overview/parts";
import { useNotebookRead } from "@/screens/overview/reads";
import { useTalk } from "@/screens/look/parts";
import { Graph, MapKey } from "@/screens/map/graph";
import { focusable, type Gap, type StoryMap } from "@/screens/map/layout";

const GAPS_SHOWN = 6;
const CAP = 24;

/** An id on the map as a chip: flip's ids and the story's open as the workbench's chips; a beat or figure links here. */
function MapRef({ id, slug }: { id: string; slug: string }) {
  if (id.startsWith("fig:"))
    return (
      <a href={nbHref(slug, "look", ["figure"], { figure: id.slice(4) })} className="inline-flex h-5 items-center rounded-sm border px-1 font-mono text-[11px] hover:bg-accent">
        {id.slice(4)}
      </a>
    );
  if (id.includes("/"))
    return (
      <a href={nbHref(slug, "map", [id])} className="inline-flex h-5 items-center rounded-sm border px-1 font-mono text-[11px] hover:bg-accent" title={`Centre the map on beat ${id}`}>
        {id.replace("/", " ")}
      </a>
    );
  return <Ref id={id} />;
}

export function MapScreen({ route }: { route: Route }) {
  const wb = useWorkbench()!;
  const live = wb.live;
  const whole = useNotebookRead<StoryMap>(live, "/map");
  const focusId = route.parts[2] ?? "";
  const around = useNotebookRead<StoryMap>(live, focusId ? `/map?focus=${encodeURIComponent(focusId)}` : null);
  const showWhole = route.params.get("whole") === "1";
  const claims = useMemo(() => new Map((live.picture?.snapshot.claims ?? []).map((c) => [c.id, c] as [string, Claim])), [live.picture]);
  const m = whole.data;
  const centre = (id: string) => (location.hash = nbHref(wb.slug, "map", id ? [id] : []));

  if (!m) return whole.error ? <ErrorBanner message={whole.error} onRetry={whole.refetch} /> : <Loading what="the map" />;
  const tally = new Map<string, number>();
  for (const c of claims.values()) {
    const s = standingOf(c, live.assessments).standing;
    tally.set(s, (tally.get(s) ?? 0) + 1);
  }
  const groups = focusable(m.nodes);
  const c = m.counts;

  return (
    <div className="space-y-8">
      <ErrorBanner message={whole.error} onRetry={whole.refetch} />
      <div className="space-y-1">
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm tabular-nums">
          <span>
            {c.claims} claim{c.claims === 1 ? "" : "s"}
          </span>
          {(["established", "probable", "contested", "not established"] as const).map((s) =>
            tally.get(s) ? (
              <span key={s} className="inline-flex items-center gap-1.5 text-muted-foreground">
                <Mark standing={s} />
                {tally.get(s)} {STANDING_LABEL[s].toLowerCase()}
              </span>
            ) : null,
          )}
          <span className="text-muted-foreground">· {c.sources} sources</span>
          {c.readerQuestions > 0 && (
            <span className="text-muted-foreground">
              · {c.answered} of {c.readerQuestions} reader questions answered
            </span>
          )}
          {c.beats > 0 && (
            <span className="text-muted-foreground">
              · {c.ready} of {c.beats} beats ready
            </span>
          )}
        </p>
        {m.notes.map((n) => (
          <Small key={n}>{n}</Small>
        ))}
      </div>

      <Gaps gaps={m.gaps} slug={wb.slug} />

      <Part
        title="The map around one item"
        description="Choose a claim, question, reader question or beat to see what it rests on and what rests on it, two steps out."
        action={<Export slug={wb.slug} base={live.base} />}
      >
        <div className="flex flex-wrap items-end gap-2">
          <label className="grid min-w-0 flex-1 gap-1 text-xs text-muted-foreground sm:max-w-xl">
            Centre on
            <NativeSelect value={focusId} onChange={(e) => centre(e.target.value)}>
              <NativeSelectOption value="">Choose an item…</NativeSelectOption>
              {groups.map((g) => (
                <NativeSelectOptGroup key={g.kind} label={g.kind}>
                  {g.items.map((n) => (
                    <NativeSelectOption key={n.id} value={n.id}>
                      {n.id.replace("/", " ")}: {n.text.slice(0, 90)}
                      {n.text.length > 90 ? "…" : ""}
                    </NativeSelectOption>
                  ))}
                </NativeSelectOptGroup>
              ))}
            </NativeSelect>
          </label>
          <Button asChild size="sm" variant={showWhole ? "secondary" : "outline"}>
            <a href={nbHref(wb.slug, "map", focusId ? [focusId] : [], { whole: showWhole ? undefined : "1" })} aria-pressed={showWhole}>
              {showWhole ? "Hide the whole map" : `Show the whole map (${m.nodes.length} items)`}
            </a>
          </Button>
        </div>
        <MapKey />
        {focusId ? (
          around.missing ? (
            <Empty>Nothing on the map is called “{focusId}”. Choose another item above.</Empty>
          ) : around.error ? (
            <ErrorBanner message={around.error} onRetry={around.refetch} />
          ) : !around.data ? (
            <Loading what={`the map around ${focusId}`} />
          ) : (
            <>
              {around.data.focus && (
                <p className="text-sm">
                  Around <MapRef id={around.data.focus.id} slug={wb.slug} />: it rests on {around.data.focus.up} item{around.data.focus.up === 1 ? "" : "s"} and {around.data.focus.down} rest{around.data.focus.down === 1 ? "s" : ""} on it. Shown here: everything within {around.data.focus.steps} steps.
                </p>
              )}
              <Graph nodes={around.data.nodes} edges={around.data.edges} cap={200} claims={claims} focus={around.data.focus?.id} onCentre={centre} />
            </>
          )
        ) : !showWhole ? (
          <Small>Nothing chosen yet. The map is clearest around one item; the whole map is behind the control above.</Small>
        ) : null}
        {showWhole && (
          <div className="space-y-1 pt-2">
            <h3 className="text-sm font-semibold">The whole map</h3>
            {m.nodes.length ? <Graph nodes={m.nodes} edges={m.edges} cap={CAP} claims={claims} onCentre={centre} /> : <Empty>Nothing to map yet: no claims, questions or reader questions.</Empty>}
          </div>
        )}
      </Part>

      <BuiltOn m={m} slug={wb.slug} standingOfId={(id) => (claims.get(id) ? standingOf(claims.get(id)!, live.assessments).standing : null)} />
    </div>
  );
}

function Gaps({ gaps, slug }: { gaps: Gap[]; slug: string }) {
  const wb = useWorkbench()!;
  const [all, setAll] = useState(false);
  const { talk, said } = useTalk(wb.live);
  const [sent, setSent] = useState("");
  const shown = all ? gaps : gaps.slice(0, GAPS_SHOWN);
  const send = (g: Gap) => {
    setSent(g.key);
    talk(g.prompt, `Work the gap: ${g.text.slice(0, 80)}`);
  };
  return (
    <Part title="What is missing" count={gaps.length} description="Ranked by what blocks the story first; each says the reporting that would close it.">
      {gaps.length === 0 ? (
        <Empty>The map finds nothing missing. That is only as good as the records: reader questions and an outline give it more to check.</Empty>
      ) : (
        <>
          <div className="hidden md:block">
            <Table className="table-fixed">
              <TableHeader>
                <TableRow>
                  <TableHead className="w-8">#</TableHead>
                  <TableHead>What is missing</TableHead>
                  <TableHead className="w-48">Involves</TableHead>
                  <TableHead className="w-36">Would close it</TableHead>
                  <TableHead className="w-36">
                    <span className="sr-only">Act</span>
                  </TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {shown.map((g) => (
                  <TableRow key={g.key} className="align-top">
                    <TableCell className="py-2 text-muted-foreground tabular-nums">{g.rank}</TableCell>
                    <TableCell className="py-2 whitespace-normal">
                      <span className="block text-xs text-muted-foreground">{g.label}</span>
                      <Prose text={g.text} inline />
                    </TableCell>
                    <TableCell className="py-2 whitespace-normal">
                      <span className="flex flex-wrap gap-1">
                        {g.ids.slice(0, 8).map((id) => (
                          <MapRef key={id} id={id} slug={slug} />
                        ))}
                        {g.ids.length > 8 && <span className="text-xs text-muted-foreground">and {g.ids.length - 8} more</span>}
                      </span>
                    </TableCell>
                    <TableCell className="py-2 text-xs whitespace-normal">
                      {g.routeLabel ?? <span className="text-muted-foreground">Correct the record</span>}
                      {g.also?.length ? <span className="block text-muted-foreground">or {g.also.join(", ")}</span> : null}
                    </TableCell>
                    <TableCell className="py-2 text-right">
                      <Button size="xs" variant="outline" disabled={sent === g.key} onClick={() => send(g)}>
                        <Bot aria-hidden="true" /> {sent === g.key ? "Sent" : "Send the agent"}
                      </Button>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
          <ul className="divide-y md:hidden" aria-label="What is missing">
            {shown.map((g) => (
              <li key={g.key} className="space-y-1.5 py-2.5">
                <p className="text-xs text-muted-foreground">
                  {g.rank}. {g.label}
                </p>
                <div className="text-sm">
                  <Prose text={g.text} inline />
                </div>
                {g.routeLabel && <p className="text-xs text-muted-foreground">Would close it: {g.routeLabel}</p>}
                <Button size="xs" variant="outline" disabled={sent === g.key} onClick={() => send(g)}>
                  <Bot aria-hidden="true" /> {sent === g.key ? "Sent" : "Send the agent"}
                </Button>
              </li>
            ))}
          </ul>
          {said && (
            <p role="status" className="text-xs text-muted-foreground">
              {said}
            </p>
          )}
          {gaps.length > GAPS_SHOWN && (
            <Button size="xs" variant="ghost" onClick={() => setAll(!all)}>
              {all ? `Show the first ${GAPS_SHOWN}` : `Show all ${gaps.length}`}
            </Button>
          )}
        </>
      )}
    </Part>
  );
}

function BuiltOn({ m, slug, standingOfId }: { m: StoryMap; slug: string; standingOfId: (id: string) => string | null }) {
  // The map reads "established" from flip's status; the desk's standards may read it lower.
  const s = { ...m.standing, established: m.standing.established.filter((e) => (standingOfId(e.id) ?? "established") === "established") };
  const lower = m.standing.established.filter((e) => !s.established.includes(e));
  return (
    <Part title="What can be built on" count={s.established.length} description={lower.length ? undefined : s.summary}>
      {lower.length > 0 && (
        <p className="text-xs text-muted-foreground">
          flip records {lower.map((e) => e.id).join(", ")} as verified, but the desk's standards read {lower.length === 1 ? "it" : "them"} as {[...new Set(lower.map((e) => (standingOfId(e.id) ?? "").toString()))].join(" or ")}, so {lower.length === 1 ? "it is" : "they are"} not listed as something to build on.
        </p>
      )}
      {s.established.length === 0 ? (
        <Empty>No claim is established yet. A claim is established when a desk standard settles it or a person rules on it; the overview's queue says what is waiting.</Empty>
      ) : (
        <ul className="divide-y">
          {s.established.map((e) => (
            <li key={e.id} className="grid gap-x-3 gap-y-1 py-2 sm:grid-cols-[3.5rem_1fr]">
              <span>
                <Ref id={e.id} />
              </span>
              <span className="min-w-0 space-y-1">
                <span className="block font-serif text-[15px] leading-relaxed">{e.text}</span>
                <span className="flex flex-wrap items-center gap-1 text-xs text-muted-foreground">
                  {e.usedBy.length ? (
                    <>
                      Used by{" "}
                      {e.usedBy.map((id) => (
                        <MapRef key={id} id={id} slug={slug} />
                      ))}
                    </>
                  ) : (
                    "Nothing uses it yet."
                  )}
                  <a className="ml-2 underline underline-offset-2" href={nbHref(slug, "map", [e.id])}>
                    The map around it
                  </a>
                </span>
              </span>
            </li>
          ))}
        </ul>
      )}
      {s.unused.length > 0 && (
        <div className="space-y-1 pt-2">
          <h3 className="text-sm font-semibold">Established, but no reader question or beat uses it</h3>
          <Small>What the reporting found that nobody asked about is often the real story. Consider a reader question or a beat for each.</Small>
          <p className="flex flex-wrap gap-1">
            {s.unused.map((u) => (
              <Ref key={u.id} id={u.id} />
            ))}
          </p>
        </div>
      )}
      {s.uncited.length > 0 && (
        <div className="space-y-1 pt-2">
          <h3 className="text-sm font-semibold">Sources nothing cites</h3>
          <Small>Captured, but no claim or figure rests on them. “Noted” means a question's notes mention it.</Small>
          <p className="flex flex-wrap gap-1.5">
            {s.uncited.map((u) => (
              <span key={u.id} className="inline-flex items-center gap-1">
                <Ref id={u.id} />
                {u.noted && <span className="text-[11px] text-muted-foreground">noted</span>}
              </span>
            ))}
          </p>
        </div>
      )}
    </Part>
  );
}

function Export({ slug, base }: { slug: string; base: string }) {
  const [error, setError] = useState("");
  const get = async (format: "tg" | "mermaid") => {
    setError("");
    try {
      const res = await fetch(`${base}/map/export?format=${format}`, { credentials: "same-origin" });
      if (!res.ok) throw new Error(`The export failed (the server answered ${res.status}).`);
      const blob = new Blob([await res.text()], { type: format === "tg" ? "application/json" : "text/plain" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `${slug}-map.${format === "tg" ? "tg.json" : "mmd"}`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    } catch (e) {
      setError(e instanceof Error ? e.message : "The export failed.");
    }
  };
  return (
    <span className="flex flex-wrap items-center gap-1 text-xs text-muted-foreground">
      <Download className="size-3.5" aria-hidden="true" /> Export
      <Button size="xs" variant="ghost" onClick={() => get("tg")} title="Graph JSON with stable keys, so a re-export updates items in place">
        graph JSON
      </Button>
      <Button size="xs" variant="ghost" onClick={() => get("mermaid")}>
        Mermaid
      </Button>
      {error && (
        <span role="alert" className="text-destructive">
          {error}
        </span>
      )}
    </span>
  );
}


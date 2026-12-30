// Look at the data: exploring first, then showing.
//
//   Explore             #nb/<slug>/look?table=…            what is in a table, before there is a claim
//   Show for the story  #nb/<slug>/look/story?table=…&serve=C3   the ranked ways to show it for a claim
//   This figure         #nb/<slug>/look/figure?figure=…    the interactive explorer for a notebook figure
//
// Pick a table (a figure's rows, a table the notebook holds, a pinned dataset); kept charts are
// listed below and open in place (`kept=`). When the chart tool is not available the screen says
// what is missing and what still works ("This figure" and the kept charts need no chart tool).
//
// Reads: /figures/tables, /figures/kept/{id}, the figure's files through /page, the notebook
// picture (`story.figures.explorations`). Commands: figures-explore and figures-suggest (jobs),
// figures-log, figures-note, figures-question, figures-keep, figures-datawrapper.
import { useMemo } from "react";
import { NativeSelect, NativeSelectOptGroup, NativeSelectOption } from "@/components/ui/native-select";
import { ErrorBanner, Loading, Small, count } from "@/components/shell";
import { ViewSwitch, type ViewChoice } from "@/components/views";
import type { Route } from "@/lib/route";
import { useWorkbench } from "@/workbench/context";
import { nbHref } from "@/workbench/routes";
import { Part } from "@/screens/overview/parts";
import { useNotebookRead } from "@/screens/overview/reads";
import { Explore } from "@/screens/look/explore";
import { FigureView } from "@/screens/look/figure-view";
import { KeptList, KeptView } from "@/screens/look/kept";
import { KIND_WORD, type Seed, type Table, type Tables } from "@/screens/look/logic";
import { ShowForStory } from "@/screens/look/story";

const MODES: ViewChoice[] = [
  { key: "explore", label: "Explore", hint: "What is in a table, before there is a claim" },
  { key: "story", label: "Show for the story", hint: "The ranked ways to show a claim or a reader question" },
  { key: "figure", label: "This figure", hint: "The interactive explorer for a notebook figure" },
];

export function LookScreen({ route }: { route: Route }) {
  const wb = useWorkbench()!;
  const live = wb.live;
  const read = useNotebookRead<Tables>(live, "/figures/tables");
  const p = route.params;
  const t = read.data;
  const figures = useMemo(() => (t?.tables ?? []).filter((x) => x.kind === "figure"), [t]);
  const modes = MODES.filter((m) => m.key !== "figure" || figures.length > 0);
  const mode = modes.find((m) => m.key === route.parts[2]) ?? modes[0];
  const link = (m: string, change: Record<string, string | undefined> = {}) => {
    const keep = Object.fromEntries([...p.entries()].filter(([k]) => ["table", "kept", "serve", ...(m === "story" ? ["x", "y", "series", "from"] : [])].includes(k)));
    return nbHref(wb.slug, "look", m === "explore" ? [] : [m], { ...keep, ...change });
  };
  const go = (m: string, change: Record<string, string | undefined> = {}) => (location.hash = link(m, change));
  const opened = (live.picture?.story?.figures?.explorations?.views as number | undefined) ?? null;

  if (!t) return read.error ? <ErrorBanner message={read.error} onRetry={read.refetch} /> : <Loading what="the notebook's tables" />;
  const table: Table | undefined = t.tables.find((x) => x.id === p.get("table")) ?? t.tables[0];
  const figureId = (p.get("figure") ?? figures[0]?.id.replace(/^figure:/, "")) || "";
  const keptAt = p.get("kept") ?? "";
  const toStory = (s: Seed) => go("story", { table: s.table, x: s.x, y: s.y, series: s.series, from: s.view });
  const seed: Seed | null = table ? { table: table.id, x: p.get("x") ?? undefined, y: p.get("y") ?? undefined, series: p.get("series") ?? undefined, view: p.get("from") ?? undefined } : null;
  const groups = (["figure", "source", "pin"] as const).map((k) => [k, t.tables.filter((x) => x.kind === k)] as const).filter(([, list]) => list.length);

  return (
    <div className="space-y-6">
      <ErrorBanner message={read.error} onRetry={read.refetch} />
      <div className="flex flex-wrap items-end gap-x-4 gap-y-2">
        <ViewSwitch views={modes} view={mode} to={(k) => link(k)} onPick={() => {}} />
        {mode.key !== "figure" && t.tables.length > 0 && (
          <label className="grid w-full min-w-0 gap-1 text-xs text-muted-foreground sm:w-auto sm:max-w-xl sm:flex-1">
            The table
            <NativeSelect value={table?.id ?? ""} onChange={(e) => go(mode.key, { table: e.target.value, x: undefined, y: undefined, series: undefined, from: undefined })}>
              {groups.map(([kind, list]) => (
                <NativeSelectOptGroup key={kind} label={KIND_WORD[kind]}>
                  {list.map((x) => (
                    <NativeSelectOption key={x.id} value={x.id}>
                      {x.title.length > 80 ? x.title.slice(0, 79) + "…" : x.title} · {count(x.rows)} rows
                    </NativeSelectOption>
                  ))}
                </NativeSelectOptGroup>
              ))}
            </NativeSelect>
          </label>
        )}
        {mode.key === "figure" && figures.length > 1 && (
          <label className="grid gap-1 text-xs text-muted-foreground">
            The figure
            <NativeSelect value={figureId} onChange={(e) => (location.hash = nbHref(wb.slug, "look", ["figure"], { figure: e.target.value }))}>
              {figures.map((x) => (
                <NativeSelectOption key={x.id} value={x.id.replace(/^figure:/, "")}>
                  {x.title}
                </NativeSelectOption>
              ))}
            </NativeSelect>
          </label>
        )}
      </div>

      {!t.role.ready && mode.key !== "figure" && (
        <div role="note" className="max-w-prose space-y-1 rounded-md border border-dashed px-3 py-2 text-xs text-muted-foreground">
          <p>
            <span className="font-medium text-foreground">The chart tool is not available here.</span> {t.role.detail}
          </p>
          {t.role.fix && <p>To fix: {t.role.fix}.</p>}
          <p>What still works: {figures.length ? "“This figure” explores the notebook's figures, and " : ""}kept charts open below.</p>
        </div>
      )}

      {mode.key === "figure" ? (
        figureId ? <FigureView live={live} id={figureId} q={p} /> : <Small>This notebook has no figure in its explorer format.</Small>
      ) : !t.tables.length ? (
        <div className="max-w-prose space-y-2 rounded-md border border-dashed px-3 py-6 text-center text-xs text-muted-foreground">
          <p>The notebook holds no table yet: no figure, no tabular source, no pinned dataset.</p>
          <p>
            Ask the agent to capture the data a question needs, or <a className="underline" href={nbHref(wb.slug, "datasets")}>bring a dataset in</a>.
          </p>
        </div>
      ) : !table ? null : !t.role.ready ? null : mode.key === "explore" ? (
        <Explore key={table.id} live={live} table={table} hasExplore={t.explore} opened={opened} toStory={toStory} />
      ) : (
        <ShowForStory key={table.id} live={live} table={table} seed={seed} token={t.datawrapper.token} serve={p.get("serve") ?? ""} setServe={(id) => go("story", { serve: id || undefined })} onKept={(id) => go("story", { kept: id })} />
      )}

      {t.skipped.length > 0 && mode.key !== "figure" && (
        <details className="text-xs text-muted-foreground">
          <summary className="cursor-pointer hover:text-foreground">
            {t.skipped.length} held file{t.skipped.length === 1 ? " is" : "s are"} not offered as tables, and why
          </summary>
          <ul className="mt-1 space-y-0.5">
            {t.skipped.map((s, i) => (
              <li key={i}>
                <span className="font-mono">{s.what}</span>: {s.why}
              </li>
            ))}
          </ul>
        </details>
      )}

      <Part title="Kept charts" count={t.charts.length} description="Charts kept for the story, each with the claims it supports and the dataset caveats in force when it was kept.">
        <KeptList charts={t.charts} at={keptAt} open={(id) => (location.hash = link(mode.key, { kept: id || undefined }))} />
        {keptAt && <KeptView live={live} id={keptAt} />}
      </Part>
    </div>
  );
}

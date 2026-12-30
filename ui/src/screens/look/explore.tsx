// Explore: what is in a table, before there is a claim. A quiet line on how much has been
// compared; quick re-cuts (centre, split by, x, y, colour, filters) that redraw as a job while the
// last drawing stays in place; back and forward through what was looked at; the views as a
// contact sheet grouped by kind; and the field sheet. Any view opens large with the ways from
// seeing to reporting: ask the agent, note what you see on a question (a note, never a claim),
// make it a question, or carry it to "Show for the story".
import { useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeft, ArrowRight, Loader2, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Empty, ErrorBanner, Small } from "@/components/shell";
import { cn } from "@/lib/utils";
import type { Live } from "@/logic/notebook";
import { Ref } from "@/workbench/evidence";
import { DataNotes } from "@/screens/datasets/notes";
import { Field as FormField, TextArea, useAct } from "@/screens/forms/parts";
import { isJob, useJob } from "@/screens/look/job";
import {
  back,
  datasetOfTable,
  describeInput,
  forward,
  groupViews,
  honestyLine,
  inputKey,
  splitGroup,
  startHistory,
  statLine,
  step,
  toolNotes,
  viewPrompt,
  type ExploreAnswer,
  type ExploreInput,
  type Field,
  type History,
  type Seed,
  type Table,
  type View,
  type Where,
} from "@/screens/look/logic";
import { Spark, useTalk } from "@/screens/look/parts";

export function Explore({ live, table, hasExplore, opened, toStory }: { live: Live; table: Table; hasExplore: boolean; opened: number | null; toStory: (s: Seed) => void }) {
  const [history, setHistory] = useState<History>(startHistory);
  const input = history.steps[history.at];
  const key = inputKey(table.id, input);
  const [cache, setCache] = useState<Map<string, ExploreAnswer>>(() => new Map());
  const [shown, setShown] = useState<ExploreAnswer | null>(null);
  const [pending, setPending] = useState("");
  const [refused, setRefused] = useState("");
  const job = useJob<ExploreAnswer>(live);
  const [large, setLarge] = useState<{ view: View; key: string } | null>(null);

  useEffect(() => {
    setHistory(startHistory());
    setCache(new Map());
    setShown(null);
    setLarge(null);
  }, [table.id]);

  // Draw what the address asks for, unless it was drawn already in this visit.
  useEffect(() => {
    const hit = cache.get(key);
    if (hit) {
      setShown(hit);
      return;
    }
    if (pending === key) return;
    let on = true;
    setPending(key);
    setRefused("");
    live
      .run("figures-explore", { table: table.id, ...input, maxViews: input.maxViews || undefined })
      .then((out) => {
        if (on && isJob(out)) job.follow(out);
      })
      .catch((e) => on && (setRefused(e instanceof Error ? e.message : "The exploration could not start."), setPending("")));
    return () => {
      on = false;
    };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!pending) return;
    if (job.result) {
      setCache((c) => new Map(c).set(pending, job.result!));
      if (pending === key) setShown(job.result);
      setPending("");
    } else if (job.error) {
      setRefused(job.error);
      setPending("");
    }
  }, [job.result, job.error]); // eslint-disable-line react-hooks/exhaustive-deps

  const ex = shown?.explore;
  const fieldOf = useMemo(() => new Map((ex?.fields ?? []).map((f) => [f.name, f])), [ex]);
  const label = (name: string) => fieldOf.get(name)?.label ?? name;
  const go = (change: Partial<ExploreInput>) => {
    setHistory((h) => step(h, change));
    setLarge(null);
  };
  const columns = table.columns.map((c) => c.name);
  const drawing = Boolean(pending);
  const open = (view: View, runKey: string) => {
    setLarge({ view, key: runKey });
    live.run("figures-log", { key: runKey, view: view.id, act: "opened" }).catch(() => {});
  };
  const groups = ex ? groupViews(ex.views) : [];
  const undrawn = ex ? ex.views.filter((v) => !v.url) : [];
  const dataset = datasetOfTable(table);
  const byValues = (fieldOf.get(input.by)?.top ?? []).map((t) => t.value);
  const groupOf = (v: View) => (input.by ? splitGroup(v.id, byValues) : null);

  return (
    <div className="space-y-4">
      {ex && (
        <p className="max-w-prose text-xs text-muted-foreground" aria-live="polite">
          {honestyLine(ex, opened)}
          {ex.subset.where.length ? ` Rows limited to ${ex.subset.where.join(" and ")}.` : ""}
        </p>
      )}
      {dataset && <DataNotes ids={[dataset]} />}

      <div className="flex flex-wrap items-end gap-x-3 gap-y-2" role="group" aria-label="Re-cut the table">
        <span className="flex gap-1" role="group" aria-label="What you looked at">
          <Button size="sm" variant="outline" disabled={history.at === 0} onClick={() => (setHistory(back), setLarge(null))} aria-label="Back to the previous look">
            <ArrowLeft aria-hidden="true" />
            <span className="sr-only sm:not-sr-only">Back</span>
          </Button>
          <Button size="sm" variant="outline" disabled={history.at >= history.steps.length - 1} onClick={() => (setHistory(forward), setLarge(null))} aria-label="Forward to the next look">
            <span className="sr-only sm:not-sr-only">Forward</span>
            <ArrowRight aria-hidden="true" />
          </Button>
        </span>
        <Pick label="At the centre" value={input.focus} none="Nothing in particular" columns={columns} label_={label} set={(v) => go({ focus: v })} />
        <Pick label="Split by" value={input.by} columns={columns} label_={label} set={(v) => go({ by: v })} />
        <Pick label="Across (x)" value={input.x} columns={columns} label_={label} set={(v) => go({ x: v })} />
        <Pick label="Up (y)" value={input.y} columns={columns} label_={label} set={(v) => go({ y: v })} />
        <Pick label="Colour" value={input.series} columns={columns} label_={label} set={(v) => go({ series: v })} />
        <Filters where={input.where} fields={ex?.fields ?? []} columns={columns} label_={label} set={(where) => go({ where })} />
      </div>
      <p className="flex min-h-5 items-center gap-1.5 text-xs text-muted-foreground" aria-live="polite">
        {drawing ? (
          <>
            <Loader2 className="size-3.5 animate-spin" aria-hidden="true" /> Drawing {describeInput(input, label)}…{shown ? " The last drawing stays until it is ready." : ""}
          </>
        ) : (
          <>
            Looking at {describeInput(input, label)}
            {history.steps.length > 1 ? ` · step ${history.at + 1} of ${history.steps.length}` : ""}
          </>
        )}
      </p>
      <ErrorBanner message={refused} />

      {!ex ? (
        !refused && <Small>Reading the table and choosing what to draw…</Small>
      ) : (
        <div className={cn("space-y-6 transition-opacity", drawing && "opacity-60")}>
          {shown?.pair && shown.pair.explore.views.length > 0 && <Sheet title="The pair you picked" what="Drawn as you chose the columns." views={shown.pair.explore.views} pick={(v) => open(v, shown.pair!.key)} />}
          {groups.map((g) => (
            <Sheet key={g.kind} title={g.title} what={g.what} views={g.views} groupOf={groupOf} pick={(v) => open(v, shown!.key)} />
          ))}
          {!ex.views.length && <Empty>No views were drawn for this selection. Choose other columns above, or clear the filters.</Empty>}
          {undrawn.length > 0 && (
            <p className="text-xs text-muted-foreground">
              {undrawn.length} more view{undrawn.length === 1 ? " was" : "s were"} found but not drawn ({undrawn.slice(0, 4).map((v) => v.title).join("; ")}
              {undrawn.length > 4 ? "…" : ""}).{" "}
              {hasExplore && input.maxViews < 60 && (
                <Button size="xs" variant="outline" onClick={() => go({ maxViews: 60 })}>
                  Draw them
                </Button>
              )}
            </p>
          )}
          {toolNotes(ex.notes).length > 0 && (
            <details className="text-xs text-muted-foreground">
              <summary className="cursor-pointer hover:text-foreground">What the chart tool says about these views</summary>
              <ul className="mt-1 list-disc space-y-0.5 pl-4">
                {toolNotes(ex.notes).map((n, i) => (
                  <li key={i}>{n}</li>
                ))}
              </ul>
            </details>
          )}
          <FieldSheet fields={ex.fields} focus={input.focus} centre={(name) => go({ focus: name === input.focus ? "" : name })} />
        </div>
      )}
      <Large live={live} group={large ? groupOf(large.view) : null} large={large} table={table} input={input} hasExplore={hasExplore && large?.key === shown?.key} close={() => setLarge(null)} toStory={toStory} />
    </div>
  );
}

function Pick({ label, value, none = "—", columns, label_, set }: { label: string; value: string; none?: string; columns: string[]; label_: (n: string) => string; set: (v: string) => void }) {
  return (
    <label className="grid gap-1 text-xs text-muted-foreground">
      {label}
      <NativeSelect size="sm" className="max-w-[11rem]" value={value} onChange={(e) => set(e.target.value)}>
        <NativeSelectOption value="">{none}</NativeSelectOption>
        {columns.map((c) => {
          const l = label_(c);
          return (
            <NativeSelectOption key={c} value={c}>
              {l.length > 32 ? `${l.slice(0, 31)}…` : l}
            </NativeSelectOption>
          );
        })}
      </NativeSelect>
    </label>
  );
}

function Filters({ where, fields, columns, label_, set }: { where: Where[]; fields: Field[]; columns: string[]; label_: (n: string) => string; set: (w: Where[]) => void }) {
  const [column, setColumn] = useState("");
  const [value, setValue] = useState("");
  const f = fields.find((x) => x.name === column);
  return (
    <div className="grid gap-1 text-xs text-muted-foreground">
      <span>Only rows where</span>
      <span className="flex flex-wrap items-center gap-1">
        {where.map((w, i) => (
          <Button key={i} size="xs" variant="secondary" title="Remove this filter" onClick={() => set(where.filter((_, k) => k !== i))} aria-label={`Remove the filter ${label_(w.column)} = ${w.value}`}>
            {label_(w.column)} = {w.value} <X aria-hidden="true" />
          </Button>
        ))}
        <NativeSelect size="sm" aria-label="Filter on the field" className="max-w-[9rem]" value={column} onChange={(e) => (setColumn(e.target.value), setValue(""))}>
          <NativeSelectOption value="">field…</NativeSelectOption>
          {columns.map((c) => (
            <NativeSelectOption key={c} value={c}>
              {label_(c)}
            </NativeSelectOption>
          ))}
        </NativeSelect>
        {column &&
          (f?.top.length ? (
            <NativeSelect size="sm" aria-label="Filter value" className="max-w-[11rem]" value={value} onChange={(e) => setValue(e.target.value)}>
              <NativeSelectOption value="">value…</NativeSelectOption>
              {f.top.map((t) => (
                <NativeSelectOption key={t.value} value={t.value}>
                  {t.value} ({t.n})
                </NativeSelectOption>
              ))}
            </NativeSelect>
          ) : (
            <Input aria-label="Filter value" className="h-7 w-32 text-xs" value={value} onChange={(e) => setValue(e.target.value)} />
          ))}
        {column && value && (
          <Button size="xs" variant="outline" onClick={() => (set([...where, { column, value }]), setColumn(""), setValue(""))}>
            Add
          </Button>
        )}
      </span>
    </div>
  );
}

function Sheet({ title, what, views, pick, groupOf = () => null }: { title: string; what: string; views: View[]; pick: (v: View) => void; groupOf?: (v: View) => string | null }) {
  return (
    <section aria-label={title} className="space-y-2">
      <h3 className="flex flex-wrap items-baseline gap-x-2 text-sm font-semibold">
        {title}
        <span className="text-xs font-normal text-muted-foreground">
          {views.length} · {what}
        </span>
      </h3>
      <div className="grid gap-3" style={{ gridTemplateColumns: "repeat(auto-fill,minmax(min(100%,300px),1fr))" }}>
        {views.map((v) => (
          <button
            key={v.id}
            type="button"
            className="group flex flex-col gap-1 rounded-md border p-2 text-left hover:border-foreground/40 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
            onClick={() => pick(v)}
            aria-label={`Open ${groupOf(v) ? groupOf(v) + ": " : ""}${v.title} large. ${statLine(v)}`}
          >
            {v.url ? <img src={v.url} alt="" loading="lazy" className="h-64 w-full rounded-sm bg-white object-contain" /> : <span className="grid h-40 place-items-center text-xs text-muted-foreground">Not drawn</span>}
            <span className="text-sm font-medium group-hover:underline">
              {groupOf(v) && <span className="block text-xs font-normal text-muted-foreground">{groupOf(v)}</span>}
              {v.title}
            </span>
            <span className="line-clamp-2 text-xs">{v.what}</span>
            <span className="text-xs text-muted-foreground tabular-nums">{statLine(v)}</span>
            {v.caution && <span className="text-xs text-muted-foreground italic">{v.caution}</span>}
          </button>
        ))}
      </div>
    </section>
  );
}

function FieldSheet({ fields, focus, centre }: { fields: Field[]; focus: string; centre: (name: string) => void }) {
  if (!fields.length) return null;
  return (
    <section aria-label="The fields" className="space-y-2">
      <h3 className="flex flex-wrap items-baseline gap-x-2 text-sm font-semibold">
        The fields <span className="text-xs font-normal text-muted-foreground">{fields.length} · choose one to put it at the centre of the views</span>
      </h3>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[46rem] text-left text-xs">
          <thead className="text-muted-foreground">
            <tr className="border-b">
              <th className="py-1 pr-2 font-medium">Field</th>
              <th className="py-1 pr-2 font-medium">Role</th>
              <th className="py-1 pr-2 font-medium">Spread</th>
              <th className="py-1 pr-2 text-right font-medium">n</th>
              <th className="py-1 pr-2 text-right font-medium">Missing</th>
              <th className="py-1 pr-2 text-right font-medium">Suppressed</th>
              <th className="py-1 pr-2 font-medium">Range, or most common</th>
              <th className="py-1 font-medium">Oddities</th>
            </tr>
          </thead>
          <tbody>
            {fields.map((f) => (
              <tr key={f.name} className={cn("border-b align-top last:border-0", focus === f.name && "bg-muted/50")}>
                <td className="py-1.5 pr-2">
                  <button type="button" className="text-left underline-offset-2 hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none" aria-pressed={focus === f.name} onClick={() => centre(f.name)}>
                    <span className="font-medium">{f.label}</span>
                    {focus === f.name && <span className="ml-1 text-muted-foreground">(at the centre)</span>}
                  </button>
                  {f.unit && <span className="text-muted-foreground"> ({f.unit})</span>}
                  {f.description && <span className="block text-muted-foreground">{f.description}</span>}
                </td>
                <td className="py-1.5 pr-2">{f.role}</td>
                <td className="py-1.5 pr-2">
                  <Spark f={f} />
                </td>
                <td className="py-1.5 pr-2 text-right tabular-nums">{f.n?.toLocaleString("en-US") ?? "—"}</td>
                <td className={cn("py-1.5 pr-2 text-right tabular-nums", f.missing ? "font-medium text-foreground" : "text-muted-foreground")}>{f.missing.toLocaleString("en-US")}</td>
                <td className={cn("py-1.5 pr-2 text-right tabular-nums", f.states ? "font-medium text-foreground" : "text-muted-foreground")}>{f.states.toLocaleString("en-US")}</td>
                <td className="py-1.5 pr-2">
                  {f.summary && f.summary.min !== null
                    ? `${fmtShort(f.summary.min)} to ${fmtShort(f.summary.max)}, median ${fmtShort(f.summary.median)}`
                    : f.top.slice(0, 3).map((t) => `${t.value} (${t.n})`).join(", ") || "—"}
                  {f.distinct !== null && !f.summary ? <span className="text-muted-foreground"> · {f.distinct.toLocaleString("en-US")} distinct</span> : null}
                </td>
                <td className="py-1.5">{f.oddities.join("; ") || <span className="text-muted-foreground">—</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

const fmtShort = (n: number | null) => (n === null ? "—" : Math.abs(n) >= 1000 ? Math.round(n).toLocaleString("en-US") : Number(n.toPrecision(3)).toLocaleString("en-US"));

/** One view, large, with the ways from seeing to reporting. */
function Large({ live, group, large, table, input, hasExplore, close, toStory }: { live: Live; group: string | null; large: { view: View; key: string } | null; table: Table; input: ExploreInput; hasExplore: boolean; close: () => void; toStory: (s: Seed) => void }) {
  const view = large?.view;
  const runKey = large?.key ?? "";
  // With the explore command, the view is redrawn on its own at a larger size (`view`).
  const big = useJob<ExploreAnswer>(live);
  const started = useRef("");
  useEffect(() => {
    if (!view || !hasExplore || started.current === runKey + view.id) return;
    started.current = runKey + view.id;
    live
      .run("figures-explore", { table: table.id, ...input, x: "", y: "", series: "", view: view.id })
      .then((out) => isJob(out) && big.follow(out))
      .catch(() => {});
  }, [view, runKey]); // eslint-disable-line react-hooks/exhaustive-deps
  const bigUrl = view ? big.result?.explore.views.find((v) => v.id === view.id)?.url : null;
  const [doing, setDoing] = useState<"" | "note" | "question">("");
  const [text, setText] = useState("");
  const questions = (live.picture?.snapshot.questions ?? []).filter((q) => q.status === "open");
  const [question, setQuestion] = useState("");
  const [said, setSaid] = useState("");
  const act = useAct();
  const { talk, said: talked, clear } = useTalk(live);
  useEffect(() => {
    setDoing("");
    setText("");
    setSaid("");
    clear();
  }, [view?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const log = (what: string) => live.run("figures-log", { key: runKey, view: view!.id, act: what }).catch(() => {});
  const submit = () =>
    act.run(doing, async () => {
      if (doing === "note") {
        const q = question || questions[0]?.id;
        await live.run("figures-note", { key: runKey, view: view!.id, question: q, text });
        setSaid(`Noted on ${q}, with this view cited and how it was found. It is a lead, not a claim.`);
      } else {
        await live.run("figures-question", { key: runKey, view: view!.id, text });
        setSaid("Added as a question in the notebook, with this view cited.");
      }
      setDoing("");
      setText("");
    });
  return (
    <Dialog open={Boolean(view)} onOpenChange={(o) => !o && close()}>
      <DialogContent className="max-h-[92vh] overflow-y-auto sm:max-w-4xl">
        {view && (
          <>
            <DialogHeader>
              <DialogTitle className="text-base">{group ? `${group}: ` : ""}{view.title}</DialogTitle>
              <DialogDescription className="text-sm text-foreground">{view.what}</DialogDescription>
            </DialogHeader>
            <p className="text-xs text-muted-foreground tabular-nums">
              {statLine(view)}
              {describeInput(input) !== "the whole table" ? ` · ${describeInput(input)}` : ""}
            </p>
            {view.caution && <p className="text-sm text-muted-foreground italic">{view.caution}</p>}
            {bigUrl || view.url ? <img src={(bigUrl || view.url)!} alt={`${view.title}. ${view.what}`} className="max-h-[60vh] w-full rounded-sm bg-white object-contain" /> : <Small>This view was not drawn.</Small>}
            {hasExplore && big.running && <Small>Redrawing it larger…</Small>}
            <div className="flex flex-wrap gap-2">
              <Button
                size="sm"
                variant="outline"
                onClick={() => {
                  talk(viewPrompt(table, view, input), `About the view “${view.title}”`);
                  log("asked");
                }}
              >
                Ask the agent about this
              </Button>
              <Button size="sm" variant="outline" aria-expanded={doing === "note"} onClick={() => setDoing(doing === "note" ? "" : "note")}>
                Note what I see
              </Button>
              <Button size="sm" variant="outline" aria-expanded={doing === "question"} onClick={() => setDoing(doing === "question" ? "" : "question")}>
                Make this a question
              </Button>
              <Button
                size="sm"
                variant="outline"
                onClick={() => {
                  log("show");
                  toStory({ table: table.id, ...view.show_args, view: view.id });
                }}
              >
                Show this for the story
              </Button>
            </div>
            {doing === "note" &&
              (!questions.length ? (
                <Small>The notebook has no open question to note this on. Make it a question instead.</Small>
              ) : (
                <div className="grid max-w-prose gap-2">
                  <FormField label="On the question">
                    {(p) => (
                      <NativeSelect size="sm" {...p} value={question || questions[0].id} onChange={(e) => setQuestion(e.target.value)}>
                        {questions.map((q) => (
                          <NativeSelectOption key={q.id} value={q.id}>
                            {q.id}: {q.text.slice(0, 90)}
                            {q.text.length > 90 ? "…" : ""}
                          </NativeSelectOption>
                        ))}
                      </NativeSelect>
                    )}
                  </FormField>
                  <FormField label="What you see, in a sentence" hint="Recorded as a note on the question with this view cited and how it was found. It is a lead until it is checked, never a claim.">
                    {(p) => <TextArea {...p} value={text} onChange={(e) => setText(e.target.value)} />}
                  </FormField>
                  <Button size="sm" className="justify-self-start" disabled={!text.trim() || Boolean(act.busy)} onClick={submit}>
                    {act.busy ? "Recording…" : "Record the note"}
                  </Button>
                </div>
              ))}
            {doing === "question" && (
              <div className="grid max-w-prose gap-2">
                <FormField label="The question this raises">{(p) => <Input {...p} value={text} onChange={(e) => setText(e.target.value)} />}</FormField>
                <Button size="sm" className="justify-self-start" disabled={!text.trim() || Boolean(act.busy)} onClick={submit}>
                  {act.busy ? "Adding…" : "Add the question"}
                </Button>
              </div>
            )}
            <ErrorBanner message={act.error} />
            {(said || talked) && (
              <p role="status" className="text-sm">
                {said || talked} {said.startsWith("Noted on") && <Ref id={said.slice(9, said.indexOf(","))} />}
              </p>
            )}
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}

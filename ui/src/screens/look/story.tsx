// Show for the story: for a claim or a reader question, the ranked ways to show a table, best
// first, drawn from its rows, each with what it shows well, what it hides and the mistakes it
// invites, and its honesty notes with whether a fix was applied. A sentence or a table is an
// option like any chart, not a refusal. A person keeps one as a figure (it records the claims it
// supports and the dataset caveats in force), downloads it, or sends it to the chart service
// (confirmed by name; a dry run when the server has no token, said plainly).
import { useEffect, useState } from "react";
import { Download, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOptGroup, NativeSelectOption } from "@/components/ui/native-select";
import { ConfirmDialog, ErrorBanner, Small } from "@/components/shell";
import type { Live } from "@/logic/notebook";
import { Ref } from "@/workbench/evidence";
import { DataNotes } from "@/screens/datasets/notes";
import { Field, useAct } from "@/screens/forms/parts";
import { isJob, useJob } from "@/screens/look/job";
import { datasetOfTable, orderOptions, type Option, type Seed, type ShowRun, type Table } from "@/screens/look/logic";
import { CsvTable, HonestyNotes, Qualities, Words } from "@/screens/look/parts";

type ReaderQuestion = { id: string; text: string; withdrawn?: unknown };
type Dw = { sent: boolean; dry_run: boolean; message: string; form: string | null; type: string | null; why: string | null; requests: { method: string; path: string; content_type: string; body: string }[]; edit_url?: string; public_url?: string; url?: string };

/** The chart service the server can send to, by name. */
const SERVICE = "Datawrapper";

export function ShowForStory({ live, table, seed, token, serve, setServe, onKept }: { live: Live; table: Table; seed: Seed | null; token: boolean; serve: string; setServe: (id: string) => void; onKept: (id: string) => void }) {
  const claims = live.picture?.snapshot.claims ?? [];
  const audiences = (live.picture?.story?.audiences?.audiences ?? []) as { questions?: ReaderQuestion[] }[];
  const rqs = audiences.flatMap((a) => (a.questions ?? []).filter((q) => !q.withdrawn));
  const [own, setOwn] = useState("");
  const [cols, setCols] = useState({ x: seed?.x ?? "", y: seed?.y ?? "", series: seed?.series ?? "" });
  useEffect(() => setCols({ x: seed?.x ?? "", y: seed?.y ?? "", series: seed?.series ?? "" }), [seed?.x, seed?.y, seed?.series, table.id]);
  const job = useJob<ShowRun>(live, "figures-suggest");
  const [refused, setRefused] = useState("");
  const said = serve.startsWith("RQ") ? (rqs.find((q) => q.id === serve)?.text ?? "") : serve.startsWith("C") ? (claims.find((c) => c.id === serve)?.text ?? "") : own;
  const run = job.result;
  const ask = (top?: number) => {
    setRefused("");
    live
      .run("figures-suggest", { table: table.id, for: said, ...cols, ...(top ? { top } : {}) })
      .then((out) => (isJob(out) ? job.follow(out) : setRefused("The chart tool did not start.")))
      .catch((e) => setRefused(e instanceof Error ? e.message : "The chart tool could not start."));
  };
  const { best, rest } = run ? orderOptions(run) : { best: null, rest: [] };
  const names = table.columns.map((c) => c.name);
  const dataset = datasetOfTable(table);
  const colPick = (k: "x" | "y" | "series", label: string) => (
    <label className="grid gap-1 text-xs text-muted-foreground">
      {label}
      <NativeSelect size="sm" value={cols[k]} onChange={(e) => setCols({ ...cols, [k]: e.target.value })}>
        <NativeSelectOption value="">The tool chooses</NativeSelectOption>
        {names.map((n) => (
          <NativeSelectOption key={n} value={n}>
            {n}
          </NativeSelectOption>
        ))}
      </NativeSelect>
    </label>
  );
  const props = { live, table, run: run!, said, serve, token, onKept, draw: (rank: number) => ask(Math.max(rank, run?.input.top ?? 3)) };

  return (
    <div className="space-y-4">
      <div className="grid max-w-3xl gap-3">
        <Field label="What should the figure show?">
          {(p) => (
            <NativeSelect {...p} value={serve} onChange={(e) => setServe(e.target.value)}>
              <NativeSelectOption value="">In my own words</NativeSelectOption>
              {claims.length > 0 && (
                <NativeSelectOptGroup label="A claim">
                  {claims.map((c) => (
                    <NativeSelectOption key={c.id} value={c.id}>
                      {c.id}: {c.text.slice(0, 100)}
                      {c.text.length > 100 ? "…" : ""}
                    </NativeSelectOption>
                  ))}
                </NativeSelectOptGroup>
              )}
              {rqs.length > 0 && (
                <NativeSelectOptGroup label="A reader question">
                  {rqs.map((q) => (
                    <NativeSelectOption key={q.id} value={q.id}>
                      {q.id}: {q.text.slice(0, 100)}
                    </NativeSelectOption>
                  ))}
                </NativeSelectOptGroup>
              )}
            </NativeSelect>
          )}
        </Field>
        {serve ? (
          <p className="text-sm">
            {serve.startsWith("C") ? <Ref id={serve} /> : <span className="font-mono text-xs">{serve}</span>} <span className="font-serif text-[15px]">{said}</span>
          </p>
        ) : (
          <Input aria-label="What the figure should show, in your words" placeholder="For example: visits is higher where traffic exposure is higher" value={own} onChange={(e) => setOwn(e.target.value)} />
        )}
        <details open={Boolean(cols.x || cols.y || cols.series)}>
          <summary className="cursor-pointer text-xs text-muted-foreground hover:text-foreground">Choose the columns (optional)</summary>
          <div className="mt-2 grid gap-3 sm:grid-cols-3">
            {colPick("x", "Across (x)")}
            {colPick("y", "Up (y)")}
            {colPick("series", "Colour or series")}
          </div>
        </details>
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" disabled={job.running} onClick={() => ask()}>
            {job.running ? "Working out how…" : "Show me how"}
          </Button>
          {job.running && <Loader2 className="size-4 animate-spin text-muted-foreground" aria-hidden="true" />}
          {seed?.view && <span className="text-xs text-muted-foreground">Carried from the view {seed.view}.</span>}
        </div>
      </div>
      {dataset && <DataNotes ids={[dataset]} />}
      <ErrorBanner message={refused || job.error} />
      {run && best && (
        <div className="space-y-4">
          <p className="text-xs text-muted-foreground">
            {run.spec.options.length} ways to show {run.table.title}
            {run.spec.claim ? ` for “${run.spec.claim.slice(0, 140)}”` : ""}, best first.
          </p>
          <OptionView o={best} best {...props} />
          {rest.length > 0 && (
            <section aria-label="The other ways, in order" className="space-y-1.5">
              <h3 className="text-sm font-semibold">The other ways, in order</h3>
              <ol className="divide-y rounded-md border">
                {rest.map((o) => (
                  <li key={o.rank} className="px-3 py-2">
                    {o.drawable ? (
                      <details>
                        <summary className="cursor-pointer text-sm">
                          <span className="font-medium">
                            {o.rank}. {o.title}
                            {o.variant ? ` (${o.variant})` : ""}
                          </span>{" "}
                          <span className="text-muted-foreground">{o.reason}</span>
                        </summary>
                        <div className="pt-2">
                          <OptionView o={o} {...props} />
                        </div>
                      </details>
                    ) : (
                      <p className="text-sm">
                        <span className="font-medium">
                          {o.rank}. {o.title}
                        </span>{" "}
                        <span className="text-muted-foreground">{o.reason}</span>
                        <span className="block text-xs text-muted-foreground">Cannot be drawn from this table: it needs {o.needs ?? "something the table does not have"}.</span>
                      </p>
                    )}
                  </li>
                ))}
              </ol>
            </section>
          )}
        </div>
      )}
      {!run && !job.running && <Small>Choose what the figure should show and ask; the chart tool ranks the ways to show this table and draws them from its rows.</Small>}
    </div>
  );
}

/** What figures-keep answers: the figure, and whether its drawing carries the title it was kept under. */
type Kept = { id: string; title: string; title_in_chart?: { in_chart: "yours" | "tool's"; tool_title: string; why?: string } };

function OptionView({ o, best = false, live, table, run, said, serve, token, onKept, draw }: { o: Option; best?: boolean; live: Live; table: Table; run: ShowRun; said: string; serve: string; token: boolean; onKept: (id: string) => void; draw: (rank: number) => void }) {
  const [keeping, setKeeping] = useState(false);
  const [picked, setPicked] = useState<string[]>(/^C\d+$/.test(serve) ? [serve] : []);
  const [title, setTitle] = useState(o.words?.title && o.words.title.length < 120 ? o.words.title : "");
  const [kept, setKept] = useState<Kept | null>(null);
  const [confirm, setConfirm] = useState(false);
  const [dw, setDw] = useState<Dw | null>(null);
  const act = useAct();
  const claims = live.picture?.snapshot.claims ?? [];
  const keep = () =>
    act.run("keep", async () => {
      const r = (await live.run("figures-keep", { key: run.key, rank: o.rank, claims: picked, title, serves: { claim: /^C\d+$/.test(serve) ? serve : null, reader_question: serve.startsWith("RQ") ? serve : null } })) as Kept;
      setKept(r);
      setKeeping(false);
      onKept(r.id);
    });
  const send = async () => {
    setDw((await live.run("figures-datawrapper", { table: table.id, for: said, x: run.input.x, y: run.input.y, series: run.input.series, confirm: true })) as unknown as Dw);
  };
  return (
    <article aria-label={`Option ${o.rank}: ${o.title}`} className={best ? "space-y-3 rounded-md border p-3 sm:p-4" : "space-y-3"}>
      {best && (
        <div className="space-y-0.5">
          <h3 className="text-base font-medium">
            <span className="text-xs font-normal text-muted-foreground">Best fit · </span>
            {o.title}
            {o.variant ? ` (${o.variant})` : ""}
          </h3>
          <p className="text-sm">{o.reason}</p>
        </div>
      )}
      {o.urls.svg && <img src={o.urls.svg} alt={[o.words?.title, o.words?.subtitle].filter(Boolean).join(". ") || o.title} className="w-full max-w-[860px] rounded-sm bg-white" />}
      {o.text && <blockquote className="max-w-prose rounded-md bg-muted/50 px-3 py-2 font-serif text-lg leading-relaxed">{o.text}</blockquote>}
      {o.urls.csv && <CsvTable url={o.urls.csv} />}
      {!o.rendered && o.drawable && (
        <p className="text-sm">
          Not drawn yet.{" "}
          <Button size="xs" variant="outline" onClick={() => draw(o.rank)}>
            Draw this
          </Button>
        </p>
      )}
      {!o.urls.svg && <Words words={o.words} />}
      <Qualities shows={o.shows} hides={o.hides} mistakes={o.mistakes} />
      {o.rendered && <HonestyNotes notes={o.notes} />}
      {o.rendered && (
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant={keeping ? "secondary" : "default"} aria-expanded={keeping} onClick={() => setKeeping(!keeping)}>
            Keep as a figure
          </Button>
          {o.urls.svg && (
            <Button asChild size="sm" variant="outline">
              <a href={`${o.urls.svg}?download=1`}>
                <Download aria-hidden="true" /> Download SVG
              </a>
            </Button>
          )}
          {o.datawrapper?.type ? (
            <Button size="sm" variant="outline" onClick={() => setConfirm(true)}>
              {token ? `Send to ${SERVICE}…` : `See what ${SERVICE} would get…`}
            </Button>
          ) : (
            <span className="text-xs text-muted-foreground">
              {SERVICE}: {o.datawrapper?.why || "no matching chart type"}
            </span>
          )}
        </div>
      )}
      {keeping && (
        <div className="grid max-w-3xl gap-2 rounded-md border px-3 py-3">
          <Field label="Title">{(p) => <Input {...p} value={title} onChange={(e) => setTitle(e.target.value)} placeholder={o.words?.title || o.title} />}</Field>
          <fieldset className="space-y-1">
            <legend className="text-xs font-medium">Which claims does it support?</legend>
            {!claims.length && <Small>The notebook has no claims yet. It can be kept without one.</Small>}
            <div className="max-h-48 space-y-0.5 overflow-y-auto">
              {claims.map((c) => (
                <label key={c.id} className="flex items-baseline gap-2 py-0.5 text-sm">
                  <input type="checkbox" className="size-3.5 accent-foreground" checked={picked.includes(c.id)} onChange={(e) => setPicked(e.target.checked ? [...picked, c.id] : picked.filter((x) => x !== c.id))} />
                  <span>
                    <span className="font-mono text-[11px] text-muted-foreground">{c.id}</span> {c.text.slice(0, 160)}
                  </span>
                </label>
              ))}
            </div>
          </fieldset>
          {run.table.dataset?.id && (
            <>
              <p className="text-xs text-muted-foreground">These caveats are recorded with the figure:</p>
              <DataNotes ids={[run.table.dataset.id]} />
            </>
          )}
          <ErrorBanner message={act.error} />
          <Button size="sm" className="justify-self-start" disabled={Boolean(act.busy)} onClick={keep}>
            {act.busy ? "Keeping…" : "Keep it"}
          </Button>
        </div>
      )}
      {kept && (
        <p role="status" className="text-sm">
          Kept as the figure “{kept.title}” (<span className="font-mono text-xs">{kept.id}</span>). It is listed under kept charts below, on the map and in the package.
          {kept.title_in_chart?.in_chart === "yours" && " The chart was drawn again so it carries this title."}
          {kept.title_in_chart?.in_chart === "tool's" && (
            <span className="mt-1 block text-xs text-muted-foreground">
              The drawing itself still reads “{kept.title_in_chart.tool_title}”. {kept.title_in_chart.why}
            </span>
          )}
        </p>
      )}
      {dw && (
        <div role="status" className="space-y-1 rounded-md border px-3 py-2 text-sm">
          <p className="font-medium">{dw.message}</p>
          <p>
            It builds {dw.form ?? "no chart"}
            {dw.type ? ` as ${SERVICE}’s ${dw.type}` : ""}
            {dw.form && dw.form !== o.form ? ` (not ${o.title}: ${SERVICE} gets the first chart form the tool can send; choose columns to change it)` : ""}.
          </p>
          {(dw.edit_url || dw.url) && (
            <p>
              <a className="underline" href={dw.edit_url || dw.url} target="_blank" rel="noreferrer noopener">
                Open it on {SERVICE}
              </a>
            </p>
          )}
          {dw.requests.length > 0 && (
            <details>
              <summary className="cursor-pointer text-xs text-muted-foreground">
                The {dw.requests.length} request{dw.requests.length === 1 ? "" : "s"} {dw.sent ? "it made" : "it would make"}
              </summary>
              {dw.requests.map((q, i) => (
                <div key={i} className="mt-1">
                  <code className="text-xs">
                    {q.method} {q.path}
                  </code>
                  <pre className="max-h-48 overflow-auto rounded-md bg-muted p-2 text-[11px] whitespace-pre-wrap">{q.body}</pre>
                </div>
              ))}
            </details>
          )}
        </div>
      )}
      <ConfirmDialog
        open={confirm}
        onOpenChange={setConfirm}
        title={token ? `Send this to ${SERVICE}?` : `See what would be sent to ${SERVICE}`}
        consequence={
          token ? (
            <>
              This creates a draft chart in the desk's {SERVICE} account, an outside service, with this table's rows ({run.table.rows.toLocaleString("en-US")}). {SERVICE} builds the first chart form it can for these columns.
            </>
          ) : (
            <>This server has no {SERVICE} token, so nothing will be sent. This is a dry run: you will see the exact requests it would make.</>
          )
        }
        confirmLabel={token ? `Send to ${SERVICE}` : "Show the requests"}
        onConfirm={send}
      />
    </article>
  );
}


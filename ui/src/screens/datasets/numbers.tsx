// Numbers: every claim that states a number, and whether a recorded derivation recomputes it.
// The agent drafts derivations (a job), or drops them in story/proposals/derivations.jsonl as it
// works; each is run against the data, and the ones that reproduce their number are kept as the
// agent's by the number standard (shown as the agent's, with "withdraw"). What does not reproduce
// is the exception, kept in the notebook's record: stated and recomputed side by side. A person can
// record one by hand; it is run first, and only a derivation that reproduces is saved.
import { Fragment, useEffect, useMemo, useState } from "react";
import { isJob, stepOf, useJob } from "@/screens/look/job";
import { Bot, Check, CircleX, Ruler } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Empty, ErrorBanner, Small } from "@/components/shell";
import { cn } from "@/lib/utils";
import type { Live } from "@/logic/notebook";
import { By, Ref } from "@/workbench/evidence";
import { useAct } from "@/screens/forms/parts";
import { DataNotes } from "@/screens/datasets/notes";
import {
  argWord,
  argsFor,
  datasetOf,
  describeSpec,
  excludedWords,
  handOfDerivation,
  lastDraftWords,
  openExceptions,
  opWord,
  shown,
  tallyNumbers,
  unrecorded,
  viaWords,
  type DataPicture,
  type DerivationException,
  type DraftAnswer,
  type NumberRow,
  type Spec,
  type Tried,
} from "@/screens/datasets/logic";

export function Numbers({ live, pic, canWrite }: { live: Live; pic: DataPicture; canWrite: boolean }) {
  const rows = pic.numbers;
  const tally = tallyNumbers(rows);
  const [open, setOpen] = useState<string | null>(null);
  const act = useAct();
  // Drafting is a job (the agent may take two minutes); its outcome and exceptions are kept in
  // the notebook's record, so they are here after a reload and for everyone.
  const job = useJob<DraftAnswer>(live, "derivation-draft");
  const canCompute = pic.figures.length > 0 || pic.datasets.length > 0;
  const askAgent = () =>
    act.run("draft", async () => {
      const out = await live.run("derivation-draft", {});
      if (isJob(out)) job.follow(out);
      else throw new Error("The draft did not start. Try again.");
    });
  const exceptions = openExceptions(pic);
  const busy = Boolean(act.busy) || job.running;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <p className="text-sm tabular-nums" aria-live="polite">
          {tally.claims === 0 ? (
            "No claim states a number."
          ) : (
            <>
              {tally.claims} claim{tally.claims === 1 ? "" : "s"} state a number · {tally.recorded} recomputed
              {tally.recorded > 0 && (
                <span className="text-muted-foreground">
                  {" "}
                  ({[tally.byAgent && `${tally.byAgent} the agent's`, tally.byPerson && `${tally.byPerson} a person's`].filter(Boolean).join(", ") || "recorded"})
                </span>
              )}{" "}
              · {tally.missing} not yet
            </>
          )}
        </p>
        <span className="flex-1" />
        {canWrite && tally.missing > 0 && (
          <Button size="sm" variant="outline" disabled={busy || !canCompute} onClick={askAgent} title={canCompute ? "The agent proposes how each number is computed; each is run, and those that reproduce are kept" : "There is nothing to compute from: no figure and no pinned dataset"}>
            <Bot aria-hidden="true" /> {busy ? (stepOf(job.job) === "running" ? "Running the agent's derivations…" : "The agent is drafting… (up to two minutes)") : "Draft with the agent"}
          </Button>
        )}
      </div>
      <ErrorBanner message={act.error || job.error} />
      {(pic.last_draft || exceptions.length > 0) && <DraftOutcome live={live} pic={pic} exceptions={exceptions} canWrite={canWrite} />}
      {rows.length === 0 ? (
        <Empty>No claim states a number yet. When one does, it appears here with how it is computed from a figure or a pinned dataset, so the published piece can recompute it.</Empty>
      ) : (
        <>
          <div className="hidden md:block">
            <Table className="table-fixed">
              <caption className="sr-only">Claims that state a number, and the derivation that recomputes each, with whose it is.</caption>
              <TableHeader>
                <TableRow>
                  <TableHead>Claim</TableHead>
                  <TableHead className="w-32">States</TableHead>
                  <TableHead className="w-[42%]">How it is recomputed</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((r) => (
                  <Fragment key={r.id}>
                    <TableRow className="align-top">
                      <TableCell className="py-2 whitespace-normal">
                        <Ref id={r.id} /> <span className="line-clamp-3 text-sm" title={r.text}>{r.text}</span>
                      </TableCell>
                      <TableCell className="py-2 text-xs whitespace-normal tabular-nums">
                        <Stated r={r} />
                      </TableCell>
                      <TableCell className="py-2 whitespace-normal">
                        <Derivations r={r} live={live} canWrite={canWrite} open={open === r.id} toggle={() => setOpen(open === r.id ? null : r.id)} canCompute={canCompute} />
                      </TableCell>
                    </TableRow>
                    {open === r.id && (
                      <TableRow className="bg-muted/30 hover:bg-muted/30">
                        <TableCell colSpan={3} className="px-4 py-3 whitespace-normal">
                          <RecordForm r={r} pic={pic} live={live} done={() => setOpen(null)} />
                        </TableCell>
                      </TableRow>
                    )}
                  </Fragment>
                ))}
              </TableBody>
            </Table>
          </div>
          <ul className="divide-y md:hidden" aria-label="Claims that state a number">
            {rows.map((r) => (
              <li key={r.id} className="space-y-1.5 py-3">
                <p className="text-sm">
                  <Ref id={r.id} /> {r.text}
                </p>
                <p className="text-xs tabular-nums">
                  <span className="text-muted-foreground">States </span>
                  <Stated r={r} />
                </p>
                <Derivations r={r} live={live} canWrite={canWrite} open={open === r.id} toggle={() => setOpen(open === r.id ? null : r.id)} canCompute={canCompute} />
                {open === r.id && (
                  <div className="rounded-md bg-muted/30 px-3 py-2">
                    <RecordForm r={r} pic={pic} live={live} done={() => setOpen(null)} />
                  </div>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

/** The derivation the agent tried for an exception, in words. */
function triedOf(x: DerivationException): string {
  return x.spec?.op && x.spec.from ? `The ${describeSpec(x.spec as Spec)}` : "—";
}

function Stated({ r }: { r: NumberRow }) {
  return (
    <>
      {r.numbers.map((n) => n.text).join(", ")}
      {r.unit ? ` ${r.unit}` : ""}
      {r.value ? <span className="block font-sans text-muted-foreground">its recorded value</span> : null}
    </>
  );
}

function DraftOutcome({ live, pic, exceptions, canWrite }: { live: Live; pic: DataPicture; exceptions: DerivationException[]; canWrite: boolean }) {
  const act = useAct();
  const last = pic.last_draft;
  const dismiss = (x: DerivationException) => act.run(`d-${x.claim}-${x.number ?? ""}`, () => live.run("derivation-dismiss", { claim: x.claim, number: x.number ?? undefined }));
  return (
    <section aria-label="What the agent drafted" className="space-y-2 rounded-md border px-3 py-2">
      {last && (
        <p className="flex items-start gap-1.5 text-sm" role="status">
          <Bot className="mt-0.5 size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
          <span className="min-w-0">
            {lastDraftWords(last)}{" "}
            <span className="text-xs text-muted-foreground">
              Asked {new Date(last.ts).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}.
            </span>
          </span>
        </p>
      )}
      {exceptions.length > 0 && (
        <>
          <p className="text-sm">
            {exceptions.length} derivation{exceptions.length === 1 ? "" : "s"} the agent tried did not reproduce {exceptions.length === 1 ? "its" : "their"} number:
          </p>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[40rem] text-left text-xs">
              <thead className="text-muted-foreground">
                <tr className="border-b">
                  <th className="py-1 pr-2 font-medium">Claim</th>
                  <th className="py-1 pr-2 text-right font-medium">Stated</th>
                  <th className="py-1 pr-2 text-right font-medium">Recomputed</th>
                  <th className="py-1 pr-2 font-medium">What the agent tried</th>
                  <th className="py-1 pr-2 font-medium">Why it was not kept</th>
                  {canWrite && <th className="py-1 font-medium"><span className="sr-only">Set aside</span></th>}
                </tr>
              </thead>
              <tbody>
                {exceptions.map((x) => (
                  <tr key={`${x.claim}-${x.number ?? ""}`} className="border-b align-top last:border-0">
                    <td className="py-1.5 pr-2">
                      <Ref id={x.claim} />
                    </td>
                    <td className="py-1.5 pr-2 text-right tabular-nums">{x.number ?? "—"}</td>
                    <td className="py-1.5 pr-2 text-right tabular-nums">{shown(x.result)}</td>
                    <td className="py-1.5 pr-2">
                      {triedOf(x)}
                      {viaWords(x.via) && <span className="block text-muted-foreground">{viaWords(x.via)}</span>}
                    </td>
                    <td className="py-1.5 pr-2">{x.reason}</td>
                    {canWrite && (
                      <td className="py-1.5">
                        <Button size="xs" variant="ghost" disabled={Boolean(act.busy)} onClick={() => dismiss(x)} title="Stop showing this one; what was tried stays in the record">
                          Set aside
                        </Button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <ErrorBanner message={act.error} />
          <Small>Record the number by hand below, or let the agent correct its derivation; an exception clears when its number is recorded.</Small>
        </>
      )}
    </section>
  );
}

function Derivations({ r, live, canWrite, open, toggle, canCompute }: { r: NumberRow; live: Live; canWrite: boolean; open: boolean; toggle: () => void; canCompute: boolean }) {
  const act = useAct();
  const withdraw = (d: Spec) => act.run(`w-${d.number ?? ""}`, () => live.run("derivation-record", { claim: r.id, number: d.number, withdraw: true }));
  const left = unrecorded(r);
  return (
    <div className="space-y-1.5 text-sm">
      {r.derivations.length === 0 && <p className="text-xs text-muted-foreground">Nothing recorded: the piece can only point at a source for this number.</p>}
      {r.derivations.map((d, k) => {
        const hand = handOfDerivation(d);
        const ds = datasetOf(d);
        return (
          <div key={k} className="space-y-1">
            <p className="flex items-start gap-1.5">
              <Check className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
              <span className="min-w-0">
                <span className="tabular-nums">{d.number ?? r.value}</span> = <span className="tabular-nums">{shown(d.recomputed)}</span>, the {describeSpec(d)}
                {d.used !== undefined && d.rows !== undefined && <span className="text-xs text-muted-foreground"> · {d.used} of {d.rows} rows</span>}
                <span className="block text-xs text-muted-foreground">
                  {hand === "agent" ? (
                    <span className="inline-flex items-center gap-1">
                      <Bot className="size-3" aria-hidden="true" /> The agent's, kept by the number standard because it reproduces
                    </span>
                  ) : hand === "person" ? (
                    <span className="inline-flex flex-wrap items-center gap-1">
                      Recorded by <By by={d.by} />
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1">
                      <Ruler className="size-3" aria-hidden="true" /> {d.by || "Who recorded it is not known"}
                    </span>
                  )}
                  {excludedWords(d.excluded) && <> · {excludedWords(d.excluded)}</>}
                </span>
              </span>
              {canWrite && (
                <Button size="xs" variant="ghost" className="ml-auto shrink-0" disabled={Boolean(act.busy)} onClick={() => withdraw(d)}>
                  {act.busy === `w-${d.number ?? ""}` ? "Withdrawing…" : "Withdraw"}
                </Button>
              )}
            </p>
            {ds && <DataNotes ids={[ds]} />}
          </div>
        );
      })}
      <ErrorBanner message={act.error} />
      {canWrite && left.length > 0 && canCompute && (
        <Button size="xs" variant="outline" aria-expanded={open} onClick={toggle}>
          {open ? "Close" : r.derivations.length ? "Record another by hand" : "Record by hand"}
        </Button>
      )}
    </div>
  );
}

type Source = { from: string; label: string; fields: { name: string; label: string }[]; filters: string[] };

function RecordForm({ r, pic, live, done }: { r: NumberRow; pic: DataPicture; live: Live; done: () => void }) {
  const sources = useMemo<Source[]>(
    () => [
      ...pic.figures.map((f) => ({ from: `figure:${f.id}`, label: `Figure: ${f.title}`, fields: f.metrics.map((m) => ({ name: m.id, label: `${m.label}${m.unit ? ` (${m.unit})` : ""}` })), filters: ["region", "id", "label", ...f.metrics.map((m) => m.id)] })),
      ...pic.datasets.map((d) => ({ from: `dataset:${d.id}`, label: `Dataset: ${d.title}`, fields: d.fields.filter((f) => ["integer", "number"].includes(f.type)).map((f) => ({ name: f.name, label: `${f.name}${f.unit ? ` (${f.unit})` : ""}` })), filters: d.fields.map((f) => f.name) })),
    ],
    [pic],
  );
  const left = unrecorded(r);
  const [spec, setSpec] = useState<Record<string, string>>({ from: sources[0]?.from ?? "", op: "median", number: r.value ? "" : (left[0]?.text ?? ""), whereField: "", whereValue: "" });
  const [tried, setTried] = useState<Tried | null>(null);
  const act = useAct();
  const src = sources.find((s) => s.from === spec.from);
  useEffect(() => setTried(null), [spec]);
  const change = (k: string, v: string) => setSpec({ ...spec, [k]: v });
  const body = () => ({
    claim: r.id,
    from: spec.from,
    op: spec.op,
    number: r.value ? undefined : spec.number,
    metric: spec.metric || undefined,
    x: spec.x || undefined,
    y: spec.y || undefined,
    control: spec.control || undefined,
    p: spec.p ? Number(spec.p) : undefined,
    where: spec.whereField ? { [spec.whereField]: spec.whereValue } : undefined,
  });
  const run = () => act.run("try", async () => setTried((await live.run("derivation-try", body())) as unknown as Tried));
  const record = () =>
    act.run("record", async () => {
      await live.run("derivation-record", body());
      done();
    });
  const select = "h-7";
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-end gap-2 text-xs">
        {!r.value && (
          <label className="grid gap-1 text-muted-foreground">
            The number
            <NativeSelect size="sm" className={select} value={spec.number} onChange={(e) => change("number", e.target.value)}>
              {r.numbers.map((n) => (
                <NativeSelectOption key={n.text} value={n.text}>
                  {n.text}
                </NativeSelectOption>
              ))}
            </NativeSelect>
          </label>
        )}
        <label className="grid gap-1 text-muted-foreground">
          Computed from
          <NativeSelect size="sm" value={spec.from} onChange={(e) => change("from", e.target.value)}>
            {sources.map((s) => (
              <NativeSelectOption key={s.from} value={s.from}>
                {s.label}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </label>
        <label className="grid gap-1 text-muted-foreground">
          As the
          <NativeSelect size="sm" value={spec.op} onChange={(e) => change("op", e.target.value)}>
            {pic.ops.map((o) => (
              <NativeSelectOption key={o.op} value={o.op}>
                {opWord(o.op)}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </label>
        {argsFor(spec.op, pic.ops).map((a) =>
          a.name === "p" ? (
            <label key="p" className="grid gap-1 text-muted-foreground">
              Quantile (0 to 1)
              <Input className="h-7 w-24 text-xs" inputMode="decimal" value={spec.p ?? ""} onChange={(e) => change("p", e.target.value)} />
            </label>
          ) : (
            <label key={a.name} className="grid gap-1 text-muted-foreground">
              {argWord(a.name)}
              {a.optional ? " (optional)" : ""}
              <NativeSelect size="sm" value={spec[a.name] ?? ""} onChange={(e) => change(a.name, e.target.value)}>
                <NativeSelectOption value="">{a.optional ? "Every row" : "Choose…"}</NativeSelectOption>
                {src?.fields.map((f) => (
                  <NativeSelectOption key={f.name} value={f.name}>
                    {f.label}
                  </NativeSelectOption>
                ))}
              </NativeSelect>
            </label>
          ),
        )}
        <label className="grid gap-1 text-muted-foreground">
          Only rows where
          <NativeSelect size="sm" value={spec.whereField} onChange={(e) => change("whereField", e.target.value)}>
            <NativeSelectOption value="">Every row</NativeSelectOption>
            {src?.filters.map((f) => (
              <NativeSelectOption key={f} value={f}>
                {f}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </label>
        {spec.whereField && (
          <label className="grid gap-1 text-muted-foreground">
            equals
            <Input className="h-7 w-32 text-xs" value={spec.whereValue} onChange={(e) => change("whereValue", e.target.value)} />
          </label>
        )}
        <Button size="sm" variant="outline" disabled={Boolean(act.busy)} onClick={run}>
          {act.busy === "try" ? "Running…" : "Run it"}
        </Button>
        <Button size="sm" disabled={Boolean(act.busy) || !tried?.ok} title={tried?.ok ? undefined : "Run it first: only a derivation that reproduces the number is recorded"} onClick={record}>
          {act.busy === "record" ? "Recording…" : "Record"}
        </Button>
      </div>
      {tried && (
        <p className="flex flex-wrap items-start gap-x-3 gap-y-1 text-sm" aria-live="polite">
          <span>
            Stated <span className="font-medium tabular-nums">{tried.stated?.text ?? "—"}</span>
          </span>
          <span>
            Recomputed <span className="font-medium tabular-nums">{shown(tried.result.value)}</span>
          </span>
          <span className={cn("inline-flex items-start gap-1", tried.ok ? "text-foreground" : "text-destructive")}>
            {tried.ok ? <Check className="mt-0.5 size-3.5" aria-hidden="true" /> : <CircleX className="mt-0.5 size-3.5" aria-hidden="true" />}
            {tried.ok ? "It reproduces the number." : tried.reason}
          </span>
          <span className="w-full text-xs text-muted-foreground">
            {tried.result.used} of {tried.result.rows} rows used. {excludedWords(tried.result.excluded)}
          </span>
        </p>
      )}
      {spec.from.startsWith("dataset:") && <DataNotes ids={[spec.from]} />}
      <ErrorBanner message={act.error} />
    </div>
  );
}

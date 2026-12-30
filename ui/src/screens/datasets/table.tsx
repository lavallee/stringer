// The pinned datasets as a dense table, and one dataset's detail sheet: its rights in plain
// words with prohibited uses first, each known issue as what it does / the misuse it invites /
// what to do instead, and its fields with what their missing values mean.
import { useState } from "react";
import { Ban, ChevronRight, ShieldCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Empty, ErrorBanner, Kv, Small, count, day } from "@/components/shell";
import { cn } from "@/lib/utils";
import type { Live } from "@/logic/notebook";
import { By } from "@/workbench/evidence";
import { Field, TextArea, useAct } from "@/screens/forms/parts";
import { MISSING_WORDS, prohibition, redistributionWords, type Dataset, type Field as DataField } from "@/screens/datasets/logic";

type Verified = { id: string; release_id?: string; ok: boolean; checked?: number | null; message: string; problems?: unknown[] };

/** Rights in words, with a mark so it never rests on colour. */
export function RightsWords({ d }: { d: Pick<Dataset, "redistribution" | "redistribute_to"> }) {
  const words = redistributionWords(d.redistribution, d.redistribute_to);
  const tone = d.redistribution === "allowed" ? "text-foreground" : d.redistribution === "prohibited" ? "text-destructive" : "text-muted-foreground";
  const Icon = d.redistribution === "allowed" ? ShieldCheck : d.redistribution === "prohibited" ? Ban : null;
  return (
    <span className={cn("inline-flex items-start gap-1", tone)}>
      {Icon && <Icon className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />}
      <span>{words[0].toUpperCase() + words.slice(1)}</span>
    </span>
  );
}

export function DatasetTable({ datasets, open, verified }: { datasets: Dataset[]; open: (id: string) => void; verified: Map<string, Verified> }) {
  if (!datasets.length) return <Empty>No dataset is pinned to this pursuit yet. Bring one in below: a table the notebook already holds, a table inside a held archive, or an address. Pinning records the exact release, so every number computed from it can be recomputed later.</Empty>;
  return (
    <>
      <div className="hidden md:block">
        <Table className="table-fixed">
          <caption className="sr-only">Pinned datasets: title, release, rows, whether each may be republished, and how many known issues. Open one for its fields and issues.</caption>
          <TableHeader>
            <TableRow>
              <TableHead>Dataset</TableHead>
              <TableHead className="w-44">Release</TableHead>
              <TableHead className="w-20 text-right">Rows</TableHead>
              <TableHead className="w-52">May it be republished?</TableHead>
              <TableHead className="w-32">Known issues</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {datasets.map((d) => (
              <TableRow key={d.id} className="align-top">
                <TableCell className="py-2 whitespace-normal">
                  <button type="button" className="group text-left focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none" onClick={() => open(d.id)} aria-label={`Open ${d.title}`}>
                    <span className="[overflow-wrap:anywhere] group-hover:underline">{d.title}</span>
                    <span className="block font-mono text-[11px] text-muted-foreground">
                      {d.id}
                      {d.publisher ? <span className="font-sans"> · {d.publisher}</span> : null}
                    </span>
                  </button>
                </TableCell>
                <TableCell className="py-2 text-xs whitespace-normal">
                  <span className="font-mono break-all">{d.release_id}</span>
                  {d.current_release && d.current_release !== d.release_id && <span className="block text-muted-foreground">A newer release exists: {d.current_release}</span>}
                  <VerifiedLine v={verified.get(d.id)} />
                </TableCell>
                <TableCell className="py-2 text-right tabular-nums">{d.rows === null ? "—" : count(d.rows)}</TableCell>
                <TableCell className="py-2 text-xs whitespace-normal">
                  <RightsWords d={d} />
                </TableCell>
                <TableCell className="py-2 text-xs whitespace-normal">
                  <IssueCount d={d} />
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      <ul className="divide-y md:hidden" aria-label="Pinned datasets">
        {datasets.map((d) => (
          <li key={d.id} className="py-2.5">
            <button type="button" className="flex w-full items-start gap-2 text-left focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none" onClick={() => open(d.id)}>
              <span className="min-w-0 flex-1 space-y-0.5">
                <span className="block text-sm [overflow-wrap:anywhere]">{d.title}</span>
                <span className="block text-xs text-muted-foreground">
                  <span className="font-mono">{d.release_id}</span> · {d.rows === null ? "rows not known" : `${count(d.rows)} rows`}
                </span>
                <span className="block text-xs">
                  <RightsWords d={d} />
                </span>
                <span className="block text-xs">
                  <IssueCount d={d} />
                </span>
                <VerifiedLine v={verified.get(d.id)} />
              </span>
              <ChevronRight className="mt-1 size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
            </button>
          </li>
        ))}
      </ul>
    </>
  );
}

function IssueCount({ d }: { d: Dataset }) {
  const issues = d.issues.length;
  const banned = d.prohibited_uses.length;
  if (!issues && !banned) return <span className="text-muted-foreground">No known issues recorded</span>;
  return (
    <span className="tabular-nums">
      {issues ? `${issues} known issue${issues === 1 ? "" : "s"}` : ""}
      {banned ? (
        <span className="block font-medium text-destructive">
          {banned} prohibited use{banned === 1 ? "" : "s"}
        </span>
      ) : null}
    </span>
  );
}

function VerifiedLine({ v }: { v?: Verified }) {
  if (!v) return null;
  return <span className={cn("block text-xs", v.ok ? "text-muted-foreground" : "font-medium text-destructive")}>{v.ok ? `Verified: ${v.message}` : `Does not match its pin: ${v.message}`}</span>;
}

/** One dataset in the detail sheet. */
export function DatasetSheet({ d, live, canWrite, palletReady, onClose }: { d: Dataset | null; live: Live; canWrite: boolean; palletReady: boolean; onClose: () => void }) {
  // Missing-value markers read for the whole table repeat on every field: say them once.
  const key = (m: DataField["missing"]) => JSON.stringify(Object.entries(m ?? {}).filter(([, t]) => t?.length));
  const shared = d && d.fields.length > 1 && key(d.fields[0].missing) !== "[]" && d.fields.every((f) => key(f.missing) === key(d.fields[0].missing)) ? d.fields[0].missing : null;
  return (
    <Sheet open={Boolean(d)} onOpenChange={(open) => !open && onClose()}>
      <SheetContent className="w-full gap-0 overflow-y-auto data-[side=right]:w-full data-[side=right]:sm:max-w-xl data-[side=right]:lg:max-w-2xl">
        {d && (
          <>
            <SheetHeader className="border-b pr-12">
              <SheetTitle className="text-base">{d.title}</SheetTitle>
              <SheetDescription className="text-xs">
                <span className="font-mono">{d.id}</span> · release <span className="font-mono">{d.release_id}</span>
                {d.rows !== null ? ` · ${count(d.rows)} rows` : ""}
              </SheetDescription>
            </SheetHeader>
            <div className="space-y-5 px-4 py-4 text-sm">
              {d.prohibited_uses.length > 0 && (
                <section aria-label="Prohibited uses" className="space-y-1 rounded-md border border-destructive/40 bg-destructive/5 px-3 py-2">
                  <h3 className="text-xs font-semibold text-destructive">Prohibited uses</h3>
                  <ul className="space-y-1">
                    {d.prohibited_uses.map((use, i) => (
                      <li key={i} className="flex items-start gap-1.5 font-medium text-destructive">
                        <Ban className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
                        {prohibition(use)}
                      </li>
                    ))}
                  </ul>
                </section>
              )}
              <Kv
                stack
                rows={[
                  ["May it be republished?", <RightsWords d={d} />],
                  ["Licence", d.license],
                  ["Attribution", d.attribution],
                  ["Publisher", d.publisher],
                  ["Pinned", d.pinned_at ? <span className="inline-flex flex-wrap gap-x-1">{day(d.pinned_at)}{d.pinned_by ? <> by <By by={d.pinned_by} /></> : null}</span> : null],
                  ["Newer release", d.current_release && d.current_release !== d.release_id ? <span className="font-mono">{d.current_release}</span> : "None known"],
                  ["Read from", d.read === "pallet show" ? "The dataset's record" : d.read === "release files" ? "The release's files" : "The pin alone (the dataset's record could not be read)"],
                ]}
              />
              <section aria-labelledby="ds-issues" className="space-y-2">
                <h3 id="ds-issues" className="text-sm font-semibold">
                  Known issues <span className="font-normal text-muted-foreground tabular-nums">{d.issues.length}</span>
                </h3>
                {d.issues.length === 0 ? (
                  <Small>None recorded. That is not the same as none existing: record one when you find it, so every chart and number that uses this dataset carries it.</Small>
                ) : (
                  <ul className="divide-y">
                    {d.issues.map((issue) => (
                      <li key={issue.id} className="space-y-1 py-2">
                        <p className="font-medium">
                          {issue.title}
                          {issue.severity && <span className="ml-2 text-xs font-normal text-muted-foreground">{issue.severity}</span>}
                          {issue.fields.length > 0 && <span className="ml-2 font-mono text-[11px] font-normal text-muted-foreground">{issue.fields.join(", ")}</span>}
                        </p>
                        <dl className="grid gap-x-3 gap-y-0.5 text-sm sm:grid-cols-[7.5rem_1fr]">
                          <dt className="text-xs text-muted-foreground">What it does</dt>
                          <dd>{issue.effect || "—"}</dd>
                          <dt className="text-xs text-muted-foreground">The misuse it invites</dt>
                          <dd>{issue.misuse || "—"}</dd>
                          <dt className="text-xs text-muted-foreground">Instead</dt>
                          <dd>{issue.instead || "—"}</dd>
                        </dl>
                      </li>
                    ))}
                  </ul>
                )}
                {canWrite && palletReady && <IssueForm d={d} live={live} />}
              </section>
              <section aria-labelledby="ds-fields" className="space-y-2">
                <h3 id="ds-fields" className="text-sm font-semibold">
                  Fields <span className="font-normal text-muted-foreground tabular-nums">{d.fields.length}</span>
                </h3>
                {shared && (
                  <div className="text-xs">
                    <span className="text-muted-foreground">In every field: </span>
                    <MissingCell missing={shared} states={null} />
                  </div>
                )}
                {d.fields.length === 0 ? (
                  <Small>The fields could not be read from the release.</Small>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full min-w-[30rem] text-left text-xs">
                      <thead className="text-muted-foreground">
                        <tr className="border-b">
                          <th className="py-1 pr-2 font-medium">Field</th>
                          <th className="py-1 pr-2 font-medium">Type</th>
                          <th className="py-1 pr-2 font-medium">Unit</th>
                          <th className="py-1 font-medium">What a missing value means</th>
                        </tr>
                      </thead>
                      <tbody>
                        {d.fields.map((f) => (
                          <tr key={f.name} className="border-b align-top last:border-0">
                            <td className="py-1 pr-2">
                              <span className="font-mono">{f.name}</span>
                              {f.description && <span className="block text-muted-foreground">{f.description}</span>}
                            </td>
                            <td className="py-1 pr-2">{f.type}</td>
                            <td className="py-1 pr-2">{f.unit ?? "—"}</td>
                            <td className="py-1">
                              {shared ? <span className="text-muted-foreground">{f.states ? <MissingCell missing={shared} states={f.states} /> : "As every field"}</span> : <MissingCell missing={f.missing} states={f.states} />}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>
            </div>
          </>
        )}
      </SheetContent>
    </Sheet>
  );
}

function MissingCell({ missing, states }: { missing: Record<string, string[]> | null; states: Record<string, number> | null }) {
  const entries = Object.entries(missing ?? {}).filter(([, tokens]) => tokens?.length);
  if (!entries.length && !states) return <span className="text-muted-foreground">{missing ? "No marker recorded" : "Not described"}</span>;
  return (
    <ul className="space-y-0.5">
      {entries.map(([state, tokens]) => (
        <li key={state}>
          <span className="font-mono">{tokens.map((t) => JSON.stringify(t)).join(", ")}</span> means {MISSING_WORDS[state] ?? state}
          {states?.[state] ? <span className="text-muted-foreground tabular-nums"> · {count(states[state])} rows</span> : null}
        </li>
      ))}
    </ul>
  );
}

function IssueForm({ d, live }: { d: Dataset; live: Live }) {
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState("");
  const [effect, setEffect] = useState("");
  const [misuse, setMisuse] = useState("");
  const [instead, setInstead] = useState("");
  const [field, setField] = useState("");
  const [severity, setSeverity] = useState("caution");
  const act = useAct();
  if (!open)
    return (
      <Button size="xs" variant="outline" onClick={() => setOpen(true)}>
        Record a known issue
      </Button>
    );
  const save = () =>
    act.run("issue", async () => {
      await live.run("data-issue", { id: d.id, title, effect, misuse, instead, field: field || undefined, severity });
      setOpen(false);
      setTitle("");
      setEffect("");
      setMisuse("");
      setInstead("");
    });
  return (
    <div className="space-y-2 rounded-md border px-3 py-3">
      <Field label="The issue, in a few words">{(p) => <Input {...p} value={title} onChange={(e) => setTitle(e.target.value)} />}</Field>
      <Field label="What it does to the numbers">{(p) => <TextArea {...p} value={effect} onChange={(e) => setEffect(e.target.value)} />}</Field>
      <Field label="The misuse it invites" hint="Optional: the wrong conclusion someone could draw.">{(p) => <TextArea {...p} value={misuse} onChange={(e) => setMisuse(e.target.value)} />}</Field>
      <Field label="What to do instead" hint="Optional.">{(p) => <TextArea {...p} value={instead} onChange={(e) => setInstead(e.target.value)} />}</Field>
      <div className="grid gap-2 sm:grid-cols-2">
        <Field label="Field it concerns" hint="Optional.">
          {(p) => (
            <NativeSelect size="sm" {...p} value={field} onChange={(e) => setField(e.target.value)}>
              <NativeSelectOption value="">The whole dataset</NativeSelectOption>
              {d.fields.map((f) => (
                <NativeSelectOption key={f.name} value={f.name}>
                  {f.name}
                </NativeSelectOption>
              ))}
            </NativeSelect>
          )}
        </Field>
        <Field label="How serious">
          {(p) => (
            <NativeSelect size="sm" {...p} value={severity} onChange={(e) => setSeverity(e.target.value)}>
              <NativeSelectOption value="info">Worth knowing</NativeSelectOption>
              <NativeSelectOption value="caution">Use with care</NativeSelectOption>
              <NativeSelectOption value="warning">Can mislead</NativeSelectOption>
            </NativeSelect>
          )}
        </Field>
      </div>
      <ErrorBanner message={act.error} />
      <div className="flex gap-2">
        <Button size="sm" disabled={!title.trim() || !effect.trim() || Boolean(act.busy)} onClick={save}>
          {act.busy ? "Recording…" : "Record the issue"}
        </Button>
        <Button size="sm" variant="outline" onClick={() => setOpen(false)}>
          Cancel
        </Button>
      </div>
    </div>
  );
}

export type { Verified };

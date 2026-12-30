// The versions of an answer (or a manuscript) and a comparison of any two: tracked changes,
// side by side, or one change at a time. Which pair and which way are in the address
// (`compare=v1..v2`, `mode=`). The comparison runs in a worker; a version whose saved text no
// longer matches its recorded digest says so instead of being compared.
import { useEffect, useMemo, useState } from "react";
import { ArrowLeftRight } from "lucide-react";
import { Button } from "@/components/ui/button";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { ErrorBanner, Small, day } from "@/components/shell";
import { cn } from "@/lib/utils";
import { compareText, type Comparison } from "@/logic/compare-text";
import { editPassages } from "@/logic/edit-passages";
import { digestText } from "@/logic/reading";
import { compareReceipts } from "@/logic/receipt-review";
import { useWorkbench } from "@/workbench/context";
import { By, Prose, Refs } from "@/workbench/evidence";
import type { Address } from "@/screens/questions/address";
import { citationChanges, defaultPair, parsePair } from "@/screens/questions/logic";
import CompareWorker from "@/screens/questions/compare.worker?worker&inline";

/* eslint-disable @typescript-eslint/no-explicit-any */
export type Version = { version: string; text?: string; sha256?: string; at?: string | null; by?: string | null; because?: string | null; question?: string | null; evidence?: Record<string, any> };

type Read = { text?: string; error?: string };

function useText(version: Version | undefined, load?: (v: Version) => Promise<string>): Read {
  const [read, setRead] = useState<{ key: string } & Read>({ key: "" });
  const key = version ? `${version.version}:${version.sha256 ?? ""}:${version.text === undefined ? "load" : "inline"}` : "";
  useEffect(() => {
    if (!version) return;
    let active = true;
    (async () => {
      const text = version.text ?? (load ? await load(version) : undefined);
      if (typeof text !== "string") throw new Error(`The text of ${version.version} is not held.`);
      if (version.sha256 && (await digestText(text)) !== version.sha256) throw new Error(`${version.version}'s text no longer matches the digest recorded when it was saved.`);
      if (active) setRead({ key, text });
    })().catch((reason) => active && setRead({ key, error: reason instanceof Error ? reason.message : "This version could not be read." }));
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  return read.key === key ? read : {};
}

function useComparison(before: string | undefined, after: string | undefined): { result?: Comparison; error?: string } {
  const [state, setState] = useState<{ before?: string; after?: string; result?: Comparison; error?: string }>({});
  useEffect(() => {
    if (before === undefined || after === undefined) return;
    if (before === after) {
      setState({ before, after, result: { unit: "word", parts: [{ value: before }] } });
      return;
    }
    let worker: Worker | null = null;
    try {
      worker = new CompareWorker();
      worker.onmessage = ({ data }) => {
        setState({ before, after, result: data });
        worker?.terminate();
      };
      worker.onerror = () => {
        // A browser without module workers compares on the main thread.
        setState({ before, after, result: compareText(before, after) });
        worker?.terminate();
      };
      worker.postMessage({ before, after });
    } catch {
      setState({ before, after, result: compareText(before, after) });
    }
    return () => worker?.terminate();
  }, [before, after]);
  return state.before === before && state.after === after ? state : {};
}

const MODES = [
  { key: "changes", label: "Tracked changes" },
  { key: "side", label: "Side by side" },
  { key: "one", label: "One change at a time" },
];

export function History({ title, versions, address, load }: { title: string; versions: Version[]; address: Address; load?: (v: Version) => Promise<string> }) {
  const wb = useWorkbench()!;
  const names = versions.map((v) => v.version);
  const pair = parsePair(address.params.compare ?? null, names) ?? defaultPair(names);
  const mode = MODES.some((m) => m.key === address.params.mode) ? address.params.mode! : "changes";
  const a = versions.find((v) => v.version === pair?.[0]);
  const b = versions.find((v) => v.version === pair?.[1]);
  const left = useText(a, load);
  const right = useText(b, load);
  const { result } = useComparison(mode === "side" ? undefined : left.text, mode === "side" ? undefined : right.text);
  const [whole, setWhole] = useState(false);
  const cites = useMemo(() => (left.text !== undefined && right.text !== undefined ? citationChanges(left.text, right.text, wb.known) : null), [left.text, right.text, wb.known]);
  const receipts = useMemo(() => {
    if (!a?.evidence && !b?.evidence) return null;
    const ids = [...new Set([...Object.keys(a?.evidence ?? {}), ...Object.keys(b?.evidence ?? {})])];
    return compareReceipts(a?.evidence, b?.evidence, ids);
  }, [a, b]);
  if (!pair) return null;
  const set = (change: { from?: string; to?: string; mode?: string }) =>
    address.replace({ compare: `${change.from ?? pair[0]}..${change.to ?? pair[1]}`, mode: (change.mode ?? mode) === "changes" ? undefined : (change.mode ?? mode) });

  return (
    <section aria-label={title} className="space-y-3 rounded-md border px-3 py-3">
      <h4 className="text-sm font-medium">{title}</h4>
      <table className="w-full text-left text-xs">
        <caption className="sr-only">Each saved version, when, by whom and why</caption>
        <thead className="text-muted-foreground">
          <tr className="border-b">
            <th scope="col" className="py-1 pr-2 font-medium">Version</th>
            <th scope="col" className="py-1 pr-2 font-medium">Saved</th>
            <th scope="col" className="hidden py-1 pr-2 font-medium sm:table-cell">By</th>
            <th scope="col" className="py-1 font-medium">Why</th>
          </tr>
        </thead>
        <tbody>
          {versions.map((v, i) => (
            <tr key={v.version} className={cn("border-b align-top last:border-0", (v.version === pair[0] || v.version === pair[1]) && "bg-muted/40")}>
              <td className="py-1 pr-2 font-mono">
                {i > 0 ? (
                  <button type="button" className="underline underline-offset-2" onClick={() => set({ from: versions[i - 1].version, to: v.version })} aria-label={`Compare ${v.version} with ${versions[i - 1].version}`}>
                    {v.version}
                  </button>
                ) : (
                  v.version
                )}
              </td>
              <td className="py-1 pr-2 whitespace-nowrap tabular-nums">{v.at ? day(v.at) : "not recorded"}</td>
              <td className="hidden py-1 pr-2 sm:table-cell">{v.by ? <By by={v.by} /> : <span className="text-muted-foreground">not recorded</span>}</td>
              <td className="py-1">{v.because ?? <span className="text-muted-foreground">{i === 0 ? "First version" : "No reason recorded"}</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <div className="flex flex-wrap items-end gap-2">
        <label className="grid gap-1 text-xs text-muted-foreground [&_select]:text-foreground">
          From
          <NativeSelect size="sm" value={pair[0]} onChange={(event) => set({ from: event.target.value })}>
            {names.map((n) => (
              <NativeSelectOption key={n} value={n}>{n}</NativeSelectOption>
            ))}
          </NativeSelect>
        </label>
        <Button size="sm" variant="outline" aria-label="Swap the two versions" onClick={() => set({ from: pair[1], to: pair[0] })}>
          <ArrowLeftRight aria-hidden="true" />
        </Button>
        <label className="grid gap-1 text-xs text-muted-foreground [&_select]:text-foreground">
          To
          <NativeSelect size="sm" value={pair[1]} onChange={(event) => set({ to: event.target.value })}>
            {names.map((n) => (
              <NativeSelectOption key={n} value={n}>{n}</NativeSelectOption>
            ))}
          </NativeSelect>
        </label>
        <nav aria-label="How to compare" className="inline-flex items-center rounded-lg border p-0.5 text-xs">
          {MODES.map((m) => (
            <button
              key={m.key}
              type="button"
              aria-pressed={mode === m.key}
              onClick={() => set({ mode: m.key })}
              className={cn("rounded-md px-2 py-1 text-muted-foreground hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none", mode === m.key && "bg-muted font-medium text-foreground")}
            >
              {m.label}
            </button>
          ))}
        </nav>
      </div>

      <ErrorBanner message={left.error || right.error} />
      {b?.because && pair[1] !== versions[0].version && <p className="text-sm"><span className="text-muted-foreground">{pair[1]} was saved because: </span>{b.because}</p>}
      {a?.question && b?.question && a.question !== b.question && (
        <details className="text-sm">
          <summary className="cursor-pointer">The question's wording changed between them</summary>
          <p className="mt-1"><span className="font-mono text-xs">{pair[0]}</span> {a.question}</p>
          <p><span className="font-mono text-xs">{pair[1]}</span> {b.question}</p>
        </details>
      )}
      {cites && (cites.added.length > 0 || cites.removed.length > 0) && (
        <dl className="grid grid-cols-[max-content_1fr] items-center gap-x-3 gap-y-1 text-xs">
          {cites.added.length > 0 && (
            <>
              <dt className="text-muted-foreground">Citations added</dt>
              <dd><Refs ids={cites.added} /></dd>
            </>
          )}
          {cites.removed.length > 0 && (
            <>
              <dt className="text-muted-foreground">Citations removed</dt>
              <dd><Refs ids={cites.removed} /></dd>
            </>
          )}
        </dl>
      )}
      {receipts && <ReceiptDiff a={a!} b={b!} groups={receipts} />}

      {left.text === undefined || right.text === undefined ? (
        !(left.error || right.error) && <p role="status" className="text-xs text-muted-foreground">Reading the saved versions…</p>
      ) : left.text === right.text ? (
        <Small>{pair[0]} and {pair[1]} have the same text.</Small>
      ) : mode === "side" ? (
        <div className="grid gap-4 @3xl/main:grid-cols-2">
          {[
            [pair[0], left.text],
            [pair[1], right.text],
          ].map(([name, text]) => (
            <section key={name} className="min-w-0 space-y-1">
              <h5 className="font-mono text-xs text-muted-foreground">{name}</h5>
              <Prose text={text} />
            </section>
          ))}
        </div>
      ) : !result ? (
        <p role="status" className="text-xs text-muted-foreground">Comparing…</p>
      ) : mode === "one" ? (
        <OneAtATime parts={result.parts} from={pair[0]} to={pair[1]} />
      ) : (
        <div className="space-y-2">
          <p className="flex flex-wrap items-center gap-x-3 text-xs text-muted-foreground">
            <span>
              <del className="text-destructive">Struck through</del> is in {pair[0]} only; <ins className="underline decoration-2 underline-offset-2">underlined</ins> is new in {pair[1]}.
            </span>
            {result.unit === "line" && <span>Changes are shown by line for texts this long.</span>}
            {result.unit === "document" && <span>The two differ throughout; the whole text is shown replaced.</span>}
            <button type="button" className="underline underline-offset-2" onClick={() => setWhole(!whole)}>
              {whole ? "Shorten unchanged text" : "Show all unchanged text"}
            </button>
          </p>
          <div className="max-w-[46rem] font-serif text-[15px] leading-relaxed whitespace-pre-wrap [overflow-wrap:anywhere]">
            {result.parts.map((part, i) =>
              part.added ? (
                <ins key={i} className="bg-primary/10 underline decoration-2 underline-offset-2">{part.value}</ins>
              ) : part.removed ? (
                <del key={i} className="bg-destructive/10 text-destructive">{part.value}</del>
              ) : (
                <span key={i}>
                  {!whole && part.value.length > 320 ? (
                    <>
                      {part.value.slice(0, 120)}
                      <span className="text-muted-foreground"> […] </span>
                      {part.value.slice(-120)}
                    </>
                  ) : (
                    part.value
                  )}
                </span>
              ),
            )}
          </div>
        </div>
      )}
    </section>
  );
}

function OneAtATime({ parts, from, to }: { parts: Comparison["parts"]; from: string; to: string }) {
  const wb = useWorkbench()!;
  const all = useMemo(() => editPassages(parts, new Set([...wb.live.picture!.snapshot.claims, ...wb.live.picture!.snapshot.sources].map((x) => x.id))), [parts, wb.live.picture]);
  const [filter, setFilter] = useState("all");
  const [at, setAt] = useState(0);
  const edits = filter === "figure" ? all.filter((e) => e.figures) : filter === "ref" ? all.filter((e) => e.refs.length) : all;
  const i = Math.min(at, Math.max(0, edits.length - 1));
  const edit = edits[i];
  const context = (text: string, kind: "added" | "removed") => (
    <p className="font-serif text-[15px] leading-relaxed whitespace-pre-wrap [overflow-wrap:anywhere]">
      {edit.leading && "…"}
      {edit.before}
      {kind === "added" ? <ins className="bg-primary/10 underline decoration-2 underline-offset-2">{text}</ins> : <del className="bg-destructive/10 text-destructive">{text}</del>}
      {edit.after}
      {edit.trailing && "…"}
    </p>
  );
  return (
    <div className="space-y-2">
      <div
        className="flex flex-wrap items-end gap-2"
        role="group"
        aria-label="Move between changes"
        onKeyDown={(event) => {
          const to = { ArrowLeft: i - 1, ArrowRight: i + 1, Home: 0, End: edits.length - 1 }[event.key];
          if (to !== undefined && !event.altKey && !event.ctrlKey && !event.metaKey) {
            event.preventDefault();
            setAt(Math.max(0, Math.min(edits.length - 1, to)));
          }
        }}
      >
        <label className="grid gap-1 text-xs text-muted-foreground [&_select]:text-foreground">
          Which changes
          <NativeSelect size="sm" value={filter} onChange={(event) => { setFilter(event.target.value); setAt(0); }}>
            <NativeSelectOption value="all">All · {all.length}</NativeSelectOption>
            <NativeSelectOption value="ref">That touch a reference · {all.filter((e) => e.refs.length).length}</NativeSelectOption>
            <NativeSelectOption value="figure">That touch a number or date · {all.filter((e) => e.figures).length}</NativeSelectOption>
          </NativeSelect>
        </label>
        <Button size="sm" variant="outline" disabled={i === 0} onClick={() => setAt(i - 1)}>Previous</Button>
        <Button size="sm" variant="outline" disabled={i >= edits.length - 1} onClick={() => setAt(i + 1)}>Next</Button>
      </div>
      {!edit ? (
        <Small>No change of this kind.</Small>
      ) : (
        <div className="space-y-2">
          <p role="status" className="text-xs font-medium">
            Change {i + 1} of {edits.length}: {edit.added && edit.removed ? "replaced" : edit.added ? "added" : "removed"}
          </p>
          {edit.removed && (
            <div>
              <p className="text-xs text-muted-foreground">In {from}</p>
              {context(edit.removed, "removed")}
            </div>
          )}
          {edit.added && (
            <div>
              <p className="text-xs text-muted-foreground">In {to}</p>
              {context(edit.added, "added")}
            </div>
          )}
          {edit.refs.length > 0 && (
            <p className="flex items-center gap-2 text-xs text-muted-foreground">
              References touched <Refs ids={edit.refs} />
            </p>
          )}
        </div>
      )}
    </div>
  );
}

function describe(r: any): string {
  if (!r) return "not recorded";
  if (r.kind === "source") return [r.grade && `grade ${r.grade}`, r.independence, r.basis].filter(Boolean).join(", ") || "recorded";
  return [r.status, r.exposure && r.exposure !== "bent" ? r.exposure : "", typeof r.corroboration === "number" ? `${r.corroboration} independent` : ""].filter(Boolean).join(", ") || "recorded";
}

/** What the record said about each cited claim and source when each version was saved. */
function ReceiptDiff({ a, b, groups }: { a: Version; b: Version; groups: ReturnType<typeof compareReceipts> }) {
  const onlyOne = !a.evidence || !b.evidence;
  const rows = groups.different.filter((id) => describe(a.evidence?.[id]) !== describe(b.evidence?.[id]));
  return (
    <details className="text-xs">
      <summary className="cursor-pointer text-muted-foreground hover:text-foreground">
        The record when each was saved · {onlyOne ? `kept for ${a.evidence ? a.version : b.version} only` : rows.length ? `${rows.length} item${rows.length === 1 ? "" : "s"} differ` : "nothing differs"}
      </summary>
      {onlyOne ? (
        <Small className="mt-1">No record of the evidence was kept with {a.evidence ? b.version : a.version}, so what changed in the record between them cannot be told.</Small>
      ) : rows.length ? (
        <table className="mt-1 w-full text-left">
          <thead className="text-muted-foreground">
            <tr className="border-b">
              <th scope="col" className="py-1 pr-2 font-medium">Item</th>
              <th scope="col" className="py-1 pr-2 font-medium">{a.version}</th>
              <th scope="col" className="py-1 font-medium">{b.version}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((id) => (
              <tr key={id} className="border-b last:border-0">
                <td className="py-1 pr-2"><Refs ids={[id]} /></td>
                <td className="py-1 pr-2">{describe(a.evidence?.[id])}</td>
                <td className="py-1">{describe(b.evidence?.[id])}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <Small className="mt-1">The cited claims and sources stood the same way when both were saved.</Small>
      )}
    </details>
  );
}

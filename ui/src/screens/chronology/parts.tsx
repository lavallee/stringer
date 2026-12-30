// Parts the chronology and cast screens share: a chip for a person or organisation, a link that
// opens a passage in the reader, the quiet line that says how the record was built, a small
// form for an act that needs a reason, and a passage picker over a source's held text.
import React, { useEffect, useMemo, useState } from "react";
import { Building2, ChevronRight, Quote as QuoteIcon, RefreshCw, User } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { ErrorBanner, Small, stamp } from "@/components/shell";
import { readJSON } from "@/lib/transport";
import { cn } from "@/lib/utils";
import { useWorkbench } from "@/workbench/context";
import { By, Ref } from "@/workbench/evidence";
import { nbHref } from "@/workbench/routes";
import { findAll, sentenceAround, type BuildRow, type SourcePassage } from "./model";

const chip =
  "inline-flex h-5 max-w-full items-center gap-1 rounded-sm border bg-background px-1 align-baseline text-[11px] leading-none whitespace-nowrap text-foreground hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none";

/** A person or organisation: their name, a mark for the kind, and a link to their sheet. */
export function CastChip({ id, name, kind, className }: { id: string; name?: string; kind?: string; className?: string }) {
  const wb = useWorkbench();
  const Icon = kind === "organisation" ? Building2 : User;
  const label = `${name ?? id}, ${kind === "organisation" ? "organisation" : "person"} ${id}. Open in People and organisations`;
  const inner = (
    <>
      <Icon className="size-3 shrink-0 text-muted-foreground" aria-hidden="true" />
      <span className="truncate">{name ?? id}</span>
    </>
  );
  if (!wb) return <span className={cn(chip, className)}>{inner}</span>;
  return (
    <a href={nbHref(wb.slug, "cast", [id])} className={cn(chip, className)} aria-label={label} title={label}>
      {inner}
    </a>
  );
}

/** A name a source gives that is not in the cast yet: plain, dashed, not a link. */
export function LooseName({ name }: { name: string }) {
  return (
    <span className={cn(chip, "border-dashed text-muted-foreground hover:bg-background")} title={`${name}: not in the cast yet`}>
      {name}
    </span>
  );
}

/** A source chip, and a button that opens the exact passage in the reader. */
export function SourcePassageLink({ sp, compact }: { sp: SourcePassage; compact?: boolean }) {
  const wb = useWorkbench();
  return (
    <span className="inline-flex items-center gap-1">
      <Ref id={sp.source} />
      {sp.extract && wb ? (
        <button
          type="button"
          onClick={(event) => {
            event.stopPropagation();
            wb.open({ kind: "extract", id: sp.extract! });
          }}
          className="inline-flex h-5 items-center gap-0.5 rounded-sm px-0.5 text-[11px] text-muted-foreground underline-offset-2 hover:text-foreground hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
          aria-label={`Read the passage of ${sp.source} in the reader`}
          title={sp.passage}
        >
          <QuoteIcon className="size-3" aria-hidden="true" />
          {!compact && "passage"}
        </button>
      ) : null}
    </span>
  );
}

/** The passage itself, in the reading face, with its source and a way to read it in place. */
export function PassageQuote({ sp }: { sp: SourcePassage }) {
  return (
    <figure className="space-y-1">
      <blockquote className="rounded-md bg-muted/50 px-3 py-1.5 font-serif text-[14px] leading-relaxed [overflow-wrap:anywhere]">{sp.passage}</blockquote>
      <figcaption className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <SourcePassageLink sp={sp} />
        <span>Matches the held copy word for word.</span>
      </figcaption>
    </figure>
  );
}

/** How the record was built, and the one act that rebuilds it. */
export function BuiltLine({ line, last, busy, onBuild, buildLabel, empty }: { line: string; last: BuildRow | null; busy: boolean; onBuild: () => void; buildLabel: string; empty?: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 text-sm">
      {empty ?? <p className="text-muted-foreground">{line}</p>}
      <Button size="sm" variant="outline" onClick={onBuild} disabled={busy}>
        <RefreshCw className={cn("size-3.5", busy && "animate-spin")} aria-hidden="true" />
        {busy ? "Starting…" : buildLabel}
      </Button>
      {last && (
        <Small className="inline-flex flex-wrap items-center gap-1">
          Last read {stamp(last.ts)}, run {last.id}, asked by <By by={last.by} />
        </Small>
      )}
    </div>
  );
}

/** An act that needs a reason: a button that opens a one-line reason and a confirm. */
export function ReasonButton({ label, confirm, placeholder, onDo, variant = "outline", disabled }: { label: string; confirm?: string; placeholder: string; onDo: (reason: string) => Promise<unknown>; variant?: "outline" | "default" | "ghost"; disabled?: boolean }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  if (!open)
    return (
      <Button size="xs" variant={variant} onClick={() => setOpen(true)} disabled={disabled}>
        {label}
      </Button>
    );
  return (
    <form
      className="flex w-full flex-wrap items-center gap-1.5"
      onSubmit={async (event) => {
        event.preventDefault();
        if (!reason.trim()) return setError("Say why.");
        setBusy(true);
        setError("");
        try {
          await onDo(reason.trim());
          setOpen(false);
          setReason("");
        } catch (reason_) {
          setError(reason_ instanceof Error ? reason_.message : "That did not work.");
        } finally {
          setBusy(false);
        }
      }}
    >
      <label className="sr-only" htmlFor={`reason-${label}`}>
        Why
      </label>
      <Input id={`reason-${label}`} autoFocus className="h-7 min-w-48 flex-1 text-xs" value={reason} onChange={(e) => setReason(e.target.value)} placeholder={placeholder} />
      <Button size="xs" type="submit" disabled={busy}>
        {busy ? "Working…" : (confirm ?? label)}
      </Button>
      <Button size="xs" variant="ghost" type="button" onClick={() => setOpen(false)}>
        Cancel
      </Button>
      {error && <span role="status" className="w-full text-xs text-destructive">{error}</span>}
    </form>
  );
}

/** A button for a one-step act; says what failed, in place. */
export function ActButton({ label, onDo, variant = "outline", disabled }: { label: string; onDo: () => Promise<unknown>; variant?: "outline" | "default" | "ghost"; disabled?: boolean }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  return (
    <span className="inline-flex flex-wrap items-center gap-1">
      <Button
        size="xs"
        variant={variant}
        disabled={busy || disabled}
        onClick={async () => {
          setBusy(true);
          setError("");
          try {
            await onDo();
          } catch (reason) {
            setError(reason instanceof Error ? reason.message : "That did not work.");
          } finally {
            setBusy(false);
          }
        }}
      >
        {busy ? "Working…" : label}
      </Button>
      {error && <span role="status" className="text-xs text-destructive">{error}</span>}
    </span>
  );
}

type Page = { text: string; truncated?: boolean };

/**
 * Pick a passage: choose a source, type a few of its words, choose the place, widen it a
 * sentence at a time. What comes back is the source's own words, so the server's word-for-word
 * check passes by construction.
 */
export function PassagePicker({ value, onChange, seed, sources }: { value: { source: string; passage: string } | null; onChange: (v: { source: string; passage: string } | null) => void; seed?: string; sources?: string[] }) {
  const wb = useWorkbench()!;
  const snap = wb.live.picture!.snapshot;
  const readable = useMemo(() => snap.sources.filter((s) => s.text || s.custody), [snap.sources]);
  const [source, setSource] = useState(value?.source ?? sources?.[0] ?? "");
  const [find, setFind] = useState(seed ?? "");
  const [text, setText] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [pick, setPick] = useState<{ at: [number, number]; more: number } | null>(null);
  useEffect(() => setFind((current) => current || seed || ""), [seed]);
  useEffect(() => {
    setText(null);
    setPick(null);
    setError("");
    if (!source) return;
    const s = snap.sources.find((x) => x.id === source);
    let live = true;
    readJSON<Page>(`${wb.live.base}/page?path=${encodeURIComponent(s?.text ?? `sources/text/${source}.txt`)}`)
      .then((page) => live && setText(page.truncated ? page.text.replace(/\n\n…$/, "") : page.text))
      .catch(() => live && setError(`No extracted text is held for ${source}; choose another source.`));
    return () => {
      live = false;
    };
  }, [source, wb.live.base, snap.sources]);
  const hits = useMemo(() => (text ? findAll(text, find, 8) : []), [text, find]);
  const span = pick && text ? sentenceAround(text, pick.at[0], pick.at[1], pick.more) : null;
  const chosen = span && text ? text.slice(span.start, span.end).replace(/\s+/g, " ").trim() : "";
  useEffect(() => {
    onChange(chosen && source ? { source, passage: chosen.slice(0, 1990) } : null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [chosen, source]);
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-end gap-2">
        <label className="grid gap-1 text-xs text-muted-foreground">
          Source
          <NativeSelect size="sm" value={source} onChange={(e) => setSource(e.target.value)}>
            <NativeSelectOption value="">Choose a source</NativeSelectOption>
            {readable.map((s) => (
              <NativeSelectOption key={s.id} value={s.id}>
                {s.id} · {s.title.slice(0, 60)}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </label>
        <label className="grid min-w-48 flex-1 gap-1 text-xs text-muted-foreground">
          Find its words
          <Input type="search" className="h-8" value={find} onChange={(e) => setFind(e.target.value)} placeholder="A few words the passage uses" />
        </label>
      </div>
      <ErrorBanner message={error} />
      {text && find.trim().length >= 3 && !hits.length && <Small role="status">Those words are not in {source}'s held text.</Small>}
      {!pick && hits.length > 0 && (
        <ul className="space-y-1" aria-label="Where those words are">
          {hits.map((h, i) => (
            <li key={i}>
              <button type="button" onClick={() => setPick({ at: h, more: 0 })} className="flex w-full items-start gap-1 rounded-md px-2 py-1 text-left font-serif text-[13px] hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
                <ChevronRight className="mt-1 size-3 shrink-0 text-muted-foreground" aria-hidden="true" />
                <span className="[overflow-wrap:anywhere]">
                  <span className="text-muted-foreground">…{text!.slice(Math.max(0, h[0] - 70), h[0]).replace(/\s+/g, " ")}</span>
                  <mark className="bg-muted text-foreground">{text!.slice(h[0], h[1])}</mark>
                  <span className="text-muted-foreground">{text!.slice(h[1], h[1] + 70).replace(/\s+/g, " ")}…</span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {pick && chosen && (
        <div className="space-y-1.5">
          <blockquote className="rounded-md bg-muted/50 px-3 py-1.5 font-serif text-[14px] leading-relaxed [overflow-wrap:anywhere]">{chosen}</blockquote>
          <div className="flex flex-wrap gap-1.5">
            <Button type="button" size="xs" variant="outline" onClick={() => setPick({ ...pick, more: pick.more + 1 })}>
              Widen by a sentence
            </Button>
            {pick.more > 0 && (
              <Button type="button" size="xs" variant="outline" onClick={() => setPick({ ...pick, more: pick.more - 1 })}>
                Narrow
              </Button>
            )}
            <Button type="button" size="xs" variant="ghost" onClick={() => setPick(null)}>
              Choose another place
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}

// The reader: one source, claim, question, decision or passage, in the template's detail
// sheet. What is open is the reading trail in the address (`read=`), so a link restores it and
// Back closes it one step at a time. Opening a source records that this person read it (the
// `source.read` action), as the first version did: it is the only honest evidence that someone
// looked.
//
// The reader is read-only. Where the first version put decisions here (grading a source,
// reviewing its authority, verifying or citing a claim, taking a stance), a screen that adds
// them passes `actions`: it is called with what is open and renders under the heading. Those
// are a person's acts and arrive as buttons, on their own screens.
import React, { useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeft, ExternalLink } from "lucide-react";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Empty, ErrorBanner, Kv, Loading, Small, stamp } from "@/components/shell";
import { NotFound, readJSON, useResource } from "@/lib/transport";
import type { Route } from "@/lib/route";
import { corroborationLabel, sourceClaimRoles } from "@/logic/claim-review";
import { digestText, parseExtract, readTrail, type Target } from "@/logic/reading";
import { fromAssessment, standingOf } from "@/logic/standing";
import type { Claim, Question, Source } from "@/logic/types";
import { backReader, closeReader, pinPassage, returnFocus } from "@/workbench/address";
import { useWorkbench, type Workbench } from "@/workbench/context";
import { By, Check, CopyCitation, Grade, Prose, Quote, Ref, Refs, StandingDetails, StandingLabel, Way, type QuoteMatch } from "@/workbench/evidence";

export type ReaderActions = (target: Target, wb: Workbench) => React.ReactNode;

const body = (md: string) => md.replace(/^---\n[\s\S]*?\n---\n?/, "").replace(/^# .*\n/, "");
const size = (n?: number) => (n == null ? "" : n > 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1e3))} kB`);
const domain = (url?: string) => {
  try {
    return new URL(url!).hostname.replace(/^www\./, "");
  } catch {
    return "";
  }
};
// The page read appends this marker to a capped preview. It is not source text.
const content = (page: { text: string; truncated?: boolean }) => (page.truncated ? page.text.replace(/\n\n…$/, "") : page.text);

type PageRead = { text: string; truncated?: boolean };

/** A file inside the notebook, read once (pages change rarely; reopening reads it again). */
function usePage(wb: Workbench, path: string | null | undefined) {
  const { data, error, missing, loading } = useResource<PageRead>(path ? `${wb.live.base}/page?path=${encodeURIComponent(path)}` : null, false);
  return { page: data, error: missing || error ? "unavailable" : "", loading };
}

const kindWord: Record<string, string> = { claim: "Claim", source: "Source", question: "Question", decision: "Decision", passage: "Transcript passage", extract: "Extracted passage", page: "Notebook page", unavailable: "Reference" };

export function Reader({ route, actions }: { route: Route; actions?: ReaderActions }) {
  const wb = useWorkbench();
  const trail = useMemo(() => readTrail(route.params), [route.params]);
  const target = trail.at(-1);
  const previous = trail.at(-2);
  if (!wb) return null;
  return (
    <Sheet open={Boolean(target)} onOpenChange={(open) => !open && closeReader()}>
      <SheetContent className="w-full gap-0 overflow-x-hidden overflow-y-auto data-[side=right]:w-full data-[side=right]:sm:max-w-xl data-[side=right]:lg:max-w-2xl" aria-describedby={undefined} onCloseAutoFocus={(event) => { event.preventDefault(); returnFocus(); }}>
        {target && (
          <>
            <SheetHeader className="gap-2 border-b pr-12">
              {previous && (
                <button type="button" onClick={backReader} className="inline-flex w-fit items-center gap-1 text-xs text-muted-foreground hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
                  <ArrowLeft className="size-3.5" aria-hidden="true" /> Back to {previous.kind === "extract" ? "the extraction" : previous.id}
                </button>
              )}
              <TargetHead target={target} wb={wb} />
              {actions?.(target, wb)}
            </SheetHeader>
            <div key={target.kind + target.id} className="space-y-5 px-4 py-4">
              <TargetBody target={target} wb={wb} />
            </div>
          </>
        )}
      </SheetContent>
    </Sheet>
  );
}

function TargetHead({ target, wb }: { target: Target; wb: Workbench }) {
  const snap = wb.live.picture?.snapshot;
  const id = target.kind === "extract" ? target.id.split("@")[0] : target.id;
  let title = "This is not in the notebook (any more).";
  let detail: React.ReactNode = kindWord[target.kind] ?? "Reference";
  let serif = false;
  if (target.kind === "claim") {
    const claim = snap?.claims.find((c) => c.id === id);
    if (claim) {
      title = claim.text;
      serif = true;
      detail = <StandingLabel view={standingOf(claim, wb.live.assessments)} />;
    }
  } else if (target.kind === "source") {
    const source = snap?.sources.find((s) => s.id === id);
    if (source) {
      title = source.title;
      detail = (
        <span className="inline-flex flex-wrap items-center gap-2">
          <Grade grade={source.grade} />
          <span>{source.grade === "?" ? "Not graded yet" : [source.independence, source.support?.basis].filter(Boolean).join(", ")}</span>
          {source.url && (
            <a href={source.url} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1 underline underline-offset-2">
              Open the original at {domain(source.url)}
              <ExternalLink className="size-3" aria-hidden="true" />
            </a>
          )}
        </span>
      );
    }
  } else if (target.kind === "question") {
    const question = snap?.questions.find((q) => q.id === id);
    if (question) {
      title = question.text;
      serif = true;
      detail = `Question, ${question.status}`;
    }
  } else if (target.kind === "decision") {
    const decision = snap?.decisions.find((d) => d.id === id);
    if (decision) title = decision.question;
  } else if (target.kind === "passage") title = "Held transcript passage";
  else if (target.kind === "extract") title = "Extracted passage";
  return (
    <>
      <SheetTitle className={(serif ? "font-serif text-lg leading-snug font-normal" : "text-base leading-snug") + " [overflow-wrap:anywhere]"}>
        <span className="mr-2 inline-block align-[2px] font-mono text-xs text-muted-foreground">{id}</span>
        {title}
      </SheetTitle>
      <SheetDescription asChild>
        <div className="text-xs text-muted-foreground">{detail}</div>
      </SheetDescription>
    </>
  );
}

function TargetBody({ target, wb }: { target: Target; wb: Workbench }) {
  const snap = wb.live.picture?.snapshot;
  if (!snap) return <Loading what="the notebook" />;
  switch (target.kind) {
    case "claim": {
      const claim = snap.claims.find((c) => c.id === target.id);
      return claim ? <ClaimView claim={claim} wb={wb} /> : <Missing />;
    }
    case "source": {
      const source = snap.sources.find((s) => s.id === target.id);
      return source ? <SourceView source={source} wb={wb} /> : <Missing />;
    }
    case "question": {
      const question = snap.questions.find((q) => q.id === target.id);
      return question ? <QuestionView question={question} wb={wb} /> : <Missing />;
    }
    case "decision": {
      const decision = snap.decisions.find((d) => d.id === target.id);
      return decision ? <PageProse wb={wb} path={decision.path} fallback={decision.text} /> : <Missing />;
    }
    case "page":
      return target.id === snap.notebook.question_plan ? <PageProse wb={wb} path={target.id} /> : <Missing />;
    case "passage":
      return <PassageView wb={wb} citation={target.id} expected={target.pin} />;
    case "extract":
      return <ExtractView wb={wb} id={target.id} />;
    default:
      return <Missing />;
  }
}

function Missing() {
  return <Empty>This reference is not in the notebook, or no longer is. The link that led here may be from an earlier version.</Empty>;
}

function PageProse({ wb, path, fallback }: { wb: Workbench; path?: string; fallback?: string }) {
  const { page, error, loading } = usePage(wb, path);
  if (!path) return fallback ? <Prose text={fallback} /> : <Small>This record has no notebook page.</Small>;
  if (page) return <Prose text={body(page.text)} />;
  if (error) return fallback ? <Prose text={fallback} /> : <Small>The notebook page could not be read.</Small>;
  return loading ? <Loading what="the notebook page" /> : null;
}

// --- a claim -----------------------------------------------------------------------------------

function ClaimView({ claim, wb }: { claim: Claim; wb: Workbench }) {
  const snap = wb.live.picture!.snapshot;
  const view = standingOf(claim, wb.live.assessments);
  const opened = wb.live.mine?.opened ?? {};
  const titleOf = (id: string) => snap.sources.find((s) => s.id === id)?.title;
  const pinned = (role: string, sid: string) => claim.citations?.filter((c) => c.role === role && c.ref.startsWith(sid + "§")) ?? [];
  return (
    <>
      <section aria-label="Where it stands" className="space-y-2">
        <StandingDetails view={view} />
      </section>
      <Kv
        stack
        rows={[
          ["Status in flip", [claim.status, claim.load_bearing && "load-bearing", claim.exposure && `exposure: ${claim.exposure}`].filter(Boolean).join(", ")],
          ...(claim.value ? ([["Value", <span className="tabular-nums">{claim.value} {claim.unit}</span>]] as [string, React.ReactNode][]) : []),
          ["Corroboration", corroborationLabel(claim.corroboration, claim.about, claim.sources)],
          [
            "Rests on",
            claim.sources.length ? (
              <ul className="space-y-1">
                {claim.sources.map((sid) => (
                  <li key={sid} className="flex flex-wrap items-baseline gap-x-2">
                    <Ref id={sid} /> <span className="min-w-0">{titleOf(sid) ?? "Not in this notebook"}</span>
                    <span className="text-xs text-muted-foreground">{opened[sid] ? "opened by you" : "not opened by you"}</span>
                    {pinned("evidence", sid).map((c) => (
                      <Ref key={c.ref} id={c.ref} />
                    ))}
                  </li>
                ))}
              </ul>
            ) : (
              <span className="text-muted-foreground">No supporting source cited.</span>
            ),
          ],
          ...(claim.about?.length
            ? ([
                [
                  "About",
                  <ul className="space-y-1">
                    {claim.about.map((sid) => (
                      <li key={sid} className="flex flex-wrap items-baseline gap-x-2">
                        <Ref id={sid} /> {titleOf(sid)}
                        {pinned("subject", sid).map((c) => (
                          <Ref key={c.ref} id={c.ref} />
                        ))}
                      </li>
                    ))}
                  </ul>,
                ],
              ] as [string, React.ReactNode][])
            : []),
          ["Caveats", claim.notes ? <Prose text={claim.notes} inline /> : null],
          ...(claim.derives_from?.length ? ([["Depends on", <Refs ids={claim.derives_from} />]] as [string, React.ReactNode][]) : []),
          ["Added", <span className="inline-flex flex-wrap gap-x-1">{stamp(claim.at)} by <By by={claim.by} /></span>],
        ]}
      />
      {claim.verified.length > 0 && (
        <section className="space-y-2">
          <h3 className="text-sm font-medium">Verification record</h3>
          <ul className="space-y-2 text-sm">
            {claim.verified.map((v, i) => (
              <li key={i}>
                <span className="font-medium">{v.method ?? "checked"}</span> by <By by={v.by} />, {stamp(v.at)}
                {Array.isArray(v.against) && v.against.length > 0 && (
                  <span className="mt-1 flex flex-wrap gap-1">
                    {v.against.map((ref) => (/^[A-Z]+\d+(§[a-z0-9-]+)?$/.test(ref) ? <Ref key={ref} id={ref} /> : <code key={ref} className="text-xs">{ref}</code>))}
                  </span>
                )}
                {v.note && <Prose text={v.note} className="mt-1 text-sm" />}
              </li>
            ))}
          </ul>
        </section>
      )}
      {claim.tests.length > 0 && (
        <section className="space-y-2">
          <h3 className="text-sm font-medium">Tests of the claim</h3>
          <ul className="space-y-2">
            {claim.tests.map((test, i) => (
              <li key={i}>
                <Check check={{ name: test.probe ?? "test", passed: test.result === "survived" ? true : test.result ? false : null, detail: [test.result && `Result: ${test.result}.`, test.error].filter(Boolean).join(" ") }} />
              </li>
            ))}
          </ul>
        </section>
      )}
      {(claim.stances.length > 0 || claim.rivals.length > 0) && (
        <Kv
          stack
          rows={[
            ...(claim.stances.length
              ? ([["Stances", <ul>{claim.stances.map((st, i) => <li key={i}><span className="font-medium">{st.stance}</span>{st.holder && st.holder !== "notebook" && ` (${st.holder})`}: {st.because}</li>)}</ul>]] as [string, React.ReactNode][])
              : []),
            ...(claim.rivals.length
              ? ([["Rivals", <ul>{claim.rivals.map((r, i) => <li key={i}><Ref id={r.id ?? r.claim ?? String(r)} /> {r.because}</li>)}</ul>]] as [string, React.ReactNode][])
              : []),
          ]}
        />
      )}
      <section className="space-y-2 border-t pt-4">
        <h3 className="text-sm font-medium">The claim's page</h3>
        <PageProse wb={wb} path={claim.path} />
      </section>
    </>
  );
}

// --- a source ----------------------------------------------------------------------------------

function SourceView({ source, wb }: { source: Source; wb: Workbench }) {
  const snap = wb.live.picture!.snapshot;
  const opened = wb.live.mine ? Boolean(wb.live.mine.opened?.[source.id]) : null;
  const assessment = wb.live.assessments?.get(source.id);
  // Opening a source is the only honest evidence that someone looked at it. Recorded once per
  // opening, and only when this person's record says they have not.
  const recorded = useRef("");
  useEffect(() => {
    if (opened !== false || recorded.current === source.id) return;
    recorded.current = source.id;
    wb.live.act("source.read", { id: source.id }).catch(() => {
      recorded.current = "";
    });
  }, [opened, source.id, wb.live]);
  const linked = snap.questions.map((q) => ({ q, notes: (q.evidence ?? []).filter((note) => note.sources.includes(source.id)) })).filter((group) => group.notes.length);
  const roles = sourceClaimRoles(source, snap.claims);
  return (
    <>
      {assessment && (
        <section aria-label="How its grade stands" className="space-y-1.5 text-sm">
          <Way settled={fromAssessment(assessment).settled} />
          <ul className="list-disc pl-4">
            {assessment.reasons.map((reason, i) => (
              <li key={i}>
                <Prose text={reason} inline />
              </li>
            ))}
          </ul>
          {assessment.checks.length > 0 && (
            <ul className="space-y-1">
              {assessment.checks.map((c, i) => (
                <li key={i}>
                  <Check check={c} />
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
      {source.grade_reason && (
        <details className="text-sm">
          <summary className="cursor-pointer font-medium">Why this source is graded {source.grade}</summary>
          <p className="mt-1 text-muted-foreground">{source.grade_reason}</p>
        </details>
      )}
      {source.description && source.description !== "web source" && <p className="max-w-prose text-sm">{source.description}</p>}
      <Kv
        stack
        rows={[
          ["Captured", <span className="inline-flex flex-wrap gap-x-1">{stamp(source.at)} by <By by={source.by} />{source.custody?.strategy && <span className="text-muted-foreground">({source.custody.strategy})</span>}</span>],
          [
            "Held copy",
            source.custody?.sha256 ? (
              <span>
                {size(source.custody.bytes)}, sha256 <span className="font-mono text-xs">{source.custody.sha256.slice(0, 16)}…</span>
              </span>
            ) : (
              <span className="text-destructive">No bytes held: this source was recorded without a copy.</span>
            ),
          ],
          ["Opened by you", opened === null ? "Not known yet" : opened ? "Yes" : "Recording that you opened it…"],
          ...(source.support?.n ? ([["Sample", String(source.support.n)]] as [string, React.ReactNode][]) : []),
          ...(source.support?.method ? ([["Method", source.support.method]] as [string, React.ReactNode][]) : []),
          ...(source.support?.vintage ? ([["Data from", source.support.vintage]] as [string, React.ReactNode][]) : []),
          ["Caveats", source.notes],
          ...(roles.evidence.length ? ([["Evidence for", <Refs ids={roles.evidence} />]] as [string, React.ReactNode][]) : []),
          ...(roles.subject.length ? ([["Subject of", <Refs ids={roles.subject} />]] as [string, React.ReactNode][]) : []),
          ...(roles.other.length ? ([["Cited by, role not recorded", <Refs ids={roles.other} />]] as [string, React.ReactNode][]) : []),
          ...(!roles.evidence.length && !roles.subject.length && !roles.other.length ? ([["Claims", "No claim cites this source."]] as [string, React.ReactNode][]) : []),
          ...(linked.length
            ? ([
                [
                  "Question notes",
                  <ul className="space-y-1">
                    {linked.map(({ q, notes }) => (
                      <li key={q.id}>
                        <Ref id={q.id} /> <span className="text-xs text-muted-foreground">{notes.length} note{notes.length === 1 ? "" : "s"}</span>
                        <span className="mt-0.5 line-clamp-2 text-xs">{notes[0].text}</span>
                      </li>
                    ))}
                  </ul>,
                ],
              ] as [string, React.ReactNode][])
            : []),
        ]}
      />
      <Tabs defaultValue="text" className="gap-3">
        <TabsList>
          <TabsTrigger value="text">Extracted text</TabsTrigger>
          <TabsTrigger value="page">Notebook page</TabsTrigger>
        </TabsList>
        <TabsContent value="text">
          <SourceText wb={wb} source={source} />
        </TabsContent>
        <TabsContent value="page">
          <PageProse wb={wb} path={source.path} />
        </TabsContent>
      </Tabs>
    </>
  );
}

function SourceText({ wb, source }: { wb: Workbench; source: Source }) {
  const { page, error, loading } = usePage(wb, source.text ?? `sources/text/${source.id}.txt`);
  if (error) return <Small>No extracted text is held for this source. Open the original, or ask the agent to extract it.</Small>;
  if (!page) return loading ? <Loading what="the extracted text" /> : null;
  const text = content(page);
  if (!text) return <Small>The extraction is empty.</Small>;
  return <ExtractionReader wb={wb} id={source.id} text={text} truncated={page.truncated} />;
}

/** The held text, with a way to find an exact passage or select one and open it as a quotation. */
function ExtractionReader({ wb, id, text, truncated }: { wb: Workbench; id: string; text: string; truncated?: boolean }) {
  const holder = useRef<HTMLDivElement>(null);
  const [selection, setSelection] = useState<{ start: number; end: number } | null>(null);
  const [query, setQuery] = useState("");
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState("");
  useEffect(() => {
    const track = () => {
      const active = document.getSelection();
      const range = active?.rangeCount === 1 && !active.isCollapsed ? active.getRangeAt(0) : null;
      const node = holder.current?.firstChild;
      setSelection(range && range.startContainer === node && range.endContainer === node ? { start: range.startOffset, end: range.endOffset } : null);
    };
    document.addEventListener("selectionchange", track);
    return () => document.removeEventListener("selectionchange", track);
  }, []);
  const show = async (start: number, end: number) => {
    try {
      const digest = await digestText(text);
      wb.open({ kind: "extract", id: `${id}@${start}-${end}.${digest}` });
    } catch {
      setError("The browser could not verify this extraction.");
    }
  };
  const start = query.trim() ? text.indexOf(query, offset) : -1;
  const end = start + query.length;
  const previous = start > 0 ? text.lastIndexOf(query, start - 1) : -1;
  const next = start >= 0 ? text.indexOf(query, end) : -1;
  return (
    <div className="space-y-3">
      {truncated && <Small>A partial preview of the extraction. The held source contains the full record.</Small>}
      <details className="text-sm">
        <summary className="cursor-pointer font-medium">Find a passage</summary>
        <form
          className="mt-2 space-y-2"
          onSubmit={(event) => {
            event.preventDefault();
            if (start >= 0) show(start, end);
          }}
        >
          <label className="grid gap-1 text-xs text-muted-foreground">
            Exact text
            <Input
              type="search"
              className="h-8"
              value={query}
              onChange={(event) => {
                setQuery(event.target.value);
                setOffset(0);
              }}
            />
          </label>
          {query.trim() &&
            (start < 0 ? (
              <p role="status" className="text-xs text-muted-foreground">No exact match in this text.</p>
            ) : (
              <>
                <p className="font-serif text-sm whitespace-pre-wrap">
                  {text.slice(Math.max(0, start - 100), start)}
                  <mark className="bg-muted text-foreground">{text.slice(start, end)}</mark>
                  {text.slice(end, end + 100)}
                </p>
                <div className="flex flex-wrap gap-2">
                  <Button type="button" size="sm" variant="outline" disabled={previous < 0} onClick={() => setOffset(previous)}>Previous match</Button>
                  <Button type="button" size="sm" variant="outline" disabled={next < 0} onClick={() => setOffset(next)}>Next match</Button>
                  <Button type="submit" size="sm">Open this passage</Button>
                </div>
              </>
            ))}
        </form>
      </details>
      <div ref={holder} className="max-w-[70ch] font-serif text-[15px] leading-relaxed whitespace-pre-wrap [overflow-wrap:anywhere]">
        {text}
      </div>
      {selection && (
        <div className="sticky bottom-0 border-t bg-popover py-2">
          <Button size="sm" onMouseDown={(event) => event.preventDefault()} onClick={() => show(selection.start, selection.end)}>
            Open the selected passage
          </Button>
        </div>
      )}
      <ErrorBanner message={error} />
    </div>
  );
}

// --- passages ----------------------------------------------------------------------------------

function PassageView({ wb, citation, expected }: { wb: Workbench; citation: string; expected?: string }) {
  const [result, setResult] = useState<{ text: string; lines: number[] } | null>(null);
  const [error, setError] = useState("");
  const [match, setMatch] = useState<QuoteMatch>("checking");
  useEffect(() => {
    if (!/^T\d+§[a-z0-9-]+$/.test(citation)) {
      setError("This is not a pinned transcript passage reference.");
      return;
    }
    let active = true;
    setResult(null);
    setError("");
    setMatch("checking");
    readJSON<{ text: string; lines: number[]; sha256: string }>(`${wb.live.base}/passage?ref=${encodeURIComponent(citation)}`).then(
      (value) => {
        if (!active) return;
        if (!/^[a-f0-9]{64}$/.test(value.sha256) || !Array.isArray(value.lines) || value.lines.length !== 2) {
          setError("The transcript reader returned an incomplete passage receipt.");
          return;
        }
        const pin = value.lines.join("-") + "." + value.sha256;
        if (expected !== undefined && expected !== pin) {
          setMatch("differs");
          setError("This label now identifies a different transcript passage. The saved quotation could not be verified.");
          return;
        }
        if (expected === undefined) pinPassage(pin);
        setMatch("matches");
        setResult(value);
      },
      (reason) => active && setError(reason instanceof NotFound ? "The notebook has no such passage." : "The passage could not be read."),
    );
    return () => {
      active = false;
    };
  }, [wb.live.base, citation, expected]);
  if (error) return <ErrorBanner message={error} />;
  if (!result) return <Loading what="the held transcript" />;
  const reference = `${citation}, lines ${result.lines.join("–")}`;
  return (
    <Quote text={result.text} source={citation.split("§")[0]} reference={`Lines ${result.lines.join("–")}`} match={match}>
      <CopyCitation quote={result.text} reference={reference} />
    </Quote>
  );
}

function ExtractView({ wb, id }: { wb: Workbench; id: string }) {
  const pin = parseExtract(id);
  const source = wb.live.picture?.snapshot.sources.find((s) => s.id === pin?.source);
  const [result, setResult] = useState<{ before: string; quote: string; after: string } | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    setResult(null);
    setError("");
    (async () => {
      if (!pin || !source) throw new Error("The source or passage reference is unavailable.");
      const page = await readJSON<PageRead>(`${wb.live.base}/page?path=${encodeURIComponent(source.text ?? `sources/text/${pin.source}.txt`)}`);
      const text = content(page);
      if (pin.end > text.length || (await digestText(text)) !== pin.digest) throw new Error("The extraction has changed since this passage was taken. Reopen the source to find it again.");
      if (active) setResult({ before: text.slice(Math.max(0, pin.start - 160), pin.start), quote: text.slice(pin.start, pin.end), after: text.slice(pin.end, pin.end + 160) });
    })().catch((reason) => active && setError(reason instanceof Error ? reason.message : "The passage could not be read."));
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wb.live.base, id, source?.id]);
  if (error) return <ErrorBanner message={error} />;
  if (!result || !pin) return <Loading what="the extracted text" />;
  return (
    <Quote text={result.quote} before={result.before} after={result.after} source={pin.source} reference={source?.title} match="matches">
      <CopyCitation quote={result.quote} reference={`${pin.source}, extracted passage`} />
    </Quote>
  );
}

// --- a question --------------------------------------------------------------------------------

function QuestionView({ question, wb }: { question: Question; wb: Workbench }) {
  const answer = question.answer ?? wb.live.picture?.snapshot.answers?.[question.id];
  return (
    <>
      {answer ? (
        <section className="space-y-2">
          <h3 className="text-sm font-medium">Recorded answer</h3>
          <Prose text={answer} />
        </section>
      ) : (
        <Small>No answer is recorded yet.</Small>
      )}
      {question.reopen_when?.length > 0 && (
        <section className="space-y-1">
          <h3 className="text-sm font-medium">Reopen this if</h3>
          <ul className="list-disc pl-5 text-sm">
            {question.reopen_when.map((r, i) => (
              <li key={i}>{r}</li>
            ))}
          </ul>
        </section>
      )}
      <section className="space-y-2 border-t pt-4">
        <h3 className="text-sm font-medium">The question's page</h3>
        <PageProse wb={wb} path={question.path} />
      </section>
    </>
  );
}

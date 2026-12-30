// The Workbench view: the question as working material. On the left, its notes and the
// notebook's manuscript; on the right, what bears on it: the claims that cite or answer it with
// their standing, the sources its notes use, and the reporting on it (what was assigned and the
// steps actually taken). The acts that are a person's sit above both.
//
// Research assignments are proposed and run by default (the Runs screen shows them), so there
// is no form here to plan or approve one: only what is assigned and how it went.
import React, { useMemo, useState } from "react";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Empty, ErrorBanner, Small, day, stamp } from "@/components/shell";
import { href } from "@/lib/route";
import { readJSON, useResource } from "@/lib/transport";
import { cn } from "@/lib/utils";
import { standingOf } from "@/logic/standing";
import type { DraftVersion, Question } from "@/logic/types";
import { useWorkbench } from "@/workbench/context";
import { By, Grade, Prose, Ref, StandingLabel, Way } from "@/workbench/evidence";
import { Acts } from "@/screens/questions/acts";
import type { Address } from "@/screens/questions/address";
import { History, type Version } from "@/screens/questions/history";
import { NotesSection } from "@/screens/questions/notes";
import { ROUTE_WORD, STEP_WORD, assignmentState, assignmentsOf, bearingClaims, citedIds, timeline, type Assignment } from "@/screens/questions/logic";

export function WorkbenchView({ question, address }: { question: Question; address: Address }) {
  return (
    <div className="space-y-5">
      <Acts question={question} address={address} />
      <div className="grid items-start gap-6 @3xl/main:grid-cols-2">
        <div className="min-w-0 space-y-6">
          <NotesSection question={question} address={address} compact />
          <Manuscript question={question} address={address} />
        </div>
        <div className="min-w-0 space-y-6">
          <BearsOn question={question} />
          <SourcesUsed question={question} address={address} />
          <Reporting question={question} />
        </div>
      </div>
    </div>
  );
}

function Heading({ id, title, note, action }: { id: string; title: string; note?: React.ReactNode; action?: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 border-b pb-1.5">
      <h3 id={id} className="text-sm font-medium">{title}</h3>
      {note && <span className="text-xs text-muted-foreground tabular-nums">{note}</span>}
      {action && <span className="ml-auto text-xs">{action}</span>}
    </div>
  );
}

// --- claims ------------------------------------------------------------------------------------

const WHY_WORD = { answer: "Its answer cites it", note: "A note cites it", source: "Rests on a source its notes use" } as const;

function BearsOn({ question }: { question: Question }) {
  const wb = useWorkbench()!;
  const snap = wb.live.picture!.snapshot;
  const rows = useMemo(() => {
    const order = { answer: 0, note: 1, source: 2 };
    return bearingClaims(question, snap, wb.known)
      .map((row) => ({ ...row, view: standingOf(row.claim, wb.live.assessments) }))
      .sort((a, b) => order[a.why] - order[b.why]);
  }, [question, snap, wb.known, wb.live.assessments]);
  return (
    <section aria-labelledby="bears-head" className="space-y-2">
      <Heading id="bears-head" title="Claims that bear on it" note={rows.length ? `${rows.filter((r) => r.view.standing === "established").length} of ${rows.length} established` : undefined} />
      {!rows.length ? (
        <Empty>No claim bears on {question.id} yet: none is cited by its answer or notes, and none rests on a source its notes use.</Empty>
      ) : (
        <ul className="divide-y" aria-label={`Claims that bear on ${question.id}`}>
          {rows.map(({ claim, view, why }) => (
            <li key={claim.id} className="space-y-1 py-2 text-sm">
              <button type="button" className="text-left hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none" onClick={() => wb.open({ kind: "claim", id: claim.id })}>
                <span className="mr-1.5 font-mono text-[11px] text-muted-foreground">{claim.id}</span>
                <span className="line-clamp-2">{claim.text}</span>
              </button>
              <p className="flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs">
                <StandingLabel view={view} bare />
                <Way settled={view.settled} />
                <span className="text-muted-foreground">{WHY_WORD[why]}</span>
              </p>
            </li>
          ))}
        </ul>
      )}
      {!wb.live.assessments && rows.length > 0 && <Small>Standing is read from flip's status: the desk's standards are not available on this server.</Small>}
    </section>
  );
}

// --- sources -----------------------------------------------------------------------------------

function SourcesUsed({ question, address }: { question: Question; address: Address }) {
  const wb = useWorkbench()!;
  const snap = wb.live.picture!.snapshot;
  const opened = wb.live.mine?.opened;
  const rows = useMemo(() => {
    const notes = question.evidence ?? [];
    const count = new Map<string, number>();
    for (const n of notes) for (const id of new Set(n.sources)) count.set(id, (count.get(id) ?? 0) + 1);
    const answerClaims = new Set(bearingClaims(question, snap, wb.known).filter((r) => r.why === "answer").map((r) => r.claim.id));
    const viaAnswer = new Set(snap.claims.filter((c) => answerClaims.has(c.id)).flatMap((c) => [...c.sources, ...(c.about ?? [])]));
    const ids = [...new Set([...count.keys(), ...viaAnswer])];
    const n = (id: string) => Number(id.replace(/\D+/g, "")) || 0;
    return ids
      .map((id) => ({ id, source: snap.sources.find((s) => s.id === id), notes: count.get(id) ?? 0, answer: viaAnswer.has(id) }))
      .sort((a, b) => b.notes - a.notes || n(a.id) - n(b.id));
  }, [question, snap, wb.known]);
  return (
    <section aria-labelledby="sources-head" className="space-y-2">
      <Heading id="sources-head" title="Sources used" note={rows.length ? `${rows.length}` : undefined} />
      {!rows.length ? (
        <Empty>No source is cited by its notes or by the claims its answer rests on.</Empty>
      ) : (
        <Table className="table-fixed text-xs">
          <caption className="sr-only">Sources the notes on {question.id} cite, and those behind the claims its answer cites</caption>
          <TableHeader>
            <TableRow>
              <TableHead className="w-16">Source</TableHead>
              <TableHead>Title</TableHead>
              <TableHead className="w-20 text-right">Notes</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((row) => (
              <TableRow key={row.id} className="align-top">
                <TableCell className="py-1.5">
                  <Ref id={row.id} />
                </TableCell>
                <TableCell className="py-1.5 whitespace-normal">
                  <span className="line-clamp-2">{row.source?.title ?? "Not in this notebook"}</span>
                  <span className="text-muted-foreground">
                    {[row.answer && "behind the answer", opened && (opened[row.id] ? "opened by you" : "not opened by you")].filter(Boolean).join(" · ")}
                  </span>
                </TableCell>
                <TableCell className="py-1.5 text-right tabular-nums">
                  {row.notes ? (
                    <a className="underline underline-offset-2" href={address.link({ view: undefined, cites: row.id, note: undefined, act: undefined })} aria-label={`Read the ${row.notes} note${row.notes === 1 ? "" : "s"} that cite ${row.id}`}>
                      {row.notes}
                    </a>
                  ) : (
                    <span className="text-muted-foreground">0</span>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </section>
  );
}

// --- reporting ---------------------------------------------------------------------------------

function Reporting({ question }: { question: Question }) {
  const wb = useWorkbench()!;
  const assignments = assignmentsOf(question);
  return (
    <section aria-labelledby="reporting-head" className="space-y-3">
      <Heading
        id="reporting-head"
        title="Reporting"
        note={assignments.length ? `${assignments.length} assignment${assignments.length === 1 ? "" : "s"}` : undefined}
        action={
          <a className="underline underline-offset-2" href={href("runs", [], { nb: wb.slug })}>
            Runs
          </a>
        }
      />
      {!assignments.length ? (
        <Empty>Nothing is assigned on {question.id}. The agent proposes and runs research in scope on its own (the Runs screen shows it); an exchange you had with someone is recorded with “Record an exchange”.</Empty>
      ) : (
        <ol className="space-y-4">
          {assignments.map((a) => (
            <AssignmentItem key={a.id} a={a} />
          ))}
        </ol>
      )}
    </section>
  );
}

const STEP_MARK: Record<string, string> = {
  asked: "size-2 rounded-full border border-foreground",
  reply: "size-2 rounded-full bg-foreground",
  declined: "size-[7px] rotate-45 bg-muted-foreground",
  "no-reply": "size-2 rounded-full border border-dashed border-muted-foreground",
  finding: "size-2 rounded-[2px] bg-foreground",
};

function AssignmentItem({ a }: { a: Assignment }) {
  const steps = timeline(a);
  return (
    <li className="space-y-1.5">
      <p className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 text-sm">
        <span className="font-mono text-[11px] text-muted-foreground">{a.id}</span>
        <span className="font-medium">{a.holder}</span>
        <span className="text-xs text-muted-foreground">{ROUTE_WORD[a.route] ?? a.route}</span>
        <span className="text-xs font-medium">{assignmentState(a)}</span>
      </p>
      <p className="text-xs text-muted-foreground">
        Asking: <span className="text-foreground">{a.prompt}</span>
        {a.test && <> · Checked against: {a.test}</>}
        {a.terms && <> · Terms: {a.terms}</>}
      </p>
      <p className="inline-flex flex-wrap gap-x-1 text-xs text-muted-foreground">
        Assigned {day(a.at)} by <By by={a.by} />
      </p>
      {steps.length > 0 && (
        <ol className="ml-1 space-y-2 border-l pl-3" aria-label={`What was done on ${a.id}`}>
          {steps.map(({ step, asked }, i) => (
            <li key={i} className="relative space-y-0.5 text-sm">
              <span aria-hidden="true" className={cn("absolute top-1.5 -left-[17px] inline-block bg-background", STEP_MARK[step.kind] ?? STEP_MARK.finding)} />
              <p className="flex flex-wrap items-baseline gap-x-2 text-xs">
                <span className="font-medium">{STEP_WORD[step.kind] ?? step.kind}</span>
                <span className="text-muted-foreground tabular-nums">{stamp(step.at)}</span>
                <By by={step.by} />
                {step.source && <Ref id={step.source} />}
              </p>
              {asked && <p className="text-xs text-muted-foreground">Asked: {asked}</p>}
              <p className={cn("whitespace-pre-wrap [overflow-wrap:anywhere]", step.kind === "reply" && "font-serif text-[15px] leading-relaxed")}>{step.text}</p>
              {step.attribution && <p className="text-xs text-muted-foreground">Attributed, as agreed, to: <span className="text-foreground">{step.attribution}</span></p>}
            </li>
          ))}
        </ol>
      )}
    </li>
  );
}

// --- the manuscript ----------------------------------------------------------------------------

const body = (md: string) => md.replace(/^---\n[\s\S]*?\n---\n?/, "");

function Manuscript({ question, address }: { question: Question; address: Address }) {
  const wb = useWorkbench()!;
  const snap = wb.live.picture!.snapshot;
  const draft = snap.draft;
  const versions = (snap.notebook.draft_versions ?? []) as (DraftVersion & Version)[];
  const [open, setOpen] = useState(false);
  // A capped preview in the snapshot: read the whole working draft when asked.
  const whole = useResource<{ text: string }>(open && draft?.truncated ? `${wb.live.base}/draft-version?version=working` : null, false);
  const text = draft ? (draft.truncated ? (whole.data?.text ?? draft.text) : draft.text) : "";
  const cites = useMemo(() => {
    const ids = new Set(citedIds(text, wb.known));
    return bearingClaims(question, snap, wb.known).filter((r) => ids.has(r.claim.id)).length;
  }, [text, question, snap, wb.known]);
  if (!draft && !versions.length) return null;
  const comparing = address.params.compare !== undefined && versions.length > 1;
  const load = (v: Version) => readJSON<{ text: string }>(`${wb.live.base}/draft-version?version=${encodeURIComponent(v.version)}`).then((r) => r.text);
  return (
    <section aria-labelledby="manuscript-head" className="space-y-2">
      <Heading
        id="manuscript-head"
        title="The notebook's manuscript"
        note={[draft?.version, draft?.at && `written ${day(draft.at)}`].filter(Boolean).join(", ")}
        action={
          versions.length > 1 ? (
            <a className="underline underline-offset-2" href={address.link({ compare: comparing ? undefined : versions.slice(-2).map((v) => v.version).join(".."), mode: undefined })}>
              {comparing ? "Close the comparison" : `${versions.length} versions · compare`}
            </a>
          ) : undefined
        }
      />
      <Small>
        One draft for the whole notebook. {cites ? `It cites ${cites} of the claims that bear on ${question.id}.` : `It cites none of the claims that bear on ${question.id}.`} Writing and keeping drafts is on the Outline screen.
      </Small>
      {draft && (
        <div className="space-y-2">
          <div className={cn(!open && "max-h-72 overflow-hidden [mask-image:linear-gradient(to_bottom,black_70%,transparent)]")}>
            <Prose text={body(text)} className="max-w-[42rem]" />
          </div>
          <button type="button" className="text-xs underline underline-offset-2" aria-expanded={open} onClick={() => setOpen(!open)}>
            {open ? "Show less" : "Read the whole manuscript"}
          </button>
          {open && draft.truncated && whole.error && <ErrorBanner message="The whole manuscript could not be read; a preview is shown." />}
        </div>
      )}
      {comparing && <History title="Versions of the manuscript" versions={versions} address={address} load={load} />}
    </section>
  );
}

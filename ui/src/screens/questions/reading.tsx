// The Reading view: the question as asked (and as it was asked before), its answer as reading
// prose with every reference a chip, its versions and what has changed since it was written,
// what would reopen it, and the evidence notes in order.
import { useMemo } from "react";
import { Small, day } from "@/components/shell";
import { answerBands } from "@/logic/question-brief";
import type { Question } from "@/logic/types";
import { useWorkbench } from "@/workbench/context";
import { By, Prose, Ref, Refs, StandingLabel } from "@/workbench/evidence";
import type { Address } from "@/screens/questions/address";
import { History, type Version } from "@/screens/questions/history";
import { NotesSection } from "@/screens/questions/notes";
import { answerOf, bearingClaims, citedIds, sinceWritten, towardAnAnswer, type Receipt } from "@/screens/questions/logic";

export type Revision = Version & { evidence?: Record<string, Receipt> };

export function revisionsOf(question: Question): Revision[] {
  const list = (question.answer_revisions ?? []).filter((r) => r && typeof r.version === "string") as Revision[];
  // flip records when the question was first answered, not on its first version: the same moment.
  return list.map((r, i) => (i === 0 && !r.at && question.answered_at ? { ...r, at: question.answered_at } : r));
}

export function ReadingView({ question, address }: { question: Question; address: Address }) {
  const wb = useWorkbench()!;
  const snap = wb.live.picture!.snapshot;
  const answer = answerOf(question, snap.answers);
  return (
    <>
      <Wordings question={question} />
      {answer ? <AnswerSection question={question} answer={answer} address={address} /> : <NotAnswered question={question} />}
      <Conditions question={question} />
      <NotesSection question={question} address={address} />
    </>
  );
}

function Wordings({ question }: { question: Question }) {
  const earlier = question.formulations ?? [];
  if (!earlier.length) return null;
  return (
    <details className="max-w-[46rem] text-sm">
      <summary className="cursor-pointer text-muted-foreground hover:text-foreground">
        Asked differently before · {earlier.length} earlier wording{earlier.length === 1 ? "" : "s"}
      </summary>
      <ol className="mt-2 space-y-3 border-l pl-3">
        {earlier.map((f, i) => (
          <li key={i}>
            <p className="text-xs text-muted-foreground">{f.date ? day(f.date) : "Undated"}</p>
            <p className="font-serif text-[15px] leading-relaxed">{f.text}</p>
            {f.note && <p className="mt-1 text-muted-foreground"><span className="font-medium text-foreground">Why it changed: </span>{f.note}</p>}
          </li>
        ))}
      </ol>
    </details>
  );
}

/** The answer in the reading face: the three bands when the answer is written that way, else whole. */
export function AnswerText({ text }: { text: string }) {
  const bands = answerBands(text);
  if (!bands) return <Prose text={text} className="max-w-[42rem]" />;
  const band = (label: string, body: string, meaning: string) => (
    <section aria-label={label} className="space-y-1">
      <h4 className="text-xs font-medium text-muted-foreground" title={meaning}>{label}</h4>
      <Prose text={body} className="max-w-[42rem]" />
    </section>
  );
  return (
    <div className="space-y-4">
      {band("What it answers", bands.direct, "The direct answer to the question as worded")}
      {band("What bears on it", bands.adjacent, "Adjacent findings that bear on the answer")}
      {band("What is unresolved", bands.unresolved, "What the evidence held cannot yet settle")}
      {bands.qualifications && <p className="max-w-[42rem] text-xs leading-relaxed text-muted-foreground">{bands.qualifications}</p>}
    </div>
  );
}

function AnswerSection({ question, answer, address }: { question: Question; answer: string; address: Address }) {
  const wb = useWorkbench()!;
  const live = wb.live;
  const snap = live.picture!.snapshot;
  const versions = revisionsOf(question);
  const latest = versions.at(-1);
  const at = latest?.at ?? question.answered_at ?? null;
  const cited = useMemo(() => citedIds(answer, wb.known), [answer, wb.known]);
  const since = useMemo(
    () => sinceWritten({ cited, claims: snap.claims, assessments: live.assessments, receipt: latest?.evidence ?? null, at, events: live.picture!.trail.recent ?? [] }),
    [cited, snap.claims, live.assessments, latest, at, live.picture],
  );
  const comparing = address.params.compare !== undefined;
  return (
    <section aria-labelledby="answer-head" className="space-y-3">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 border-b pb-1.5">
        <h3 id="answer-head" className="text-sm font-medium">The answer</h3>
        <span className="inline-flex flex-wrap gap-x-1 text-xs text-muted-foreground">
          {latest ? `${latest.version}, ` : ""}
          {at ? `written ${day(at)}` : "date not recorded"}
          {latest?.by && <> by <By by={latest.by} /></>}
        </span>
        {versions.length > 1 && (
          <a className="ml-auto text-xs underline underline-offset-2" href={address.link({ compare: comparing ? undefined : versions.slice(-2).map((v) => v.version).join(".."), mode: undefined })} aria-expanded={comparing}>
            {comparing ? "Close the comparison" : `${versions.length} versions · compare`}
          </a>
        )}
      </div>
      {latest?.because && <p className="text-xs text-muted-foreground">Last revised because: {latest.because}</p>}
      <AnswerText text={answer} />
      <Since rows={since.rows} basis={since.basis} cited={cited.length} />
      {comparing && versions.length > 1 && (
        <History title="Versions of the answer" versions={versions} address={address} />
      )}
    </section>
  );
}

function Since({ rows, basis, cited }: { rows: ReturnType<typeof sinceWritten>["rows"]; basis: string; cited: number }) {
  if (!cited) return <Small>The answer cites nothing in the notebook, so nothing in it can be checked here.</Small>;
  if (!rows.length)
    return <Small>{basis === "none" ? "When this answer was written is not recorded, so what changed since cannot be told." : `Since it was written, nothing has moved on the ${cited} claim${cited === 1 ? "" : "s"} and sources it cites.`}</Small>;
  return (
    <section aria-label="What changed since this was written" className="space-y-1.5 rounded-md border px-3 py-2">
      <h4 className="text-xs font-medium">What changed since this was written</h4>
      <ul className="space-y-1.5 text-sm">
        {rows.map((row) => (
          <li key={row.id} className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
            <Ref id={row.id} />
            {row.standing && <StandingLabel view={row.standing} bare className="text-xs" />}
            <span className="min-w-0 basis-full text-xs text-muted-foreground sm:basis-auto">{row.detail}</span>
          </li>
        ))}
      </ul>
      <Small>{basis === "receipt" ? "Compared with the record saved alongside this version." : "From the notebook's recent trail."}</Small>
    </section>
  );
}

function NotAnswered({ question }: { question: Question }) {
  const wb = useWorkbench()!;
  const snap = wb.live.picture!.snapshot;
  const bearing = useMemo(() => bearingClaims(question, snap, wb.known), [question, snap, wb.known]);
  const { established, yours, contested, agents, missing } = useMemo(() => towardAnAnswer(bearing, wb.live.assessments), [bearing, wb.live.assessments]);
  return (
    <section aria-labelledby="answer-head" className="space-y-3">
      <div className="border-b pb-1.5">
        <h3 id="answer-head" className="text-sm font-medium">Not answered yet</h3>
      </div>
      {!bearing.length ? (
        <Small className="max-w-prose">
          No claim bears on this question yet. Claims arrive as sources are read; send the agent after the question from the Workbench, or add a note of what you know.
        </Small>
      ) : (
        <div className="grid gap-4 @2xl/main:grid-cols-2">
          <div className="min-w-0 space-y-1.5">
            <h4 className="text-xs font-medium text-muted-foreground">Established so far · {established.length}</h4>
            {established.length ? (
              <ul className="space-y-1.5 text-sm">
                {established.map(({ claim }) => (
                  <li key={claim.id} className="flex gap-2">
                    <Ref id={claim.id} />
                    <span className="min-w-0 line-clamp-3">{claim.text}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <Small>Nothing that bears on it is established yet.</Small>
            )}
          </div>
          <div className="min-w-0 space-y-3">
            {missing.length === 0 && <Small>Every claim that bears on it is established.</Small>}
            {[
              { rows: yours, title: "Waiting on you" },
              { rows: contested, title: "Contested" },
            ]
              .filter((g) => g.rows.length)
              .map((g) => (
                <div key={g.title} className="space-y-1.5">
                  <h4 className="text-xs font-medium text-muted-foreground">{g.title} · {g.rows.length}</h4>
                  <ul className="space-y-2 text-sm">
                    {g.rows.map(({ claim, view, need }) => (
                      <li key={claim.id} className="space-y-0.5">
                        <span className="flex flex-wrap items-center gap-2">
                          <Ref id={claim.id} />
                          <StandingLabel view={view} bare className="text-xs" />
                        </span>
                        <span className="block text-xs text-muted-foreground">{need}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            {agents.length > 0 && (
              <div className="space-y-1.5">
                <h4 className="text-xs font-medium text-muted-foreground">The agent's next step · {agents.length}</h4>
                <Refs ids={agents.map((m) => m.claim.id)} />
                <details className="text-xs">
                  <summary className="cursor-pointer text-muted-foreground hover:text-foreground">What each one needs</summary>
                  <ul className="mt-1 space-y-1">
                    {agents.map(({ claim, need }) => (
                      <li key={claim.id} className="flex gap-2">
                        <span className="w-8 shrink-0 font-mono">{claim.id}</span>
                        <span className="min-w-0 text-muted-foreground">{need}</span>
                      </li>
                    ))}
                  </ul>
                </details>
              </div>
            )}
          </div>
        </div>
      )}
      {!wb.live.assessments && bearing.length > 0 && <Small>Standing is read from flip's status: the desk's standards are not available on this server.</Small>}
    </section>
  );
}

function Conditions({ question }: { question: Question }) {
  const reopen = question.reopen_when ?? [];
  const via = question.resolves_via ?? [];
  if (!reopen.length && !via.length) return null;
  const list = (title: string, items: string[]) => (
    <section className="min-w-0 space-y-1">
      <h3 className="text-sm font-medium">{title}</h3>
      <ul className="list-disc space-y-1 pl-5 text-sm">
        {items.map((item, i) => (
          <li key={i}>
            <Prose text={item} inline />
          </li>
        ))}
      </ul>
    </section>
  );
  return (
    <div className="max-w-[46rem] space-y-4">
      {reopen.length > 0 && list("Reopen this if", reopen)}
      {via.length > 0 && list("Where an answer could come from", via)}
    </div>
  );
}

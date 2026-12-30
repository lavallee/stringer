// The Linked view: the question in context, as short lists rather than a graph. The reader
// questions it serves (from the story's audiences), the beats and claims that depend on its
// answer, and the other questions in the notebook.
import { useMemo } from "react";
import { Small } from "@/components/shell";
import { standingOf } from "@/logic/standing";
import type { Question } from "@/logic/types";
import { useWorkbench } from "@/workbench/context";
import { nbHref } from "@/workbench/routes";
import { Ref, StandingLabel } from "@/workbench/evidence";
import type { Address } from "@/screens/questions/address";
import { linkedTo, statusWord, type QuestionStanding } from "@/screens/questions/logic";

function Block({ title, count, empty, children }: { title: string; count: number; empty: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="min-w-0 space-y-2">
      <h3 className="flex items-baseline gap-2 border-b pb-1.5 text-sm font-medium">
        {title} <span className="text-xs font-normal text-muted-foreground tabular-nums">{count}</span>
      </h3>
      {count ? children : <Small>{empty}</Small>}
    </section>
  );
}

export function LinkedView({ question, address, standings }: { question: Question; address: Address; standings: Map<string, QuestionStanding> }) {
  const wb = useWorkbench()!;
  const snap = wb.live.picture!.snapshot;
  const links = useMemo(() => linkedTo(question, snap, wb.live.picture!.story, wb.known), [question, snap, wb.live.picture, wb.known]);
  const claims = links.claims.map((id) => snap.claims.find((c) => c.id === id)!).filter(Boolean);
  return (
    <div className="grid items-start gap-6 @3xl/main:grid-cols-2">
      <Block title="Reader questions it serves" count={links.readerQuestions.length} empty={<>No reader question is linked to {question.id}. Reader questions are written for an audience on the <a className="underline" href={nbHref(wb.slug, "audience")}>Audience</a> screen and can be pursued as a question.</>}>
        <ul className="space-y-2 text-sm">
          {links.readerQuestions.map((rq) => (
            <li key={rq.id} className="flex gap-2">
              <Ref id={rq.id} />
              <span className="min-w-0">
                {rq.text}
                {(rq.audienceName || rq.audience) && <span className="block text-xs text-muted-foreground">for {rq.audienceName ?? rq.audience}</span>}
              </span>
            </li>
          ))}
        </ul>
      </Block>
      <Block title="Beats that depend on its answer" count={links.beats.length} empty={<>No beat in any outline answers its reader questions or uses the claims its answer cites. Outlines are on the <a className="underline" href={nbHref(wb.slug, "outline")}>Outline</a> screen.</>}>
        <ul className="space-y-2 text-sm">
          {links.beats.map((b) => (
            <li key={`${b.projection}-${b.id}`} className="space-y-0.5">
              <span className="flex flex-wrap items-center gap-1.5">
                <Ref id={b.projection} />
                <Ref id={b.id} />
                <span className="text-xs text-muted-foreground">{b.why}</span>
              </span>
              {b.says && <span className="line-clamp-2 block">{b.says}</span>}
            </li>
          ))}
        </ul>
      </Block>
      <Block title="Claims its answer rests on" count={claims.length} empty={question.status === "answered" ? "Its recorded answer cites no claim in the notebook." : "It has no recorded answer yet, so nothing rests on it."}>
        <ul className="space-y-1.5 text-sm">
          {claims.map((c) => (
            <li key={c.id} className="space-y-0.5">
              <span className="flex flex-wrap items-center gap-2">
                <Ref id={c.id} />
                <StandingLabel view={standingOf(c, wb.live.assessments)} bare className="text-xs" />
              </span>
              <span className="line-clamp-2 block">{c.text}</span>
            </li>
          ))}
        </ul>
      </Block>
      <Block title="Other questions in this notebook" count={links.siblings.length} empty="This is the notebook's only question.">
        <ul className="space-y-2 text-sm">
          {links.siblings.map((q) => (
            <li key={q.id}>
              <a href={address.question(q.id)} className="group block">
                <span className="mr-1.5 font-mono text-[11px] text-muted-foreground">{q.id}</span>
                <span className="text-xs font-medium">{statusWord(q.status)}</span>
                <span className="line-clamp-2 block group-hover:underline">{q.text}</span>
                <span className="block text-xs text-muted-foreground">{standings.get(q.id)?.line}</span>
              </a>
            </li>
          ))}
        </ul>
      </Block>
    </div>
  );
}
